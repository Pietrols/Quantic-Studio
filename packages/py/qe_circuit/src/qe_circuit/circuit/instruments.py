"""Instruments as parts of a circuit: oscilloscope, signal generator, power meter and Bode plotter (WP-6.26).

They are ordinary linear parts. What they show is read from the run by qe_circuit.instruments; here is only what they do to the circuit.
Usual values of real instruments:
  oscilloscope input  1 Mohm in parallel with 14 pF: Tektronix TBS1000C series, data sheet, vertical system
  signal generator    50 ohm at the output: Keysight 33521A and 33522A, data sheet, output characteristics
"""
from __future__ import annotations

from qe_circuit.base import P, register, show

from .parts import LOADING, Part, Source, load, load_current, load_noise, source_fields, stamp_load

E = "electrical"
INPUT = {"resistance": P(1e6, "ohm", above=0, help="Of each input, to com"), "capacitance": P(14e-12, "farad", low=0, help="Of each input, to com. A probe with a divider has less"), "loading": LOADING}


@register
class Oscilloscope(Part):
    type, title, equation = "oscilloscope", "Oscilloscope", "every channel reads v(ch) - v(com)"
    P = {"channels": P(2, kind="integer", low=1, high=4), **INPUT}

    @classmethod
    def ports(cls, raw):
        n = raw.get("channels", 2)
        n = int(n) if isinstance(n, (int, float)) and not isinstance(n, bool) and n in (1, 2, 3, 4) else 2
        return (), (), dict.fromkeys([*(f"ch{k + 1}" for k in range(n)), "com"], E)

    def check(self):
        names = [t for t in self.terminals if t != "com"]
        self.shows = dict.fromkeys(names, "V")
        load(self, *((name, "com") for name in names))

    noise = load_noise

    def stamp(self, m):
        stamp_load(self, m)

    def reads(self, name, now):
        return now.v(name, "com")


@register
class SignalGenerator(Source):
    type, title, equation = "signal_generator", "Signal generator", "v = E(t) + R i, with i into the plus terminal"
    P = {**source_fields("volt"), "resistance": P(50.0, "ohm", low=0, help="Output resistance"), "loading": P(True, kind="logical", help="Off: the output has no resistance")}
    branches = ("i",)
    conducts = (("p", "n"),)

    def check(self):
        super().check()
        self.drop = self.p["resistance"] if self.p["loading"] else 0.0
        self.fixes = self.source_of = () if self.drop else (("p", "n"),)

    noise = load_noise

    def stamp(self, m):
        m.branch("i", "p", "n")
        if self.drop:
            m.row("i", "i", -self.drop)
        m.source("i", self, -1.0)

    def current(self, now):
        return now.x("i")

    def explain(self, now):
        i, v = now.x("i"), now.v("p", "n")
        return self.equation, f"E = {show(v - self.drop * i)} V, R = {show(self.drop)} ohm, i = {show(i)} A", f"v = {show(v)} V"


@register
class PowerMeter(Part):
    type, title, equation = "power_meter", "Power meter", "p = v(vp, vn) i, with i from p to n"
    terminals = {"p": E, "n": E, "vp": E, "vn": E}
    P = {"current_resistance": P(0.0, "ohm", low=0, help="Of the current path"), "resistance": P(float("inf"), "ohm", above=0, help="Of the voltage path; without a value it takes no current"), "loading": LOADING}
    branches = ("i",)
    conducts = (("p", "n"),)
    shows = {"v": "V", "i": "A", "p": "W"}

    def check(self):
        self.drop = self.p["current_resistance"] if self.p["loading"] else 0.0
        self.fixes = self.wires = () if self.drop else (("p", "n"),)
        self.p = {**self.p, "capacitance": 0.0}
        load(self, ("vp", "vn"))

    noise = load_noise

    def stamp(self, m):
        m.branch("i", "p", "n")
        if self.drop:
            m.row("i", "i", -self.drop)
        stamp_load(self, m)

    def current(self, now):
        return now.x("i")

    def reads(self, name, now):
        v = now.v("vp", "vn")
        return v if name == "v" else now.x("i") if name == "i" else v * now.x("i")


@register
class BodePlotter(Part):
    type, title, equation = "bode_plotter", "Bode plotter", "answer = v(out) / v(in) over the frequency"
    terminals = {"in": E, "out": E, "com": E}
    P = {"start": P(10.0, "hertz", above=0, high=1e12), "stop": P(1e6, "hertz", above=0, high=1e12), "points_per_decade": P(50, kind="integer", low=1, high=1000), **INPUT}

    def check(self):
        if self.p["stop"] <= self.p["start"]:
            self.fail("stop", "The last frequency must be above the first one")
        load(self, ("in", "com"), ("out", "com"))

    noise = load_noise

    def stamp(self, m):
        stamp_load(self, m)

    def current(self, now):
        return load_current(self, now, "in", "com")


INSTRUMENTS = ("voltmeter", "ammeter", "oscilloscope", "power_meter", "bode_plotter")
