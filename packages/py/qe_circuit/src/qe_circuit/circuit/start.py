"""The first instant of a run that begins from given values.

A capacitor with a given voltage, or an inertia with a given speed, is an equation of its own, v(a) - v(b) = V0, and its current is the
unknown that belongs to it. So the value holds exactly, whatever stands beside the part. Where other parts already determine a value (a
ring of capacitors, two inertias with a gear between them) one of the equations says nothing new. It is left out, values that nobody
gave first, and a value that was given there must agree with what the others give.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.errors import CircuitError

from .solve import Factor, truly_singular
from .system import System, short

SHUNT = 1e-12          # S, from every node to ground: a node without any way of its own stays at 0


class Held:
    """The equations of a circuit with some values held. It looks like a System to the search for a solution."""

    def __init__(self, system, held):
        self.base, self.linear, self.steep, self.voltages = system, system.linear, system.steep, system.voltages
        self.turning = system.turning
        self.unknowns = [*system.unknowns, *(("i", part.path) for part, *_ in held)]
        self.size = len(self.unknowns)
        self.at = [*range(system.size), self.size]              # ground stays at the end

    name = System.name
    explain_singular = System.explain_singular

    def widen(self, a):
        out = np.zeros((self.size + 1,) * a.ndim)
        out[np.ix_(*[self.at] * a.ndim)] = a
        return out

    def first_guess(self):
        return self.widen(self.base.first_guess())

    def load(self, z, used, gmin=0.0):
        i, q, gx, cx, now, limited = self.base.load(z[self.at], used, gmin)
        return self.widen(i), self.widen(q), self.widen(gx), self.widen(cx), now, limited


def choose(system, states):
    """(held, following): the values that get an equation, and those that the others determine. An entry is (part, a, b, value, field).

    `states` are rows whose unknown is given in another way, such as the currents of coils. The left side of a dependence between the
    equations shows which values take part in it. The last of them goes: first those without a value of their own, then the later parts.
    """
    asked = sorted(((part, system.index[part.path][a], system.index[part.path][b], value, field) for part in system.parts for a, b, value, field in part.begin_voltages()), key=lambda h: math.isnan(h[3]))
    n, held, following = system.size, list(asked), []
    base = system.G.copy()
    if not system.linear:
        base += system.load(system.first_guess(), None)[2]
    base[range(system.voltages), range(system.voltages)] += SHUNT
    for k in states:
        base[k] = 0.0
        base[k, k] = 1.0
    while held:
        a = hold(system, base, np.zeros(n + 1), held)[1][:-1, :-1]
        try:
            if not Factor(a).weak or not truly_singular(a):
                break
        except np.linalg.LinAlgError:
            pass
        scale = np.abs(a).max(axis=1, keepdims=True)
        u, s, _ = np.linalg.svd(a / np.where(scale > 0, scale, 1.0))
        share = np.linalg.norm(u[n:, s < 1e-15 * len(a) * s[0]], axis=1)
        if not share.size or share.max() < 1e-6:
            break                                  # the fault lies elsewhere, and the search will name it
        following.append(held.pop(int(np.flatnonzero(share > 1e-6 * share.max())[-1])))
    return held, following


def hold(system, g, b, held):
    """(system, matrix, constant) with one more unknown and one more equation for each held value."""
    out = Held(system, held)
    g, b = out.widen(g), out.widen(b)
    for k, (_, p, n, want, _) in enumerate(held, system.size):
        p, n = out.at[p], out.at[n]
        g[p, k] += 1.0
        g[n, k] -= 1.0
        g[k, p] += 1.0
        g[k, n] -= 1.0
        b[k] = 0.0 if math.isnan(want) else -want
    return out, g, b


def agree(z, following):
    """A value that follows from others must be the one that was given for it."""
    for part, p, n, want, field in following:
        found = z[p] - z[n]
        if not math.isnan(want) and abs(found - want) > 1e-6 * max(abs(want), abs(found), 1e-6):
            unit = {"volt": "V"}.get(type(part).P[field].unit, type(part).P[field].unit)
            raise CircuitError("START_CONTRADICTION", f"{short(part.path)} should begin at {want:.6g} {unit}, but the parts beside it already give {found:.6g} {unit}. Leave its value out, or put a part between them that lets the two differ", part.path, field)
