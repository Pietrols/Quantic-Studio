"""Tables, delays, logic, noise, limits of change, and a block that holds an expression."""
from __future__ import annotations

from bisect import bisect_right

import numpy as np

from qe_circuit.base import Block, P, common_width, register, show
from qe_circuit.errors import CircuitError
from qe_circuit.lang.evaluate import CONSTANTS, FUNCTIONS, LanguageError, evaluate
from qe_circuit.lang.parser import parse_expression

from .continuous import pack
from .discrete import TIMES, Sampled
from .events import Moded


def _rising(block, name):
    values = block.p[name]
    if len(values) < 2 or any(b <= a for a, b in zip(values, values[1:], strict=False)):
        block.fail(name, "at least two values are needed, each greater than the one before")
    return values


@register
class LookupTable(Moded):
    type, title, equation = "lookup_table", "Table", "y on the straight line between the two nearest points"
    P = {"inputs": P(kind="vector"), "outputs": P(kind="vector"), "outside": P("hold", kind="choice", choices=("hold", "extend"), help="Beyond the last point: hold the value or continue the line")}

    def check(self):
        self.u = _rising(self, "inputs")
        self.y = self.p["outputs"]
        if len(self.y) != len(self.u):
            self.fail("outputs", f"{len(self.u)} outputs are needed")

    def out(self, t, x, d, u):
        v = u[0]
        k = min(max(bisect_right(self.u, v) - 1, 0), len(self.u) - 2)
        q = (v - self.u[k]) / (self.u[k + 1] - self.u[k])
        if self.p["outside"] == "hold":
            q = min(max(q, 0.0), 1.0)
        return (self.y[k] + q * (self.y[k + 1] - self.y[k]),)

    def crossings(self, t, x, d, u):    # each corner of the curve
        return [u[0] - p for p in self.u]


@register
class LookupTable2D(Moded):
    type, title, equation = "lookup_table_2d", "Table with two inputs", "bilinear between the four nearest points"
    inputs = ("row", "column")
    P = {"rows": P(kind="vector"), "columns": P(kind="vector"), "outputs": P(kind="matrix")}

    def check(self):
        self.r, self.c = _rising(self, "rows"), _rising(self, "columns")
        self.y = np.asarray(self.p["outputs"], dtype=float)
        if self.y.shape != (len(self.r), len(self.c)):
            self.fail("outputs", f"a table of {len(self.r)} rows and {len(self.c)} columns is needed")

    def out(self, t, x, d, u):
        place = []
        for v, axis in zip(u, (self.r, self.c), strict=True):
            v = min(max(v, axis[0]), axis[-1])
            k = min(max(bisect_right(axis, v) - 1, 0), len(axis) - 2)
            place.append((k, (v - axis[k]) / (axis[k + 1] - axis[k])))
        (i, p), (j, q) = place
        z = self.y[i:i + 2, j:j + 2]
        return (float((1 - p) * ((1 - q) * z[0, 0] + q * z[0, 1]) + p * ((1 - q) * z[1, 0] + q * z[1, 1])),)

    def crossings(self, t, x, d, u):
        return [u[0] - p for p in self.r] + [u[1] - p for p in self.c]


@register
class TimeTable(Block):
    type, title, equation = "time_table", "Signal from a table", "y(t) on the straight line between the given points; two equal times are a jump"
    inputs = ()
    P = {"times": P(kind="vector", unit="s"), "values": P(kind="vector")}

    def check(self):
        self.t, self.y = self.p["times"], self.p["values"]
        if len(self.t) < 1 or any(b < a for a, b in zip(self.t, self.t[1:], strict=False)):
            self.fail("times", "times must not run backwards")
        if len(self.y) != len(self.t):
            self.fail("values", f"{len(self.t)} values are needed")
        self.d0 = 0             # number of points that lie behind

    def shape(self, widths):
        return [1]

    def out(self, t, x, d, u):
        if d == 0:
            return (self.y[0],)
        if d == len(self.t):
            return (self.y[-1],)
        a, b = self.t[d - 1], self.t[d]
        return (self.y[d - 1] + (t - a) / (b - a) * (self.y[d] - self.y[d - 1]) if b > a else self.y[d],)

    def next_break(self, t, d):
        return self.t[d] if d < len(self.t) else None

    def sync(self, t, x, d, u):
        new = bisect_right(self.t, t)
        return None if new == d else (x, new)


class History:
    """Past values of one signal: a growing list that is only ever extended, so an older state stays valid while a step is tried."""
    __slots__ = ("times", "values", "size")

    def __init__(self, times, values, size):
        self.times, self.values, self.size = times, values, size

    def extended(self, t, value):
        if len(self.times) != self.size:      # someone continued from here before: branch off
            self.times, self.values = self.times[: self.size], self.values[: self.size]
        self.times.append(t)
        self.values.append(value)
        return History(self.times, self.values, self.size + 1)

    def at(self, t, after):
        """Value at a past time from the cubic through the four nearest points on the same side of every jump."""
        times, n = self.times, self.size
        k = bisect_right(times, t, 0, n)
        if k and times[k - 1] == t:
            if after or k == 1 or times[k - 2] != t:
                return self.values[k - 1]
            return self.values[bisect_right(times, t, 0, n) - 2]
        lo, hi = k - 1, k                       # times[lo] < t < times[hi]
        if hi >= n:
            return self.values[n - 1]
        left = lo - 1 if lo >= 1 and times[lo - 1] < times[lo] else None
        right = hi + 1 if hi + 1 < n and times[hi + 1] > times[hi] else None
        points = [i for i in (left, lo, hi, right) if i is not None]
        total = 0.0
        for i in points:
            weight = 1.0
            for j in points:
                if j != i:
                    weight *= (t - times[j]) / (times[i] - times[j])
            total = total + weight * self.values[i]
        return total


@register
class TransportDelay(Block):
    """y(t) = u(t - T). A jump at the input leaves again as a jump exactly T later."""
    type, title, equation = "transport_delay", "Dead time", "y(t) = u(t - T)"
    P = {"delay": P(1.0, "s", above=0), "initial": P(0.0)}
    direct = frozenset()

    def check(self):
        self.longest_step = self.p["delay"] / 2

    def shape(self, widths):
        return [widths[0]]

    def setup(self, widths):
        self.start = self.p["initial"] if widths[0] == 1 else np.full(widths[0], self.p["initial"])
        self.d0 = (History([], [], 0), (), None)   # past, jumps still to leave, time of the last jump that left

    def out(self, t, x, d, u):
        past, _, left = d
        at = t - self.p["delay"]
        if not past.size or at < past.times[0] or (at == past.times[0] and left != at):
            return (self.start,)
        # Rounding must not take the value from the wrong side of a jump.
        if left is not None and abs(at - left) <= 4 * np.spacing(abs(t)):
            return (past.at(left, True),)
        if d[1] and abs(at - d[1][0]) <= 4 * np.spacing(abs(t)):
            return (past.at(d[1][0], False),)
        return (past.at(at, False),)

    def next_break(self, t, d):
        return d[1][0] + self.p["delay"] if d[1] else None

    def sync(self, t, x, d, u):
        if d[1] and t >= d[1][0] + self.p["delay"]:
            return x, (d[0], d[1][1:], d[1][0])
        return None

    def track(self, t, x, d, u):
        """Called with the values before and after an instant: a second value at the same time is a jump."""
        past, jumps, left = d
        value = u[0]
        if past.size and past.times[past.size - 1] == t:
            if np.array_equal(past.values[past.size - 1], value):
                return d
            jumps = (*jumps, t)
        elif not past.size and not np.array_equal(value, self.start):
            jumps = (*jumps, t)      # the start itself: the initial value ends there
        return past.extended(t, value), jumps, left


@register
class MathFunction(Block):
    type, title = "function", "Function of the inputs"
    P = {"expression": P(kind="text", help="For example u^2 + 3*sin(v). t is the time"), "inputs": P("u", kind="text", help="Names separated by commas")}

    @classmethod
    def ports(cls, p):
        text = p["inputs"] if isinstance(p["inputs"], str) else ""
        names = tuple(n.strip() for n in text.split(",") if n.strip())
        if any(not n.isidentifier() for n in names) or len(set(names)) != len(names):
            raise CircuitError("FIELD_VALUE", "inputs: use different names separated by commas", "$", "inputs")
        return names, ("out",), {}

    def check(self):
        try:
            self.tree = parse_expression(self.p["expression"])
        except LanguageError as exc:
            self.fail("expression", exc.message, exc.code)
        self.equation = f"y = {self.p['expression']}"

    def shape(self, widths):
        if any(w is None for w in widths):
            return [None]
        sample = [1.0 if w == 1 else np.linspace(0.9, 1.1, w) for w in widths]
        return [np.size(self._value(1.0, sample))]

    def _value(self, t, u):
        names = {n: v if isinstance(v, float) else np.asarray(v, dtype=float).reshape(-1, 1) if np.ndim(v) else float(v) for n, v in zip(self.inputs, u, strict=True)}
        names.setdefault("t", t)

        def lookup(name):
            return names[name] if name in names else CONSTANTS[name]
        try:
            y = evaluate(self.tree, lookup, FUNCTIONS)
        except LanguageError as exc:
            self.fail("expression", exc.message, exc.code)
        if isinstance(y, complex) or np.iscomplexobj(y) or isinstance(y, str):
            self.fail("expression", f"the result at t = {t:.9g} s is not real")
        if not np.isfinite(y).all():
            self.fail("expression", f"the result at t = {t:.9g} s is not finite", "NOT_FINITE")
        return y.ravel() if isinstance(y, np.ndarray) else float(y)

    def out(self, t, x, d, u):
        return (self._value(t, u),)


@register
class Logic(Moded):
    type, title = "logic", "Logic"
    P = {"operator": P("and", kind="choice", choices=("and", "or", "not", "xor", "nand", "nor")), "inputs": P(2, kind="integer", low=1, high=64)}
    RULES = {"and": all, "or": any, "nand": lambda v: not all(v), "nor": lambda v: not any(v), "not": lambda v: not v[0], "xor": lambda v: sum(v) % 2 == 1}

    @classmethod
    def ports(cls, p):
        n = 1 if p["operator"] == "not" else p["inputs"]
        if not isinstance(n, (int, float)) or n != int(n) or not 1 <= n <= 64:
            raise CircuitError("FIELD_VALUE", "inputs: a plain whole number from 1 to 64 is needed", "$", "inputs")
        return tuple(f"in{k + 1}" for k in range(int(n))), ("out",), {}

    def out(self, t, x, d, u):
        return (1.0 if self.RULES[self.p["operator"]]([v > 0.5 for v in u]) else 0.0,)

    def crossings(self, t, x, d, u):
        return [v - 0.5 for v in u]

    def explain(self, t, x, d, u, y):
        return f"y = {self.p['operator']}(inputs above 0.5)", ", ".join(show(v) for v in u), f"y = {show(y[0])}"


@register
class MinMax(Block):
    type, title = "min_max", "Least or greatest"
    P = {"function": P("max", kind="choice", choices=("min", "max")), "inputs": P(2, kind="integer", low=1, high=64)}
    ports = classmethod(lambda cls, p: Logic.ports.__func__(cls, {"operator": "", **p}))

    def out(self, t, x, d, u):
        return (float((min if self.p["function"] == "min" else max)(u)) if all(isinstance(v, float) for v in u) else
                (np.minimum if self.p["function"] == "min" else np.maximum).reduce(np.broadcast_arrays(*u)),)


@register
class Mux(Block):
    type, title, equation = "mux", "Join signals", "y = [u1, u2, ...]"
    P = {"inputs": P(2, kind="integer", low=1, high=64)}
    ports = MinMax.__dict__["ports"]

    def shape(self, widths):
        return [None if None in widths else sum(widths)]

    def out(self, t, x, d, u):
        return (pack([float(v) for w in u for v in np.atleast_1d(w)]),)


@register
class Selector(Block):
    type, title, equation = "selector", "Pick elements", "y = u[indices], counted from 1"
    P = {"indices": P([1], kind="vector")}

    def check(self):
        v = self.p["indices"]
        if not v or any(k != int(k) or k < 1 for k in v):
            self.fail("indices", "whole numbers from 1 are needed")
        self.pick = [int(k) - 1 for k in v]

    def shape(self, widths):
        if widths[0] is not None and max(self.pick) >= widths[0]:
            self.fail("indices", f"index {max(self.pick) + 1} is beyond the {widths[0]} elements of the line", "SIGNAL_WIDTH")
        return [len(self.pick)]

    def out(self, t, x, d, u):
        v = np.atleast_1d(u[0])
        return (pack([float(v[k]) for k in self.pick]),)


@register
class Noise(Sampled):
    """White noise of a sampled system. Sample k depends on the seed and on k only, so a run can be repeated exactly."""
    type, title, equation = "noise", "Random signal", "y[k] = mean + deviation * z[k], z normal with variance 1"
    inputs = ()
    P = {"mean": P(0.0), "deviation": P(1.0, low=0), "seed": P(1, kind="integer", low=0), **TIMES}
    d0 = 0

    def shape(self, widths):
        return [1]

    def out(self, t, x, d, u):
        z = np.random.Generator(np.random.Philox(key=self.p["seed"], counter=[0, 0, 0, d])).standard_normal()
        return (self.p["mean"] + self.p["deviation"] * float(z),)

    def update(self, t, x, d, u):
        return d + 1


@register
class RateLimiter(Sampled):
    type, title, equation = "rate_limiter", "Limit of change", "y[k] = y[k-1] + min(max(u[k] - y[k-1], -F T), R T)"
    P = {"rising": P(1.0, above=0, help="Greatest rise per second"), "falling": P(1.0, above=0, help="Greatest fall per second"), "initial": P(0.0), **TIMES}

    def check(self):
        if self.p["sample_time"] == "trigger":
            self.fail("sample_time", "a limit per second needs a sample time of its own")
        from fractions import Fraction
        self.period, self.d0 = float(Fraction(self.p["sample_time"])), self.p["initial"]

    def out(self, t, x, d, u):
        return (d + np.clip(u[0] - d, -self.p["falling"] * self.period, self.p["rising"] * self.period),)

    def update(self, t, x, d, u):
        return self.out(t, x, d, u)[0]


PID_FIELDS = {"gain": P(1.0, help="K"), "integral_time": P(np.inf, "s", above=0, help="Ti; inf switches the integral part off"), "derivative_time": P(0.0, "s", low=0, help="Td"),
              "filter": P(10.0, above=0, help="N: the derivative acts up to N / Td"), "setpoint_weight": P(1.0, low=0, help="b"),
              "derivative_weight": P(0.0, low=0, help="c"), "lower": P(-np.inf), "upper": P(np.inf), "tracking_time": P(0.0, "s", low=0, help="Tt; 0 chooses sqrt(Ti Td), or Ti without derivative"), "initial": P(0.0)}


class _Pid(Block):
    """Astrom and Hagglund, PID Controllers, 2nd ed (1995), chapter 3: sections 3.4 (weights) and 3.5 (back-calculation, pp. 80 to 92)."""
    inputs = ("setpoint", "measurement")

    def check(self):
        p = self.p
        if p["lower"] >= p["upper"]:
            self.fail("upper", "the upper limit must be greater than the lower limit")
        self.integral, self.derivative = p["integral_time"] < np.inf, p["derivative_time"] > 0
        ti, td = p["integral_time"], p["derivative_time"]
        self.tt = p["tracking_time"] or ((ti * td) ** 0.5 if self.derivative and self.integral else ti)

    def limit(self, v):
        return min(max(v, self.p["lower"]), self.p["upper"])


@register
class Pid(_Pid, Moded):
    type, title = "pid", "PID controller with limits"
    P = PID_FIELDS
    equation = "v = K (b r - y) + I + D, u = limit(v), dI/dt = K (r - y) / Ti + (u - v) / Tt, D = K Td s (c r - y) / (1 + s Td / N)"

    def setup(self, widths):
        self.x0 = (self.p["initial"], 0.0)

    def _parts(self, x, u):
        p = self.p
        r, y = u
        proportional = p["gain"] * (p["setpoint_weight"] * r - y)
        # D = K N (w - xf) with dxf/dt = (w - xf) N / Td and w = c r - y
        w = p["derivative_weight"] * r - y
        d = p["gain"] * p["filter"] * (w - x[1]) if self.derivative else 0.0
        v = proportional + x[0] + d
        return v, self.limit(v), w

    def out(self, t, x, d, u):
        return (self._parts(x, u)[1],)

    def der(self, t, x, d, u):
        v, out, w = self._parts(x, u)
        p = self.p
        di = p["gain"] * (u[0] - u[1]) / p["integral_time"] + (out - v) / self.tt if self.integral else 0.0
        return di, (w - x[1]) * p["filter"] / p["derivative_time"] if self.derivative else 0.0

    def crossings(self, t, x, d, u):
        v = self._parts(x, u)[0]
        return (v - self.p["lower"] if self.p["lower"] > -np.inf else 1.0, v - self.p["upper"] if self.p["upper"] < np.inf else -1.0)

    def explain(self, t, x, d, u, y):
        p, (v, out, _) = self.p, self._parts(x, u)
        return self.equation, f"K = {show(p['gain'])}, r = {show(u[0])}, y = {show(u[1])}, I = {show(x[0])}", f"v = {show(v)}, u = {show(out)}, dI/dt = {show(self.der(t, x, d, u)[0])}"


@register
class DiscretePid(_Pid, Sampled):
    """The same controller sampled: forward differences for I, backward differences for D (section 3.6)."""
    type, title = "discrete_pid", "Sampled PID controller"
    P = {**PID_FIELDS, **TIMES}
    equation = "D[k] = ad D[k-1] + bd (w[k] - w[k-1]), v = K (b r - y) + I[k] + D[k], u = limit(v), I[k+1] = I[k] + K T (r - y) / Ti + T (u - v) / Tt"

    def check(self):
        super().check()
        if self.p["sample_time"] == "trigger":
            self.fail("sample_time", "a controller needs a sample time of its own")
        from fractions import Fraction
        self.period, td, n = float(Fraction(self.p["sample_time"])), self.p["derivative_time"], self.p["filter"]
        self.ad = td / (td + n * self.period)
        self.bd = self.p["gain"] * td * n / (td + n * self.period)
        self.d0 = (self.p["initial"], 0.0, None)      # I, D, last w

    def shape(self, widths):
        return [common_width(self, widths)]

    def _parts(self, d, u):
        p = self.p
        r, y = u
        w = p["derivative_weight"] * r - y
        part = self.ad * d[1] + self.bd * (w - (w if d[2] is None else d[2])) if self.derivative else 0.0
        v = p["gain"] * (p["setpoint_weight"] * r - y) + d[0] + part
        return v, self.limit(v), part, w

    def out(self, t, x, d, u):
        return (self._parts(d, u)[1],)

    def update(self, t, x, d, u):
        v, out, part, w = self._parts(d, u)
        i = d[0]
        if self.integral:
            i += self.p["gain"] * self.period * (u[0] - u[1]) / self.p["integral_time"] + self.period * (out - v) / self.tt
        return i, part, w
