"""Linear time-invariant systems (WP-6.16).

A system is held in state space, x' = A x + B u, y = C x + D u, or x[k+1] = A x[k] + B u[k] with a sample time. Polynomials are a
view of it: roots move a lot when a coefficient moves a little, so calculations stay in state space, and a conversion that loses
accuracy says so in `warnings`. Dead time is kept exact beside the matrices and is never turned into a fraction silently.
"""
from __future__ import annotations

import functools
import inspect
import math
import numbers
from contextvars import ContextVar

import numpy as np
from scipy import linalg

from qe_circuit.errors import CircuitError

# The command window puts its counter here, so that long work inside one command still meets the limits of the window.
BUDGET = ContextVar("budget", default=None)


def tick(order=0):
    """One unit of work; more for large systems."""
    counter = BUDGET.get()
    if counter:
        counter(1 + order // 20)


def fault(message, code="LINEAR_SYSTEM"):
    raise CircuitError(code, message, "system", "$", "design")


# ---- what a function takes ----------------------------------------------------------------------------------------------------


def _number(value, finite=True):
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.item()
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, numbers.Real):
        return None
    value = float(value)
    return value if math.isfinite(value) or not finite else None


def _whole(value):
    value = _number(value)
    return int(value) if value is not None and value == int(value) else None


def _array(value, kind=float):
    if isinstance(value, (str, bytes, dict)) or value is None:
        return None
    out = np.asarray(value)
    if out.dtype.kind not in ("biufc" if kind is complex else "biuf"):      # texts, objects and numbers beyond the range are none of these
        out = np.asarray(value, dtype=kind) if out.dtype == object and all(isinstance(v, numbers.Real) for v in out.ravel()) else None
    return None if out is None or not np.isfinite(out).all() else out.astype(kind)


TAKES = {
    "system": (lambda v: v if isinstance(v, LTI) else None, "a linear system, made with tf, ss or zpk"),
    "path": (lambda v: v if isinstance(v, LTI) else _array(v), "a linear system, a number or a matrix"),
    "number": (_number, "a finite real number"),
    "time": (lambda v: _number(v, False), "a real number"),
    "whole": (_whole, "a whole number"),
    "reals": (_array, "a matrix or list of finite real numbers"),
    "roots": (lambda v: _array(v, complex), "a list of finite numbers"),
    "text": (lambda v: v if isinstance(v, str) else None, "a text"),
}


def takes(**kinds):
    """Checks the values that a function is given before it calculates with them. None is allowed where it is the default.

    What still divides by zero or leaves the range of numbers inside is told as such, and never as an exception of Python."""
    def wrap(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def checked(*args, **named):
            given = signature.bind(*args, **named)
            for name, kind in kinds.items():
                if name not in given.arguments or (given.arguments[name] is None and signature.parameters[name].default is None):
                    continue
                read, text = TAKES[kind]
                try:
                    value = read(given.arguments[name])
                except (ValueError, TypeError, OverflowError):
                    value = None
                if value is None:
                    fault(f"{function.__name__}: {name} must be {text}", "ARGUMENT")
                given.arguments[name] = value
            try:
                return function(*given.args, **given.kwargs)
            except ZeroDivisionError:
                fault(f"{function.__name__} divides by zero with these values", "NOT_COMPUTABLE")
            except (OverflowError, np.linalg.LinAlgError) as exc:
                fault(f"{function.__name__} cannot be computed with these values: {exc}", "NOT_COMPUTABLE")
        return checked
    return wrap


def square(a):
    a = np.atleast_2d(a)
    if a.shape[0] != a.shape[1] or not a.size:
        fault(f"A must be square and not empty; it is {a.shape[0]} x {a.shape[1]}")
    return a


def fitting(m, n, name):
    """A matrix with n rows; a list of n numbers is one column."""
    m = np.asarray(m, dtype=float)
    if not m.size or m.size % n or (m.ndim == 2 and m.shape[0] != n and 1 not in m.shape):
        fault(f"{name} does not fit to {n} states")
    return m if m.ndim == 2 and m.shape[0] == n else m.reshape(n, -1)


class LTI:
    __array_priority__ = 100

    def __init__(self, a, b, c, d, dt=0.0, delay=0.0, *, polynomials=None, warnings=()):
        self.a, self.b, self.c, self.d = (np.atleast_2d(np.asarray(m, dtype=float)) for m in (a, b, c, d))
        n = self.a.shape[0] if self.a.size else 0
        q, m = self.d.shape
        self.a, self.b, self.c = self.a.reshape(n, n) if self.a.size == n * n else self.a, self.b.reshape(n, m) if self.b.size == n * m else self.b, \
            self.c.reshape(q, n) if self.c.size == q * n else self.c
        if self.a.shape != (n, n) or self.b.shape != (n, m) or self.c.shape != (q, n):
            fault(f"Sizes do not fit: A {self.a.shape}, B {self.b.shape}, C {self.c.shape}, D {self.d.shape}")
        if not all(np.isfinite(v).all() for v in (self.a, self.b, self.c, self.d)):
            fault("A matrix holds a value that is not finite")
        if dt < 0 or delay < 0 or not math.isfinite(dt) or not math.isfinite(delay):
            fault("Sample time and dead time must not be negative")
        if dt and delay:
            whole = delay / dt
            if abs(whole - round(whole)) > 1e-9 * max(1, whole):
                fault("The dead time of a sampled system must be a whole number of samples")
        self.dt, self.delay, self.warnings = float(dt), float(delay), tuple(warnings)
        self._polynomials = polynomials

    # ---- sizes and views -------------------------------------------------------------------------------------------------

    @property
    def order(self):
        return len(self.a)

    @property
    def outputs(self):
        return self.d.shape[0]

    @property
    def inputs(self):
        return self.d.shape[1]

    @property
    def siso(self):
        return self.outputs == self.inputs == 1

    def __getitem__(self, key):
        """One path, counted from zero: system[output, input]."""
        i, j = key
        if not (0 <= i < self.outputs and 0 <= j < self.inputs):
            fault(f"There is no path from input {j + 1} to output {i + 1}")
        return LTI(self.a, self.b[:, [j]], self.c[[i]], self.d[[i]][:, [j]], self.dt, self.delay)

    def need_siso(self, what):
        if not self.siso:
            fault(f"{what} needs one input and one output; pick a path first")

    def poles(self):
        if self._polynomials:
            return _sorted(np.roots(self._polynomials[1]))
        return _sorted(np.linalg.eigvals(self.a)) if self.order else np.empty(0, complex)

    def zeros(self):
        """Transmission zeros: the finite eigenvalues of the pencil [[A, B], [C, D]] - s [[I, 0], [0, 0]]."""
        if self._polynomials:
            return _sorted(np.roots(self._polynomials[0]))
        if self.inputs != self.outputs:
            fault("Zeros are computed for as many inputs as outputs")
        n, m = self.order, self.inputs
        if not n:
            return np.empty(0, complex)
        # Balanced first, so that the test for "infinite" does not depend on the units of the states.
        scaled, t = linalg.matrix_balance(self.a, permute=False)
        b, c = np.linalg.solve(t, self.b), self.c @ t
        b, c = b / max(np.abs(b).max(), 1e-300), c / max(np.abs(c).max(), 1e-300)
        k = np.abs(np.linalg.solve(t, self.b)).max() * np.abs(self.c @ t).max()
        left = np.block([[scaled, b], [c, self.d / k if k else self.d]])
        right = np.zeros((n + m, n + m))
        right[:n, :n] = np.eye(n)
        alpha, beta = linalg.eig(left, right, right=False, homogeneous_eigvals=True)
        size = np.hypot(np.abs(alpha), np.abs(beta))
        finite = np.abs(beta) > 1e-10 * np.maximum(size, 1e-300)
        return _sorted(alpha[finite] / beta[finite])

    def polynomials(self):
        """Numerator and denominator, highest power first, denominator starting with 1."""
        self.need_siso("A transfer function")
        if self._polynomials:
            return self._polynomials
        if not self.order:
            return np.array([self.d[0, 0]]), np.array([1.0])
        den = np.real(np.poly(self.a))
        num = np.real(np.poly(self.a - self.b @ self.c)) + (self.d[0, 0] - 1) * den
        scale = np.abs(num).max() if num.any() else 0.0
        num = np.where(np.abs(num) < 1e-13 * scale, 0.0, num)
        return _trim(num), den

    def conversion_error(self):
        """Largest relative difference between both views on a few frequencies: what the polynomials have lost."""
        num, den = self.polynomials()
        p = self.poles()
        size = np.abs(p[np.abs(p) > 0])
        w = np.geomspace(size.min() / 10, size.max() * 10, 40) if size.size else np.array([1.0])
        s = np.exp(1j * w * self.dt) if self.dt else 1j * w
        exact = np.array([self._at(v)[0, 0] for v in s])
        with np.errstate(all="ignore"):
            view = np.polyval(num, s) / np.polyval(den, s)
        good = np.isfinite(exact) & (np.abs(exact) > 0)
        return float(np.max(np.abs(view[good] - exact[good]) / np.abs(exact[good]))) if good.any() else 0.0

    def _at(self, s):
        """C (s I - A)^-1 B + D without the dead time."""
        tick(self.order)
        if self._polynomials:
            den = np.polyval(self._polynomials[1], s)
            return np.array([[np.polyval(self._polynomials[0], s) / den if den else complex(np.inf)]])
        if not self.order:
            return self.d.astype(complex)
        try:
            return self.c @ np.linalg.solve(s * np.eye(self.order) - self.a, self.b.astype(complex)) + self.d
        except np.linalg.LinAlgError:
            return np.full(self.d.shape, complex(np.inf))

    def at(self, s):
        """The transfer matrix at one complex value of s, or of z for a sampled system."""
        s = complex(s)
        g = self._at(s)
        if self.delay:
            g = g * (s ** (-round(self.delay / self.dt)) if self.dt else np.exp(-s * self.delay))
        return g

    def dc_gain(self):
        """Final value of a unit step where the system settles; infinite with an integrator."""
        point = 1.0 if self.dt else 0.0
        with np.errstate(all="ignore"):
            g = np.real(self._at(complex(point)))
        if self.order and np.min(np.abs(self.poles() - point)) < 1e-12:
            g = np.where(np.abs(g) > 1e-9, np.sign(np.real(self._at(complex(point + 1e-6)))) * np.inf, g)
        return float(g[0, 0]) if self.siso else g

    def stable(self):
        """True when every pole is inside the region of stability, with a margin of rounding."""
        p = self.poles()
        if not p.size:
            return True
        return bool(np.all(np.abs(p) < 1 - 1e-12) if self.dt else np.all(p.real < -1e-12 * max(1.0, np.abs(p).max())))

    # ---- arithmetic --------------------------------------------------------------------------------------------------------

    def __mul__(self, other):
        """self * other: the signal passes `other` first."""
        return series(_system(other, self), self)

    def __rmul__(self, other):
        return series(self, _system(other, self))

    def __add__(self, other):
        return parallel(self, _system(other, self))

    __radd__ = __add__

    def __neg__(self):
        return LTI(self.a, self.b, -self.c, -self.d, self.dt, self.delay, polynomials=self._polynomials and (-self._polynomials[0], self._polynomials[1]))

    def __sub__(self, other):
        return self + (-_system(other, self))

    def __rsub__(self, other):
        return _system(other, self) + (-self)

    def __truediv__(self, other):
        return self * _system(other, self).inverse()

    def __rtruediv__(self, other):
        return _system(other, self) * self.inverse()

    def __pow__(self, k):
        if k != int(k) or self.inputs != self.outputs:
            fault("A power needs a whole exponent and as many inputs as outputs")
        base, out = self if k >= 0 else self.inverse(), _system(1.0, self)
        for _ in range(abs(int(k))):
            out = out * base
        return out

    def inverse(self):
        if self.delay:
            fault("A dead time has no inverse: it would need future values", "NO_INVERSE")
        if self._polynomials:
            num, den = self._polynomials
            if len(num) == len(den):
                return tf(den, num, self.dt)
            return _Improper(den, num, self.dt)
        if self.inputs != self.outputs or np.linalg.cond(self.d) > 1e12:
            fault("The inverse would need future values: D is singular", "NO_INVERSE")
        di = np.linalg.inv(self.d)
        return LTI(self.a - self.b @ di @ self.c, self.b @ di, -di @ self.c, di, self.dt)

    def minimal(self, tolerance=1e-8):
        """Without the states that no input reaches or no output shows. For one input and output, equal poles and zeros cancel."""
        if self._polynomials:
            num, den = self._polynomials
            z, p = list(np.roots(num)), list(np.roots(den))
            for root in list(z):
                near = min(p, key=lambda q: abs(q - root), default=None)
                if near is not None and abs(near - root) <= tolerance ** 0.5 * max(1.0, abs(root)):
                    z.remove(root)
                    p.remove(near)
            if len(p) == len(den) - 1:
                return self
            return tf(np.real(np.poly(z)) * num[0], np.real(np.poly(p)) * den[0], self.dt, self.delay)
        a, b, c = _reachable(self.a, self.b, self.c, tolerance)
        a, c, b = _reachable(a.T, c.T, b.T, tolerance)
        return LTI(a.T, b.T, c.T, self.d, self.dt, self.delay)

    def __repr__(self):
        return describe(self)


class _Improper(LTI):
    """More zeros than poles, such as s or 1 / G: a step on the way to a system. It has polynomials and no state space."""

    def __init__(self, num, den, dt=0.0, delay=0.0):
        num, den = _trim(num), _trim(den)
        if not den.any():
            fault("The denominator is zero")
        self.dt, self.delay, self.warnings, self._polynomials = float(dt), float(delay), (), (num / den[0], den / den[0])

    order = property(lambda self: len(self._polynomials[1]) - 1)
    inputs = outputs = property(lambda self: 1)

    @property
    def a(self):
        num, den = self._polynomials
        fault(f"The numerator has degree {len(num) - 1}, the denominator {len(den) - 1}: the system would need future values", "IMPROPER_TRANSFER")

    b = c = d = a

    def __neg__(self):
        return _Improper(-self._polynomials[0], self._polynomials[1], self.dt, self.delay)


def _rational(num, den, dt=0.0, delay=0.0):
    return (_Improper if len(_trim(num)) > len(_trim(den)) else tf)(num, den, dt, delay)


def _reachable(a, b, c, tolerance):
    n = len(a)
    if not n:
        return a, b, c
    basis, block = np.zeros((n, 0)), b
    size = max(np.linalg.norm(b), 1e-300)
    while basis.shape[1] < n:
        rest = block - basis @ (basis.T @ block)
        rest = rest - basis @ (basis.T @ rest)
        u, s, _ = np.linalg.svd(rest, full_matrices=False)
        new = u[:, s > tolerance * size]
        if not new.shape[1]:
            break
        basis = np.hstack([basis, new])[:, :n]
        block = a @ new
        size = max(np.linalg.norm(block), 1e-300)
    return basis.T @ a @ basis, basis.T @ b, c @ basis


def _sorted(values):
    values = np.asarray(values, dtype=complex)
    return values[np.lexsort((np.round(values.imag, 9), np.round(values.real, 9)))]


def _trim(p):
    p = np.trim_zeros(np.atleast_1d(np.asarray(p, dtype=float)).ravel(), "f")
    return p if p.size else np.array([0.0])


def _system(value, like):
    if isinstance(value, LTI):
        return value
    d = np.atleast_2d(np.asarray(value, dtype=float))
    if d.shape == (1, 1) and like.inputs == like.outputs:
        d = d[0, 0] * np.eye(like.inputs)
    k = d.shape
    return LTI(np.zeros((0, 0)), np.zeros((0, k[1])), np.zeros((k[0], 0)), d, like.dt, polynomials=(np.array([d[0, 0]]), np.array([1.0])) if k == (1, 1) else None)


def _same_time(p, q):
    if p.dt == q.dt:
        return p.dt
    for one, other in ((p, q), (q, p)):
        if not isinstance(one, _Improper) and one.siso and not one.order and not one.dt:      # a plain gain has no time
            return other.dt
    fault(f"The sample times differ: {p.dt:g} s and {q.dt:g} s. Convert one system first.", "SAMPLE_TIMES")


# ---- making systems ------------------------------------------------------------------------------------------------------------


@takes(a="reals", b="reals", c="reals", d="reals", dt="number", delay="number")
def ss(a, b, c, d=0.0, dt=0.0, delay=0.0):
    b, c = np.atleast_2d(np.asarray(b, dtype=float)), np.atleast_2d(np.asarray(c, dtype=float))
    n = np.atleast_2d(a).shape[0]
    if b.shape[0] != n and b.size == n:
        b = b.reshape(n, 1)
    if np.ndim(d) == 0:
        d = np.full((c.shape[0], b.shape[1]), float(d)) if d == 0 or (c.shape[0], b.shape[1]) == (1, 1) else fault("D needs one value per path")
    return LTI(a, b, c, d, dt, delay)


@takes(num="reals", den="reals", dt="number", delay="number")
def tf(num, den, dt=0.0, delay=0.0):
    num, den = _trim(num), _trim(den)
    if not den.any():
        fault("The denominator is zero")
    if len(num) > len(den):
        fault(f"The numerator has degree {len(num) - 1}, the denominator {len(den) - 1}: the system would need future values", "IMPROPER_TRANSFER")
    num, den = num / den[0], den / den[0]
    n = len(den) - 1
    full = np.concatenate([np.zeros(n + 1 - len(num)), num])
    a = np.zeros((n, n))
    if n:
        a[0], a[np.arange(1, n), np.arange(n - 1)] = -den[1:], 1.0
    return LTI(a, np.eye(n, 1), (full[1:] - full[0] * den[1:]).reshape(1, n), [[full[0]]], dt, delay, polynomials=(num, den))


@takes(zeros="roots", poles="roots", gain="number", dt="number", delay="number")
def zpk(zeros, poles, gain, dt=0.0, delay=0.0):
    for name, roots in (("zeros", zeros), ("poles", poles)):
        r = np.atleast_1d(np.asarray(roots, dtype=complex)).ravel()
        if r.size and abs(np.poly(r).imag).max() > 1e-9 * max(1.0, abs(np.poly(r)).max()):
            fault(f"Complex {name} must come in pairs a + jb and a - jb")
    z, p = (np.atleast_1d(np.asarray(r, dtype=complex)).ravel() for r in (zeros, poles))
    return tf(gain * np.real(np.poly(z)) if z.size else [gain], np.real(np.poly(p)) if p.size else [1.0], dt, delay)


# ---- joining systems -------------------------------------------------------------------------------------------------------------


@takes(first="system", second="system")
def series(first, second):
    """second(first(u))"""
    dt = _same_time(first, second)
    if first.outputs != second.inputs:
        fault(f"The first system has {first.outputs} outputs, the second {second.inputs} inputs")
    delay = first.delay + second.delay
    if first._polynomials and second._polynomials:
        num, den = np.polymul(first._polynomials[0], second._polynomials[0]), np.polymul(first._polynomials[1], second._polynomials[1])
        return _rational(num, den, dt, delay)
    n1, n2 = first.order, second.order
    return LTI(np.block([[first.a, np.zeros((n1, n2))], [second.b @ first.c, second.a]]), np.vstack([first.b, second.b @ first.d]),
               np.hstack([second.d @ first.c, second.c]), second.d @ first.d, dt, delay)


@takes(p="system", q="system")
def parallel(p, q):
    dt = _same_time(p, q)
    if (p.outputs, p.inputs) != (q.outputs, q.inputs):
        fault("Only systems with the same number of inputs and outputs can be added")
    if p.delay != q.delay:
        fault("Systems with different dead times cannot be added exactly; use pade or simulate the model", "DEAD_TIME")
    if p._polynomials and q._polynomials:
        (a, b), (c, d) = p._polynomials, q._polynomials
        if np.array_equal(b, d):
            return _rational(np.polyadd(a, c), b, dt, p.delay)
        return _rational(np.polyadd(np.polymul(a, d), np.polymul(c, b)), np.polymul(b, d), dt, p.delay)
    return LTI(linalg.block_diag(p.a, q.a) if p.order and q.order else p.a if p.order else q.a, np.vstack([p.b, q.b]), np.hstack([p.c, q.c]), p.d + q.d, dt, p.delay)


@takes(forward="system", back="path", sign="number")
def feedback(forward, back=1.0, sign=-1):
    """forward / (1 - sign * forward * back)"""
    back = _system(back, forward)
    dt = _same_time(forward, back)
    if (forward.outputs, forward.inputs) != (back.inputs, back.outputs):
        fault("The sizes of the two paths of the loop do not fit")
    if forward.delay or back.delay:
        fault("A closed loop with dead time has no finite number of states. Read it from the open loop with margins, use pade, or simulate the model.", "DEAD_TIME")
    if forward._polynomials and back._polynomials:
        (a, b), (c, d) = forward._polynomials, back._polynomials
        den = np.polyadd(np.polymul(b, d), -sign * np.polymul(a, c))
        if not _trim(den).any() or len(_trim(den)) < len(np.polymul(b, d)):
            fault("The loop has no solution or infinitely many: 1 - sign * D1 * D2 = 0", "ALGEBRAIC_LOOP_NONE")
        return _rational(np.polymul(a, d), den, dt)
    m = np.eye(forward.outputs) - sign * forward.d @ back.d
    if np.linalg.cond(m) > 1e12:
        fault("The loop has no solution or infinitely many: I - sign * D1 * D2 is singular", "ALGEBRAIC_LOOP_NONE")
    f = np.linalg.inv(m)                                    # y = f (C1 x1 + D1 u + sign D1 C2 x2)
    yx = np.hstack([f @ forward.c, sign * f @ forward.d @ back.c])
    yu = f @ forward.d
    ux = sign * (np.hstack([np.zeros((back.outputs, forward.order)), back.c]) + back.d @ yx)      # input of the forward path
    uu = np.eye(forward.inputs) + sign * back.d @ yu
    a = np.vstack([np.hstack([forward.a, np.zeros((forward.order, back.order))]) + forward.b @ ux, np.hstack([np.zeros((back.order, forward.order)), back.a]) + back.b @ yx])
    return LTI(a, np.vstack([forward.b @ uu, back.b @ yu]), yx, yu, dt)


# ---- continuous and sampled --------------------------------------------------------------------------------------------------------


@takes(system="system", dt="number", method="text")
def c2d(system, dt, method="zoh"):
    """zoh: exact for an input that is held between samples. tustin: s = (2 / T) (z - 1) / (z + 1), the trapezoidal rule."""
    if system.dt:
        fault("The system is sampled already")
    if not dt > 0:
        fault("The sample time must be greater than 0")
    n, m = system.order, system.inputs
    if method == "zoh":
        e = linalg.expm(np.block([[system.a, system.b], [np.zeros((m, n + m))]]) * dt)
        out = LTI(e[:n, :n], e[:n, n:], system.c, system.d, dt, system.delay)
    elif method == "tustin":
        w = np.eye(n) - system.a * dt / 2
        if n and np.linalg.cond(w) > 1e12:
            fault("Tustin's rule fails: 2 / T is a pole of the system")
        inv = np.linalg.inv(w) if n else w
        out = LTI(inv @ (np.eye(n) + system.a * dt / 2), inv @ system.b * dt, system.c @ inv, system.d + system.c @ inv @ system.b * dt / 2, dt, system.delay)
    else:
        fault(f"Unknown method {method!r}; use zoh or tustin")
    return tf(*out.polynomials(), dt, out.delay) if system._polynomials else out


@takes(system="system", method="text")
def d2c(system, method="zoh"):
    if not system.dt:
        fault("The system is continuous already")
    n, m, dt = system.order, system.inputs, system.dt
    if method == "zoh":
        p = system.poles()
        if p.size and np.any((p.real <= 0) & (np.abs(p.imag) < 1e-12)):
            fault("A pole on the negative real axis or at zero has no continuous counterpart", "NO_COUNTERPART")
        e = linalg.logm(np.block([[system.a, system.b], [np.zeros((m, n)), np.eye(m)]])) / dt
        out = LTI(np.real(e[:n, :n]), np.real(e[:n, n:]), system.c, system.d, 0.0, system.delay)
    elif method == "tustin":
        w = np.eye(n) + system.a
        if n and np.linalg.cond(w) > 1e12:
            fault("A pole at z = -1 has no continuous counterpart", "NO_COUNTERPART")
        inv = np.linalg.inv(w) if n else w
        out = LTI(2 / dt * inv @ (system.a - np.eye(n)), 2 / dt * inv @ system.b, 2 * system.c @ inv, system.d - system.c @ inv @ system.b, 0.0, system.delay)
    else:
        fault(f"Unknown method {method!r}; use zoh or tustin")
    return tf(*out.polynomials(), 0.0, out.delay) if system._polynomials else out


@takes(delay="number", order="whole")
def pade(delay, order=3):
    """A rational system close to a dead time: right in size at every frequency, right in phase up to about order / delay.

    Coefficients (2n - k)! / (k! (n - k)!) of (sT)^k, with alternating signs in the numerator; the tests compare the first
    2n + 1 terms of the series with exp(-x) exactly.
    """
    if delay == 0:
        return tf([1.0], [1.0])
    if order < 1 or order > 10:
        fault("The order of the approximation must be 1 to 10")
    f = math.factorial
    c = [f(2 * order - k) // (f(k) * f(order - k)) * delay ** k for k in range(order, -1, -1)]
    return tf([v * (-1) ** (order - i) for i, v in enumerate(c)], c)


@takes(system="system", digits="whole")
def describe(system, digits=5):
    """The system as text."""
    if not 1 <= digits <= 17:
        fault("A number is shown with 1 to 17 digits", "ARGUMENT")
    def poly(p, v):
        parts = []
        for k, c in enumerate(p):
            power = len(p) - 1 - k
            if c == 0 and len(p) > 1:
                continue
            size = f"{abs(c):.{digits}g}"
            body = ("" if size == "1" and power else size) + (f" {v}^{power}" if power > 1 else f" {v}" if power else "")
            parts.append(("- " if c < 0 else "+ " if parts else "") + body.strip())
        return " ".join(parts) or "0"
    tail = (f", sample time {system.dt:g} s" if system.dt else "") + (f", dead time {system.delay:g} s" if system.delay else "")
    if system.siso and system._polynomials:
        n, d = (poly(p, "z" if system.dt else "s") for p in system._polynomials)
        return f"({n}) / ({d}){tail}"
    return f"state space, {system.order} states, {system.inputs} inputs, {system.outputs} outputs{tail}\n" + "\n".join(f"{k.upper()} = {np.array2string(getattr(system, k), precision=digits)}" for k in "abcd")
