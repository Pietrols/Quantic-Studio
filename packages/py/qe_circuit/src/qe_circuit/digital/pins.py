"""Pins between logic and circuit (WP-6.37).

    out   the level becomes a voltage behind a resistance, and an edge takes its time:   v = E(t) + R i
    in    the voltage becomes a level when it passes a threshold; between both thresholds the old level stays

What a digital node reads is always the voltage at its pin, not what the output wished. So an output that is overloaded reads wrong, as in life.
"""
from __future__ import annotations

import math

from qe_circuit.base import P, register, show
from qe_circuit.circuit.parts import Part
from qe_circuit.circuit.switches import Switching

from .values import NUMBER

OPEN, DRIVE, PULL = 0, 1, 2
FAMILIES = {
    # Microchip DS40002061B, table 32-2: VIL up to 0.3 VCC and VIH from 0.6 VCC for a supply of 2.4 to 5.5 V; VOL at most 0.9 V while 20 mA flow in at 5 V, so at most
    # 45 ohm; VOH at least 4.2 V while 20 mA flow out, so at most 40 ohm; pull-up 20 to 50 kiloohm, the middle is taken.
    "atmega328p": {"low": 0.3, "high": 0.6, "resistance_low": 45.0, "resistance_high": 40.0, "pull": 35e3},
}


class Ramp:
    """A voltage that goes from one value to another in a straight line."""
    kind = "logic"

    def __init__(self):
        self.a = self.b = 0.0
        self.t0 = self.t1 = -math.inf

    def go(self, t, to, duration):
        self.a, self.b, self.t0, self.t1 = self.value(t), to, t, t + duration

    def jump(self, t, to):
        self.a, self.b, self.t0, self.t1 = self.value(t, False), to, t, t

    def value(self, t, after=True):
        if t > self.t1 or (t == self.t1 and after) or t == self.t1 > self.t0:
            return self.b
        if t <= self.t0:
            return self.a
        return self.a + (self.b - self.a) * (t - self.t0) / (self.t1 - self.t0)

    def corner(self, t):
        return self.t1 if t < self.t1 else None

    longest_step = staticmethod(lambda: None)
    rhythm = staticmethod(lambda: None)


@register
class LogicPin(Switching):
    type, title, equation = "logic_pin", "Pin between logic and circuit", "out: v = E(t) + R i, in: level = v against thresholds"
    terminals = {"p": "electrical", "n": "electrical", "d": "digital"}
    fidelity = "logic pin: a voltage behind a resistance; its supply current, input current and protection diodes are left out"
    P = {"family": P("own", kind="choice", choices=("own", *FAMILIES), help="own takes the numbers below"),
         "supply": P(math.nan, "volt", help="Voltage of a high output above n"),
         "low": P(math.nan, help="A voltage below this share of the supply is low"), "high": P(math.nan, help="A voltage above this share is high"),
         "resistance_low": P(math.nan, "ohm", help="Output resistance while low"), "resistance_high": P(math.nan, "ohm", help="Output resistance while high"),
         "pull": P(math.nan, "ohm", help="Resistance of weak levels (pull-up, pull-down)"),
         "edge_time": P(0.0, "s", low=0, help="Time of a full edge from 0 to the supply"), "leakage": P(1e-9, "siemens", above=0, help="Conductance while nobody drives; a numerical setting")}
    conducts = (("p", "n"),)
    modes = ("open", "low", "high", "pulled")
    by_voltage = True

    def check(self):
        known = FAMILIES.get(self.p["family"], {})
        self.v = {}
        for name in ("supply", "low", "high", "resistance_low", "resistance_high", "pull"):
            value = known.get(name, self.p[name]) if math.isnan(self.p[name]) else self.p[name]
            if math.isnan(value):
                self.fail(name, "has no value; give it, or choose a family that knows it")
            if value <= 0:
                self.fail(name, "must be above 0")
            self.v[name] = value
        if not self.v["low"] < self.v["high"] < 1:
            self.fail("high", "must lie above low and below 1")
        self.limits = self.v["low"] * self.v["supply"], self.v["high"] * self.v["supply"]
        self.shape_, self.want, self.node, self.volts = Ramp(), OPEN, None, 0.0
        self.given = "Z"
        self.told = False

    def stamp(self, m):
        super().stamp(m)
        m.source("i", self, -1.0)

    def stamp_mode(self, m, mode):
        if mode == OPEN:
            m.row("i", "i", -1.0)
            m.row("i", "p", self.p["leakage"])
            m.row("i", "n", -self.p["leakage"])
            return
        m.row("i", "p", 1.0)
        m.row("i", "n", -1.0)
        m.row("i", "i", -self.resistance(mode))

    def resistance(self, mode):
        return self.v[("", "resistance_low", "resistance_high", "pull")[mode]]

    def drop(self, mode):
        return 0.0, self.resistance(mode), 1.0

    def joins(self, mode):
        return ()

    def carries(self, mode):
        return 0

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        return self.want

    def drive(self, level, t):
        """Takes what the digital side puts on the node from the instant t on."""
        self.given = level
        supply = self.v["supply"]
        if level == "Z":
            self.want = OPEN
            self.shape_.jump(t, 0.0)
            return
        share = NUMBER.get(level, 0.5)
        was_open = self.want == OPEN
        self.want = 3 if level in "LHW" else 2 if share > 0.5 else 1
        if was_open or self.want == 3 or not self.p["edge_time"]:
            self.shape_.jump(t, share * supply)
        else:
            self.shape_.go(t, share * supply, self.p["edge_time"] * abs(share * supply - self.shape_.value(t)) / supply)

    def reads(self, v):
        """The level for a voltage, with the old level kept between the thresholds."""
        low, high = self.limits
        return "1" if v > high else "0" if v < low else self.node.value if self.node and self.node.value in "01" else "X" if low < high else "0"

    def edge(self, mode, v, i):
        low, high = self.limits
        now = self.node.value if self.node else "X"
        return v - low if now == "1" else high - v if now == "0" else min(v - low, high - v)

    def explain(self, now):
        v = now.v("p", "n")
        return self.equation, f"given {self.given}, E = {show(self.shape_.value(now.t, now.after))} V, i = {show(now.x('i'))} A", f"v = {show(v)} V, read as {self.node.value if self.node else 'X'}"


@register
class SignalToLogic(Part):
    type, title, equation = "signal_to_logic", "Signal to logic level", "level = 1 while the signal is above the threshold"
    terminals = {"d": "digital"}
    inputs = ("in",)
    P = {"threshold": P(0.5), "hysteresis": P(0.0, low=0, help="Full width around the threshold")}

    def check(self):
        self.limits = self.p["threshold"] - self.p["hysteresis"] / 2, self.p["threshold"] + self.p["hysteresis"] / 2
        self.node = None

    def sense(self, m):
        pass

    reads = LogicPin.reads
    edge = LogicPin.edge


@register
class LogicToSignal(Part):
    type, title, equation = "logic_to_signal", "Logic level to signal", "out = the value for the present level"
    terminals = {"d": "digital"}
    outputs = ("out",)
    P = {"low": P(0.0), "high": P(1.0), "unknown": P(0.5, help="Value for a level that is not known or that nobody drives")}

    def check(self):
        self.shape_, self.node = Ramp(), None
        self.given = None

    def sense(self, m):
        m.g("out", "out", 1.0)
        m.source("out", self, -1.0)

    def drive(self, level, t):
        self.given = level
        self.shape_.jump(t, self.p["high"] if level in ("1", "H") else self.p["low"] if level in ("0", "L") else self.p["unknown"])
