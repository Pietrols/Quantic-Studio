"""Linear parts and sources.

Every part speaks about currents that leave a node through it. For all nodes the sum is zero:

    G z + d/dt (C z) + currents of nonlinear parts + sources = 0

z holds the node voltages and, for parts whose current cannot be written from their voltage, that current as a further unknown.
A part puts its share into G, C and the sources through the methods of `Stamps` in system.py.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.base import Element, P, register, show

TNOM = 27.0      # degree Celsius at which model values are given, the convention of SPICE netlists


def known(value):
    """A start value that was left open counts as 0."""
    return 0.0 if math.isnan(value) else value


class Part(Element):
    """terminals in the order of the netlist. `current` names the unknown that is the current into the first terminal, if there is one."""
    branches: tuple = ()       # further unknowns, all of them currents
    internal: tuple = ()       # further nodes inside the part
    conducts: tuple = ()       # pairs of terminals that carry a direct current
    fixes: tuple = ()          # pairs whose voltage is given in direct current: a ring of these has no solution or too many
    wires: tuple = ()          # pairs that are one point for the circuit: no voltage at any current, as in an ideal meter
    source_of: tuple = ()      # pairs that hold a voltage whatever the current: a source, steered or not
    follows: tuple = ()        # pairs whose voltage another reading of the circuit gives: only the numbers say whether a ring has a solution
    equation = ""
    modes = None               # parts with modes (switches) are in switches.py

    def stamp(self, m):
        pass

    def remark(self, now):
        """(code, text) if the model of the part does not hold at these values."""
        return None

    def begin(self):
        """{unknown: value} at the start of a run from given values: currents of coils and other states."""
        return {}

    def begin_voltages(self):
        """[(a, b, value, field)]: voltages that hold at such a start. Without a value (NaN) it is 0, or what the other parts give."""
        return []

    def resting(self):
        """{unknown: value} of states that rest does not determine, such as an angle."""
        return {}

    def current(self, now):
        """Current into the first terminal; `now` reads voltages, unknowns and sources of one instant."""
        return None

    def explain(self, now):
        return None


class TwoTerminal(Part):
    terminals = {"p": "electrical", "n": "electrical"}


@register
class Ground(Part):
    type, title = "ground", "Ground, 0 V"
    terminals = {"t": "electrical"}


@register
class Resistor(TwoTerminal):
    type, title, equation = "resistor", "Resistor", "i = v / R"
    P = {"resistance": P(unit="ohm", help="Not zero; use a wire or an ammeter for zero"), "tc1": P(0.0, "1/kelvin"), "tc2": P(0.0, "1/kelvin**2"),
         "tolerance": P(0.0, low=0, below=1, help="Half width as a share, for the tolerance study")}
    conducts = (("p", "n"),)

    def check(self):
        if self.p["resistance"] == 0:
            self.fail("resistance", "must not be 0; join the nodes instead")

    def value(self, temperature):
        d = temperature - TNOM
        return self.p["resistance"] * (1 + self.p["tc1"] * d + self.p["tc2"] * d * d)

    def stamp(self, m):
        self.r = self.value(m.temperature)
        if self.r == 0:
            self.fail("tc1", f"the resistance is 0 at {m.temperature:g} degrees Celsius")
        m.conductance("p", "n", 1 / self.r)

    def current(self, now):
        return now.v("p", "n") / self.r

    def noise(self, now):
        return (("p", "n", 4 * now.kt / abs(self.r), 0.0, "thermal"),)

    def explain(self, now):
        return self.equation, f"v = {show(now.v('p', 'n'))} V, R = {show(self.r)} ohm", f"i = {show(self.current(now))} A"


@register
class Capacitor(TwoTerminal):
    type, title, equation = "capacitor", "Capacitor", "i = C dv/dt"
    P = {"capacitance": P(unit="farad", above=0), "initial": P(math.nan, "volt", kind="real", help="Voltage at the start of a run that begins from given values"),
         "tolerance": P(0.0, low=0, below=1)}

    def stamp(self, m):
        m.capacitance("p", "n", self.p["capacitance"])

    def begin_voltages(self):
        return [("p", "n", self.p["initial"], "initial")]

    def current(self, now):
        return now.rate("p", "n") * self.p["capacitance"]

    def explain(self, now):
        return self.equation, f"C = {show(self.p['capacitance'])} F, dv/dt = {show(now.rate('p', 'n'))} V/s", f"i = {show(self.current(now))} A"


@register
class Inductor(TwoTerminal):
    type, title, equation = "inductor", "Inductor", "v = L di/dt"
    P = {"inductance": P(unit="henry", above=0), "initial": P(math.nan, "ampere", help="Current at the start of a run that begins from given values"),
         "tolerance": P(0.0, low=0, below=1)}
    branches = ("i",)
    conducts = fixes = (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")
        m.flux("i", "i", self.p["inductance"])

    def begin(self):
        return {"i": known(self.p["initial"])}

    def current(self, now):
        return now.x("i")

    def explain(self, now):
        return self.equation, f"L = {show(self.p['inductance'])} H, v = {show(now.v('p', 'n'))} V", f"i = {show(now.x('i'))} A"


@register
class CoupledInductors(Part):
    type, title, equation = "coupled_inductors", "Two coupled inductors", "v1 = L1 di1/dt + M di2/dt, v2 = M di1/dt + L2 di2/dt, M = k sqrt(L1 L2)"
    P = {"inductance_1": P(unit="henry", above=0), "inductance_2": P(unit="henry", above=0), "coupling": P(0.99, low=-1, high=1),
         "initial_1": P(math.nan, "ampere"), "initial_2": P(math.nan, "ampere")}
    terminals = {"p1": "electrical", "n1": "electrical", "p2": "electrical", "n2": "electrical"}
    branches = ("i1", "i2")
    conducts = fixes = (("p1", "n1"), ("p2", "n2"))

    def stamp(self, m):
        a, b = self.p["inductance_1"], self.p["inductance_2"]
        mutual = self.p["coupling"] * math.sqrt(a * b)
        m.branch("i1", "p1", "n1")
        m.branch("i2", "p2", "n2")
        m.flux("i1", "i1", a)
        m.flux("i2", "i2", b)
        m.flux("i1", "i2", mutual)
        m.flux("i2", "i1", mutual)

    def begin(self):
        return {"i1": known(self.p["initial_1"]), "i2": known(self.p["initial_2"])}

    def current(self, now):
        return now.x("i1")


@register
class IdealTransformer(Part):
    type, title, equation = "ideal_transformer", "Ideal transformer", "v1 = n v2, i2 = -n i1"
    fidelity = "ideal transformer: no magnetising current, no leakage, and it also passes direct voltage"
    P = {"ratio": P(1.0, help="Turns of winding 1 per turn of winding 2")}
    terminals = {"p1": "electrical", "n1": "electrical", "p2": "electrical", "n2": "electrical"}
    branches = ("i1",)
    conducts = (("p1", "n1"), ("p2", "n2"))

    def check(self):
        if self.p["ratio"] == 0:
            self.fail("ratio", "must not be 0")

    def stamp(self, m):
        n = self.p["ratio"]
        m.branch("i1", "p1", "n1")
        m.row("i1", "p2", -n)
        m.row("i1", "n2", n)
        m.inject("p2", "i1", -n)
        m.inject("n2", "i1", n)

    def current(self, now):
        return now.x("i1")


# ---- independent sources -------------------------------------------------------------------------------------------------------------------


class Shape:
    """Value over time. `corners(t)` is the next instant after t at which the value or its slope jumps."""
    def __init__(self, p, fail):
        self.p, self.kind = p, p["shape"]
        if self.kind == "pulse":
            r, f, w, period = p["rise"], p["fall"], p["width"], p["period"]
            if r + w + f > period * (1 + 1e-12):
                fail("period", "rise, width and fall together are longer than the period")
            self.edges = (0.0, r, r + w, r + w + f)
        if self.kind == "table":
            pairs = np.asarray(p["points"], dtype=float)
            if pairs.ndim != 2 or pairs.shape[1] != 2 or not len(pairs) or np.any(np.diff(pairs[:, 0]) < 0):
                fail("points", "expected rows [time value] with times that do not fall")
            self.times, self.values = pairs[:, 0], pairs[:, 1]

    def start(self):
        return self.value(0.0)

    def value(self, t, after=True):
        """At a jump: the value after it, or before it."""
        p = self.p
        if self.kind == "constant":
            return p["dc"]
        if self.kind == "sine":
            s = t - p["delay"]
            if s <= 0:
                return p["dc"] + p["amplitude"] * math.sin(p["phase"])
            return p["dc"] + p["amplitude"] * math.exp(-p["damping"] * s) * math.sin(2 * math.pi * p["frequency"] * s + p["phase"])
        if self.kind == "table":
            i = int(np.searchsorted(self.times, t, side="right" if after else "left"))
            if i == 0:
                return float(self.values[0])
            if i == len(self.times):
                return float(self.values[-1])
            a, b = self.times[i - 1], self.times[i]
            return float(self.values[i - 1] + (self.values[i] - self.values[i - 1]) * ((t - a) / (b - a)))
        low, high = p["low"], p["high"]

        def reached(edge):
            return edge <= t if after else edge < t
        n = 0
        if math.isfinite(p["period"]):
            n = math.floor((t - p["delay"]) / p["period"]) + 1
            while n > 0 and not reached(p["delay"] + n * p["period"]):
                n -= 1
        base = p["delay"] + (n * p["period"] if n else 0.0)
        if n < 0 or not reached(base):
            return low
        _, rise, top, end = self.edges
        if not reached(base + rise):
            return low + (high - low) * ((t - base) / rise)
        if not reached(base + top):
            return high
        if not reached(base + end):
            return high + (low - high) * ((t - base - top) / (end - top))
        return low

    def corner(self, t):
        p = self.p
        if self.kind == "sine":
            return p["delay"] if t < p["delay"] else None
        if self.kind == "table":
            later = self.times[self.times > t]
            return float(later[0]) if len(later) else None
        if self.kind == "pulse":
            periodic = math.isfinite(p["period"])
            first = max(math.floor((t - p["delay"]) / p["period"]), 0) if periodic else 0
            for n in range(first, first + 3 if periodic else 1):
                base = p["delay"] + (n * p["period"] if n else 0.0)
                for e in self.edges:
                    if t < base + e < math.inf:
                        return base + e
        return None

    def rhythm(self):
        """(period, first instant) of a pulse that repeats: at least one step falls into every period."""
        return (self.p["period"], self.p["delay"]) if self.kind == "pulse" and math.isfinite(self.p["period"]) else None

    def longest_step(self):
        """Forty steps per period of a sine: a coarser record would not show its top."""
        return 1 / (40 * self.p["frequency"]) if self.kind == "sine" and self.p["frequency"] > 0 and self.p["amplitude"] else None


def source_fields(unit):
    return {"dc": P(0.0, unit, help="Constant value, and the offset of a sine"),
            "shape": P("constant", kind="choice", choices=("constant", "sine", "pulse", "table")),
            "amplitude": P(0.0, unit), "frequency": P(50.0, "hertz", low=0, high=1e20), "phase": P(0.0, "rad"), "damping": P(0.0, "1/s", low=0),
            "low": P(0.0, unit), "high": P(0.0, unit), "delay": P(0.0, "s", low=0), "rise": P(0.0, "s", low=0), "fall": P(0.0, "s", low=0),
            "width": P(math.inf, "s", low=0), "period": P(math.inf, "s", above=0), "points": P([[0.0, 0.0]], kind="matrix", help="Rows [time value]"),
            "ac": P(0.0, unit, help="Size in the frequency study"), "ac_phase": P(0.0, "rad")}


# ---- the load of a meter --------------------------------------------------------------------------------------------------------------------
# `typical` holds usual values of real instruments. An editor offers them; the parts themselves are ideal without them.
# Voltmeter: 10 Mohm and at most 100 pF for direct voltage (Fluke 117, users manual, table 2, input characteristics).
# Ammeter: 37 mV per ampere in the 10 A range (Fluke 115, data sheet, note on the burden voltage of the input).

LOADING = P(True, kind="logical", help="Off: the instrument reads without touching the circuit")


def load(part, *pairs):
    """The pairs of terminals that carry the resistance and capacitance of an instrument."""
    r = part.p["resistance"]
    part.g_load = 1 / r if part.p["loading"] and math.isfinite(r) else 0.0
    part.c_load = part.p["capacitance"] if part.p["loading"] else 0.0
    part.loads = pairs
    part.conducts = (*type(part).conducts, *(pairs if part.g_load else ()))


def stamp_load(part, m):
    for a, b in part.loads:
        if part.g_load:
            m.conductance(a, b, part.g_load)
        if part.c_load:
            m.capacitance(a, b, part.c_load)


def load_noise(part, now):
    """Thermal noise of the load, 4 k T / R for each pair, and of a resistance in the path. A resistor is a resistor, also inside an instrument."""
    drop = getattr(part, "drop", 0.0)
    return [*((a, b, 4 * now.kt * part.g_load, 0.0, "thermal, input") for a, b in getattr(part, "loads", ()) if part.g_load), *([("p", "n", 4 * now.kt / drop, 0.0, "thermal, inside")] if drop else [])]


def load_current(part, now, a, b):
    return part.g_load * now.v(a, b) + (part.c_load * now.rate(a, b) if part.c_load else 0.0)


class Source(TwoTerminal):
    def check(self):
        self.shape_ = Shape(self.p, self.fail)

    def phasor(self):
        return self.p["ac"] * complex(math.cos(self.p["ac_phase"]), math.sin(self.p["ac_phase"]))


@register
class VoltageSource(Source):
    type, title, equation = "voltage_source", "Voltage source", "v = E(t)"
    source_of = (("p", "n"),)
    P = source_fields("volt")
    branches = ("i",)
    conducts = fixes = (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")
        m.source("i", self, -1.0)

    def current(self, now):
        return now.x("i")

    def explain(self, now):
        return self.equation, f"E = {show(now.v('p', 'n'))} V", f"i = {show(now.x('i'))} A into the plus terminal, power delivered {show(-now.v('p', 'n') * now.x('i'))} W"


@register
class CurrentSource(Source):
    type, title, equation = "current_source", "Current source", "i = J(t) from p through the source to n"
    P = source_fields("ampere")

    def stamp(self, m):
        m.source("p", self, 1.0)
        m.source("n", self, -1.0)

    def current(self, now):
        return now.source(self)


@register
class Ammeter(TwoTerminal):
    type, title, equation = "ammeter", "Ammeter", "v = R i, i is read"
    P = {"resistance": P(0.0, "ohm", low=0, help="Inner resistance; 0 is an ideal meter"), "loading": LOADING}
    typical = {"resistance": 0.037}
    branches = ("i",)
    conducts = (("p", "n"),)
    shows = {"i": "A"}

    def check(self):
        self.drop = self.p["resistance"] if self.p["loading"] else 0.0
        self.fixes = self.wires = () if self.drop else (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")
        if self.drop:
            m.row("i", "i", -self.drop)

    noise = load_noise

    def current(self, now):
        return now.x("i")


@register
class Voltmeter(TwoTerminal):
    type, title, equation = "voltmeter", "Voltmeter", "i = v / R + C dv/dt, v is read"
    P = {"resistance": P(math.inf, "ohm", above=0, help="Inner resistance; without a value the meter is ideal"), "capacitance": P(0.0, "farad", low=0), "loading": LOADING}
    typical = {"resistance": 10e6, "capacitance": 100e-12}
    shows = {"v": "V"}

    def check(self):
        load(self, ("p", "n"))

    def stamp(self, m):
        stamp_load(self, m)

    noise = load_noise

    def current(self, now):
        return load_current(self, now, "p", "n")


# ---- controlled sources ------------------------------------------------------------------------------------------------------------------------


class Controlled(Part):
    fidelity = None
    terminals = {"p": "electrical", "n": "electrical", "cp": "electrical", "cn": "electrical"}


@register
class VoltageControlledVoltage(Controlled):
    type, title, equation = "vcvs", "Voltage source controlled by a voltage", "v(p, n) = gain v(cp, cn)"
    source_of = (("p", "n"),)
    P = {"gain": P()}
    branches = ("i",)
    conducts = follows = (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")
        m.row("i", "cp", -self.p["gain"])
        m.row("i", "cn", self.p["gain"])

    def current(self, now):
        return now.x("i")


@register
class VoltageControlledCurrent(Controlled):
    type, title, equation = "vccs", "Current source controlled by a voltage", "i from p to n = g v(cp, cn)"
    P = {"transconductance": P(unit="siemens")}

    def stamp(self, m):
        m.transfer("p", "n", "cp", "cn", self.p["transconductance"])

    def current(self, now):
        return self.p["transconductance"] * now.v("cp", "cn")


@register
class CurrentControlledVoltage(Controlled):
    type, title, equation = "ccvs", "Voltage source controlled by a current", "v(p, n) = r i(cp to cn), v(cp, cn) = 0"
    wires, source_of = (("cp", "cn"),), (("p", "n"),)
    P = {"transresistance": P(unit="ohm")}
    branches = ("i", "control")
    conducts = (("p", "n"), ("cp", "cn"))
    fixes, follows = (("cp", "cn"),), (("p", "n"),)

    def stamp(self, m):
        m.branch("control", "cp", "cn")
        m.branch("i", "p", "n")
        m.row("i", "control", -self.p["transresistance"])

    def current(self, now):
        return now.x("i")


@register
class CurrentControlledCurrent(Controlled):
    type, title, equation = "cccs", "Current source controlled by a current", "i from p to n = gain i(cp to cn), v(cp, cn) = 0"
    wires = (("cp", "cn"),)
    P = {"gain": P()}
    branches = ("control",)
    conducts = fixes = (("cp", "cn"),)

    def stamp(self, m):
        m.branch("control", "cp", "cn")
        m.inject("p", "control", self.p["gain"])
        m.inject("n", "control", -self.p["gain"])

    def current(self, now):
        return self.p["gain"] * now.x("control")


@register
class IdealOpAmp(Part):
    type, title, equation = "ideal_opamp", "Ideal operational amplifier", "v(p) = v(n), no input current"
    fidelity = "ideal operational amplifier: infinite gain, no limits; it needs feedback, and it cannot tell positive from negative feedback"
    terminals = {"p": "electrical", "n": "electrical", "out": "electrical"}
    branches = ("i",)
    conducts = (("out", "ground"),)

    def stamp(self, m):
        m.inject("out", "i", 1.0)
        m.row("i", "p", 1.0)
        m.row("i", "n", -1.0)

    def current(self, now):
        return now.x("i")
