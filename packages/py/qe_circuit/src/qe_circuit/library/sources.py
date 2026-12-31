"""Sources. A planned jump is a change of stored state at an exact time, so a step never averages over it."""
import math

import numpy as np

from qe_circuit.base import Block, P, register, show


class Source(Block):
    inputs = ()

    def shape(self, widths):
        return [1]


@register
class Constant(Block):
    type, title, equation = "constant", "Constant", "y = c"
    inputs = ()
    P = {"value": P(1.0, kind="any", help="One number or a list")}

    def check(self):
        v = self.p["value"]
        self.value = np.array(v, dtype=float).ravel() if isinstance(v, list) else float(v)

    def shape(self, widths):
        return [self.value.size if isinstance(self.value, np.ndarray) else 1]

    def out(self, t, x, d, u):
        return (self.value,)


@register
class Step(Source):
    type, title, equation = "step", "Step", "y = before for t < T, after for t >= T"
    P = {"time": P(0.0, "s"), "before": P(0.0), "after": P(1.0)}
    d0 = False

    def out(self, t, x, d, u):
        return (self.p["after"] if d else self.p["before"],)

    def next_break(self, t, d):
        return None if d else self.p["time"]

    def sync(self, t, x, d, u):
        return (x, True) if not d and t >= self.p["time"] else None

    def explain(self, t, x, d, u, y):
        return self.equation, f"t = {show(t)}, T = {show(self.p['time'])}", f"y = {show(y[0])}"


@register
class Ramp(Source):
    type, title, equation = "ramp", "Ramp", "y = y0 + slope (t - T) for t >= T"
    P = {"slope": P(1.0), "time": P(0.0, "s"), "initial": P(0.0)}
    d0 = False
    next_break, sync = Step.next_break, Step.sync

    def out(self, t, x, d, u):
        return (self.p["initial"] + (self.p["slope"] * (t - self.p["time"]) if d else 0.0),)


@register
class Sine(Source):
    type, title, equation = "sine", "Sine", "y = bias + A sin(w t + phi)"
    P = {"amplitude": P(1.0), "frequency": P(1.0, "rad/s", low=0), "phase": P(0.0, "rad"), "bias": P(0.0)}

    def out(self, t, x, d, u):
        p = self.p
        return (p["bias"] + p["amplitude"] * math.sin(p["frequency"] * t + p["phase"]),)

    def explain(self, t, x, d, u, y):
        p = self.p
        return self.equation, f"{show(p['bias'])} + {show(p['amplitude'])} sin({show(p['frequency'])} x {show(t)} + {show(p['phase'])})", f"y = {show(y[0])}"


@register
class Pulse(Source):
    """Edges are computed from the pulse number, not by adding the period again and again."""
    type, title, equation = "pulse", "Pulse train", "y = high during the first duty share of each period"
    P = {"period": P(1.0, "s", above=0), "duty": P(0.5, low=0, high=1), "delay": P(0.0, "s"), "high": P(1.0), "low": P(0.0)}
    d0 = (0, False)     # (pulse number, high)

    def rhythm(self):
        """(period, first instant): at least one step falls into every period."""
        return (self.p["period"], self.p["delay"]) if 0 < self.p["duty"] < 1 else None

    def _edge(self, d):
        k, high = d
        return self.p["delay"] + (k + (self.p["duty"] if high else 0.0)) * self.p["period"]

    def out(self, t, x, d, u):
        return (self.p["high"] if d[1] else self.p["low"],)

    def next_break(self, t, d):
        return None if self.p["duty"] == 0 or (self.p["duty"] == 1 and d[1]) else self._edge(d)

    def sync(self, t, x, d, u):
        if self.next_break(t, d) is None or t < self._edge(d):
            return None
        # Periods that lie wholly behind are skipped: a run may start late, and a delay may be negative.
        behind = int((t - self.p["delay"]) // self.p["period"]) - 1
        if behind > d[0]:
            d = (behind, False)
        while self.next_break(t, d) is not None and t >= self._edge(d):
            d = (d[0] + 1, False) if d[1] else (d[0], True)
        return x, d


@register
class Clock(Source):
    type, title, equation = "clock", "Time", "y = t"
    output_units = {"out": "s"}

    def out(self, t, x, d, u):
        return (t,)
