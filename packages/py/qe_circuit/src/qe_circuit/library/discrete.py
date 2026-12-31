"""Sampled blocks. At a sample instant all of them read their inputs first; then all of them store their new state together."""
import numpy as np

from qe_circuit.base import Block, P, register, show
from qe_circuit.library.continuous import Linear, _StateSpace, realise

TIMES = {"sample_time": P(unit="s", kind="time", above=0, help="Exact when written as a fraction, for example 1/3"),
         "offset": P("0", "s", kind="time", low=0)}


class Sampled(Block):
    sampled = True


@register
class ZeroOrderHold(Sampled):
    type, title, equation = "zero_order_hold", "Sample and hold", "y[k] = u(kT), held until the next sample"
    P = TIMES

    def out(self, t, x, d, u):
        return (u[0],)


@register
class UnitDelay(Sampled):
    type, title, equation = "unit_delay", "Delay of one sample", "y[k] = u[k-1]"
    P = {"initial": P(0.0), **TIMES}
    direct = frozenset()

    def setup(self, widths):
        self.d0 = self.p["initial"] if widths[0] == 1 else np.full(widths[0], self.p["initial"])

    def out(self, t, x, d, u):
        return (d,)

    def update(self, t, x, d, u):
        return u[0]


@register
class DiscreteIntegrator(Sampled):
    """Franklin, Powell and Workman, Digital Control of Dynamic Systems, 3rd ed (1998), section 4.1, pp. 77 to 79."""
    type, title = "discrete_integrator", "Discrete integrator"
    P = {"gain": P(1.0), "initial": P(0.0), "lower": P(-np.inf), "upper": P(np.inf),
         "method": P("forward", kind="choice", choices=("forward", "backward", "trapezoidal")), **TIMES}
    RULES = {"forward": "y[k] = x[k], x[k+1] = x[k] + K T u[k]", "backward": "y[k] = x[k] + K T u[k], x[k+1] = y[k]",
             "trapezoidal": "y[k] = x[k] + K T u[k] / 2, x[k+1] = y[k] + K T u[k] / 2"}

    def check(self):
        from fractions import Fraction
        self.kt = self.p["gain"] * float(Fraction(self.p["sample_time"]))
        self.direct = frozenset() if self.p["method"] == "forward" else None
        self.equation = self.RULES[self.p["method"]]
        if not self.p["lower"] < self.p["upper"]:
            self.fail("upper", "the upper limit must be greater than the lower limit")
        if not self.p["lower"] <= self.p["initial"] <= self.p["upper"]:
            self.fail("initial", "the initial value lies outside the limits")

    def setup(self, widths):
        self.d0 = self.p["initial"] if widths[0] == 1 else np.full(widths[0], self.p["initial"])

    def _clip(self, v):
        return min(max(v, self.p["lower"]), self.p["upper"]) if not isinstance(v, np.ndarray) else np.clip(v, self.p["lower"], self.p["upper"])

    def out(self, t, x, d, u):
        share = {"forward": 0.0, "backward": 1.0, "trapezoidal": 0.5}[self.p["method"]]
        return (self._clip(d + share * self.kt * u[0]) if share else d,)

    def update(self, t, x, d, u):
        rest = {"forward": 1.0, "backward": 0.0, "trapezoidal": 0.5}[self.p["method"]]
        return self._clip(self.out(t, x, d, u)[0] + rest * self.kt * u[0])

    def explain(self, t, x, d, u, y):
        return self.equation, f"x[k] = {show(d)}, K T = {show(self.kt)}, u[k] = {show(u[0])}", f"y[k] = {show(y[0])}"


class SampledLinear(Linear):
    sampled = True

    def _states(self, start):
        self.d0 = start

    def out(self, t, x, d, u):
        return super().out(t, d, None, u)

    def der(self, t, x, d, u):
        return ()

    def update(self, t, x, d, u):
        return tuple(self._advance(d, u))

    def explain(self, t, x, d, u, y):
        return "y[k] = C x[k] + D u[k], x[k+1] = A x[k] + B u[k]", f"x[k] = {show(list(d))}, u[k] = {show(u[0])}", f"y[k] = {show(y[0])}, x[k+1] = {show(self._advance(d, u))}"


@register
class DiscreteTransferFunction(SampledLinear):
    type, title = "discrete_transfer_function", "Discrete transfer function"
    P = {"numerator": P([1.0], kind="vector", help="Highest power of z first"), "denominator": P([1.0, 0.0], kind="vector"), **TIMES}

    def check(self):
        self.matrices(*realise(self, self.p["numerator"], self.p["denominator"]), [0.0] * (len(np.trim_zeros(self.p["denominator"], "f")) - 1))


@register
class DiscreteFilter(SampledLinear):
    """The same block written in powers of 1/z, as a difference equation is."""
    type, title = "discrete_filter", "Discrete filter"
    P = {"numerator": P([1.0], kind="vector", help="b0, b1, ... of b0 + b1/z + ..."), "denominator": P([1.0], kind="vector", help="a0, a1, ..."), **TIMES}

    def check(self):
        num, den = list(self.p["numerator"]), list(self.p["denominator"])
        if not den or den[0] == 0:
            self.fail("denominator", "a0 must not be zero")
        size = max(len(num), len(den))
        num, den = num + [0.0] * (size - len(num)), den + [0.0] * (size - len(den))
        self.matrices(*realise(self, num, den), [0.0] * (size - 1))


@register
class DiscreteStateSpace(SampledLinear):
    type, title = "discrete_state_space", "Discrete state space"
    P = {**_StateSpace.P, **TIMES}
    check = _StateSpace.check
