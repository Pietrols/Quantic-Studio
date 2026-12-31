"""The methods are checked by what they must satisfy: order conditions in exact fractions, measured order, and damping."""
from fractions import Fraction as F
from functools import lru_cache

import numpy as np
import pytest
from qe_circuit.ode import DP_A, DP_B, DP_B4, METHODS


@lru_cache
def trees(order):
    """Rooted trees with `order` nodes as sorted tuples of subtrees."""
    if order == 1:
        return [()]
    found = set()

    def grow(left, largest, parts):
        if left == 0:
            found.add(tuple(sorted(parts)))
        for size in range(1, min(left, largest) + 1):
            for t in trees(size):
                grow(left - size, size, (*parts, t))
    grow(order - 1, order - 1, ())
    return sorted(found)


def nodes(t):
    return 1 + sum(map(nodes, t))


def density(t):
    out = nodes(t)
    for s in t:
        out *= density(s)
    return out


def weights(t):
    """Elementary weight of each stage."""
    n = len(DP_A)
    out = [F(1)] * n
    for s in t:
        inner = weights(s)
        out = [o * sum((a * w for a, w in zip(DP_A[i], inner)), F(0)) for i, o in enumerate(out)]
    return out


def test_dormand_prince_meets_every_order_condition_exactly():
    assert [len(trees(k)) for k in range(1, 6)] == [1, 1, 2, 4, 9]
    for b, order in ((DP_B, 5), (DP_B4, 4)):
        for k in range(1, order + 1):
            for t in trees(k):
                assert sum(x * w for x, w in zip(b, weights(t), strict=True)) == F(1, density(t))
    assert any(sum(x * w for x, w in zip(DP_B4, weights(t), strict=True)) != F(1, density(t)) for t in trees(5))


@pytest.mark.parametrize("name, order", [("euler", 1), ("heun", 2), ("rk4", 4), ("rk45", 5), ("rosenbrock23", 2)])
def test_the_error_falls_with_the_order_of_the_method(name, order):
    def f(t, x):   # x' = -2 t x^2 with x(0) = 1 has the solution 1 / (1 + t^2)
        return -2 * t * x * x
    errors = []
    for n in (20, 40, 80):
        t, x, h = 0.0, np.array([1.0]), 1 / n
        for k in range(n):
            x = METHODS[name](f, t, x, f(t, x), h)[0]
            t = (k + 1) / n
        errors.append(abs(x[0] - 0.5))
    assert np.log2(errors[1] / errors[2]) == pytest.approx(order, abs=0.25)


def test_the_stiff_method_damps_what_it_cannot_follow():
    f = lambda t, x: -1e8 * (x - np.cos(t))  # noqa: E731
    x = METHODS["rosenbrock23"](f, 0.0, np.array([2.0]), f(0.0, np.array([2.0])), 0.01)[0]
    assert abs(x[0] - np.cos(0.01)) < 0.02
    assert abs(METHODS["rk4"](f, 0.0, np.array([2.0]), f(0.0, np.array([2.0])), 0.01)[0][0]) > 1e6
