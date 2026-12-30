"""Original linear B-theta power flow candidate, no voltage-magnitude or Q claims."""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu

from qe_power.native.topology import find_islands


@dataclass(frozen=True)
class DCResult:
    status: str
    angles_rad: dict[str, float | None]
    flows_mw: dict[str, float | None]
    diagnostics: tuple[str, ...]
    trace: dict


def solve_dc(snapshot):
    """P = A.T diag(b) (A theta - shift), with one explicit reference per island.

    Standard lossless DC approximations: V=1 pu, R and shunt terms ignored,
    angles small. Off-nominal ratio and phase shift affect the branch coefficient
    and offset. Unsupplied/ambiguous islands have unavailable, not zero, results.
    """
    n = len(snapshot.node_ids)
    branches = snapshot.branches
    angles = {node: None for node in snapshot.node_ids}
    flows = {branch.id: None for branch in branches}
    diagnostics = []
    for branch in branches:
        if branch.dc_b is None or not np.isfinite(branch.dc_b) or branch.dc_b == 0 or not np.isfinite(branch.shift_rad):
            diagnostics.append(f"{branch.id}: DC flow requires a nonzero reactance and a finite phase shift")
    if diagnostics:
        return DCResult("invalid", angles, flows, tuple(diagnostics), {})
    idx = np.arange(len(branches))
    A = coo_matrix((np.r_[np.ones(len(branches)), -np.ones(len(branches))],
                    (np.r_[idx,idx], [b.i for b in branches]+[b.j for b in branches])),
                   shape=(len(branches),n)).tocsr()
    coefficients = np.array([b.dc_b for b in branches], dtype=float)
    shifts = np.array([b.shift_rad for b in branches], dtype=float)
    matrix = (A.T @ diags(coefficients) @ A).tocsc()
    rhs = snapshot.p + A.T @ (coefficients*shifts)
    solved = np.full(n, np.nan)
    references = []
    for island in find_islands(snapshot):
        if island.reference is None:
            diagnostics.append(f"{island.status}: " + ", ".join(snapshot.node_ids[i] for i in island.nodes))
            continue
        ref = island.reference
        other = np.array([i for i in island.nodes if i!=ref], dtype=int)
        references.append(snapshot.node_ids[ref])
        solved[ref] = snapshot.va[ref]
        if len(other):
            try:
                solved[other] = splu(matrix[other,:][:,other].tocsc()).solve(rhs[other]-matrix[other,ref].toarray().ravel()*solved[ref])
            except (ValueError, RuntimeError) as exc:
                solved[list(island.nodes)] = np.nan
                diagnostics.append(f"Numerical failure in island {snapshot.node_ids[ref]}: {exc}")
    for i,node in enumerate(snapshot.node_ids):
        if np.isfinite(solved[i]):
            angles[node] = float(solved[i])
    for k,branch in enumerate(branches):
        if np.isfinite(solved[[branch.i,branch.j]]).all():
            flows[branch.id] = float(coefficients[k]*(solved[branch.i]-solved[branch.j]-shifts[k])*snapshot.base_mva)
    coo = matrix.tocoo()
    trace = {"equation":"B theta = p + A.T diag(b) shift", "B": {"row":coo.row.tolist(),"column":coo.col.tolist(),"value":coo.data.tolist()},
             "rhs_pu":rhs.tolist(),"reference_nodes": references, "base_mva":snapshot.base_mva}
    return DCResult("partial" if diagnostics and any(v is not None for v in angles.values()) else "invalid" if diagnostics else "solved",
                    angles, flows, tuple(diagnostics), trace)
