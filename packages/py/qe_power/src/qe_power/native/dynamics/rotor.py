"""Synchronous machines with field, dampers, saturation, voltage regulator, stabiliser and governor (WP-3.31, CC-19).

The machine is its equivalent circuit (Kundur 1994, sections 3.4 and 4.1): in each axis the mutual reactance Xa and the rotor
circuits behind their leakage. State: the flux linkages of the rotor circuits.

    d(flux)/dt = w0 (voltage - R i),    i = (flux - air-gap flux) / X          field, damper d, dampers q1 and q2
    vd = -Ra id + Xq'' iq - e2          vq = -Ra iq - Xd'' id + e1             stator, transients and speed voltage left out
    e1 = Xad'' (flux_fd / Xfd + flux_1d / X1d)          e2 = Xaq'' (flux_1q / X1q + flux_2q / X2q)
    air-gap torque = P + Ra I^2

A missing circuit has infinite leakage. All vectors run over the machines; currents and voltages are per unit of the machine.
"""
import math

import numpy as np

STATES = ("angle", "speed", "field", "d1", "q1", "q2", "measured", "lead", "exciter", "washout", "stage1", "stage2", "gate", "turbine", "droop")
AT = {name: k for k, name in enumerate(STATES)}
FASTEST = 1e-4  # seconds; a shorter time constant acts at once


class RotorError(ValueError):
    pass


def circuits(row, name, w0):
    """Elements of the equivalent circuits from the usual constants, with the classical definitions (Kundur 1994, table 4.1)."""
    xl, xd, xq, xd1 = row["xl_pu"], row["xd_pu"], row["xq_pu"], row["xd_transient_pu"]

    def falls(*values):
        if any(b >= a for a, b in zip(values, values[1:], strict=False)):
            raise RotorError(f"{name}: reactances must fall in the order synchronous, transient, subtransient, leakage")

    def pair(reactance, time, what):
        given = row.get(reactance), row.get(time)
        if (given[0] is None) != (given[1] is None):
            raise RotorError(f"{name}: the {what} needs both its reactance and its time constant")
        return given

    xd2, td2 = pair("xd_subtransient_pu", "td0_subtransient_s", "damper in the d axis")
    xq1, tq1 = pair("xq_transient_pu", "tq0_transient_s", "first damper in the q axis")
    xq2, tq2 = pair("xq_subtransient_pu", "tq0_subtransient_s", "second damper in the q axis")
    s10, s12 = pair("saturation_1_0", "saturation_1_2", "saturation curve")
    falls(xd, xd1, *([xd2] if xd2 else []), xl)
    falls(xq, *(x for x in (xq1, xq2) if x), xl)
    xad, xaq = xd - xl, xq - xl
    # Inverse leakage: 0 means that the circuit does not exist.
    bfd = 1 / (xd1 - xl) - 1 / xad
    rfd = (xad + 1 / bfd) / (w0 * row["td0_transient_s"])
    b1d = 1 / (xd2 - xl) - 1 / (xd1 - xl) if xd2 else 0.0
    r1d = (1 / b1d + xd1 - xl) / (w0 * td2) if xd2 else 0.0
    b1q = 1 / (xq1 - xl) - 1 / xaq if xq1 else 0.0
    r1q = (xaq + 1 / b1q) / (w0 * tq1) if xq1 else 0.0
    before = (xq1 if xq1 else xq) - xl
    b2q = 1 / (xq2 - xl) - 1 / before if xq2 else 0.0
    r2q = (1 / b2q + before) / (w0 * tq2) if xq2 else 0.0
    if s10 is not None and not 0 < s10 < 1.2 * s12:
        raise RotorError(f"{name}: the saturation at 1.2 pu must be above that at 1.0 pu")
    return {"xl": xl, "ra": row["ra_pu"], "xad": xad, "xaq": xaq, "bfd": bfd, "rfd": rfd, "b1d": b1d, "r1d": r1d, "b1q": b1q, "r1q": r1q, "b2q": b2q, "r2q": r2q,
            "sat": s10 or 0.0, "bend": math.log(1.2 * s12 / s10) / 0.2 if s10 else 0.0}


class Rotors:
    """All machines with rotor circuits. a turns network voltage into machine voltage, share turns machine current into system current."""

    def __init__(self, rows, w0):
        self.names, self.w0 = [r["id"] for r in rows], w0
        parts = [circuits(r["data"], r["id"], w0) for r in rows]
        for key in ("xl", "ra", "xad", "xaq", "bfd", "rfd", "b1d", "r1d", "b1q", "r1q", "b2q", "r2q", "sat", "bend"):
            setattr(self, key, np.array([p[key] for p in parts]))
        self.a, self.share = np.array([r["a"] for r in rows]), np.array([r["share"] for r in rows])
        self.h, self.d = np.array([r["h"] for r in rows]), np.array([r["d"] for r in rows])
        self.avr = _Columns([r.get("regulator") for r in rows], {"gain": 0, "measuring_s": 0, "lead_s": 0, "lag_s": 0, "exciter_s": 0, "field_min_pu": -np.inf, "field_max_pu": np.inf})
        self.pss = _Columns([r.get("stabiliser") for r in rows], {"gain": 0, "washout_s": 1, "lead_1_s": 0, "lag_1_s": 0, "lead_2_s": 0, "lag_2_s": 0, "limit_pu": 0})
        self.gov = _Columns([r.get("governor") for r in rows], {"droop_pu": np.inf, "servo_s": 1, "gate_min_pu": -np.inf, "gate_max_pu": np.inf, "lead_s": 0, "reheat_s": 0, "water_s": 0, "temporary_droop_pu": 0, "reset_s": 0})
        self.hydro = np.array([bool(r.get("governor")) and r["governor"]["kind"] == "hydro" for r in rows])
        self.saturated = bool(self.sat.any())
        self.n, self.ra2 = len(rows), np.concatenate((self.ra, self.ra))

    # Air gap

    def factor(self, flux):
        """How much of the unsaturated reactance is left at this air-gap flux: flux / (flux + extra ampere-turns)."""
        return flux / (flux + self.sat * np.exp(self.bend * (flux - 1.0)))

    def inside(self, state, k):
        """(e1, e2, Xd'', Xq'', Xad'', Xaq'') at saturation k."""
        sd = 1 / (1 / (k * self.xad) + self.bfd + self.b1d)
        sq = 1 / (1 / (k * self.xaq) + self.b1q + self.b2q)
        return sd * (state[AT["field"]] * self.bfd + state[AT["d1"]] * self.b1d), sq * (state[AT["q1"]] * self.b1q + state[AT["q2"]] * self.b2q), self.xl + sd, self.xl + sq, sd, sq

    def currents(self, state, z, v0):
        """Solve stator and network together: V = Z I + v0 at the machine terminals, on the system base.

        Without saturation this is one linear system. With it, the air-gap flux is repeated until it stands still.
        """
        turn = np.exp(1j * (state[AT["angle"]] - np.pi / 2))
        couple = self.a[:, None] * z * (self.a * self.share)[None, :] * turn[None, :] / turn[:, None]
        open_voltage = self.a * v0 / turn
        k, before = getattr(self, "_k", np.ones(self.n)) if self.saturated else np.ones(self.n), None
        n = self.n
        fixed, m = np.empty((2 * n, 2 * n)), np.empty((2 * n, 2 * n))
        fixed[:n, :n], fixed[:n, n:], fixed[n:, :n], fixed[n:, n:] = couple.real, -couple.imag, couple.imag, couple.real
        fixed.ravel()[::2 * n + 1] += self.ra2
        right = np.empty(2 * n)
        for _ in range(100):
            e1, e2, xd, xq, sd, sq = self.inside(state, k)
            m[:] = fixed
            m.ravel()[n:2 * n * n:2 * n + 1] -= xq  # diagonal of the upper right block
            m.ravel()[2 * n * n::2 * n + 1] += xd  # and of the lower left block
            right[:n], right[n:] = -e2 - open_voltage.real, e1 - open_voltage.imag
            i = np.linalg.solve(m, right)
            i_d, i_q = i[:n], i[n:]
            gap = np.hypot(e1 - sd * i_d, e2 - sq * i_q)
            if not self.saturated:
                break
            wanted = self.factor(gap)
            miss = wanted - k
            if np.max(np.abs(miss)) < 1e-12:
                break
            # Secant step per machine: the plain repetition converges slowly at high saturation.
            step = miss if before is None else np.where(np.abs(before[1] - miss) > 1e-15, miss * (k - before[0]) / np.where(np.abs(before[1] - miss) > 1e-15, before[1] - miss, 1), miss)
            before, k = (k, miss), _between(k + _between(step, -0.2, 0.2), 0.05, 1.0)
        self._k = k
        flux_d, flux_q = e1 - sd * i_d, e2 - sq * i_q
        v = couple @ (i_d + 1j * i_q) + open_voltage
        return i_d, i_q, v, flux_d, flux_q, turn

    # The moment before the fault

    def start(self, voltage, power):
        """Steady state with this terminal voltage and power, both on the system base. Returns the states and keeps the references."""
        v = self.a * np.abs(voltage)
        i = np.conj(power / self.share / v)  # terminal voltage as reference
        gap = np.abs(v + (self.ra + 1j * self.xl) * i)
        k = self.factor(gap)
        self._k = k
        inner = np.angle(v + (self.ra + 1j * (self.xl + k * self.xaq)) * i)
        angle = inner + np.angle(voltage)
        turn = np.exp(1j * (inner - np.pi / 2))
        vdq, idq = v / turn, i / turn
        field_current = (vdq.imag + self.ra * idq.imag + (self.xl + k * self.xad) * idq.real) / (k * self.xad)
        state = np.zeros((len(STATES), self.n))
        flux_d, flux_q = k * self.xad * (field_current - idq.real), -k * self.xaq * idq.imag
        state[AT["angle"]] = angle
        state[AT["field"]] = flux_d + field_current / self.bfd
        state[AT["d1"]] = flux_d
        state[AT["q1"]] = state[AT["q2"]] = flux_q
        self.field0 = self.xad * field_current
        self.power0 = vdq.real * idq.real + vdq.imag * idq.imag + self.ra * np.abs(idq) ** 2
        state[AT["measured"]] = v
        for name, low, high, value, what in (("avr", "field_min_pu", "field_max_pu", self.field0, "field voltage"), ("gov", "gate_min_pu", "gate_max_pu", self.power0, "turbine power")):
            data = getattr(self, name)
            for j in np.flatnonzero(data.given & ((value < data[low] - 1e-9) | (value > data[high] + 1e-9))):
                raise RotorError(f"{self.names[j]}: before the fault it needs a {what} of {value[j]:.3f} pu, outside its limits")
        drive = np.where(self.avr.given, self.field0 / np.where(self.avr.given, self.avr["gain"], 1), 0)
        self.reference = drive + v
        state[AT["lead"]], state[AT["exciter"]] = drive, self.field0
        state[AT["gate"]] = state[AT["turbine"]] = self.power0
        return state

    # In motion

    def controls(self, state, v):
        """(field voltage, turbine power, slopes of the control states)."""
        slope, speed = np.zeros_like(state), state[AT["speed"]]
        avr, pss, gov = self.avr, self.pss, self.gov
        # Stabiliser: washout and two lead-lag stages on the speed.
        washed = pss["gain"] * speed - state[AT["washout"]]
        slope[AT["washout"]] = np.where(pss.given, washed / pss["washout_s"], 0)
        first, slope[AT["stage1"]] = _lead_lag(washed, state[AT["stage1"]], pss["lead_1_s"], pss["lag_1_s"], pss.given)
        second, slope[AT["stage2"]] = _lead_lag(first, state[AT["stage2"]], pss["lead_2_s"], pss["lag_2_s"], pss.given)
        extra = _between(second, -pss["limit_pu"], pss["limit_pu"])
        # Regulator: measured voltage, lead-lag, exciter with firm limits.
        size = np.abs(v)
        seen = np.where(avr["measuring_s"] > FASTEST, state[AT["measured"]], size)
        slope[AT["measured"]] = np.where(avr.given & (avr["measuring_s"] > FASTEST), (size - state[AT["measured"]]) / np.maximum(avr["measuring_s"], FASTEST), 0)
        led, slope[AT["lead"]] = _lead_lag(self.reference + extra - seen, state[AT["lead"]], avr["lead_s"], avr["lag_s"], avr.given)
        wanted, low, high = avr["gain"] * led, avr["field_min_pu"], avr["field_max_pu"]
        slow = avr.given & (avr["exciter_s"] > FASTEST)
        held = _between(state[AT["exciter"]], low, high)
        slope[AT["exciter"]] = np.where(slow, _firm((wanted - held) / np.maximum(avr["exciter_s"], FASTEST), state[AT["exciter"]], low, high), 0)
        field = np.where(slow, held, np.where(avr.given, _between(wanted, low, high), self.field0))
        # Governor and turbine.
        call = -speed / gov["droop_pu"]
        temporary = np.where(self.hydro, gov["temporary_droop_pu"], 0)
        slower = np.where(self.hydro, gov["reset_s"] * temporary / np.where(np.isfinite(gov["droop_pu"]), gov["droop_pu"], 1), 0)
        call, slope[AT["droop"]] = _lead_lag(call, state[AT["droop"]], np.where(self.hydro, gov["reset_s"], 0), slower, gov.given)
        gate = _between(state[AT["gate"]], gov["gate_min_pu"], gov["gate_max_pu"])
        slope[AT["gate"]] = np.where(gov.given, _firm((self.power0 + call - gate) / gov["servo_s"], state[AT["gate"]], gov["gate_min_pu"], gov["gate_max_pu"]), 0)
        steam, slope_steam = _lead_lag(gate, state[AT["turbine"]], gov["lead_s"], gov["reheat_s"], gov.given & ~self.hydro)
        water = np.maximum(gov["water_s"], FASTEST)  # (1 - sT) / (1 + sT/2) = 3 / (1 + sT/2) - 2
        slope[AT["turbine"]] = np.where(self.hydro, (gate - state[AT["turbine"]]) / (water / 2), slope_steam)
        power = np.where(gov.given, np.where(self.hydro, 3 * state[AT["turbine"]] - 2 * gate, steam), self.power0)
        return field, power, slope

    def slopes(self, state, z, v0):
        """(d state / dt, currents into the network on the system base)."""
        i_d, i_q, v, flux_d, flux_q, turn = self.currents(state, z, v0)
        field, power, slope = self.controls(state, v)
        torque = v.real * i_d + v.imag * i_q + self.ra * (i_d ** 2 + i_q ** 2)
        slope[AT["angle"]] = self.w0 * state[AT["speed"]]
        slope[AT["speed"]] = (power - torque - self.d * state[AT["speed"]]) / (2 * self.h)
        slope[AT["field"]] = self.w0 * self.rfd * (field / self.xad - (state[AT["field"]] - flux_d) * self.bfd)
        slope[AT["d1"]] = -self.w0 * self.r1d * (state[AT["d1"]] - flux_d) * self.b1d
        slope[AT["q1"]] = -self.w0 * self.r1q * (state[AT["q1"]] - flux_q) * self.b1q
        slope[AT["q2"]] = -self.w0 * self.r2q * (state[AT["q2"]] - flux_q) * self.b2q
        return slope, (i_d + 1j * i_q) * turn * self.a * self.share, (np.abs(v), field, power, torque)

    def used(self):
        """Which states exist, as a mask of the state array."""
        mask = np.zeros((len(STATES), self.n), dtype=bool)
        mask[[AT["angle"], AT["speed"], AT["field"]]] = True
        mask[AT["d1"]], mask[AT["q1"]], mask[AT["q2"]] = self.b1d > 0, self.b1q > 0, self.b2q > 0
        mask[AT["measured"]], mask[AT["exciter"]] = self.avr["measuring_s"] > FASTEST, self.avr["exciter_s"] > FASTEST
        mask[AT["lead"]] = self.avr["lag_s"] > FASTEST
        mask[AT["washout"]] = self.pss.given
        mask[AT["stage1"]], mask[AT["stage2"]] = self.pss["lag_1_s"] > FASTEST, self.pss["lag_2_s"] > FASTEST
        mask[AT["gate"]], mask[AT["droop"]] = self.gov.given, self.hydro & (self.gov["temporary_droop_pu"] * self.gov["reset_s"] > 0)
        mask[AT["turbine"]] = self.hydro | (self.gov["reheat_s"] > FASTEST)
        return mask


class _Columns:
    """Data of an optional control for all machines; machines without it get values that do nothing."""

    def __init__(self, rows, idle):
        self.given = np.array([r is not None for r in rows])
        self.columns = {k: np.array([idle[k] if r is None or r.get(k) is None else float(r[k]) for r in rows]) for k in idle}

    def __getitem__(self, key):
        return self.columns[key]


def _lead_lag(signal, state, lead, lag, given):
    """(1 + s lead) / (1 + s lag). Without a lag the signal passes."""
    works = given & (lag > FASTEST)
    lag = np.where(works, lag, 1)
    return np.where(works, state + lead / lag * (signal - state), np.where(given, signal, 0)), np.where(works, (signal - state) / lag, 0)


def _firm(slope, value, low, high):
    """A limit that stops the state itself, so it leaves the limit as soon as the slope turns."""
    return np.where(((value >= high) & (slope > 0)) | ((value <= low) & (slope < 0)), 0, slope)


def _between(value, low, high):
    """np.clip does the same for these small arrays at four times the price."""
    return np.minimum(np.maximum(value, low), high)
