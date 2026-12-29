"""Specified power as a function of voltage magnitude (PLAN.md WP-3.12, step 6).

P = P0 |V|^a and Q = Q0 |V|^b, with V per unit of the nominal voltage. Constant
impedance, current and power are a = 2, 1 and 0; a ZIP load is their weighted sum.
"""
import numpy as np


class Demand:
    def __init__(self, snapshot, voltage_dependent=True):
        self.p, self.q = snapshot.p, snapshot.q
        self.size = len(snapshot.p)
        table = np.array(snapshot.load_terms, dtype=float).reshape(-1, 5)
        self.node = table[:, 0].astype(int)
        self.p0, self.a, self.q0, self.b = table[:, 1:].T.copy()
        if not voltage_dependent:
            self.a, self.b = np.zeros_like(self.a), np.zeros_like(self.b)

    def _sum(self, values):
        return np.bincount(self.node, weights=values, minlength=self.size)

    def drawn(self, vm):
        """Voltage-dependent demand per node."""
        v = vm[self.node]
        return self._sum(self.p0 * v ** self.a), self._sum(self.q0 * v ** self.b)

    def specified(self, vm):
        """Net injected P and Q at the present voltage magnitudes."""
        if not len(self.node):
            return self.p, self.q
        p, q = self.drawn(vm)
        return self.p - p, self.q - q

    def slopes(self, vm):
        """d(specified P)/d|V| and d(specified Q)/d|V| at each node."""
        v = vm[self.node]
        return (-self._sum(self.p0 * self.a * v ** (self.a - 1)),
                -self._sum(self.q0 * self.b * v ** (self.b - 1)))
