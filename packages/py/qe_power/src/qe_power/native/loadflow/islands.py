"""Solve every energised island on its own and merge the results (PLAN.md WP-3.13).

for each island:
    no reference           -> unsupplied: no voltage, named in the diagnostics
    several references     -> not solved, the whole result is invalid
    exactly one reference  -> starting angles, then the chosen solver
merge voltages, branch flows, traces and diagnostics in network order
"""
from collections import deque
from dataclasses import dataclass, replace

import numpy as np

from qe_power.native.topology import find_islands


@dataclass(frozen=True)
class Result:
    """status: converged, partial (some nodes unsupplied) or the failure found.

    valid means every energised island converged. Unsupplied nodes then carry NaN
    voltage and their branches carry None, never an invented number.
    """

    status: str
    valid: bool
    voltage: np.ndarray | None
    iterations: int
    trace: list
    diagnostics: list
    flows: dict


def start_angles(snapshot, reference):
    """Angles for zero branch flow: theta_i - theta_j = shift along each branch.

    A star-delta transformer turns every node behind it by its vector group (150
    degrees for clock number 5). Starting those nodes at zero puts Newton outside
    its convergence region. Without phase shifts this is the ordinary flat start
    at the reference angle. In a loop with unequal shifts the shortest path wins,
    which is enough for a starting point.
    """
    neighbours = [[] for _ in snapshot.node_ids]
    for branch in snapshot.branches:
        neighbours[branch.i].append((branch.j, -branch.shift_rad))
        neighbours[branch.j].append((branch.i, branch.shift_rad))
    angles = np.full(len(snapshot.node_ids), snapshot.va[reference])
    seen, queue = {reference}, deque([reference])
    while queue:
        i = queue.popleft()
        for j, turn in neighbours[i]:
            if j not in seen:
                seen.add(j)
                angles[j] = angles[i] + turn
                queue.append(j)
    return angles


def _subset(snapshot, island):
    nodes = np.array(island.nodes, dtype=int)
    local = {node: k for k, node in enumerate(island.nodes)}
    wanted = set(island.branches)
    part = replace(
        snapshot, node_ids=tuple(snapshot.node_ids[i] for i in nodes),
        terminal_to_node={t: local[i] for t, i in snapshot.terminal_to_node.items() if i in local},
        nominal_kv=snapshot.nominal_kv[nodes],
        branches=tuple(replace(b, i=local[b.i], j=local[b.j]) for b in snapshot.branches if b.id in wanted),
        shunts=tuple((local[i], y) for i, y in snapshot.shunts if i in local),
        p=snapshot.p[nodes], q=snapshot.q[nodes], vm=snapshot.vm[nodes], va=snapshot.va[nodes],
        kinds=tuple(snapshot.kinds[i] for i in nodes),
    )
    return replace(part, va=start_angles(part, local[island.reference]))


def solve_islands(snapshot, solve_one):
    """Apply solve_one(island_snapshot) -> Result to each island with one reference."""
    voltage = np.full(len(snapshot.node_ids), complex(np.nan, np.nan))
    flows = {branch.id: None for branch in snapshot.branches}
    trace, notes, failures, iterations, solved, unsupplied = [], [], [], 0, 0, False
    has_voltage = False
    for island in find_islands(snapshot):
        names = ", ".join(snapshot.node_ids[i] for i in island.nodes)
        if island.status != "supplied":
            notes.append(f"{island.status}: {names}")
            if island.status == "unsupplied":
                unsupplied = True
            else:
                failures.append("invalid_topology")
            continue
        reference = snapshot.node_ids[island.reference]
        result = solve_one(_subset(snapshot, island))
        iterations = max(iterations, result.iterations)
        trace += [{**entry, "reference": reference} for entry in result.trace]
        notes += [f"island {reference}: {text}" for text in result.diagnostics]
        if result.voltage is not None:
            voltage[list(island.nodes)] = result.voltage
            has_voltage = True
        if result.valid:
            solved += 1
            flows.update(result.flows)
        else:
            failures.append(result.status)
    if not solved and not failures:
        failures.append("invalid_topology")
        notes.append("No island has a reference source")
    status = failures[0] if failures else "partial" if unsupplied else "converged"
    return Result(status, not failures, voltage if has_voltage else None, iterations, trace, notes,
                  flows if solved else {})
