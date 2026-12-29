"""Continuation power flow: follow the solution as the load grows, around the nose and beyond.

An ordinary load flow fails near the largest load, because there its Jacobian becomes singular. Here the load factor is
one more unknown, and the length of the step along the curve is one more equation. That larger system stays regular at the nose.

    F(x, growth) = 0                          the load flow equations
    predictor   tangent of the curve, a step of length ds along it
    corrector   Newton on F = 0 and (point - predicted) . tangent = 0
    nose        the tangent has no growth component any more

Method: Kundur, Power System Stability and Control (1994), section 14.3.5. There the continuation parameter changes
between load and voltage; the arc length used here does both jobs at once.
"""
from dataclasses import dataclass, replace

import numpy as np
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus
from qe_power.native.loadflow.controls import _set_kind, machine_q
from qe_power.native.loadflow.loads import Demand
from qe_power.native.loadflow.mismatch import mismatch
from qe_power.native.loadflow.newton import Unknowns
from qe_power.native.loadflow.options import Options

TOLERANCE = 1e-10  # per unit power
FIRST_STEP, LARGEST_STEP, SMALLEST_STEP = 0.02, 0.1, 1e-9
LIMIT = 1e-8  # per unit; a limit is reached when this little is left


@dataclass(frozen=True)
class Point:
    magnitudes: np.ndarray
    angles: np.ndarray
    growth: float

    @property
    def voltage(self):
        return self.magnitudes * np.exp(1j * self.angles)


class Curve:
    """The load flow of one island along a direction of growth. dp and dq are the injections added at growth 1."""

    def __init__(self, snapshot, dp, dq, limited, consider_limits):
        self.original, self.dp, self.dq = snapshot, dp, dq
        self.consider_limits, self.limited = consider_limits, dict(limited)
        self.y = build_ybus(snapshot)
        self._apply()

    def _apply(self):
        """Machines at a limit give a fixed reactive power, all others hold their voltage."""
        shot = self.original
        for g, side in self.limited.items():
            q = shot.q.copy()
            q[g] += self.bound(g, side)
            shot = _set_kind(shot, g, "pq", q, tuple(r for r in shot.remote if r[0] != g))
        self.snapshot, self.demand = shot, Demand(shot)
        self.unknown = Unknowns.of(shot, Options(1, 1))

    def bound(self, g, side):
        return float((self.original.q_high if side == "max" else self.original.q_low)[g])

    def target(self, g):
        return dict(self.original.remote).get(g, g)

    def _equations(self, point):
        p, q = self.demand.specified(point.magnitudes)
        delta, _ = mismatch(self.y, point.voltage, p + point.growth * self.dp, q + point.growth * self.dq, self.unknown.p_nodes, self.unknown.q_nodes)
        return delta

    def _matrix(self, point, last_row):
        growth = -np.r_[self.dp[self.unknown.p_nodes], self.dq[self.unknown.q_nodes]]
        J = self.unknown.jacobian(self.y, point.voltage, self.demand)
        return splu(bmat([[J, csc_matrix(growth.reshape(-1, 1))], [csc_matrix(last_row[:-1]), csc_matrix([[last_row[-1]]])]], format="csc"))

    def _moved(self, point, step):
        u, n = self.unknown, len(self.unknown.angles)
        angles, magnitudes = point.angles.copy(), point.magnitudes.copy()
        angles[u.angles] += step[:n]
        magnitudes[u.magnitudes] += step[n:-1]
        return Point(magnitudes, angles, point.growth + step[-1])

    def tangent(self, point, along):
        """Unit vector along the curve, on the same side as the vector along."""
        size = len(self.unknown.angles) + len(self.unknown.magnitudes) + 1
        t = self._matrix(point, along).solve(np.eye(1, size, size - 1).ravel())
        return t / np.linalg.norm(t)

    def start(self):
        """Direction in which only the growth is known to rise."""
        return np.eye(1, len(self.unknown.angles) + len(self.unknown.magnitudes) + 1, len(self.unknown.angles) + len(self.unknown.magnitudes)).ravel()

    def advance(self, point, tangent, ds):
        """The point of the curve one step ahead, or None when the corrector does not settle."""
        guess = self._moved(point, ds * tangent)
        travelled = ds * tangent
        for _ in range(12):
            if np.any(guess.magnitudes <= 0):
                return None
            delta = self._equations(guess)
            arc = float((travelled - ds * tangent) @ tangent)
            if not np.all(np.isfinite(delta)):
                return None
            if np.max(np.abs(delta), initial=0) < TOLERANCE and abs(arc) < TOLERANCE:
                return guess
            try:
                step = self._matrix(guess, tangent).solve(np.r_[delta, -arc])
            except RuntimeError:
                return None
            travelled = travelled + step
            guess = self._moved(guess, step)
        return None

    # Reactive limits ----------------------------------------------------------
    def reserves(self, point):
        """{node: (what happens, margin)}: how far each machine is from its next change. Negative: it is past it."""
        if not self.consider_limits:
            return {}
        grown = replace(self.snapshot, q=self.snapshot.q + point.growth * self.dq)
        output, found = machine_q(grown, point.voltage, self.y), {}
        for g, kind in enumerate(self.snapshot.kinds):
            if kind == "pv":
                high, low = self.original.q_high[g] - output[g], output[g] - self.original.q_low[g]
                found[g] = ("max", float(high)) if high <= low else ("min", float(low))
        for g, side in self.limited.items():
            error = point.magnitudes[self.target(g)] - self.original.vm[self.target(g)]
            found[g] = "free", float(-error if side == "max" else error)
        return found

    def switch(self, g, event):
        if event == "free":
            del self.limited[g]
        else:
            self.limited[g] = event
        self._apply()

    def direction_after(self, point, g, event):
        """After a machine changes, the curve goes on where the new state is allowed.

        At its upper limit the voltage it held may only fall. If the load would have to shrink for that, this point is
        the largest load: a limit-induced nose.
        """
        t = self.tangent(point, self.start())
        if event == "free":
            return t  # it holds its voltage again; the load goes on growing
        column = len(self.unknown.angles) + int(np.flatnonzero(self.unknown.magnitudes == self.target(g))[0])
        falling = t[column] < 0
        return t if falling == (event == "max") else -t


def trace(curve, point, progress=lambda text: None, keep=0.75, most=3000):
    """(points, nose, events). points: (Point, tangent). The curve is followed back to keep times the largest growth."""
    t = curve.tangent(point, curve.start())
    points, events, nose, ds = [(point, t)], [], None, FIRST_STEP
    if t[-1] < 0:
        t = -t
    while len(points) < most:
        ahead = curve.advance(point, t, ds)
        if ahead is None:
            ds /= 2
            if ds < SMALLEST_STEP:
                break
            continue
        crossed = [(margin, g, event) for g, (event, margin) in curve.reserves(ahead).items() if margin < -LIMIT]
        if crossed:
            ahead, g, event = _first_event(curve, point, t, ds)
            tangent = curve.tangent(ahead, t)
            if nose is None and tangent[-1] < 0:  # the nose came before the limit
                nose = _nose(curve, point, t, ds)
            curve.switch(g, event)
            events.append((ahead, g, event))
            after = curve.direction_after(ahead, g, event)
            if nose is None and after[-1] < 0:
                nose = ahead, tangent, g
            point, t = ahead, after
            points.append((point, t))
            ds = FIRST_STEP / 4
            continue
        tangent = curve.tangent(ahead, t)
        if nose is None and tangent[-1] < 0:
            nose = _nose(curve, point, t, ds)
            points.append(nose[:2])
        points.append((ahead, tangent))
        point, t, ds = ahead, tangent, min(ds * 1.4, LARGEST_STEP)
        progress(f"load growth {100 * point.growth:.1f} %")
        if nose is not None and point.growth < keep * nose[0].growth or point.growth <= 0 or point.growth > 1000:
            break
    return points, nose, events


def _first_event(curve, point, t, ds):
    """Bisect the step until the first machine is just at its change."""
    low, high, found = 0.0, ds, None
    for _ in range(60):
        middle = (low + high) / 2
        ahead = curve.advance(point, t, middle)
        crossed = sorted((margin, g, event) for g, (event, margin) in curve.reserves(ahead).items() if margin < -LIMIT) if ahead else []
        if crossed:
            high, found = middle, (ahead, crossed[0][1], crossed[0][2])
        else:
            low = middle
        if high - low < 1e-12:
            break
    if found is None:
        ahead = curve.advance(point, t, high)
        _, g, event = min((margin, g, event) for g, (event, margin) in curve.reserves(ahead).items())
        found = ahead, g, event
    return found


def _nose(curve, point, t, ds):
    """Bisect the step until the growth component of the tangent changes sign."""
    low, high = 0.0, ds
    best = point, t
    for _ in range(60):
        middle = (low + high) / 2
        ahead = curve.advance(point, t, middle)
        tangent = curve.tangent(ahead, t)
        if tangent[-1] > 0:
            low, best = middle, (ahead, tangent)
        else:
            high = middle
        if high - low < 1e-9:
            break
    return *best, None
