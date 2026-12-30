"""The optimal power flow as one problem of quadratic functions.

With rectangular voltages V = e + jf every function of the network is quadratic, so its second derivatives are constant:

    power into node i     S_i = V_i conj(Y_i V)
    voltage               |V_i|^2
    branch current        |I_k|^2 = |r_k V|^2         r_k = (a at one end, b at the other)

A real weighted sum of them is V^H H V with one Hermitian matrix H, and its Hessian in (e, f) is 2 [[Re H, -Im H], [Im H, Re H]].
Unknowns: x = (e, f, Pg, Qg), all per unit. Equalities are zero, inequalities are not positive.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import (
    block_array,
    coo_matrix,
    csr_matrix,
    diags_array,
    hstack,
    vstack,
)

from qe_power.native.core import build_ybus


@dataclass
class Problem:
    """demand: complex, per node. Generator arrays: node, P and Q bounds. Voltage bands may be open (0, inf)."""

    snapshot: object
    demand: np.ndarray
    node: np.ndarray
    p_low: np.ndarray
    p_high: np.ndarray
    q_low: np.ndarray
    q_high: np.ndarray
    v_low: np.ndarray
    v_high: np.ndarray
    fixed_v: dict  # node: magnitude held by a machine that is not dispatched
    references: list  # one node per island, its imaginary part is zero
    quadratic: np.ndarray  # cost a Pg^2 + b Pg
    linear: np.ndarray
    losses: float = 0.0  # weight of the network losses in the objective
    loading: float | None = None  # largest current over rated current
    y: csr_matrix = field(init=False)

    def __post_init__(self):
        shot, self.n, self.m = self.snapshot, len(self.snapshot.node_ids), len(self.node)
        self.y = build_ybus(shot).tocsr()
        only = np.zeros(self.n, dtype=complex)
        for i, y in shot.shunts:
            only[i] += y
        network = self.y - diags_array(only)
        self.loss_form = (network + network.conj().T) / 2  # losses = V^H ((Y + Y^H) / 2) V, without the shunts
        self.at = csr_matrix((np.ones(self.m), (self.node, np.arange(self.m))), shape=(self.n, self.m))
        self.held = np.array(sorted(self.fixed_v), dtype=int)
        self.held_square = np.array([self.fixed_v[i] ** 2 for i in self.held])
        lower, upper = np.r_[self.p_low, self.q_low], np.r_[self.p_high, self.q_high]
        same = np.isfinite(lower) & (upper - lower < 1e-9)
        self.pinned, self.pinned_value = np.flatnonzero(same), lower[same]
        self.below = np.flatnonzero(np.isfinite(lower) & ~same)
        self.above = np.flatnonzero(np.isfinite(upper) & ~same)
        self.lower, self.upper = lower, upper
        free = np.array([i not in self.fixed_v for i in range(self.n)])
        self.low_nodes, self.high_nodes = np.flatnonzero(free & (self.v_low > 0)), np.flatnonzero(free & np.isfinite(self.v_high))
        self._currents()

    def _currents(self):
        rows, limits, names = [], [], []
        for branch in self.snapshot.branches if self.loading else ():
            a, b, c, d = branch.stamp
            for end, (first, second), rated in ((branch.i, (a, b), branch.rated_ka[0]), (branch.j, (c, d), branch.rated_ka[1])):
                if rated:
                    rows.append((branch.i, first, branch.j, second))
                    unit = self.snapshot.base_mva / (np.sqrt(3) * self.snapshot.nominal_kv[end])  # kA
                    limits.append((self.loading * rated / unit) ** 2)
                    names.append(branch.element)
        k = np.arange(len(rows))
        self.r = coo_matrix((np.array([v for i, a, j, b in rows for v in (a, b)], dtype=complex), (np.repeat(k, 2), [v for i, a, j, b in rows for v in (i, j)])), shape=(len(rows), self.n)).tocsr()
        self.current_square, self.current_names = np.array(limits), names

    def split(self, x):
        n, m = self.n, self.m
        return x[:n] + 1j * x[n:2 * n], x[2 * n:2 * n + m], x[2 * n + m:]

    def objective(self, x):
        v, pg, _ = self.split(x)
        flow = self.loss_form @ v
        value = self.quadratic @ pg ** 2 + self.linear @ pg + self.losses * np.vdot(v, flow).real
        return value, np.r_[2 * self.losses * flow.real, 2 * self.losses * flow.imag, 2 * self.quadratic * pg + self.linear, np.zeros(self.m)]

    def equalities(self, x):
        v, pg, qg = self.split(x)
        current = self.y @ v
        s = v * np.conj(current) + self.demand - self.at @ (pg + 1j * qg)
        value = np.r_[s.real, s.imag, np.abs(v[self.held]) ** 2 - self.held_square, v.imag[self.references], np.r_[pg, qg][self.pinned] - self.pinned_value]
        near, far = diags_array(np.conj(current)), diags_array(v) @ self.y.conj()
        de, df = (near + far).tocsr(), (1j * (near - far)).tocsr()
        both = 2 * self.m
        jacobian = vstack([
            hstack([de.real, df.real, -self.at, csr_matrix((self.n, self.m))]),
            hstack([de.imag, df.imag, csr_matrix((self.n, self.m)), -self.at]),
            hstack([self._square(v, self.held), csr_matrix((len(self.held), both))]),
            _pick(self.n + np.array(self.references), 2 * self.n + both),
            _pick(2 * self.n + self.pinned, 2 * self.n + both),
        ]).tocsr()
        return value, jacobian

    def _square(self, v, nodes):
        k = np.arange(len(nodes))
        return csr_matrix((np.r_[2 * v.real[nodes], 2 * v.imag[nodes]], (np.r_[k, k], np.r_[nodes, self.n + nodes])), shape=(len(nodes), 2 * self.n))

    def inequalities(self, x):
        """Upper voltages, lower voltages, currents, upper and lower bounds of the generators."""
        v, pg, qg = self.split(x)
        size, both, power, i = np.abs(v) ** 2, 2 * self.m, np.r_[pg, qg], self.r @ v
        value = np.r_[size[self.high_nodes] - self.v_high[self.high_nodes] ** 2, self.v_low[self.low_nodes] ** 2 - size[self.low_nodes],
                      np.abs(i) ** 2 - self.current_square, power[self.above] - self.upper[self.above], self.lower[self.below] - power[self.below]]
        slope = 2 * diags_array(np.conj(i)) @ self.r
        jacobian = vstack([
            hstack([self._square(v, self.high_nodes), csr_matrix((len(self.high_nodes), both))]),
            hstack([-self._square(v, self.low_nodes), csr_matrix((len(self.low_nodes), both))]),
            hstack([slope.real, -slope.imag, csr_matrix((len(i), both))]),
            _pick(2 * self.n + self.above, 2 * self.n + both), -_pick(2 * self.n + self.below, 2 * self.n + both),
        ]).tocsr()
        return value, jacobian

    def hessian(self, equal, unequal):
        """Of the Lagrangian; independent of x, because everything is quadratic."""
        n, high, low = self.n, len(self.high_nodes), len(self.low_nodes)
        price = equal[:n] - 1j * equal[n:2 * n]
        half = self.y.conj().T @ diags_array(price)
        square = np.zeros(n)
        square[self.held] += equal[2 * n:2 * n + len(self.held)]
        square[self.high_nodes] += unequal[:high]
        square[self.low_nodes] -= unequal[high:high + low]
        flow = unequal[high + low:high + low + len(self.current_square)]
        form = (half + half.conj().T) / 2 + diags_array(square) + self.r.conj().T @ diags_array(flow) @ self.r + self.losses * self.loss_form
        corner = diags_array(np.r_[2 * self.quadratic, np.zeros(self.m)])
        return block_array([[2 * form.real, -2 * form.imag, None], [2 * form.imag, 2 * form.real, None], [None, None, corner]]).tocsr()

    def name_of(self, k):
        """(kind, name) of an inequality, for messages and the list of limits that hold the result."""
        ids, terminals = self.snapshot.node_ids, {}
        for t, i in self.snapshot.terminal_to_node.items():
            terminals.setdefault(i, t)
        for kind, rows in (("highest voltage", self.high_nodes), ("lowest voltage", self.low_nodes)):
            if k < len(rows):
                return kind, terminals.get(rows[k], ids[rows[k]])
            k -= len(rows)
        if k < len(self.current_names):
            return "current", self.current_names[k]
        k -= len(self.current_names)
        for word, rows in (("largest", self.above), ("smallest", self.below)):
            if k < len(rows):
                return f"{word} {'P' if rows[k] < self.m else 'Q'}", int(rows[k] % self.m)
            k -= len(rows)
        raise IndexError(k)


def _pick(columns, width):
    return csr_matrix((np.ones(len(columns)), (np.arange(len(columns)), columns)), shape=(len(columns), width))
