"""Primal-dual interior point method.

    minimise f(x)   with g(x) = 0,  h(x) + z = 0,  z > 0

The barrier -t sum(ln z) keeps z positive; its optimum has mu z = t. Newton's method solves the optimality conditions while t
falls to zero. Eliminating dz and dmu leaves

    [ W + Jh' (mu/z) Jh   Jg' ] [ dx      ]     [ f' + Jg' lam + Jh' (mu + (mu h + t) / z)  ]
    [ Jg                  0   ] [ dlam    ] = - [ g                                         ]

    dz = -h - z - Jh dx            dmu = -mu + (t - mu dz) / z

Steps are cut so that z and mu stay positive. A result is accepted only when feasibility, stationarity and mu z are all small.
"""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import block_array
from scipy.sparse.linalg import splu

KEEP = 0.99995  # part of the way to the boundary
CENTRE = 0.1  # wanted fall of mu z per step


@dataclass
class Optimum:
    converged: bool
    x: np.ndarray
    equal: np.ndarray  # multipliers of g
    unequal: np.ndarray  # multipliers of h
    iterations: int
    residuals: dict


def minimise(problem, x, tolerance=1e-8, limit=150, progress=None):
    f0 = problem.objective(x)[0]
    g, jg = problem.equalities(x)
    h, jh = problem.inequalities(x)
    z = np.maximum(-h, 0.1)
    mu, lam = np.ones(len(h)), np.zeros(len(g))
    residuals = {}
    for step in range(limit + 1):
        value, slope = problem.objective(x)
        gap = float(z @ mu)
        stationary = slope + jg.T @ lam + jh.T @ mu
        size = 1 + max(np.max(np.abs(lam), initial=0), np.max(mu, initial=0))
        residuals = {"feasibility": float(max(np.max(np.abs(g), initial=0), np.max(h, initial=0))), "stationarity": float(np.max(np.abs(stationary)) / size),
                     "gap": gap / (1 + abs(value)), "change": abs(value - f0) / (1 + abs(value))}
        if progress:
            progress(step, 0, f"feasibility {residuals['feasibility']:.1e}, optimality {residuals['stationarity']:.1e}")
        if step and residuals["feasibility"] < tolerance and residuals["stationarity"] < tolerance and residuals["gap"] < tolerance:
            return Optimum(True, x, lam, mu, step, residuals)
        if step == limit or not np.isfinite(value) or np.max(np.abs(x)) > 1e6:
            break
        f0, t = value, CENTRE * gap / max(len(h), 1)
        weighted = jh.T.multiply(mu / z).tocsr()
        w = problem.hessian(lam, mu) + weighted @ jh
        right = -np.r_[stationary + jh.T @ ((mu * h + t) / z), g]
        try:
            move = splu(block_array([[w, jg.T], [jg, None]]).tocsc()).solve(right)
        except RuntimeError:  # singular: the limits or the network leave no unique direction
            break
        dx, dlam = move[:len(x)], move[len(x):]
        dz = -h - z - jh @ dx
        dmu = -mu + (t - mu * dz) / z
        a, b = (min(1.0, KEEP * np.min(-v[d < 0] / d[d < 0], initial=np.inf)) for v, d in ((z, dz), (mu, dmu)))
        x, z, lam, mu = x + a * dx, z + a * dz, lam + b * dlam, mu + b * dmu
        g, jg = problem.equalities(x)
        h, jh = problem.inequalities(x)
    return Optimum(False, x, lam, mu, step, residuals)
