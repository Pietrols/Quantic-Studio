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


def find_islands(snapshot):
    """Closed ideal switches are already coalesced by preparation."""
    rows, cols = [], []
    for branch in snapshot.branches:
        rows += [branch.i, branch.j]
        cols += [branch.j, branch.i]
    n = len(snapshot.node_ids)
    graph = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n,n)).tocsr()
    count, labels = connected_components(graph, directed=False)
    islands = []
    for label in range(count):
        members = tuple(int(i) for i in np.flatnonzero(labels == label))
        member_set = set(members)
        slacks = [i for i in members if snapshot.kinds[i] == "slack"]
        branches = tuple(b.id for b in snapshot.branches if b.i in member_set and b.j in member_set)
        status = "supplied" if len(slacks) == 1 else "unsupplied" if not slacks else "ambiguous_reference"
        islands.append(Island(members, branches, slacks[0] if len(slacks) == 1 else None, status))
    return tuple(islands)
