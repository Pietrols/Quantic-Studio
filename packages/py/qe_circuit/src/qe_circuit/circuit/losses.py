"""Losses and temperature of switches (WP-6.32).

    conduction   integral of (Vf + Ron i) i over every step, exact for a current of straight pieces
    leakage      integral of Goff v^2 while the part blocks
    switching    energy tables of the user, read at the current of each change and scaled with the blocked voltage
    temperature  junction -> case (stages R, tau) -> sink -> air; the loss of a hot switch is larger, so both are solved together

An ideal switch changes in no time, so the circuit itself does not feel the switching energy. It is added to the loss and to the power
that the source must give. The balance of the circuit is checked on its own: what sources give = what loads take + conduction + storage.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.base import show
from qe_circuit.errors import CircuitError
from qe_circuit.study import record_result

from .studies import Bench, guarded, runner
from .system import Now, short

STORES = ("capacitor", "inductor", "coupled_inductors", "inertia", "elastic_shaft")
REFERENCE = 25.0          # degree Celsius of the on resistance in the model
TABLES = ("on_energy", "off_energy", "recovery_energy")


def table(part, name):
    rows = np.asarray(part.p[name], dtype=float)
    if not rows.size:
        return None                                     # left out: the energy is unknown, which is not the same as [[0, 0]]
    if rows.ndim != 2 or rows.shape[1] != 2 or not np.isfinite(rows).all() or (rows < 0).any() or (np.diff(rows[:, 0]) <= 0).any():
        part.fail(name, "needs rows [current, energy] with rising currents and no negative value")
    return rows


def is_power(part):
    """Whether a part with modes is a switch of the power circuit and not a pin of the logic, which gives power like a source."""
    return "on_energy" in part.p


def read(rows, current):
    """Energy at a current: straight between the rows, along the last piece beyond them. Returns (energy, whether beyond)."""
    x, y, current = rows[:, 0], rows[:, 1], abs(current)
    if len(rows) == 1:
        return float(y[0]), False
    if current > x[-1]:
        return max(float(y[-1] + (y[-1] - y[-2]) / (x[-1] - x[-2]) * (current - x[-1])), 0.0), True
    return float(np.interp(current, x, y)), False


class Meter:
    """Adds up energies between two instants, one accepted step after the other."""

    def __init__(self, system, begin, end):
        self.system, self.begin, self.end = system, begin, end
        self.last = None
        self.energy = np.zeros(len(system.parts))
        n = len(system.switching)
        self.fixed, self.ohmic, self.leak = np.zeros(n), np.zeros(n), np.zeros(n)      # by the forward voltage, by the resistance, while it blocks
        self.square = np.zeros(n)
        self.times, self.course = [begin], []              # of every step: power of each switch at its begin, middle and end, [that stays, that grows with the on resistance]

    def add(self, t, z, rate, after=False):
        s = self.system
        z = np.append(z, 0.0) if len(z) == s.size else np.asarray(z)
        if self.last is not None and t > self.last[0] and t > self.begin and self.last[0] < self.end:
            self.piece(*self.last, t, z)
        self.last = (t, z.copy())

    def piece(self, t0, z0, t1, z1):
        s = self.system
        if t0 < self.begin or t1 > self.end:             # a step that lies across the edge of the window counts with its inner part
            a, b = max(t0, self.begin), min(t1, self.end)
            z0, z1 = z0 + (z1 - z0) * (a - t0) / (t1 - t0), z0 + (z1 - z0) * (b - t0) / (t1 - t0)
            t0, t1 = a, b
        h = t1 - t0
        slope = (z1 - z0)[:-1] / h
        # Voltages and currents run straight, so a power is a parabola and three points give its exact area (Simpson).
        for share, at, z in ((1, t0, z0), (4, t0 + h / 2, (z0 + z1) / 2), (1, t1, z1)):
            now = Now(s, z[:-1] if len(z) > s.size else z, slope, at, at == t0)
            for k, part in enumerate(s.parts):
                self.energy[k] += share * h / 6 * s.power(part, now.of(part))
        course = np.zeros((len(s.switching), 2, 3))
        for k, (part, mode) in enumerate(zip(s.switching, s.mode, strict=True)):
            row = s.index[part.path]["i"]
            i0, i1 = z0[row], z1[row]
            if mode:
                vf, r, _ = part.drop(mode)
                self.fixed[k] += vf * abs(i0 + i1) / 2 * h
                self.ohmic[k] += r * h / 3 * (i0 * i0 + i0 * i1 + i1 * i1)
                i = np.array([i0, (i0 + i1) / 2, i1])
                course[k] = vf * abs(i), r * i * i
            else:
                p, n = s.index[part.path]["p"], s.index[part.path]["n"]
                v0, v1, g = z0[p] - z0[n], z1[p] - z1[n], part.p.get("off_conductance", 0.0)
                self.leak[k] += g * h / 3 * (v0 * v0 + v0 * v1 + v1 * v1)
                course[k, 0] = g * np.array([v0, (v0 + v1) / 2, v1]) ** 2
            self.square[k] += h / 3 * (i0 * i0 + i0 * i1 + i1 * i1) if mode else 0.0
        self.times.append(t1)
        self.course.append(course)


def switched(run, meter, tables):
    """Energies of all changes in the window: {path: {on, off, recovery}}, [(t, path, energy)], the parts whose table was too short and {path: what has no table}."""
    parts = {p.path: p for p in run.system.switching}
    total = {path: dict.fromkeys(("on", "off", "recovery"), 0.0) for path in parts}
    single, beyond, missing = [], set(), {}
    for c in run.changes:
        if not meter.begin < c.t <= meter.end:
            continue
        part, found = parts[c.path], []
        names = part.modes
        if names[c.after] in ("closed", "transistor", "conducting"):
            found.append(("on", "on_energy", c.i1, c.v0))
        if names[c.before] in ("closed", "transistor", "conducting"):
            found.append(("off", "off_energy", c.i0, c.v1))
        if names[c.before] == "diode":
            found.append(("recovery", "recovery_energy", c.i0, c.v1))
        for kind, name, current, voltage in found:
            if name not in tables[c.path]:
                continue                        # a push button or a pin has no field for it
            if tables[c.path][name] is None:
                missing.setdefault(c.path, {})[name] = None
                continue
            energy, out = read(tables[c.path][name], current)
            energy *= abs(voltage) / part.p["reference_voltage"]
            if out:
                beyond.add(c.path)
            total[c.path][kind] += energy
            single.append((c.t, c.path, energy))
    return total, single, sorted(beyond), missing


# ---- heat -------------------------------------------------------------------------------------------------------------------------------


def stages(rows, path):
    try:
        a = np.asarray(rows, dtype=float)
        a = a.reshape(0, 2) if not a.size else a
    except (TypeError, ValueError, OverflowError):
        a = np.zeros(0)
    if a.ndim != 2 or a.shape[1] != 2 or not np.isfinite(a).all() or (a < 0).any():
        raise CircuitError("THERMAL_STAGES", "The stages from junction to case are rows [K/W, s], none of them negative", path, "stages")
    return a


def temperatures(ambient, loss, growth, own, shared):
    """Junction temperatures at rest. The loss of switch k is loss[k] + growth[k] (T[k] - 25), so T = Ta + Z P(T) is a set of linear equations.

    own[k] is the resistance from junction to sink, shared[k][j] the resistance of a common sink. Without a stable answer: None.
    """
    z = np.diag(own) + shared
    loop = z * growth
    # Z is symmetric and not negative, so the roots of Z dP/dT are real. A loss that falls with temperature only steadies the system.
    if len(loss) and np.linalg.eigvals(loop).real.max() >= 1:
        return None                                     # each kelvin makes more heat than the cooling carries away for it
    return np.linalg.solve(np.eye(len(loss)) - loop, ambient + z @ (loss - growth * REFERENCE)) if len(loss) else np.zeros(0)


class Course:
    """Temperature above the case when a course of power repeats for ever.

    power[j, k] is the power of kind j at the begin, in the middle and at the end of step k: a parabola, as currents run straight. Kind 0 stays, kind 1
    grows with the on resistance. edges[j, k] is an energy released in no time at the end of step k; it lifts a stage by R E / tau. Every stage is
    solved exactly, T + tau dT/dt = R P, so the answer does not depend on the steps. A stage without a time has no heat to store: there an edge counts
    with its mean.
    """

    def __init__(self, rows, times, power, edges):
        h, power, edges = np.diff(times), np.asarray(power, dtype=float), np.asarray(edges, dtype=float)
        self.p0, self.a, self.b = power[..., 0], 4 * power[..., 1] - 3 * power[..., 0] - power[..., 2], 2 * (power[..., 0] - 2 * power[..., 1] + power[..., 2])
        self.power = (power @ [1, 4, 1] / 6 @ h + edges.sum(axis=1)) / h.sum()          # means of both kinds
        self.level, self.still, self.stages = np.zeros((2, 1)), 0.0, []
        self.after = np.zeros_like(edges)                                               # just after the edge at the end of each step
        for r, tau in rows:
            if tau == 0:
                self.still += r
                self.level += r * (edges.sum(axis=1) / h.sum())[:, None]
                self.after += r * power[..., 2]
            elif h.sum() / tau < 1e-12:                                                 # so slow that it stands still at its mean
                self.level += r * self.power[:, None]
            else:
                k, begin = h / tau, np.empty_like(edges)
                keep, rise, lift = np.exp(-k).tolist(), self._rise(r, k, slice(None), 1.0), r * edges / tau
                for j in range(2):
                    gain, x = (rise[j] + lift[j]).tolist(), 0.0
                    for f, g in zip(keep, gain, strict=True):
                        x = x * f + g
                    x /= -math.expm1(-h.sum() / tau)                                    # the start that the period reproduces
                    for n, (f, g) in enumerate(zip(keep, gain, strict=True)):
                        begin[j, n] = x
                        x = x * f + g
                self.stages.append((r, k, begin))
                self.after += begin * np.exp(-k) + rise + lift
        self.after += self.level

    def _rise(self, r, k, which, s):
        """What the power of a step adds to a stage up to the share s of the step."""
        k, p0, a, b = k[which], self.p0[:, which], self.a[:, which], self.b[:, which]
        gone = -np.expm1(-k * s)
        # A short step: the mean power up to s. A longer one: the parabola that the temperature runs along, plus what fades away.
        b1 = a - 2 * b / k
        return r * np.where(k < 1e-3, (p0 + s * (a / 2 + s * b / 3)) * gone, (p0 - b1 / k) * gone + s * (b1 + s * b))

    def at(self, which, s):
        """Temperatures of both kinds at the share s of the steps `which`."""
        out = self.level + self.still * (self.p0[:, which] + s * (self.a[:, which] + s * self.b[:, which]))
        for r, k, begin in self.stages:
            out = out + begin[:, which] * np.exp(-k[which] * s) + self._rise(r, k, which, s)
        return out

    def _bend(self, which, s):
        """No second derivative of the temperature is larger than this from s to the end of the step."""
        p0, a, b = self.p0[:, which], self.a[:, which], self.b[:, which]
        out = 2 * self.still * abs(b)
        for r, k, begin in self.stages:
            k, begin = k[which], begin[:, which]
            slow = k * k * (abs(begin - r * p0) + r * (abs(a) / 2 + abs(b) / 3)) + r * k * (abs(a) + 2 * abs(b))
            fast = 2 * r * abs(b) + k * k * np.exp(-k * s) * abs(begin - r * (p0 - (a - 2 * b / k) / k))
            out = out + np.where(k < 1e-3, slow, fast)
        return out

    def highest(self, factor):
        """The highest temperature with kind 1 taken `factor` times. No sample decides: a piece is given up only when its bend proves that nothing higher lies in it."""
        kinds, n = np.array([1.0, factor]), len(self.p0[0])
        which, low, high = np.repeat(np.arange(n), 4), np.tile([0.0, 0.25, 0.5, 0.75], n), np.tile([0.25, 0.5, 0.75, 1.0], n)
        left, right = kinds @ self.at(which, low), kinds @ self.at(which, high)
        best = max(float((kinds @ self.after).max()), float(left.max()), float(right.max()))
        for _ in range(200):
            above = np.maximum(left, right) + (high - low) ** 2 / 8 * (kinds @ self._bend(which, low))
            open_ = above > best + 1e-10 * abs(best)
            if not open_.any():
                break
            which, low, high, left, right = (v[open_] for v in (which, low, high, left, right))
            middle = (low + high) / 2
            now = kinds @ self.at(which, middle)
            best = max(best, float(now.max()))
            which, low, high, left, right = np.tile(which, 2), np.append(low, middle), np.append(middle, high), np.append(left, now), np.append(now, right)
        return best


def step_response(rows, times, power=1.0):
    """Temperature above the case after a power is switched on: P sum R (1 - e^(-t/tau))."""
    t = np.asarray(times, dtype=float)
    return power * sum((r * (1.0 if tau == 0 else -np.expm1(-t / tau)) for r, tau in rows), np.zeros(len(t)))


def largest_sink(ambient, loss, growth, own, limits, hottest=lambda t: t):
    """Largest resistance from sink to air that keeps every junction at or below its limit, or None if even a perfect sink does not.

    hottest: from the mean temperatures to the highest ones. The limit holds for those.
    """
    n = len(loss)

    def fits(r):
        t = temperatures(ambient, loss, growth, own, np.full((n, n), r))
        return t is not None and bool((hottest(t) <= limits).all())
    if not fits(0.0):
        return None
    if not (loss > 0).any():
        return math.inf
    low, high = 0.0, 1e-3
    while fits(high):
        low, high = high, 2 * high
        if high > 1e9:
            return math.inf
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (middle, high) if fits(middle) else (low, middle)
    return low


# ---- the study -----------------------------------------------------------------------------------------------------------------------------


def number(value, name, least=0.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -1e300 < value < 1e300 or value < least:
        raise CircuitError("THERMAL_VALUE", f"{name} must be a number of at least {least:g}", "study", name.split()[-1], "study")
    return float(value)


@guarded("transient")
def losses(model, begin, end, *, start="given", ambient=40.0, cooling=None, sink=None, progress=None):
    """Mean losses between two instants, and temperatures at rest if this window repeats for ever.

    cooling: {path of a switch: {"stages": [[K/W, s], ...], "to_sink": K/W, "limit": degree Celsius}}. All of them sit on one sink.
    sink: its resistance to the air in K/W. Without it the largest one that keeps every limit is computed.
    """
    if cooling and not (isinstance(cooling, dict) and all(isinstance(c, dict) for c in cooling.values())):
        raise CircuitError("THERMAL_VALUE", 'cooling must be {"switch": {"stages": [[K/W, s], ...], "to_sink": K/W, "limit": degrees}, ...}', "study", "cooling", "study")
    b = Bench(model, REFERENCE, mixed=True)
    solver, s = b.ir["solver"], b.system
    begin, end = number(begin, "begin", -math.inf), number(end, "end", -math.inf)
    if not solver.get("start_s", 0.0) <= begin < end <= solver["stop_s"]:
        raise CircuitError("WINDOW", f"The window must lie inside the run, {solver.get('start_s', 0.0):g} to {solver['stop_s']:g} s, and end after its beginning", "study", "begin", "study")
    if not any(is_power(p) for p in s.switching):
        raise CircuitError("NO_SWITCHES", "There is no ideal switch, diode, thyristor or transistor with modes in this circuit", b.ir["model_id"], "elements", "model")
    names = {short(p.path): k for k, p in enumerate(s.switching) if is_power(p)}
    unknown = [n for n in cooling or {} if n not in names]
    if unknown:
        raise CircuitError("MISSING_LINK", f"There is no switch {unknown[0]!r}; there are: {', '.join(names)}", "study", "cooling", "study")
    tables = {p.path: {n: table(p, n) for n in TABLES if n in p.p} for p in s.switching}
    meter = Meter(s, begin, end)
    run = runner(b, solver, meter.add, progress, start)
    run.system = s
    status = run.run()
    total, single, beyond, missing = switched(run, meter, tables)
    span = end - begin
    notes = [{"code": "TABLE_RANGE", "message": f"{short(p)}: the current goes beyond the last row of an energy table; the last piece was continued", "severity": "warning", "element_ref": None} for p in beyond]
    if status == "partial":
        raise CircuitError("RUN_STOPPED", "The run was stopped before the end of the window", "study", "end", "study")

    fixed, ohmic, leak = meter.fixed / span, meter.ohmic / span, meter.leak / span
    switching = np.array([sum(total[p.path].values()) for p in s.switching]) / span
    growth = ohmic * np.array([p.p.get("resistance_rise", 0.0) for p in s.switching])
    rows, working = [], []
    kinds = {"given": 0.0, "taken": 0.0, "stored": 0.0, "conduction": 0.0, "open": 0.0}
    for part, energy in zip(s.parts, meter.energy, strict=True):
        if part.modes and is_power(part):
            kinds["conduction"] += energy / span
        elif part.type in STORES:
            kinds["stored"] += energy / span
        else:
            kinds["given" if energy < 0 else "taken"] += energy / span
    kinds.pop("open")
    given = 0.0 - kinds["given"]
    rest = given - kinds["taken"] - kinds["stored"] - kinds["conduction"]
    warm = {}
    if cooling:
        chosen = [names[n] for n in cooling]
        parts = [stages(c.get("stages", []), n) for n, c in cooling.items()]
        own = np.array([r[:, 0].sum() + number(c.get("to_sink", 0.0), "to_sink") for r, c in zip(parts, cooling.values(), strict=True)])
        limits = np.array([number(c.get("limit", 150.0), "limit", -273.15) for c in cooling.values()])
        loss, grow = (fixed + ohmic + leak + switching)[chosen], growth[chosen]
        ambient = number(ambient, "ambient", -273.15)
        swings = [swing(meter, single, s.switching[k].path, k, r) for k, r in zip(chosen, parts, strict=True)]
        heat = np.array([s.switching[k].p.get("resistance_rise", 0.0) for k in chosen])

        def hottest(t):
            factors = 1 + heat * (t - REFERENCE)
            return np.array([x + course.highest(f) - float(mean @ [1.0, f]) for x, f, (course, mean) in zip(t, factors, swings, strict=True)])
        largest = largest_sink(ambient, loss, grow, own, limits, hottest)
        if largest is None:
            bare = temperatures(ambient, loss, grow, own, np.zeros((len(loss),) * 2))
            bare = hottest(bare) if bare is not None else None
            who = list(cooling)[int(np.argmax(bare - limits)) if bare is not None else int(np.argmax(own * grow))]
            raise CircuitError("NO_HEATSINK", f"{who} gets too hot even on a perfect sink" + (f": {bare[list(cooling).index(who)]:.4g} degrees" if bare is not None else ": its loss rises faster than the heat leaves")
                               + ". Lower the loss, use a better case, or put more parts side by side.", s.switching[names[who]].path, "cooling")
        used = number(sink, "sink") if sink is not None else largest
        if math.isinf(used):
            used = 0.0
        t = temperatures(ambient, loss, grow, own, np.full((len(loss),) * 2, used))
        if t is None:
            raise CircuitError("THERMAL_RUNAWAY", f"On a sink of {used:g} K/W the loss rises faster with temperature than the heat leaves. The largest sink resistance that keeps all limits is {largest:.4g} K/W", "study", "sink", "study")
        for j, k in enumerate(chosen):
            if 1 + heat[j] * (t[j] - REFERENCE) < 0:
                raise CircuitError("RESISTANCE_RISE", f"At {t[j]:.4g} degrees the on resistance of {list(cooling)[j]} would be below zero: {heat[j]:g} per kelvin does not hold that far", s.switching[k].path, "resistance_rise")
        hot, peak = loss + grow * (t - REFERENCE), hottest(t)
        for j, (n, k) in enumerate(zip(cooling, chosen, strict=True)):
            warm[k] = {"junction_c": float(t[j]), "peak_junction_c": float(peak[j]), "limit_c": float(limits[j]), "loss_when_warm_w": float(hot[j])}
            if peak[j] > limits[j] + 1e-9 * abs(limits[j]):
                notes.append({"code": "TOO_HOT", "message": f"{n} reaches {peak[j]:.4g} degrees at its hottest moment ({t[j]:.4g} on average), above its limit of {limits[j]:g}. The sink may have at most {largest:.4g} K/W",
                              "severity": "warning", "element_ref": {"element_type": "element", "element_id": s.switching[k].path, "field": "cooling"}})
            working.append({"title": "junction at rest", "element": s.switching[k].path, "equation": "T = Ta + P (Rjc + Rcs) + Rsa sum(P)", "substituted":
                            f"{show(ambient)} + {show(float(hot[j]))} * {show(float(own[j]))} + {show(used)} * {show(float(hot.sum()))}", "result": f"{show(float(t[j]))} degrees Celsius"})
    for k, part in enumerate(s.switching):
        if not is_power(part):
            continue
        e = {n: v / span for n, v in total[part.path].items()}
        rows.append({"element": short(part.path), "forward_w": float(fixed[k]), "resistance_w": float(ohmic[k]), "leakage_w": float(leak[k]), **{f"{n}_w": float(v) for n, v in e.items()},
                     "total_w": float(fixed[k] + ohmic[k] + leak[k] + switching[k]), "rms_a": math.sqrt(meter.square[k] / span), **warm.get(k, {})})
        working.append({"title": f"mean loss, {show(begin)} to {show(end)} s", "element": part.path, "equation": "P = Vf mean(i) + Ron mean(i^2) + Goff mean(v^2) + (sum Eon + sum Eoff + sum Erec) / T",
                        "substituted": f"{show(float(fixed[k]))} + {show(float(ohmic[k]))} + {show(float(leak[k]))} + ({show(total[part.path]['on'])} + {show(total[part.path]['off'])} + {show(total[part.path]['recovery'])}) J / {show(span)} s",
                        "result": f"{show(rows[-1]['total_w'])} W"})
    moved = float(np.abs(meter.energy).sum()) / 2 / span         # what goes from one part to another; without a source the stores give it
    added = float(switching.sum())
    balance = {"given_w": given, "taken_w": kinds["taken"], "stored_w": kinds["stored"], "conduction_w": kinds["conduction"], "unexplained_w": rest, "switching_w": added,
               "efficiency": kinds["taken"] / (given + added) if given > 1e-9 * moved else None}
    working.append({"title": "balance", "equation": "given = taken + stored + conduction", "substituted": f"{show(given)} = {show(kinds['taken'])} + {show(kinds['stored'])} + {show(kinds['conduction'])} W",
                    "result": f"{show(rest)} W are left over, by the length of the steps"})
    if missing:
        which = "; ".join(f"{short(p)}: {', '.join(names)}" for p, names in sorted(missing.items()))
        first = min(missing)
        notes.append({"code": "NO_ENERGY_TABLE", "message": f"Changes without an energy table, so their losses are missing here, not zero: {which}. Give the table, or [[0, 0]] where there is no such loss",
                      "severity": "warning", "element_ref": {"element_type": "element", "element_id": first, "field": next(iter(missing[first]))}})
    if abs(kinds["stored"]) > 0.02 * abs(given):
        notes.append({"code": "NOT_SETTLED", "message": f"Coils and capacitors take {show(kinds['stored'])} W in this window, so it is not a steady state. Efficiency and temperatures need a later window of whole periods", "severity": "warning", "element_ref": None})
    if abs(rest) > 1e-2 * moved:
        notes.append({"code": "BALANCE", "message": f"{abs(rest) / moved:.2%} of the power is not accounted for; use a smaller tolerance", "severity": "warning", "element_ref": None})
    values = {"window_s": [begin, end], "switches": rows, "balance": balance}
    if cooling:
        values["sink"] = {"ambient_c": ambient, "resistance_k_per_w": used, "largest_k_per_w": None if math.isinf(largest) else largest}
    return record_result(model, "transient", "complete", notes, ir=b.ir, values=values, working=working,
                         solver={"steps": run.steps, "events": run.events, "switchings": len(run.changes), "relative_tolerance": run.rtol}, reached=float(run.t),
                         fidelity=[*b.fidelity, "switching energy from tables: it warms the switch but does not change the waveforms of the circuit",
                                   "on resistance grows in a straight line with temperature; the current is taken as unchanged by it", *(["temperatures at rest, as if the window repeated for ever"] if cooling else [])])


def swing(meter, single, path, k, rows):
    """The course of a junction above its case, and its two means."""
    times = np.array(meter.times)
    edges = np.zeros((2, len(times) - 1))
    for t, p, e in single:
        if p == path:
            edges[0, max(int(np.searchsorted(times, t)), 1) - 1] += e
    course = Course(rows, times, np.moveaxis(np.array(meter.course)[:, k], 1, 0), edges)
    return course, rows[:, 0].sum() * course.power
