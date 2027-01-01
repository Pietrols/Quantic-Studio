"""The first instant of a run that begins from given values.

A capacitor with a given voltage is an equation of its own, v(p) - v(n) = V0, and its current is the unknown that belongs to it. So the
voltage holds exactly, whatever stands beside the capacitor. In a ring of capacitors and sources the last voltage follows from the
others: no equation is added for it, and a value that was given there must agree with them.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.errors import CircuitError

from .system import System, short


class Held:
    """The equations of a circuit with some voltages held. It looks like a System to the search for a solution."""

    def __init__(self, system, held):
        self.base, self.linear, self.voltages = system, system.linear, system.voltages
        self.unknowns = [*system.unknowns, *(("i", part.path) for part, _ in held)]
        self.size = len(self.unknowns)
        self.at = [*range(system.size), self.size]              # ground stays at the end

    name = System.name
    explain_singular = System.explain_singular

    def widen(self, a):
        out = np.zeros((self.size + 1,) * a.ndim)
        out[np.ix_(*[self.at] * a.ndim)] = a
        return out

    def load(self, z, used, gmin=0.0):
        i, q, gx, cx, now, limited = self.base.load(z[self.at], used, gmin)
        return self.widen(i), self.widen(q), self.widen(gx), self.widen(cx), now, limited


def choose(system):
    """(capacitors whose voltage is held, capacitors whose voltage follows). Those with a given value come first."""
    root = {}

    def join(a, b):
        for k in (a, b):
            root.setdefault(k, k)
        while root[a] != a:
            a = root[a]
        while root[b] != b:
            b = root[b]
        root[a] = b
        return a != b
    for part in system.parts:
        if part.type not in ("inductor", "coupled_inductors"):
            for a, b in (*part.fixes, *part.follows):
                join(system.index[part.path][a], system.index[part.path][b])
    capacitors = [p for p in system.parts if p.type == "capacitor"]
    held, following = [], []
    for part in sorted(capacitors, key=lambda p: math.isnan(p.p["initial"])):
        want = part.p["initial"]
        if join(system.index[part.path]["p"], system.index[part.path]["n"]):
            held.append((part, 0.0 if math.isnan(want) else want))
        else:
            following.append(part)
    return held, following


def hold(system, g, b, held):
    """(system, matrix, constant) with one more unknown and one more equation for each held voltage."""
    out = Held(system, held)
    g, b = out.widen(g), out.widen(b)
    for k, (part, want) in enumerate(held, system.size):
        p, n = (out.at[system.index[part.path][t]] for t in ("p", "n"))
        g[p, k] += 1.0
        g[n, k] -= 1.0
        g[k, p] += 1.0
        g[k, n] -= 1.0
        b[k] = -want
    return out, g, b


def agree(system, z, following):
    """A voltage that follows from others must be the one that was given for it."""
    for part in following:
        want, at = part.p["initial"], system.index[part.path]
        found = z[at["p"]] - z[at["n"]]
        if not math.isnan(want) and abs(found - want) > 1e-6 * max(abs(want), abs(found), 1e-6):
            raise CircuitError("START_CONTRADICTION", f"{short(part.path)} should begin at {want:.6g} V, but it stands in a ring whose other parts give {found:.6g} V. Leave its initial value out, or put a resistance into the ring", part.path, "initial")
