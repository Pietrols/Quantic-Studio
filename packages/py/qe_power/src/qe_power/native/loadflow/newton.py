"""Native sparse polar Newton-Raphson for compiled constant-power models."""
import math
from dataclasses import dataclass

import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus

from .flows import branch_flows
from .mismatch import jacobian, mismatch


@dataclass(frozen=True)
class Result:
    status: str
    valid: bool
    voltage: np.ndarray | None
    iterations: int
    trace: list
    diagnostics: list
    flows: dict


def solve_nr(snapshot, options):
    """Reject unsupported controls and never return a failed iterate as valid."""
    if (not math.isfinite(options.tolerance_mva) or options.tolerance_mva <= 0
            or options.max_iterations_inner < 1 or options.consider_q_limits
            or (options.nr_max_voltage_step_pu is not None
                and (not math.isfinite(options.nr_max_voltage_step_pu) or options.nr_max_voltage_step_pu <= 0))):
        return Result("invalid_options", False, None, 0, [], ["Unsupported or invalid options; Q-limit loop not implemented"], {})
    Y = build_ybus(snapshot)
    graph = Y.copy()
    graph.setdiag(0)
    graph.eliminate_zeros()
    _, labels = connected_components(graph, directed=False)
    for label in set(labels):
        slack = [i for i, kind in enumerate(snapshot.kinds) if kind == "slack" and labels[i] == label]
        if len(slack) != 1:
            return Result("invalid_topology", False, None, 0, [], ["Exactly one slack required in each island"], {})
    pv_pq = np.array([i for i, kind in enumerate(snapshot.kinds) if kind != "slack"], dtype=int)
    pq = np.array([i for i, kind in enumerate(snapshot.kinds) if kind == "pq"], dtype=int)
    V = snapshot.vm * np.exp(1j * snapshot.va)
    trace = []
    for iteration in range(options.max_iterations_inner + 1):
        delta, _ = mismatch(Y, V, snapshot.p, snapshot.q, pv_pq, pq)
        norm = float(np.max(np.abs(delta), initial=0))
        worst = None
        if len(delta):
            k = int(np.argmax(np.abs(delta)))
            worst = snapshot.node_ids[pv_pq[k] if k < len(pv_pq) else pq[k - len(pv_pq)]]
        trace.append({"iteration": iteration, "max_mismatch_pu": norm, "worst_node": worst})
        if not np.isfinite(norm):
            return Result("numerical_failure", False, V, iteration, trace, ["Non-finite mismatch"], {})
        if norm * snapshot.base_mva <= options.tolerance_mva:
            return Result("converged", True, V, iteration, trace, [], branch_flows(snapshot, V))
        if iteration == options.max_iterations_inner:
            break
        try:
            J = jacobian(Y, V, pv_pq, pq)
            step = splu(J).solve(delta)
        except (ValueError, RuntimeError) as exc:
            return Result("numerical_failure", False, V, iteration, trace, [str(exc)], {})
        angles, magnitudes = np.angle(V), np.abs(V)
        angles[pv_pq] += step[:len(pv_pq)]
        updates = step[len(pv_pq):]
        cap = options.nr_max_voltage_step_pu
        if cap is not None:
            updates = np.clip(updates, -cap, cap)
        magnitudes[pq] += updates
        if np.any(magnitudes <= 0) or not np.all(np.isfinite(magnitudes)):
            return Result("numerical_failure", False, V, iteration, trace, ["Nonpositive or invalid voltage"], {})
        if iteration == 0:
            trace[-1]["mismatch"] = delta.tolist()
            trace[-1]["increment"] = step.tolist()
        V = magnitudes * np.exp(1j * angles)
    return Result("not_converged", False, V, options.max_iterations_inner, trace,
                  [f"Iteration budget exhausted; worst node {trace[-1]['worst_node']}"], {})
