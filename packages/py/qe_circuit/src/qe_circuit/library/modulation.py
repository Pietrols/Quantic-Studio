"""Gate signals (WP-6.31). Every edge is an event, so a duty is exact and does not depend on the step."""
from __future__ import annotations

import math

from qe_circuit.base import Block, P, register, show

from .events import Moded

CARRIERS = ("triangle", "sawtooth")


def against(duty, c):
    """Positive while a gate with this duty is on. A duty of 0 has no pulse, one of 1 no gap, also where the carrier touches it."""
    return -1.0 if duty <= 0 else 1.0 if duty >= 1 else duty - c


class Modulator(Moded):
    """Compares its inputs with a carrier. The stored state is (number of the carrier half, None before the first look, gate of each output)."""

    def check(self):
        self.d0 = (None, (False,) * self.count)

    direct = frozenset()     # the gates follow the stored state

    def number(self, t):
        """Which straight piece of the carrier t lies in. A triangle has two per period."""
        self.pieces = self.p["frequency"] * (2 if self.p["carrier"] == "triangle" else 1)
        return math.floor(t * self.pieces + 1e-9)

    def carrier(self, t, number):
        """0 to 1. The triangle begins at 1 and is lowest in the middle of a period, so that a pulse lies in the middle."""
        number = self.number(t) if number is None else number
        s = t * self.p["frequency"] * (2 if self.p["carrier"] == "triangle" else 1) - number
        return 1 - s if self.p["carrier"] == "triangle" and number % 2 == 0 else s

    def next_break(self, t, d):
        """Corners of the carrier."""
        n = self.number(t) + 1
        return n / self.pieces

    def rhythm(self):
        return 1 / self.p["frequency"], -math.inf

    def out(self, t, x, d, u):
        return tuple(1.0 if g else 0.0 for g in d[1])

    def compare(self, c, u):
        """One value per output: positive means on."""
        raise NotImplementedError

    def crossings(self, t, x, d, u):
        return self.compare(self.carrier(t, d[0]), u)

    def sync(self, t, x, d, u):
        number = self.number(t)
        c = self.carrier(t, number)
        if d[0] is None:                       # the carrier may meet a duty just at the start: what holds a moment later holds now
            c += -1e-9 if self.p["carrier"] == "triangle" and number % 2 == 0 else 1e-9
        s = self.compare(c, u)
        # The same rule by which the solver finds a crossing: only the sign counts, and exactly 0 keeps the gate.
        gates = tuple(bool(v > 0) if v else g for v, g in zip(s, d[1], strict=True))
        return (x, (number, gates)) if (number, gates) != d else None


@register
class PulseWidth(Modulator):
    type, title, equation = "pwm", "Pulse width modulator", "gate = 1 while duty > carrier, 0 to 1"
    P = {"frequency": P(1e4, "hertz", above=0), "carrier": P("sawtooth", kind="choice", choices=CARRIERS)}
    inputs, outputs = ("duty",), ("gate", "inverse")
    count = 2

    def compare(self, c, u):
        v = against(u[0], c)
        return [v, -v]

    def explain(self, t, x, d, u, y):
        return self.equation, f"duty = {show(u[0])}, carrier = {show(self.carrier(t, d[0]))}", f"gate = {show(y[0])}"


@register
class ThreePhasePulseWidth(Modulator):
    """Upper gates a, b, c and their inverses. The inputs are references from -1 to 1 of half the direct voltage."""
    type, title = "pwm_three_phase", "Three-phase modulator"
    equation = "gate = 1 while (1 + reference + common) / 2 > carrier"
    P = {"frequency": P(1e4, "hertz", above=0), "carrier": P("triangle", kind="choice", choices=CARRIERS),
         "method": P("sine", kind="choice", choices=("sine", "space_vector"), help="space_vector adds the common part that centres the three references")}
    inputs, outputs = ("a", "b", "c"), ("a_up", "b_up", "c_up", "a_low", "b_low", "c_low")
    count = 6

    def compare(self, c, u):
        # Space vectors in their centred form: the largest and the smallest reference are moved to equal distance from the limits.
        common = -(max(u) + min(u)) / 2 if self.p["method"] == "space_vector" else 0.0
        v = [against((1 + r + common) / 2, c) for r in u]
        return [*v, *(-x for x in v)]


@register
class FiringPulses(Block):
    """Gates of a thyristor bridge, counted from the zero crossing of the voltage from phase a to neutral (one phase) or from a to b (six pulses)."""
    type, title, equation = "firing_pulses", "Firing pulses", "gate k is on from its natural instant plus the angle, for `length` of a period"
    P = {"frequency": P(50.0, "hertz", above=0), "angle": P(0.0, "rad", low=0, high=math.pi), "pulses": P(2, kind="integer", low=2, high=6), "length": P(0.1, above=0, below=0.5), "phase": P(0.0, "rad", help="Phase of the voltage at t = 0")}
    inputs = ()
    d0 = 0

    @classmethod
    def ports(cls, raw):
        n = raw.get("pulses", 2)
        return (), tuple(f"t{k + 1}" for k in range(6 if n in (6, "6") else 2)), {}

    def check(self):
        if self.p["pulses"] not in (2, 6):
            self.fail("pulses", "must be 2 for a single-phase or 6 for a three-phase bridge")

    def shape(self, widths):
        return [1] * self.p["pulses"]

    def start_of(self, k):
        """Share of a period, from the reference zero, at which gate k + 1 comes."""
        return (self.p["angle"] - self.p["phase"]) / (2 * math.pi) + k / self.p["pulses"]

    def windows(self, k):
        """A gate of a six-pulse bridge comes twice, 60 degrees apart, because two thyristors must start together."""
        first = self.start_of(k)
        return (first, first + 1 / 6) if self.p["pulses"] == 6 else (first,)

    def gate(self, t, k):
        s = t * self.p["frequency"]
        width = min(self.p["length"], 1 / 6 - 1e-6) if self.p["pulses"] == 6 else self.p["length"]
        return any((s - w + 1e-9) % 1.0 < width for w in self.windows(k))

    def out(self, t, x, d, u):
        return tuple(1.0 if d >> k & 1 else 0.0 for k in range(self.p["pulses"]))

    def sync(self, t, x, d, u):
        new = sum(1 << k for k in range(self.p["pulses"]) if self.gate(t, k))
        return (x, new) if new != d else None

    def next_break(self, t, d):
        f = self.p["frequency"]
        width = min(self.p["length"], 1 / 6 - 1e-6) if self.p["pulses"] == 6 else self.p["length"]
        edges = []
        for k in range(self.p["pulses"]):
            for w in self.windows(k):
                for e in (w, w + width):
                    n = math.floor(t * f - e + 1e-9) + 1
                    edges.append((n + e) / f)
        return min(edges)

    def rhythm(self):
        return 1 / self.p["frequency"], -math.inf


@register
class ClarkePark(Moded):
    type, title, equation = "abc_to_dq", "Three phases to d and q", "d + j q = 2/3 (a + b e^(j 120) + c e^(j 240)) e^(-j angle)"
    P = {}
    inputs, outputs = ("a", "b", "c", "angle"), ("d", "q")

    def out(self, t, x, d, u):
        a, b, c, e = u
        al, be = (2 * a - b - c) / 3, (b - c) / math.sqrt(3)
        return al * math.cos(e) + be * math.sin(e), -al * math.sin(e) + be * math.cos(e)


@register
class ParkClarke(Moded):
    type, title, equation = "dq_to_abc", "d and q to three phases", "a = d cos(angle) - q sin(angle), b and c 120 and 240 degrees behind"
    P = {}
    inputs, outputs = ("d", "q", "angle"), ("a", "b", "c")

    def out(self, t, x, d, u):
        dd, q, e = u
        return tuple(dd * math.cos(e - k * 2 * math.pi / 3) - q * math.sin(e - k * 2 * math.pi / 3) for k in range(3))



