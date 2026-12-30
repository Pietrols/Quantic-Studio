"""Connectivity of a prepared graph; no invented slack or unsupplied voltages."""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


@dataclass(frozen=True)
class Island:
    nodes: tuple[int, ...]
    branches: tuple[str, ...]
    reference: int | None
    status: str
    kinds: tuple[str, ...] = ()  # control of each node once the reference is chosen
    notes: tuple[str, ...] = ()


def _choose_reference(snapshot, members, automatic):
    """PLAN.md WP-3.13: external grid slack, then slack machine, then the largest regulator."""
    kinds = {i: snapshot.kinds[i] for i in members}
    slacks = [i for i in members if kinds[i] == "slack"]
    grids = [i for i in slacks if snapshot.grid_slack and snapshot.grid_slack[i]]
    names = snapshot.node_ids
    if len(grids) == 1 and len(slacks) > 1:
        others = [i for i in slacks if i != grids[0]]
        for i in others:
            kinds[i] = "pv"
        note = f"{names[grids[0]]} is the reference; slack machines at {', '.join(names[i] for i in others)} hold voltage and scheduled P"
        return grids[0], "supplied", kinds, (note,)
    if len(slacks) == 1:
        return slacks[0], "supplied", kinds, ()
    if slacks:
        return None, "ambiguous_reference", kinds, ()
    regulators = [i for i in members if kinds[i] == "pv" and i not in dict(snapshot.remote)]
    if automatic and regulators:
        chosen = max(regulators, key=lambda i: snapshot.generation[i])
        kinds[chosen] = "slack"
        note = f"{names[chosen]} was chosen as reference: it has the largest scheduled generation of the voltage-controlling machines"
        return chosen, "supplied", kinds, (note,)
    return None, "unsupplied", kinds, ()


def find_islands(snapshot, automatic_reference=False):
    """Closed ideal switches are already coalesced by preparation."""
    rows, cols = [], []
    for branch in snapshot.branches:
        rows += [branch.i, branch.j]
        cols += [branch.j, branch.i]
    n = len(snapshot.node_ids)
    graph = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    count, labels = connected_components(graph, directed=False)
    members = [[] for _ in range(count)]
    for i, label in enumerate(labels):
        members[label].append(i)
    branches = [[] for _ in range(count)]
    for branch in snapshot.branches:
        branches[labels[branch.i]].append(branch.id)
    islands = []
    for nodes, inside in zip(members, branches, strict=True):
        reference, status, kinds, notes = _choose_reference(snapshot, nodes, automatic_reference)
        islands.append(Island(tuple(nodes), tuple(inside), reference, status, tuple(kinds[i] for i in nodes), notes))
    return tuple(islands)
