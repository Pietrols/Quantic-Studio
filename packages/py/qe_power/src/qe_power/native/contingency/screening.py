"""Post-outage DC flows from line outage distribution factors.

With B theta = P, opening branch k (flow f_k) is the same as injecting a pair of
powers at its ends that cancels its flow. For a unit pair at the ends of k let
phi = B^-1 a_k. The share of it that flows in branch l is
    h_lk = b_l (phi_i(l) - phi_j(l))
and the flow after the outage is f_l + f_k h_lk / (1 - h_kk). One factorisation of
B serves every outage. h_kk = 1 means k is the only path, so its loss splits the network.
"""
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu

from qe_power.native.loadflow.dc import solve_dc
from qe_power.native.topology import find_islands


def outage_flows(snapshot, element_ids):
    """Flows in MW per branch after each single-branch outage; None if the network splits.

    Elements that are not exactly one branch (machines, three-winding transformers)
    are left out of the answer for the caller to solve directly.
    """
    base = solve_dc(snapshot).flows_mw
    branches = snapshot.branches
    n, m = len(snapshot.node_ids), len(branches)
    ends = np.array([(b.i, b.j) for b in branches]).reshape(-1, 2)
    b = np.array([branch.dc_b for branch in branches], dtype=float)
    A = coo_matrix((np.r_[np.ones(m), -np.ones(m)], (np.r_[np.arange(m), np.arange(m)], ends.T.ravel())), shape=(m, n)).tocsr()
    references = {island.reference for island in find_islands(snapshot)}
    keep = np.array([i for i in range(n) if i not in references], dtype=int)
    factor = splu((A.T @ diags(b) @ A).tocsc()[keep, :][:, keep])
    flow = np.array([base[branch.id] for branch in branches], dtype=float)
    count = {}
    for branch in branches:
        count[branch.element] = count.get(branch.element, 0) + 1
    position = {branch.element: k for k, branch in enumerate(branches)}
    results = {}
    for element in element_ids:
        if count.get(element) != 1:
            continue
        k = position[element]
        unit = np.zeros(n)
        unit[ends[k, 0]] += 1
        unit[ends[k, 1]] -= 1
        phi = np.zeros(n)
        phi[keep] = factor.solve(unit[keep])
        share = b * (phi[ends[:, 0]] - phi[ends[:, 1]])
        if abs(1 - share[k]) < 1e-9:
            results[element] = None
            continue
        after = flow + flow[k] * share / (1 - share[k])
        after[k] = 0
        results[element] = {branch.id: float(value) for branch, value in zip(branches, after, strict=True)}
    return results
