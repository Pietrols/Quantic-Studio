"""Native sparse polar Newton-Raphson."""
import numpy as np
from scipy.sparse import bmat, csc_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus

from .controls import with_controls
from .flows import branch_flows
from .islands import Result, solve_islands
from .loads import Demand
from .mismatch import jacobian, mismatch


def solve_nr(snapshot, options, start=None):
    """Never returns a failed iterate as valid. start: optional voltages per node."""
    problem = options.problem()
    if problem:
        return Result("invalid_options", False, None, 0, [], [problem], {})
    return solve_islands(
        snapshot, lambda island, v0: with_controls(island, options, v0, lambda s, v: _solve_island(s, options, v)),
        options.automatic_reference, start)


def _shares(snapshot, mode):
    """Participation of each node in the island's power imbalance; sums to one."""
    if mode == "by_generation":
        weight = np.maximum(snapshot.generation, 0)
    else:
        demand = snapshot.generation - snapshot.p + Demand(snapshot).drawn(np.ones(len(snapshot.p)))[0]
        weight = np.maximum(demand, 0)
    return weight / weight.sum() if weight.sum() > 0 else None


def _solve_island(snapshot, options, v0):
    Y = build_ybus(snapshot)
    demand = Demand(snapshot, options.load_voltage_dependency)
    kinds = np.array(snapshot.kinds)
    angle_vars = np.flatnonzero(kinds != "slack")
    q_nodes = np.flatnonzero(kinds == "pq")
    # A remote regulator's own magnitude is free; its target's magnitude is held instead.
    regulators = [g for g, _ in snapshot.remote]
    held = {target for _, target in snapshot.remote}
    magnitude_vars = np.array(sorted({*q_nodes.tolist(), *regulators} - held), dtype=int)
    p_nodes, share, imbalance = angle_vars, None, 0.0
    if options.distributed_slack != "none":
        share = _shares(snapshot, options.distributed_slack)
        if share is None:
            return Result("invalid_options", False, None, 0, [], [f"Distributed slack {options.distributed_slack} has nothing to share by"], {})
        p_nodes = np.arange(len(kinds))
    fixed = np.setdiff1d(np.arange(len(kinds)), magnitude_vars)
    magnitudes, angles = np.abs(v0), np.angle(v0)
    magnitudes[fixed] = snapshot.vm[fixed]
    angles[kinds == "slack"] = snapshot.va[kinds == "slack"]
    trace = []
    for iteration in range(options.max_iterations_inner + 1):
        V = magnitudes * np.exp(1j * angles)
        p, q = demand.specified(magnitudes)
        if share is not None:
            p = p + share * imbalance
        delta, calc = mismatch(Y, V, p, q, p_nodes, q_nodes)
        norm = float(np.max(np.abs(delta), initial=0))
        worst = None
        if len(delta):
            k = int(np.argmax(np.abs(delta)))
            worst = snapshot.node_ids[p_nodes[k] if k < len(p_nodes) else q_nodes[k - len(p_nodes)]]
        trace.append({"iteration": iteration, "max_mismatch_pu": norm, "worst_node": worst})
        if share is not None:
            trace[-1]["shared_imbalance_mw"] = imbalance * snapshot.base_mva
        if not np.isfinite(norm):
            return Result("numerical_failure", False, V, iteration, trace, ["Non-finite mismatch"], {})
        if norm * snapshot.base_mva <= options.tolerance_mva:
            return Result("converged", True, V, iteration, trace, [], branch_flows(snapshot, V))
        if iteration == options.max_iterations_inner:
            break
        slopes = demand.slopes(magnitudes) if len(demand.node) else None
        J = jacobian(Y, V, p_nodes, q_nodes, angle_vars, magnitude_vars, slopes)
        if share is not None:
            J = bmat([[J, csc_matrix(np.r_[-share[p_nodes], np.zeros(len(q_nodes))].reshape(-1, 1))]], format="csc")
        try:
            step = splu(J).solve(delta)
        except (ValueError, RuntimeError) as exc:
            return Result("numerical_failure", False, V, iteration, trace, [f"{exc}; worst node {worst}"], {})
        if iteration == 0:
            trace[-1] |= {"mismatch": delta.tolist(), "increment": step.tolist(),
                          "jacobian_diagonal_of_worst_node": _own_entries(J, snapshot, worst, p_nodes, q_nodes, angle_vars, magnitude_vars)}
        angles[angle_vars] += step[:len(angle_vars)]
        updates = step[len(angle_vars):len(angle_vars) + len(magnitude_vars)]
        cap = options.nr_max_voltage_step_pu
        magnitudes[magnitude_vars] += updates if cap is None else np.clip(updates, -cap, cap)
        if share is not None:
            imbalance += step[-1]
        if np.any(magnitudes <= 0) or not np.all(np.isfinite(magnitudes)):
            return Result("numerical_failure", False, V, iteration, trace, [f"Nonpositive or invalid voltage; worst node {worst}"], {})
    return Result("not_converged", False, V, options.max_iterations_inner, trace,
                  [f"Iteration budget exhausted; worst node {trace[-1]['worst_node']}"], {})


def _own_entries(J, snapshot, name, p_nodes, q_nodes, angle_vars, magnitude_vars):
    """dP/dangle, dP/dV, dQ/dangle and dQ/dV of one node, for the worked first iteration."""
    node = snapshot.node_ids.index(name)
    rows = {"P": np.flatnonzero(p_nodes == node), "Q": len(p_nodes) + np.flatnonzero(q_nodes == node)}
    columns = {"angle": np.flatnonzero(angle_vars == node), "V": len(angle_vars) + np.flatnonzero(magnitude_vars == node)}
    return {f"d{r}/d{c}": float(J[rows[r][0], columns[c][0]]) for r in rows for c in columns if len(rows[r]) and len(columns[c])}
