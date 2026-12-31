"""Blocks with modes. The mode is stored and stays fixed during a step; it changes only at an instant that the engine located."""
import numpy as np

from qe_circuit.base import Block, P, register, show


class Moded(Block):
    def shape(self, widths):
        for name, w in zip(self.inputs, widths, strict=True):
            if w not in (None, 1):
                self.fail(name, f"the block works on one value, the line has {w}", "SIGNAL_WIDTH")
        return [1] * len(self.outputs)


@register
class Relay(Moded):
    type, title, equation = "relay", "Relay with hysteresis", "on when u >= on_point, off when u <= off_point, otherwise unchanged"
    P = {"on_point": P(0.0), "off_point": P(0.0), "on_value": P(1.0), "off_value": P(0.0), "initially_on": P(False, kind="logical")}

    def check(self):
        if self.p["on_point"] < self.p["off_point"]:
            self.fail("on_point", "the switch-on point must not be below the switch-off point")
        self.d0 = self.p["initially_on"]

    def _next(self, d, u):
        if d:
            return not (u < self.p["off_point"] or (u == self.p["off_point"] < self.p["on_point"]))
        return u >= self.p["on_point"]

    def out(self, t, x, d, u):
        return (self.p["on_value"] if d else self.p["off_value"],)

    direct = frozenset()     # the output follows the stored mode, not the input itself

    def crossings(self, t, x, d, u):
        return (u[0] - (self.p["off_point"] if d else self.p["on_point"]),)

    def sync(self, t, x, d, u):
        new = self._next(d, u[0])
        return None if new == d else (x, new)

    def explain(self, t, x, d, u, y):
        return self.equation, f"u = {show(u[0])}, on at {show(self.p['on_point'])}, off at {show(self.p['off_point'])}", f"{'on' if d else 'off'}, y = {show(y[0])}"


@register
class Compare(Moded):
    type, title = "compare", "Comparison"
    inputs = ("in1", "in2")
    P = {"operator": P(">=", kind="choice", choices=("<", "<=", ">", ">=", "==", "~="))}
    d0 = False
    direct = frozenset()
    TEST = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "==": lambda a, b: a == b, "~=": lambda a, b: a != b}

    def out(self, t, x, d, u):
        return (1.0 if d else 0.0,)

    def crossings(self, t, x, d, u):
        return (u[0] - u[1],)

    def sync(self, t, x, d, u):
        new = bool(self.TEST[self.p["operator"]](u[0], u[1]))
        return None if new == d else (x, new)

    def explain(self, t, x, d, u, y):
        return f"y = u1 {self.p['operator']} u2", f"{show(u[0])} {self.p['operator']} {show(u[1])}", f"y = {show(y[0])}"


@register
class Switch(Block):
    type, title, equation = "switch", "Switch", "y = in1 when control >= threshold, otherwise in2"
    inputs = ("in1", "control", "in2")
    P = {"threshold": P(0.5)}
    d0 = False
    direct = frozenset({0, 2})

    def shape(self, widths):
        if widths[1] not in (None, 1):
            self.fail("control", "the control signal must be one value", "SIGNAL_WIDTH")
        return super().shape([widths[0], widths[2]])

    def setup(self, widths):
        self.fill = {i: np.ones(max(widths)) for i in (0, 2) if widths[i] != max(widths)}      # one value beside several counts for each

    def out(self, t, x, d, u):
        i = 0 if d else 2
        return (u[i] * self.fill[i] if i in self.fill else u[i],)

    def crossings(self, t, x, d, u):
        return (u[1] - self.p["threshold"],)

    def sync(self, t, x, d, u):
        new = bool(u[1] >= self.p["threshold"])
        return None if new == d else (x, new)

    def explain(self, t, x, d, u, y):
        return self.equation, f"control = {show(u[1])}, threshold = {show(self.p['threshold'])}", f"y = {'in1' if d else 'in2'} = {show(y[0])}"


@register
class DeadZone(Moded):
    type, title, equation = "dead_zone", "Dead zone", "y = 0 between the limits, otherwise the distance to the nearer limit"
    P = {"lower": P(-0.5), "upper": P(0.5)}

    def check(self):
        if self.p["lower"] > self.p["upper"]:
            self.fail("upper", "the upper limit must not be below the lower limit")

    def out(self, t, x, d, u):
        v, low, high = u[0], self.p["lower"], self.p["upper"]
        return (v - high if v > high else v - low if v < low else 0.0,)

    def crossings(self, t, x, d, u):
        return (u[0] - self.p["lower"], u[0] - self.p["upper"])


@register
class Sign(Moded):
    type, title, equation = "sign", "Sign", "y = 1 for u > 0, -1 for u < 0, 0 for u = 0"
    d0 = 0.0
    direct = frozenset()

    def out(self, t, x, d, u):
        return (d,)

    def crossings(self, t, x, d, u):
        return (u[0],)

    def sync(self, t, x, d, u):
        new = float(np.sign(u[0]))
        return None if new == d else (x, new)


@register
class Absolute(Moded):
    type, title, equation = "absolute", "Absolute value", "y = |u|"

    def out(self, t, x, d, u):
        return (abs(u[0]),)

    def crossings(self, t, x, d, u):
        return (u[0],)


@register
class FrictionMass(Moded):
    """A mass that sticks. At rest it stays until the force beats the static friction; the two states have different equations,
    so no smoothing constant is needed. Private study notes on friction (rest, start and reversal) guided the choice of modes.
    """
    type, title = "friction_mass", "Mass with friction"
    equation = "sticking: v = 0 while |F| <= Fs; sliding: m dv/dt = F - Fc sign(v) - b v"
    inputs, outputs = ("force",), ("velocity",)
    output_units = {"velocity": "m/s"}
    P = {"mass": P(1.0, "kg", above=0), "static": P(1.0, "N", low=0), "coulomb": P(1.0, "N", low=0), "viscous": P(0.0, "N*s/m", low=0), "initial": P(0.0, "m/s")}
    direct = frozenset()

    def check(self):
        if self.p["static"] < self.p["coulomb"]:
            self.fail("static", "static friction must not be below sliding friction")
        self.x0 = (self.p["initial"],)
        self.d0 = int(np.sign(self.p["initial"]))     # -1, 1 sliding; 0 sticking

    def out(self, t, x, d, u):
        return (x[0],)

    def der(self, t, x, d, u):
        p = self.p
        return ((u[0] - p["coulomb"] * d - p["viscous"] * x[0]) / p["mass"] if d else 0.0,)

    def crossings(self, t, x, d, u):
        return (x[0], 1.0) if d else (u[0] - self.p["static"], u[0] + self.p["static"])

    def sync(self, t, x, d, u):
        force, limit = u[0], self.p["static"]
        if d and x[0] * d <= 0 and force * d <= self.p["coulomb"]:      # came to rest: start again only against static friction
            d2 = 0 if abs(force) <= limit else int(np.sign(force))
            return (0.0,), d2
        if not d and abs(force) > limit:
            return (0.0,), int(np.sign(force))
        return None

    def explain(self, t, x, d, u, y):
        p = self.p
        if not d:
            return self.equation, f"|{show(u[0])}| <= {show(p['static'])}", "v = 0"
        return self.equation, f"({show(u[0])} - {show(p['coulomb'])} x {d} - {show(p['viscous'])} x {show(x[0])}) / {show(p['mass'])}", f"dv/dt = {show(self.der(t, x, d, u)[0])}, v = {show(y[0])}"
