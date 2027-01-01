"""Nonlinear parts: current and charge at every pin, with their slopes, at given pin voltages.

    load(v, old, gmin) -> (currents, slopes, charges or None, slopes of the charges, voltages used, limited)

An exponential turns a small step of the search into a huge current. `limit` therefore lets a junction voltage grow slowly, and
returns currents that are extended on the tangent to the voltages asked for. The search ends only when no voltage was limited.
Where a field is left open, the value is the default of the Berkeley SPICE3 user manual, chapter on semiconductor devices (energy gap
1.11 eV, XTI 3, junction 1 V and 0.5 for a diode, 0.75 V and 0.33 for a bipolar transistor, FC 0.5).
All voltages in V, currents in A into the part, charges in C, temperatures in K inside this file.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.base import P, register, show

from .parts import Part, TwoTerminal

T0 = 273.15
K_OVER_Q = 1.380649e-23 / 1.602176634e-19
Q = 1.602176634e-19
EXP_MAX = 80.0


def expo(x):
    """(exp(x), its slope), continued as a straight line above 80 so that no number overflows."""
    if x > EXP_MAX:
        e = math.exp(EXP_MAX)
        return e * (1 + x - EXP_MAX), e
    e = math.exp(x) if x > -700 else 0.0
    return e, e


def limit(new, old, scale, critical):
    """Junction voltage for the next turn of the search. `scale` is N Vt; above `critical` the current runs away."""
    if new > critical and abs(new - old) > 2 * scale:
        if old > 0:
            grow = 1 + (new - old) / scale
            return old + scale * math.log(grow) if grow > 0 else critical
        return scale * math.log(new / scale) if new > scale else critical
    return new


def junction(v, isat, scale, gmin):
    """Current and slope of an ideal junction with a small conductance beside it."""
    e, d = expo(v / scale)
    return isat * (e - 1) + gmin * v, isat * d / scale + gmin


def depletion(v, c0, vj, m, fc):
    """Charge and capacitance of a junction: C = C0 (1 - v/VJ)^-M, continued as a straight line in v above FC VJ."""
    if not c0:
        return 0.0, 0.0
    if v < fc * vj:
        u = 1 - v / vj
        return c0 * vj * (1 - u ** (1 - m)) / (1 - m), c0 * u**-m
    f1 = vj * (1 - (1 - fc) ** (1 - m)) / (1 - m)
    f2, f3 = (1 - fc) ** (1 + m), 1 - fc * (1 + m)
    return c0 * (f1 + (f3 * (v - fc * vj) + m / (2 * vj) * (v * v - (fc * vj) ** 2)) / f2), c0 / f2 * (f3 + m * v / vj)


def saturation(isat, t, tnom, eg, xti, n=1.0):
    """Is grows with the square of the charge carriers that heat makes: Is(T) = Is (T/Tnom)^(XTI/N) exp((T/Tnom - 1) EG / (N k T/q))."""
    r = t / tnom
    return isat * r ** (xti / n) * math.exp((r - 1) * eg / (n * K_OVER_Q * t))


def critical(isat, scale):
    return scale * math.log(scale / (math.sqrt(2) * isat))


class Device(Part):
    """`pins` are the terminals and inner nodes in the order of the voltages that load gets."""
    pins: tuple = ()
    stores = False
    steep = True           # far from the answer its slope misleads, so the search may not go too far at once

    def prepare(self, temperature, vt, gmin):
        """Values at the temperature, computed once."""

    @property
    def kt(self):
        """k T of the part itself, in joule: it may be warmer than the study."""
        return Q * self.vt

    def load(self, v, old, gmin):
        raise NotImplementedError

    def terminal_current(self, now):
        v = [now.v(k) if k != "ground" else 0.0 for k in self.pins]
        return self.load(v, v if self.settled is None else self.settled(v), 0.0)[0]

    settled = None

    def current(self, now):
        """Direct part of the current into the first terminal; the charging part comes from the change of the charge."""
        i = self.terminal_current(now)
        return i[0] + self.charging(now, 0)

    def charging(self, now, pin):
        if not self.stores:
            return 0.0
        if now.flow is not None:
            return now.charging(self, pin)
        v = [now.v(k) for k in self.pins]
        c = self.load(v, None if self.settled is None else self.settled(v), 0.0)[3]
        n = len(self.pins)
        return sum(c[pin * n + k] * float(now.dz[now.index[name]]) for k, name in enumerate(self.pins))


SEMI = {"eg": P(1.11, help="Energy gap in eV; 1.11 for silicon"), "xti": P(3.0), "temperature_offset": P(0.0, "kelvin", help="Warmer than the study by this much")}
CAPS = {"fc": P(0.5, low=0, below=0.95)}


@register
class Diode(Device, TwoTerminal):
    """p is the anode. Breakdown is an exponential of its own, so the curve is smooth."""
    type, title = "diode", "Diode"
    equation = "i = Is (exp(v / (N Vt)) - 1) - Ibv exp(-(v + BV) / (Nbv Vt))"
    P = {"saturation_current": P(1e-14, "ampere", above=0), "emission": P(1.0, above=0), "series_resistance": P(0.0, "ohm", low=0),
         "breakdown_voltage": P(math.inf, "volt", above=0), "breakdown_current": P(1e-3, "ampere", above=0), "breakdown_emission": P(1.0, above=0),
         "junction_capacitance": P(0.0, "farad", low=0), "junction_potential": P(1.0, "volt", above=0), "grading": P(0.5, low=0, below=1),
         "transit_time": P(0.0, "s", low=0), "area": P(1.0, above=0), **CAPS, **SEMI}
    conducts = (("p", "n"),)

    def __init__(self, path, p):
        super().__init__(path, p)
        self.inner = p.get("series_resistance", 0.0) > 0
        self.internal = ("a",) if self.inner else ()
        self.pins = ("a" if self.inner else "p", "n")
        self.stores = bool(p.get("junction_capacitance") or p.get("transit_time"))

    def stamp(self, m):
        if self.inner:
            m.conductance("p", "a", self.p["area"] / self.p["series_resistance"])

    def values(self):
        p = self.p
        return {"is": p["saturation_current"] * p["area"], "n": p["emission"], "bv": p["breakdown_voltage"], "ibv": p["breakdown_current"] * p["area"],
                "nbv": p["breakdown_emission"], "cj": p["junction_capacitance"] * p["area"], "vj": p["junction_potential"], "m": p["grading"], "tt": p["transit_time"]}

    def prepare(self, temperature, vt, gmin):
        w, p = self.values(), self.p
        t = temperature + p["temperature_offset"] + T0
        self.vt, self.gmin, self.w = K_OVER_Q * t, gmin, w
        self.isat = saturation(w["is"], t, 27.0 + T0, p["eg"], p["xti"], w["n"])
        self.scale, self.back = w["n"] * self.vt, w["nbv"] * self.vt
        self.crit = critical(self.isat, self.scale)
        self.crit_back = critical(w["ibv"], self.back) if math.isfinite(w["bv"]) else math.inf

    def law(self, v, gmin=None):
        """Current and slope. The helping conductance of the solver is part of it, unless gmin = 0 asks for the junction alone."""
        w = self.w
        i, g = junction(v, self.isat, self.scale, self.gmin if gmin is None else gmin)
        if w["bv"] < math.inf:
            e, d = expo(-(v + w["bv"]) / self.back)
            i -= w["ibv"] * e
            g += w["ibv"] * d / self.back
        return i, g

    def load(self, v, old, gmin):
        want = v[0] - v[1]
        used = want
        if old is not None:
            used = limit(want, old, self.scale, self.crit)
            if self.w["bv"] < math.inf and want < -self.w["bv"] + 10 * self.back:
                used = -(limit(-(want + self.w["bv"]), -(old + self.w["bv"]), self.back, max(self.crit_back, 0.0)) + self.w["bv"])
        i, g = self.law(used)
        g += gmin
        i = i + gmin * used + g * (want - used)
        cha = c = None
        if self.stores:
            w = self.w
            qd, cd = depletion(used, w["cj"], w["vj"], w["m"], self.p["fc"])
            id_, gd = junction(used, self.isat, self.scale, 0.0)
            qd, cd = qd + w["tt"] * id_, cd + w["tt"] * gd
            qd += cd * (want - used)
            cha, c = (qd, -qd), (cd, -cd, -cd, cd)
        return (i, -i), (g, -g, -g, g), cha, c, used, abs(used - want) > 1e-12 + 1e-9 * abs(want)

    def settled(self, v):
        return v[0] - v[1]

    def noise(self, now):
        i = self.law(now.v(*self.pins), 0.0)[0]          # the helping conductance makes no noise
        out = [(*self.pins, 2 * Q * abs(i), 0.0, "shot")]
        if self.inner:
            out.append(("p", "a", 4 * self.kt * self.p["area"] / self.p["series_resistance"], 0.0, "thermal"))
        return out

    def explain(self, now):
        v = now.v(*self.pins)
        return self.equation, f"v = {show(v)} V, Is = {show(self.isat)} A, N Vt = {show(self.scale)} V", f"i = {show(self.law(v)[0])} A"


@register
class Zener(Diode):
    """A diode whose breakdown goes through the point of the data sheet: `current` at `voltage`, with that slope there."""
    type, title = "zener", "Zener diode"
    equation = "i = Is (exp(v / (N Vt)) - 1) - Iz exp(-(v + Vz) / (rz Iz))"
    P = {"voltage": P(unit="volt", above=0, help="Vz at the test current"), "test_current": P(5e-3, "ampere", above=0), "dynamic_resistance": P(10.0, "ohm", above=0, help="rz at the test current"),
         "saturation_current": P(1e-14, "ampere", above=0), "emission": P(1.0, above=0), "junction_capacitance": P(0.0, "farad", low=0), **CAPS, **SEMI}

    def values(self):
        p = self.p
        return {"is": p["saturation_current"], "n": p["emission"], "bv": p["voltage"], "ibv": p["test_current"], "nbv": 1.0,
                "cj": p["junction_capacitance"], "vj": 1.0, "m": 0.5, "tt": 0.0}

    def prepare(self, temperature, vt, gmin):
        super().prepare(temperature, vt, gmin)
        self.back = self.p["dynamic_resistance"] * self.p["test_current"]
        self.crit_back = critical(self.w["ibv"], self.back)


@register
class Bipolar(Device):
    """Gummel and Poon's model. With the defaults it is that of Ebers and Moll. Constant base resistance."""
    type, title = "bjt", "Bipolar transistor"
    equation = "ic = (If - Ir) / qb - Ir/BR - ..., ib = If/BF + Ir/BR + ..., If = Is (exp(vbe / (NF Vt)) - 1)"
    fidelity = "bipolar transistor: Gummel-Poon with constant base resistance, without substrate, excess phase and quasi-saturation"
    terminals = {"c": "electrical", "b": "electrical", "e": "electrical"}
    P = {"polarity": P("npn", kind="choice", choices=("npn", "pnp")), "saturation_current": P(1e-16, "ampere", above=0),
         "forward_beta": P(100.0, above=0), "reverse_beta": P(1.0, above=0), "forward_emission": P(1.0, above=0), "reverse_emission": P(1.0, above=0),
         "forward_early": P(math.inf, "volt", above=0), "reverse_early": P(math.inf, "volt", above=0),
         "forward_knee": P(math.inf, "ampere", above=0), "reverse_knee": P(math.inf, "ampere", above=0),
         "leakage_be": P(0.0, "ampere", low=0), "leakage_be_emission": P(1.5, above=0), "leakage_bc": P(0.0, "ampere", low=0), "leakage_bc_emission": P(2.0, above=0),
         "base_resistance": P(0.0, "ohm", low=0), "collector_resistance": P(0.0, "ohm", low=0), "emitter_resistance": P(0.0, "ohm", low=0),
         "be_capacitance": P(0.0, "farad", low=0), "be_potential": P(0.75, "volt", above=0), "be_grading": P(0.33, low=0, below=1),
         "bc_capacitance": P(0.0, "farad", low=0), "bc_potential": P(0.75, "volt", above=0), "bc_grading": P(0.33, low=0, below=1),
         "forward_transit": P(0.0, "s", low=0), "reverse_transit": P(0.0, "s", low=0), "beta_exponent": P(0.0), "area": P(1.0, above=0), **CAPS, **SEMI}
    conducts = (("b", "e"), ("b", "c"))

    def __init__(self, path, p):
        super().__init__(path, p)
        self.series = [(t, f"{t}i", p.get(f, 0.0)) for t, f in (("c", "collector_resistance"), ("b", "base_resistance"), ("e", "emitter_resistance"))]
        self.internal = tuple(i for _, i, r in self.series if r > 0)
        self.pins = tuple(i if r > 0 else t for t, i, r in self.series)
        self.stores = any(p.get(k) for k in ("be_capacitance", "bc_capacitance", "forward_transit", "reverse_transit"))
        self.sign = -1.0 if p.get("polarity") == "pnp" else 1.0

    def stamp(self, m):
        for t, i, r in self.series:
            if r > 0:
                m.conductance(t, i, self.p["area"] / r)

    def prepare(self, temperature, vt, gmin):
        p, a = self.p, self.p["area"]
        t, tn = temperature + p["temperature_offset"] + T0, 27.0 + T0
        self.vt, self.gmin = K_OVER_Q * t, gmin
        rise = (t / tn) ** p["beta_exponent"]
        self.isat = a * saturation(p["saturation_current"], t, tn, p["eg"], p["xti"])
        self.bf, self.br = p["forward_beta"] * rise, p["reverse_beta"] * rise
        self.ise = a * saturation(p["leakage_be"], t, tn, p["eg"], p["xti"], p["leakage_be_emission"]) / rise if p["leakage_be"] else 0.0
        self.isc = a * saturation(p["leakage_bc"], t, tn, p["eg"], p["xti"], p["leakage_bc_emission"]) / rise if p["leakage_bc"] else 0.0
        self.nf, self.nr = p["forward_emission"] * self.vt, p["reverse_emission"] * self.vt
        self.ne, self.nc = p["leakage_be_emission"] * self.vt, p["leakage_bc_emission"] * self.vt
        self.crit = critical(self.isat, self.nf), critical(self.isat, self.nr)

    def law(self, vbe, vbc, gmin=None):
        """(ic, ib, slopes ic to vbe and vbc, slopes ib, forward charging current If/qb with its slopes to vbe and vbc, reverse one with its slope)"""
        p, a, gmin = self.p, self.p["area"], self.gmin if gmin is None else gmin
        f, df = junction(vbe, self.isat, self.nf, 0.0)
        r, dr = junction(vbc, self.isat, self.nr, 0.0)
        le, dle = junction(vbe, self.ise, self.ne, gmin)
        lc, dlc = junction(vbc, self.isc, self.nc, gmin)
        # Base charge: q1 from the width of the base, q2 from strong injection.
        inv = 1 - vbc / p["forward_early"] - vbe / p["reverse_early"]
        if inv > 1e-3:
            q1, q1e, q1c = 1 / inv, 1 / inv**2 / p["reverse_early"], 1 / inv**2 / p["forward_early"]
        else:                      # far outside of any real use; only a search passes here
            q1, q1e, q1c = 1e3, 0.0, 0.0
        q2 = f / (p["forward_knee"] * a) + r / (p["reverse_knee"] * a)
        q2e, q2c = df / (p["forward_knee"] * a), dr / (p["reverse_knee"] * a)
        root = math.sqrt(max(1 + 4 * q2, 1e-12))
        qb = q1 * (1 + root) / 2
        qbe, qbc = q1e * (1 + root) / 2 + q1 * q2e / root, q1c * (1 + root) / 2 + q1 * q2c / root
        it = (f - r) / qb
        ite, itc = df / qb - it * qbe / qb, -dr / qb - it * qbc / qb
        ic = it - r / self.br - lc
        ib = f / self.bf + r / self.br + le + lc
        ff = f / qb
        return ic, ib, ite, itc - dr / self.br - dlc, df / self.bf + dle, dr / self.br + dlc, ff, (df - ff * qbe) / qb, -ff * qbc / qb, r, dr

    def load(self, v, old, gmin):
        s = self.sign
        want = s * (v[1] - v[2]), s * (v[1] - v[0])
        used = want if old is None else (limit(want[0], old[0], self.nf, self.crit[0]), limit(want[1], old[1], self.nr, self.crit[1]))
        ic, ib, gce, gcc, gbe, gbc, f, df, dfc, r, dr = self.law(*used)
        ib, gbe, gbc = ib + gmin * (used[0] + used[1]), gbe + gmin, gbc + gmin
        ic, gcc = ic - gmin * used[1], gcc - gmin
        de, dc = want[0] - used[0], want[1] - used[1]
        ic, ib = ic + gce * de + gcc * dc, ib + gbe * de + gbc * dc
        # pins c, b, e; vbe = b - e, vbc = b - c. The sign of a pnp cancels in the slopes.
        slopes = (-gcc, gce + gcc, -gce, -gbc, gbe + gbc, -gbe, gcc + gbc, -(gce + gcc + gbe + gbc), gce + gbe)
        cha = c = None
        if self.stores:
            p, a = self.p, self.p["area"]
            qe, ce = depletion(used[0], a * p["be_capacitance"], p["be_potential"], p["be_grading"], p["fc"])
            qc, cc = depletion(used[1], a * p["bc_capacitance"], p["bc_potential"], p["bc_grading"], p["fc"])
            qe, ce = qe + p["forward_transit"] * f, ce + p["forward_transit"] * df
            qc, cc = qc + p["reverse_transit"] * r, cc + p["reverse_transit"] * dr
            cx = p["forward_transit"] * dfc                 # the base charge depends on the collector as well
            qe, qc = qe + ce * de + cx * dc, qc + cc * dc
            cha = (-s * qc, s * (qe + qc), -s * qe)
            c = (cc, -cc, 0.0, -cx - cc, ce + cx + cc, -ce, cx, -ce - cx, ce)
        moved = abs(de) > 1e-12 + 1e-9 * abs(want[0]) or abs(dc) > 1e-12 + 1e-9 * abs(want[1])
        return (s * ic, s * ib, -s * (ic + ib)), slopes, cha, c, used, moved

    def settled(self, v):
        return self.sign * (v[1] - v[2]), self.sign * (v[1] - v[0])

    def readings(self, now):
        c, b, e = (now.v(k) for k in self.pins)
        vbe, vbc = self.settled((c, b, e))
        ic, ib, gm, *_ = self.law(vbe, vbc)
        forward, reverse = vbe > 0.4, vbc > 0.4
        region = {(True, False): "active", (True, True): "saturated", (False, False): "off", (False, True): "reverse"}[forward, reverse]
        return {"ic_a": self.sign * ic, "ib_a": self.sign * ib, "vbe_v": self.sign * vbe, "vce_v": c - e, "gm_s": gm, "region": region}

    def noise(self, now):
        ic, ib, *_ = self.law(*self.settled([now.v(k) for k in self.pins]), 0.0)
        c, b, e = self.pins
        out = [(c, e, 2 * Q * abs(ic), 0.0, "shot, collector"), (b, e, 2 * Q * abs(ib), 0.0, "shot, base")]
        return out + [(t, i, 4 * self.kt * self.p["area"] / r, 0.0, f"thermal, {t}") for t, i, r in self.series if r > 0]

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"vbe = {show(r['vbe_v'])} V, vce = {show(r['vce_v'])} V: {r['region']}", f"ic = {show(r['ic_a'])} A, ib = {show(r['ib_a'])} A, gm = {show(r['gm_s'])} S"


@register
class Mosfet(Device):
    """The square law of Shichman and Hodges (level 1) with body effect, channel length modulation and body diodes."""
    type, title = "mosfet", "MOSFET"
    equation = "id = K W/L ((vgs - vt) vds - vds^2 / 2)(1 + lambda vds) below saturation, K/2 W/L (vgs - vt)^2 (1 + lambda vds) in saturation"
    fidelity = "MOSFET: square law (level 1). No current below the threshold, no short channel effects, constant capacitances at the gate. The threshold does not move with temperature, the mobility only with a given exponent"
    terminals = {"d": "electrical", "g": "electrical", "s": "electrical", "b": "electrical"}
    P = {"polarity": P("n", kind="choice", choices=("n", "p")), "threshold": P(1.0, "volt", help="Threshold without body voltage; negative for an enhancement type p"),
         "transconductance": P(2e-5, "ampere/volt**2", above=0, help="K' = mobility times oxide capacitance"), "width": P(1.0, above=0, help="Only W/L counts"), "length": P(1.0, above=0),
         "modulation": P(0.0, "1/volt", low=0, help="lambda"), "body_factor": P(0.0, low=0, help="gamma in V^0.5"), "surface_potential": P(0.6, "volt", above=0),
         "mobility_exponent": P(0.0, low=0, help="n in K'(T) = K' (T/300.15 K)^-n, T in K. 0 is no change: take n from the data of the part"),
         "drain_resistance": P(0.0, "ohm", low=0), "source_resistance": P(0.0, "ohm", low=0), "body_saturation": P(1e-14, "ampere", above=0),
         "cgs": P(0.0, "farad", low=0), "cgd": P(0.0, "farad", low=0), "cgb": P(0.0, "farad", low=0),
         "cbd": P(0.0, "farad", low=0), "cbs": P(0.0, "farad", low=0), "body_potential": P(0.8, "volt", above=0), "body_grading": P(0.5, low=0, below=1), **CAPS, **SEMI}
    conducts = (("d", "s"), ("b", "s"), ("b", "d"))

    def __init__(self, path, p):
        super().__init__(path, p)
        self.series = [("d", "di", p.get("drain_resistance", 0.0)), ("s", "si", p.get("source_resistance", 0.0))]
        self.internal = tuple(i for _, i, r in self.series if r > 0)
        inner = {t: i if r > 0 else t for t, i, r in self.series}
        self.pins = (inner["d"], "g", inner["s"], "b")
        self.stores = any(p.get(k) for k in ("cgs", "cgd", "cgb", "cbd", "cbs"))
        self.sign = -1.0 if p.get("polarity") == "p" else 1.0

    def stamp(self, m):
        for t, i, r in self.series:
            if r > 0:
                m.conductance(t, i, 1 / r)

    def prepare(self, temperature, vt, gmin):
        p = self.p
        t = temperature + p["temperature_offset"] + T0
        self.vt, self.gmin = K_OVER_Q * t, gmin
        self.k = p["transconductance"] * p["width"] / p["length"] * ((27.0 + T0) / t) ** p["mobility_exponent"]
        self.isat = saturation(p["body_saturation"], t, 27.0 + T0, p["eg"], p["xti"])
        self.crit = critical(self.isat, self.vt)

    def channel(self, vgs, vds, vbs):
        """(id, slopes to vgs, vds, vbs) of an n channel. Drain and source change places when vds < 0."""
        if vds < 0:
            i, gm, gd, gb = self.channel(*self.forward(vgs, vds, vbs))
            return -i, -gm, gm + gd + gb, -gb
        p = self.p
        vt, dvt = self.threshold(vbs)
        over = vgs - vt
        if over <= 0:
            return 0.0, 0.0, 0.0, 0.0
        lam = 1 + p["modulation"] * vds
        if vds < over:
            core = over * vds - vds * vds / 2
            i, gm, gd = self.k * core * lam, self.k * vds * lam, self.k * ((over - vds) * lam + core * p["modulation"])
        else:
            i, gm, gd = self.k / 2 * over * over * lam, self.k * over * lam, self.k / 2 * over * over * p["modulation"]
        return i, gm, gd, -gm * dvt

    @staticmethod
    def forward(vgs, vds, vbs):
        """The same voltages seen from the end that works as the source: with vds < 0 that is the drain."""
        return (vgs - vds, -vds, vbs - vds) if vds < 0 else (vgs, vds, vbs)

    def threshold(self, vbs):
        """Threshold with the body voltage, and its slope. With the body forward the square root goes on smoothly and never ends."""
        phi, gamma = self.p["surface_potential"], self.p["body_factor"]
        root = math.sqrt(phi - vbs) if vbs <= 0 else math.sqrt(phi) / (1 + vbs / (2 * phi))
        slope = -1 / (2 * root) if vbs <= 0 else -math.sqrt(phi) / (2 * phi) / (1 + vbs / (2 * phi)) ** 2
        return self.sign * self.p["threshold"] + gamma * (root - math.sqrt(phi)), gamma * slope

    def load(self, v, old, gmin):
        s = self.sign
        d, g, src, b = (s * x for x in v)
        want = (g - src, d - src, b - src, b - d)
        used = want
        if old is not None:
            step = 0.5 + abs(old[0])          # a gate voltage may move by its own size, a drain voltage a little more
            vgs = min(max(want[0], old[0] - step - 1), old[0] + step + 1)
            far = 2 + 2 * abs(old[1])
            vds = min(max(want[1], old[1] - far), old[1] + far)
            used = (vgs, vds, limit(want[2], old[2], self.vt, self.crit), limit(want[3], old[3], self.vt, self.crit))
        vgs, vds, vbs, vbd = used
        i, gm, gd, gb = self.channel(vgs, vds, vbs)
        i += (self.gmin + gmin) * vds
        gd += self.gmin + gmin
        js, gs = junction(vbs, self.isat, self.vt, self.gmin)
        jd, gdj = junction(vbd, self.isat, self.vt, self.gmin)
        dg, dd, ds, db = (w - u for w, u in zip(want, used, strict=True))
        i += gm * dg + gd * dd + gb * ds
        js, jd = js + gs * ds, jd + gdj * db
        slopes = (gd + gdj, gm, -(gm + gd + gb), gb - gdj,
                  0.0, 0.0, 0.0, 0.0,
                  -gd, -gm, gm + gd + gb + gs, -gb - gs,
                  -gdj, 0.0, -gs, gs + gdj)
        cha = c = None
        if self.stores:
            p = self.p
            qs, cs = depletion(vbs, p["cbs"], p["body_potential"], p["body_grading"], p["fc"])
            qd, cd = depletion(vbd, p["cbd"], p["body_potential"], p["body_grading"], p["fc"])
            qs, qd = qs + cs * ds, qd + cd * db
            a, e, h = p["cgs"], p["cgd"], p["cgb"]
            q1, q2, q3 = a * (g - src), e * (g - d), h * (g - b)
            cha = (s * (-q2 - qd), s * (q1 + q2 + q3), s * (-q1 - qs), s * (qs + qd - q3))
            c = (e + cd, -e, 0.0, -cd, -e, a + e + h, -a, -h, 0.0, -a, a + cs, -cs, -cd, -h, -cs, cs + cd + h)
        moved = any(abs(w - u) > 1e-12 + 1e-9 * abs(w) for w, u in zip(want, used, strict=True))
        return (s * (i - jd), 0.0, s * (-i - js), s * (js + jd)), slopes, cha, c, used, moved

    def settled(self, v):
        d, g, src, b = (self.sign * x for x in v)
        return g - src, d - src, b - src, b - d

    def readings(self, now):
        vgs, vds, vbs, _ = self.settled([now.v(k) for k in self.pins])
        i, gm, gd, _ = self.channel(vgs, vds, vbs)
        control, across, body = self.forward(vgs, vds, vbs)
        threshold = self.threshold(body)[0]
        over = control - threshold
        region = "off" if over <= 0 else ("triode" if across < over else "saturation") + (", drain and source reversed" if vds < 0 else "")
        return {"id_a": self.sign * i, "vgs_v": self.sign * vgs, "vds_v": self.sign * vds, "threshold_v": self.sign * threshold, "gm_s": gm, "gds_s": gd, "region": region}

    def noise(self, now):
        vgs, vds, vbs = self.forward(*self.settled([now.v(k) for k in self.pins])[:3])
        over = max(vgs - self.threshold(vbs)[0], 0.0)
        # Long channel: S = 4 k T mu |Q| / L^2 with Q the charge in the channel (Mandal and Sarpeshkar 2017, equation 1). With the charge of the
        # square law, added up along the channel, this is 4 k T g0 (2/3)(1 + eta + eta^2)/(1 + eta), eta = 1 - vds / vov: 4 k T g0 at vds = 0
        # and two thirds of it in saturation (the same limits: Enz 2004, slide 6). Sources: docs/sources/entries/circuit-engine-2026-12-31.yaml
        eta = max(1 - vds / over, 0.0) if over else 0.0
        g0 = self.k * over
        d, _, s, b = self.pins
        out = [(d, s, 4 * self.kt * g0 * 2 / 3 * (1 + eta + eta * eta) / (1 + eta), 0.0, "thermal, channel")]
        # A body diode makes shot noise as every junction does; without current it adds nothing.
        out += [(b, end, 2 * Q * abs(junction(self.sign * now.v(b, end), self.isat, self.vt, 0.0)[0]), 0.0, f"shot, body to {name}") for end, name in ((s, "source"), (d, "drain"))]
        return out + [(t, i, 4 * self.kt / r, 0.0, f"thermal, {t}") for t, i, r in self.series if r > 0]

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"vgs = {show(r['vgs_v'])} V, vds = {show(r['vds_v'])} V, vt = {show(r['threshold_v'])} V: {r['region']}", f"id = {show(r['id_a'])} A, gm = {show(r['gm_s'])} S"


def soft_plus(x, width):
    """x above 0 and 0 below, round over `width`; with its slope."""
    u = x / width
    if u > 40:
        return x, 1.0
    if u < -40:
        return 0.0, 0.0
    e = math.exp(u)
    return width * math.log1p(e), e / (1 + e)


@register
class OpAmp(Device):
    """One inner node x carries the slow part: gm (limited) charges a capacitor, that is the bandwidth and the slew rate. The output follows x within the limits."""
    type, title = "opamp", "Operational amplifier with limits"
    equation = "C dx/dt = Imax tanh(gm (vp - vn + vos) / Imax) - x / R, out = x within its limits, behind the output resistance"
    fidelity = "operational amplifier: one pole, slew rate, output limits, offset, input and output resistance. No supply pins, no current limit, no noise"
    terminals = {"p": "electrical", "n": "electrical", "out": "electrical"}
    internal = ("x",)
    # Usual values of a general-purpose amplifier: uA741, Texas Instruments SLOS094, electrical characteristics (200 V/mV, 2 Mohm, 75 ohm,
    # 0.5 V/us) and product page (1 MHz). The limits of the output are those of an ideal one at +-15 V.
    P = {"gain": P(2e5, above=0), "bandwidth": P(1e6, "hertz", above=0, help="Gain times bandwidth"), "slew_rate": P(0.5e6, "volt/s", above=0),
         "low": P(-15.0, "volt", help="Lowest output"), "high": P(15.0, "volt", help="Highest output"), "offset": P(0.0, "volt"),
         "input_resistance": P(2e6, "ohm", above=0), "output_resistance": P(75.0, "ohm", above=0)}
    conducts = (("out", "ground"), ("p", "n"))
    pins = ("p", "n", "out", "x")
    stores = True
    GM = 1e-3            # sets the size of the inner currents only; no reading depends on it

    def check(self):
        if self.p["low"] >= self.p["high"]:
            self.fail("high", "must be greater than low")

    def stamp(self, m):
        m.conductance("p", "n", 1 / self.p["input_resistance"])

    def prepare(self, temperature, vt, gmin):
        p = self.p
        self.r = p["gain"] / self.GM
        self.cap = self.GM / (2 * math.pi * p["bandwidth"])
        self.top = p["slew_rate"] * self.cap
        self.width = 1e-3 * (p["high"] - p["low"])
        self.hard = 1e3 * self.top / self.width       # the inner node stays within a thousandth of the range of its limit

    def load(self, v, old, gmin):
        p = self.p
        diff, out, x = v[0] - v[1] + p["offset"], v[2], v[3]
        t = math.tanh(max(min(self.GM * diff / self.top, 300.0), -300.0))
        drive, slope = self.top * t, self.GM * (1 - t * t)
        over, dover = soft_plus(x - p["high"], self.width / 40)
        under, dunder = soft_plus(p["low"] - x, self.width / 40)
        ix = -drive + x / self.r + self.hard * (over - under)
        gx = 1 / self.r + self.hard * (dover + dunder)
        go = 1 / p["output_resistance"]
        i = go * (out - x)
        return ((0.0, 0.0, i, ix), (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, go, -go, -slope, slope, 0, gx),
                (0.0, 0.0, 0.0, self.cap * x), (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, self.cap), None, False)

    def current(self, now):
        return now.v("p", "n") / self.p["input_resistance"]

    def readings(self, now):
        i = (now.v("out") - now.v("x")) / self.p["output_resistance"]
        x = now.v("x")
        near = 0.01 * (self.p["high"] - self.p["low"])
        region = "at its upper limit" if x > self.p["high"] - near else "at its lower limit" if x < self.p["low"] + near else "linear"
        return {"input_v": now.v("p", "n"), "output_v": now.v("out"), "output_a": -i, "region": region}

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"vp - vn = {show(r['input_v'])} V", f"out = {show(r['output_v'])} V, {r['region']}"


def numeric_slopes(device, v, h=1e-6):
    """Slopes by differences, for tests."""
    n = len(v)
    g, c = np.zeros((n, n)), np.zeros((n, n))
    for k in range(n):
        up, down = list(v), list(v)
        up[k] += h
        down[k] -= h
        a, b = device.load(up, None, 0.0), device.load(down, None, 0.0)
        g[:, k] = (np.array(a[0]) - np.array(b[0])) / (2 * h)
        if a[2] is not None:
            c[:, k] = (np.array(a[2]) - np.array(b[2])) / (2 * h)
    return g, c
