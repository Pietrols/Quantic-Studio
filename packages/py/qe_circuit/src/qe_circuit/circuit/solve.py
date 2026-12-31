"""Solving the equations at one instant: Newton iteration and the ways to a first operating point.

    J dz = -F,  F = G z + i(z) + s,  J = G + di/dz

When the search from zero fails, a helping conductance from every node to ground makes the circuit easy and is then taken away in
steps ("gmin stepping"). When that fails too, all sources grow from zero together ("source stepping"). Najm, pp. 186-190.
"""
from __future__ import annotations

import warnings

import numpy as np
from scipy import linalg, sparse
from scipy.sparse.linalg import splu

from qe_circuit.errors import CircuitError

TURNS = 100
SPARSE = 250          # from this size on, a sparse factorisation is faster
V_TOL, I_TOL, REL_TOL = 1e-9, 1e-12, 1e-9       # numerical settings of the search, far below any use of the values


class Factor:
    """LU factors of the equations without ground."""

    def __init__(self, a):
        self.sparse = len(a) > SPARSE
        # Rows of volts and rows of amperes differ by many powers of ten: each is divided by its largest entry.
        scale = np.abs(a).max(axis=1) if len(a) else np.ones(0)
        if not np.isfinite(a).all() or (scale == 0).any():
            raise np.linalg.LinAlgError("singular")
        self.scale = 1 / scale
        a = a * self.scale[:, None]
        if self.sparse:
            try:
                self.lu = splu(sparse.csc_matrix(a))
            except RuntimeError as exc:
                raise np.linalg.LinAlgError("singular") from exc
            pivots = np.abs(self.lu.U.diagonal())
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", linalg.LinAlgWarning)
                self.lu = linalg.lu_factor(a, check_finite=False)
            pivots = np.abs(np.diagonal(self.lu[0]))
        self.weak = bool(len(a)) and pivots.min() < 1e-14 * pivots.max()

    def solve(self, b):
        b = b * self.scale if b.ndim == 1 else b * self.scale[:, None]
        return self.lu.solve(b) if self.sparse else linalg.lu_solve(self.lu, b, check_finite=False)

    def solve_transposed(self, b):
        x = self.lu.solve(b, trans="T") if self.sparse else linalg.lu_solve(self.lu, b, trans=1, check_finite=False)
        return x * self.scale


def truly_singular(a):
    """The cheap look at the pivots can be wrong in both directions; this one decides."""
    scale = np.abs(a).max(axis=1, keepdims=True)
    if (scale == 0).any():
        return True
    s = np.linalg.svd(a / scale, compute_uv=False)
    return s[-1] < 1e-15 * len(a) * s[0]


def factor(system, a):
    wild = ~np.isfinite(a).all(axis=1)
    if wild.any():
        k = int(np.argmax(wild))
        raise CircuitError("NOT_FINITE", f"The values at {system.name(k)} are too large to compute with", system.unknowns[k][1], "terminals", "nodes")
    try:
        lu = Factor(a)
    except np.linalg.LinAlgError:
        raise system.explain_singular(a) from None
    if lu.weak and truly_singular(a):
        raise system.explain_singular(a)
    return lu


class NotFound(Exception):
    def __init__(self, z, worst):
        super().__init__("no solution found")
        self.z, self.worst = z, worst


def newton(system, z, linear, constant, *, load_scale=1.0, charge=0.0, gmin=0.0, shunt=0.0, used=None, turns=TURNS, given=None):
    """Solves linear z + i(z) + charge q(z) + constant = 0. Returns (z, used, i, q, Gx, Cx, turns, LU).

    `given` is {row: value}: these unknowns are not solved for, their equation becomes z = value.
    """
    n = system.size
    a0 = linear[:n, :n]
    if shunt:
        a0 = a0 + np.diag(np.concatenate([np.full(system.voltages, shunt), np.zeros(n - system.voltages)]))
    b0 = constant[:n]
    held = np.array(sorted(given), dtype=int) if given else None
    if given:
        want = np.array([given[k] for k in held])
        a0, b0 = a0.copy(), b0.copy()
        a0[held], b0[held] = 0.0, -want
        a0[held, held] = 1.0
    if system.linear:
        lu = factor(system, a0)
        x = lu.solve(-b0)
        x += lu.solve(-(a0 @ x + b0))
        zero = np.zeros(n + 1)
        return np.append(x, 0.0), None, zero, zero, None, None, 1, lu
    z = z.copy()
    size = np.full(n, I_TOL)
    size[: system.voltages] = V_TOL
    worst = 0

    def rest(z, i, q):
        """What is left of every equation."""
        f = a0 @ z[:n] + i[:n] + b0
        if charge:
            f += charge * q[:n]
        if given:
            f[held] = z[held] - want
        return f
    i, q, gx, cx, used, limited = system.load(z, used, gmin)
    f = rest(z, i, q)
    for turn in range(1, turns + 1):
        a = a0 + gx[:n, :n]        # always a new array
        if charge:
            a = a + charge * cx[:n, :n]
        if given:
            a[held] = 0.0
            a[held, held] = 1.0
        if not np.isfinite(f).all():
            raise NotFound(z, int(np.argmax(~np.isfinite(f))))
        try:
            lu = Factor(a)
        except np.linalg.LinAlgError:
            raise NotFound(z, 0) from None
        dz = lu.solve(-f)
        if not np.isfinite(dz).all():
            raise NotFound(z, 0)
        # Far from the solution the tangent of an amplifier can point thousands of volts away.
        far = np.abs(dz[: system.voltages]).max(initial=0.0)
        room = 50.0 + 2 * np.abs(z[: system.voltages]).max(initial=0.0)
        damp = min(1.0, room / far) if far and system.steep else 1.0
        if turn > 25 and turn % 5 == 0:
            damp *= 0.4            # breaks a search that jumps between two places
        z[:n] += damp * dz
        if turn == (9 if system.steep else 3) and not limited:
            # Nearly there but not closer: the last changes may be rounding only. This is how far rounding alone can move the answer.
            lost = 4 * np.finfo(float).eps * (np.abs(a0) @ np.abs(z[:n]) + np.abs(b0) + abs(charge) * np.abs(q[:n]))
            size = size + 2 * np.max([np.abs(lu.solve(lost * signs)) for signs in np.random.default_rng(1).choice([-1.0, 1.0], (6, n))], axis=0)
        near = size + REL_TOL * np.abs(z[:n])
        close = not limited and damp == 1.0 and bool((np.abs(dz) <= near).all())
        i, q, gx, cx, used, limited = system.load(z, used, gmin)
        f = rest(z, i, q)
        if not limited and damp == 1.0:
            # With the slopes at hand one more solution is cheap. Where it moves next to nothing, new slopes would not either.
            if close or (np.abs(lu.solve(-f)) <= 1e-3 * near).all():
                return z, used, i, q, gx, cx, turn, lu
        worst = int(np.argmax(np.abs(dz) / near))
    raise NotFound(z, worst)


def operating_point(system, *, t=0.0, after=True, z=None, used=None, extra=None, given=None):
    """Voltages and currents at rest: coils are wires, capacitors are open. Returns (z, used, how)."""
    n = system.size
    system.time = t
    zero = system.first_guess()
    source = system.driven(t, after) + (extra if extra is not None else 0.0)
    if system.linear:
        return newton(system, zero, system.G, source, given=given)[0], None, "direct"
    if z is not None:
        try:
            z, used, *_ = newton(system, z, system.G, source, used=used, turns=50, given=given)
            return _sound(system, z, used, "from the point before", given)
        except NotFound:
            pass
    try:
        z, used, *_ = newton(system, zero, system.G, source, given=given)
        return _sound(system, z, used, "direct", given)
    except NotFound:
        pass
    found = _shrinking_shunt(system, source, given) or _growing_sources(system, source, given)
    if isinstance(found, tuple):
        return _sound(system, *found, given)
    k = getattr(found, "worst", 0)
    raise CircuitError("NO_OPERATING_POINT", f"No operating point was found. The search moved most at {system.name(k)}. Look there for a wrong value, a part the wrong way round, "
                       "or a circuit without a point of rest.", system.unknowns[k][1], "terminals", "nodes")


def _sound(system, z, used, how, given=None):
    """A solution at which the slope matrix is singular is no operating point: a neighbour solves it as well."""
    if how != "direct" or system.size <= SPARSE:
        a = system.G[: system.size, : system.size] + system.load(z, used)[2][: system.size, : system.size]
        for k in given or ():
            a[k] = 0.0
            a[k, k] = 1.0
        if Factor(a).weak and truly_singular(a):
            raise system.explain_singular(a)
    return z, used, how


def _shrinking_shunt(system, source, given):
    z, used, g, ratio = system.first_guess(), None, 1e-2, 10.0
    try:
        z, used, *_ = newton(system, z, system.G, source, shunt=g, given=given)
    except NotFound:
        return None
    while g > 1e-13:
        try:
            z, used, *_ = newton(system, z, system.G, source, shunt=g / ratio, used=used, given=given)
            g, ratio = g / ratio, min(ratio * 1.5, 100.0)
        except NotFound:
            ratio **= 0.5
            if ratio < 1.001:
                return None
    try:
        z, used, *_ = newton(system, z, system.G, source, used=used, given=given)
    except NotFound:
        return None
    return z, used, "with a helping conductance, taken away in steps"


def _growing_sources(system, source, given):
    z, used, share, step, last = system.first_guess(), None, 0.0, 0.1, None
    while share < 1:
        to = min(1.0, share + step)
        try:
            z, used, *_ = newton(system, z, system.G, source * to, used=used, given=given)
            share, step = to, min(step * 2, 0.5)
        except NotFound as exc:
            last, step = exc, step / 4
            if step < 1e-7:
                return last
    return z, used, "with sources grown from zero"
