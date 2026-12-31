"""Arithmetic and continuous states."""
import numpy as np

from qe_circuit.base import Block, P, register, show
from qe_circuit.errors import CircuitError


def flat(value):
    return value.tolist() if isinstance(value, np.ndarray) else [value]


def pack(values):
    """States or outputs as one signal: a plain number, or an array when it is wide."""
    return values[0] if len(values) == 1 else np.array(values, dtype=float)


@register
class Sum(Block):
    type, title = "sum", "Sum"
    P = {"signs": P("++", kind="text", help="One sign per input, for example +- for a comparison")}

    @classmethod
    def ports(cls, p):
        signs = p["signs"]
        if not isinstance(signs, str) or not 1 <= len(signs) <= 64 or set(signs) - {"+", "-"}:
            raise CircuitError("FIELD_VALUE", "signs: use one + or - per input", "$", "signs")
        return tuple(f"in{k + 1}" for k in range(len(signs))), ("out",), {}

    def check(self):
        self.negative = [s == "-" for s in self.p["signs"]]

    def out(self, t, x, d, u):
        total = 0.0
        for value, negative in zip(u, self.negative, strict=True):
            total = total - value if negative else total + value
        return (total,)

    def explain(self, t, x, d, u, y):
        signs = self.p["signs"]
        return "y = " + " ".join(f"{s} u{k + 1}" for k, s in enumerate(signs)), " ".join(f"{s} ({show(v)})" for s, v in zip(signs, u, strict=True)), f"y = {show(y[0])}"


@register
class Gain(Block):
    type, title, equation = "gain", "Gain", "y = K u"
    P = {"gain": P(1.0, kind="any", help="A number, one number per element, or a matrix"),
         "product": P("element", kind="choice", choices=("element", "matrix"), help="matrix: y = K u with K a matrix")}

    def check(self):
        k = self.p["gain"]
        k = np.array(k, dtype=float) if isinstance(k, list) else float(k)
        self.matrix = self.p["product"] == "matrix"
        if self.matrix:
            k = np.atleast_2d(k)
        elif isinstance(k, np.ndarray):
            if 1 not in k.shape and k.ndim > 1:
                self.fail("gain", "a gain per element needs a list; choose the matrix product for a matrix")
            k = k.ravel()
        self.k = k

    def shape(self, widths):
        if self.matrix:
            if widths[0] not in (None, self.k.shape[1]):
                raise CircuitError("SIGNAL_WIDTH", f"The gain needs {self.k.shape[1]} values, the input has {widths[0]}", self.path, "in")
            return [self.k.shape[0]]
        own = self.k.size if isinstance(self.k, np.ndarray) else 1
        if widths[0] is None:
            return [own if own > 1 else None]
        if own > 1 and widths[0] not in (1, own):
            raise CircuitError("SIGNAL_WIDTH", f"The gain has {own} values, the input has {widths[0]}", self.path, "in")
        return [max(own, widths[0])]

    def out(self, t, x, d, u):
        if self.matrix:
            y = self.k @ np.atleast_1d(u[0])
            return (float(y[0]) if y.size == 1 else y,)
        return (self.k * u[0],)

    def explain(self, t, x, d, u, y):
        return self.equation, f"{show(self.k)} x {show(u[0])}", f"y = {show(y[0])}"


@register
class Product(Block):
    type, title = "product", "Product"
    P = {"operations": P("**", kind="text", help="* multiplies and / divides, one per input")}

    @classmethod
    def ports(cls, p):
        ops = p["operations"]
        if not isinstance(ops, str) or not 1 <= len(ops) <= 64 or set(ops) - {"*", "/"}:
            raise CircuitError("FIELD_VALUE", "operations: use one * or / per input", "$", "operations")
        return tuple(f"in{k + 1}" for k in range(len(ops))), ("out",), {}

    def out(self, t, x, d, u):
        total = 1.0
        for value, op in zip(u, self.p["operations"], strict=True):
            if op == "/":
                if np.any(np.asarray(value) == 0):
                    raise CircuitError("DIVISION_BY_ZERO", f"Division by zero at t = {t:.9g} s", self.path, "operations")
                total = total / value
            else:
                total = total * value
        return (total,)

    def explain(self, t, x, d, u, y):
        ops = self.p["operations"]
        return "y = 1 " + " ".join(f"{o} u{k + 1}" for k, o in enumerate(ops)), "1 " + " ".join(f"{o} {show(v)}" for o, v in zip(ops, u, strict=True)), f"y = {show(y[0])}"


@register
class Integrator(Block):
    """Limits hold the state at the limit while the input pushes outward. A reset sets the state at an edge of the reset signal."""
    type, title, equation = "integrator", "Integrator", "dx/dt = u, y = x"
    P = {"initial": P(0.0, kind="any"), "lower": P(-np.inf), "upper": P(np.inf),
         "reset": P("none", kind="choice", choices=("none", "rising", "falling", "either")),
         "reset_value": P("", kind="choice", choices=("", "input"), help="input: a further input gives the value after a reset")}

    @classmethod
    def ports(cls, p):
        names = ["in"] + (["reset"] if p["reset"] != "none" else []) + (["value"] if p["reset_value"] == "input" else [])
        return tuple(names), ("out",), {}

    def check(self):
        p = self.p
        self.start = [float(v) for v in np.ravel(p["initial"])]
        self.limited = p["lower"] > -np.inf or p["upper"] < np.inf
        self.resets = p["reset"] != "none"
        if p["lower"] >= p["upper"]:
            self.fail("upper", "the upper limit must be greater than the lower limit")
        if any(not p["lower"] <= v <= p["upper"] for v in self.start):
            self.fail("initial", "the initial value lies outside the limits")
        if p["reset_value"] and not self.resets:
            self.fail("reset_value", "a reset value needs a reset signal")
        self.direct = frozenset()
        if self.limited:
            self.crossings, self.sync = self._crossings, self._sync
        elif self.resets:
            self.crossings, self.sync = self._crossings, self._sync

    def shape(self, widths):
        for port, w in zip(self.inputs[1:], widths[1:], strict=True):
            if w not in (None, 1):
                self.fail(port, f"{port} must be one value, the line carries {w}", "SIGNAL_WIDTH")
        own, given = len(self.start), [w for w in (widths[0],) if w is not None]
        width = max([own, *given])
        if any(w not in (1, width) for w in [own, *given]):
            raise CircuitError("SIGNAL_WIDTH", f"The initial value has {own} values, the input has {given[0]}", self.path, "initial")
        return [width if given or own > 1 else None]

    def setup(self, widths):
        width = max(len(self.start), widths[0])
        self.x0 = tuple(self.start * width if len(self.start) == 1 else self.start)
        if width > 1 and (self.limited or self.resets):
            self.fail("reset" if self.resets else "upper", "limits and resets work on one value; use one integrator per value")
        self.d0 = (0, None)      # (limit in force: -1, 0, 1; last sign of the reset signal)

    def out(self, t, x, d, u):
        return (x[0] if len(x) == 1 else np.array(x),)

    def der(self, t, x, d, u):
        if d[0]:
            return (0.0,)
        return flat(u[0]) if len(x) > 1 and isinstance(u[0], np.ndarray) else [float(u[0])] * len(x)

    def _crossings(self, t, x, d, u):
        out = []
        if self.limited:
            p = self.p
            # At a limit the question is when the input turns back; otherwise when the state arrives.
            out += [u[0], u[0]] if d[0] else [x[0] - p["lower"] if p["lower"] > -np.inf else 1.0, x[0] - p["upper"] if p["upper"] < np.inf else -1.0]
        if self.resets:
            out.append(u[1])
        return out

    def _sync(self, t, x, d, u):
        limit, last = d
        value, p = x[0], self.p
        if self.resets:
            sign = 1 if u[1] > 0 else -1
            edge = {"rising": sign > 0, "falling": sign < 0, "either": True}[p["reset"]]
            if last is not None and sign != last and edge:
                value = float(u[2]) if p["reset_value"] else self.start[0]
                value = min(max(value, p["lower"]), p["upper"])
                limit = 0
            last = sign
        if self.limited:
            if value >= p["upper"] and u[0] > 0:
                limit, value = 1, p["upper"]
            elif value <= p["lower"] and u[0] < 0:
                limit, value = -1, p["lower"]
            else:
                limit = 0
                value = min(max(value, p["lower"]), p["upper"])
        new = (limit, last)
        return None if new == d and value == x[0] else ((value,), new)

    def explain(self, t, x, d, u, y):
        return self.equation, f"u = {show(u[0])}" + (", held at its limit" if d[0] else ""), f"dx/dt = {show(0.0 if d[0] else u[0])}, y = {show(y[0])}"


class Linear(Block):
    """dx/dt = A x + B u, y = C x + D u with a, b, c, d as arrays."""

    def matrices(self, a, b, c, d, x0):
        self.a, self.b, self.c, self.d_ = (np.atleast_2d(np.asarray(m, dtype=float)) for m in (a, b, c, d))
        self.n, self.m, self.q = len(self.a), self.b.shape[1], self.c.shape[0]
        self.start = tuple(float(v) for v in x0)
        self.direct = None if self.d_.any() else frozenset()
        # Plain numbers are faster than small arrays, and most blocks are small.
        self.small = self.m == self.q == 1 and self.n <= 6
        if self.small:
            self.rows = [(r.tolist(), float(bb)) for r, bb in zip(self.a, self.b[:, 0], strict=True)]
            self.cr, self.dr = self.c[0].tolist(), float(self.d_[0, 0])
            if self.n == 1 and not self.sampled:
                (a1,), b1 = self.rows[0]
                c1, d1 = self.cr[0], self.dr
                self.out = (lambda t, x, d, u: (c1 * x[0] + d1 * u[0],)) if d1 else (lambda t, x, d, u: (c1 * x[0],))
                self.der = lambda t, x, d, u: (a1 * x[0] + b1 * u[0],)

    def shape(self, widths):
        if widths[0] not in (None, self.m):
            raise CircuitError("SIGNAL_WIDTH", f"The block needs {self.m} input values, the line has {widths[0]}", self.path, "in")
        return [self.q]

    def setup(self, widths):
        self._states(self.start)

    def _states(self, start):
        self.x0 = start

    def out(self, t, x, d, u):
        if self.small:
            y = sum(c * v for c, v in zip(self.cr, x, strict=True))
            return (y + self.dr * u[0] if self.dr else y,)
        y = self.c @ np.asarray(x) + (self.d_ @ np.atleast_1d(u[0]) if self.direct is None else 0.0)
        return (float(y[0]) if self.q == 1 else y,)

    def _advance(self, x, u):
        if self.small:
            v = u[0]
            return [sum(a * s for a, s in zip(row, x, strict=True)) + b * v for row, b in self.rows]
        return (self.a @ np.asarray(x) + self.b @ np.atleast_1d(u[0])).tolist()

    def der(self, t, x, d, u):
        return self._advance(x, u)

    def explain(self, t, x, d, u, y):
        return "dx/dt = A x + B u, y = C x + D u", f"A = {show(self.a)}, B = {show(self.b)}, C = {show(self.c)}, D = {show(self.d_)}, x = {show(list(x))}, u = {show(u[0])}", \
            f"dx/dt = {show(self._advance(x, u))}, y = {show(y[0])}"


def realise(block, numerator, denominator):
    """Controllable canonical form of b(s) / a(s): x' = A x + B u, y = C x + D u.

    With a scaled to a0 = 1: the first row of A is -a1 .. -an, ones below it, C = b - d a. Ogata, Modern Control Engineering,
    4th ed (2002), section 11-2, printed with the states in reverse order.
    """
    num, den = np.trim_zeros(np.asarray(numerator, dtype=float), "f"), np.trim_zeros(np.asarray(denominator, dtype=float), "f")
    if not den.size:
        block.fail("denominator", "the denominator is zero")
    if num.size > den.size:
        block.fail("numerator", f"the numerator has degree {num.size - 1}, the denominator {den.size - 1}: the block would need future values", "IMPROPER_TRANSFER")
    n = den.size - 1
    num = np.concatenate([np.zeros(n + 1 - num.size), num]) / den[0]
    den = den / den[0]
    a = np.zeros((n, n))
    if n:
        a[0] = -den[1:]
        a[np.arange(1, n), np.arange(n - 1)] = 1.0
    return a, np.eye(n, 1), (num[1:] - num[0] * den[1:]).reshape(1, n), [[num[0]]]


@register
class TransferFunction(Linear):
    type, title = "transfer_function", "Transfer function"
    P = {"numerator": P([1.0], kind="vector", help="Highest power of s first"), "denominator": P([1.0, 1.0], kind="vector")}

    def check(self):
        self.matrices(*realise(self, self.p["numerator"], self.p["denominator"]), [0.0] * (len(np.trim_zeros(self.p["denominator"], "f")) - 1))


class _StateSpace(Linear):
    P = {"a": P(kind="matrix"), "b": P(kind="matrix"), "c": P(kind="matrix"), "d": P([[0.0]], kind="matrix"), "initial": P([], kind="vector")}

    def check(self):
        p = {k: np.atleast_2d(np.asarray(self.p[k], dtype=float)) for k in "abcd"}
        n = len(p["a"])
        if p["a"].shape != (n, n):
            self.fail("a", "A must be square")
        if p["b"].shape[0] != n:
            self.fail("b", f"B needs {n} rows")
        if p["c"].shape[1] != n:
            self.fail("c", f"C needs {n} columns")
        if not p["d"].any():
            p["d"] = np.zeros((p["c"].shape[0], p["b"].shape[1]))
        if p["d"].shape != (p["c"].shape[0], p["b"].shape[1]):
            self.fail("d", f"D needs {p['c'].shape[0]} rows and {p['b'].shape[1]} columns")
        x0 = self.p["initial"] or [0.0] * n
        if len(x0) != n:
            self.fail("initial", f"{n} initial values are needed")
        self.matrices(p["a"], p["b"], p["c"], p["d"], x0)


@register
class StateSpace(_StateSpace):
    type, title = "state_space", "State space"


@register
class Saturation(Block):
    type, title, equation = "saturation", "Saturation", "y = min(max(u, lower), upper)"
    P = {"lower": P(-1.0), "upper": P(1.0)}

    def check(self):
        if self.p["lower"] >= self.p["upper"]:
            self.fail("upper", "the upper limit must be greater than the lower limit")

    def out(self, t, x, d, u):
        v, low, high = u[0], self.p["lower"], self.p["upper"]
        if isinstance(v, np.ndarray):
            return (np.clip(v, low, high),)
        return (low if v < low else high if v > high else v,)

    def crossings(self, t, x, d, u):   # a corner: a step that ends on it keeps its accuracy
        return [w for v in flat(u[0]) for w in (v - self.p["lower"], v - self.p["upper"])]

    def explain(self, t, x, d, u, y):
        return self.equation, f"min(max({show(u[0])}, {show(self.p['lower'])}), {show(self.p['upper'])})", f"y = {show(y[0])}"
