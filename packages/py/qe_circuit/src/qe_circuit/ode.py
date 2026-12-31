"""One-step methods for x' = f(t, x). A step is a proposal: it returns new values and an error estimate and stores nothing."""
from __future__ import annotations

import math
from fractions import Fraction as F

import numpy as np

# Dormand and Prince (1980), a pair of orders 5 and 4 with seven stages, the last of which is the first of the next step.
# tests/test_ode.py proves the 17 conditions of order 5 and the 8 of order 4 with exact fractions, so no digit rests on the citation.
DP_A = ((), (F(1, 5),), (F(3, 40), F(9, 40)), (F(44, 45), F(-56, 15), F(32, 9)),
        (F(19372, 6561), F(-25360, 2187), F(64448, 6561), F(-212, 729)),
        (F(9017, 3168), F(-355, 33), F(46732, 5247), F(49, 176), F(-5103, 18656)),
        (F(35, 384), F(0), F(500, 1113), F(125, 192), F(-2187, 6784), F(11, 84)))
DP_B = (*DP_A[6], F(0))
DP_B4 = (F(5179, 57600), F(0), F(7571, 16695), F(393, 640), F(-92097, 339200), F(187, 2100), F(1, 40))
DP_C = tuple(sum(row, F(0)) for row in DP_A)
_A = [np.array([float(a) for a in row]) for row in DP_A]
_C = [float(c) for c in DP_C]
_E = np.array([float(b - c) for b, c in zip(DP_B, DP_B4, strict=True)])


def euler(f, t, x, k1, h):
    return x + h * k1, None


def heun(f, t, x, k1, h):
    return x + h / 2 * (k1 + f(t + h, x + h * k1)), None


def rk4(f, t, x, k1, h):
    k2 = f(t + h / 2, x + h / 2 * k1)
    k3 = f(t + h / 2, x + h / 2 * k2)
    return x + h / 6 * (k1 + 2 * k2 + 2 * k3 + f(t + h, x + h * k3)), None


def rk45(f, t, x, k1, h):
    k = np.empty((7, x.size))
    k[0] = k1
    for i in range(1, 7):
        k[i] = f(t + _C[i] * h, x + h * (_A[i] @ k[:i]))
    return x + h * (_A[6] @ k[:6]), h * (_E @ k)


def jacobian(f, t, x, fx):
    """Forward differences, one evaluation per state."""
    n = x.size
    out = np.empty((n, n))
    for j in range(n):
        step = math.sqrt(np.finfo(float).eps) * max(abs(x[j]), 1e-6)
        moved = x.copy()
        moved[j] += step
        out[:, j] = (f(t, moved) - fx) / (moved[j] - x[j])
    return out


D = 1 / (2 + math.sqrt(2))
E32 = 6 + math.sqrt(2)


def rosenbrock23(f, t, x, k1, h):
    """Linearly implicit, L-stable, order 2 with an error estimate of order 3: for stiff models.

    Shampine and Reichelt, The MATLAB ODE Suite, SIAM J. Sci. Comput. 18 (1997) 1-22. D and E32 are the constants that give the
    order and the damping; tests/test_ode.py checks both properties, not the citation.
    """
    j = jacobian(f, t, x, k1)
    dt = h * 1e-6
    slope = (f(t + dt, x) - k1) / dt
    w = np.eye(x.size) - h * D * j
    s1 = np.linalg.solve(w, k1 + h * D * slope)
    f1 = f(t + h / 2, x + h / 2 * s1)
    s2 = np.linalg.solve(w, f1 - s1) + s1
    new = x + h * s2
    f2 = f(t + h, new)
    s3 = np.linalg.solve(w, f2 - E32 * (s2 - f1) - 2 * (s1 - k1) + h * D * slope)
    return new, h / 6 * (s1 - 2 * s2 + s3)


METHODS = {"euler": euler, "heun": heun, "rk4": rk4, "rk45": rk45, "rosenbrock23": rosenbrock23}
ERROR_ORDER = {"rk45": 5, "rosenbrock23": 3}    # the estimate falls with this power of the step
