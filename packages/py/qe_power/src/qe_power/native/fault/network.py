"""The three sequence networks, factored once and reused for every fault place."""
from dataclasses import replace

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core.network import pi_branch
from qe_power.native.topology import find_islands


def series_stamp(branch):
    """The branch stamp without line charging, which the no-load assumption leaves out."""
    a, b, c, d = branch.stamp
    half = 0.5j * branch.charge_b_pu
    return a - half / branch.tap_ratio ** 2, b, c, d - half


def turned(stamp):
    """The same branch for negative sequence: every winding shift changes its sign."""
    a, b, c, d = stamp
    return a, c, b, d


def at_frequency(snapshot, sources, scale):
    """Network and sources with every reactance multiplied by scale, for the equivalent frequency method."""
    def z(value):
        return complex(value.real, value.imag * scale)

    branches = tuple(pi_branch(b.id, b.i, b.j, z(b.series_z_pu), 0.0, b.tap_ratio, b.shift_rad, element=b.element, kind=b.kind) for b in snapshot.branches)
    scaled = [s if s.z1 is None else replace(s, z1=z(complex(s.z1.real if s.r_peak is None else s.r_peak, s.z1.imag)),
                                             z2=z(complex(s.z2.real if s.r_peak is None else s.r_peak, s.z2.imag))) for s in sources]
    return replace(snapshot, branches=branches), scaled


class Sequence:
    """One factored nodal matrix over part of the nodes, addressed by study node number."""

    def __init__(self, nodes, total, entries):
        self.nodes, self.total = sorted(nodes), total
        self.local = {node: k for k, node in enumerate(self.nodes)}
        rows, cols, values = [], [], []
        for i, j, value in entries:
            rows.append(self.local[i])
            cols.append(self.local[j])
            values.append(value)
        size = len(self.nodes)
        self.matrix = coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsc()
        self.factor = splu(self.matrix)

    def solve(self, injected):
        """Voltage of every study node for the currents {node: value}."""
        right = np.zeros(len(self.nodes), dtype=complex)
        for node, value in injected.items():
            right[self.local[node]] += value
        full = np.zeros(self.total, dtype=complex)
        full[self.nodes] = self.factor.solve(right)
        return full


def _stamps(branches, stamps, nodes):
    for branch, (a, b, c, d) in zip(branches, stamps, strict=True):
        if branch.i in nodes:
            yield from ((branch.i, branch.i, a), (branch.i, branch.j, b), (branch.j, branch.i, c), (branch.j, branch.j, d))


class FaultNetwork:
    def __init__(self, snapshot, sources, unbalanced=False, parts=()):
        self.snapshot, self.sources, self.parts = snapshot, sources, parts
        self.stamps1 = [series_stamp(b) for b in snapshot.branches]
        self.stamps2 = [turned(s) for s in self.stamps1]
        self.island_of, feeding = {}, {s.node for s in sources if s.z1 is not None}
        for number, island in enumerate(find_islands(snapshot)):
            if feeding & set(island.nodes):
                self.island_of.update((node, number) for node in island.nodes)
        self.one = self._rotating(self.stamps1, "z1")
        self.two = self._rotating(self.stamps2, "z2") if unbalanced else self.one
        self._zero_cache = {}
        self._group_zero()

    def _rotating(self, stamps, name):
        if not self.island_of:
            return None
        entries = list(_stamps(self.snapshot.branches, stamps, self.island_of))
        entries += [(s.node, s.node, 1 / getattr(s, name)) for s in self.sources if s.z1 is not None]
        return Sequence(self.island_of, len(self.snapshot.node_ids), entries)

    def _group_zero(self):
        """Nodes joined by zero-sequence paths. Parts with missing data still join what they might connect."""
        parent = list(range(len(self.snapshot.node_ids)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for part in self.parts:
            for node in part.joined[1:]:
                parent[root(node)] = root(part.joined[0])
        self.zero_of = [root(i) for i in range(len(parent))]

    def zero_at(self, node):
        """(parts a fault here can see, factored matrix or None when nothing leads to earth)."""
        group = self.zero_of[node]
        if group not in self._zero_cache:
            nodes = [i for i, g in enumerate(self.zero_of) if g == group]
            parts = [p for p in self.parts if p.joined and self.zero_of[p.joined[0]] == group]
            solved = None
            charging = any(p.kind == "lines" and p.y is not None and (p.y[0, 0] + p.y[0, 1]) != 0 for p in parts)
            entries = [] if any(p.missing for p in parts) else list(self.zero_entries(parts))
            if entries and (charging or any(p.to_earth for p in parts)):
                solved = Sequence(nodes, len(self.snapshot.node_ids), entries)
            self._zero_cache[group] = parts, solved, nodes, entries
        return self._zero_cache[group]

    @staticmethod
    def zero_entries(parts):
        for part in parts:
            if part.y is None:
                continue
            for a, i in enumerate(part.nodes):
                for b, j in enumerate(part.nodes):
                    yield i, j, part.y[a, b]

    def floating(self, node, voltage):
        """Zero-sequence voltage of a network without a path to earth, held at one node."""
        _, _, nodes, entries = self.zero_at(node)
        full = np.zeros(len(self.snapshot.node_ids), dtype=complex)
        full[node] = voltage
        rest = [n for n in nodes if n != node]
        if rest:
            inner = [(i, j, y) for i, j, y in entries if i != node and j != node]
            pushed = {}
            for i, j, y in entries:
                if i != node and j == node:
                    pushed[i] = pushed.get(i, 0) - y * voltage
            full += Sequence(rest, len(full), inner).solve(pushed)
        return full
