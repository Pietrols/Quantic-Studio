"""Solve every energised island on its own and merge the results (PLAN.md WP-3.13).

for each island:
    no reference           -> unsupplied: no voltage, named in the diagnostics
    several references     -> not solved, the whole result is invalid
    exactly one reference  -> starting angles, then the chosen solver with its controls
merge voltages, branch flows, traces and diagnostics in network order
"""
from collections import deque
from dataclasses import dataclass, field, replace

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
    state: dict = field(default_factory=dict)  # final tap positions and limited machines


def neighbours_of(snapshot, skip=None):
    """Per node, the (other node, angle turn) of every branch except skip."""
    neighbours = [[] for _ in snapshot.node_ids]
    for branch in snapshot.branches:
        if branch.id != skip:
            neighbours[branch.i].append((branch.j, -branch.shift_rad))
            neighbours[branch.j].append((branch.i, branch.shift_rad))
    return neighbours


def start_angles(snapshot, reference):
    """Angles for zero branch flow: theta_i - theta_j = shift along each branch.

    A star-delta transformer turns every node behind it by its vector group (150
    degrees for clock number 5). Starting those nodes at zero puts Newton outside
    its convergence region. Without phase shifts this is the ordinary flat start
    at the reference angle. In a loop with unequal shifts the shortest path wins,
    which is enough for a starting point.
    """
    neighbours = neighbours_of(snapshot)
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

    def pick(array):
        return None if array is None else array[nodes]

    part = replace(
        snapshot, node_ids=tuple(snapshot.node_ids[i] for i in nodes),
        terminal_to_node={t: local[i] for t, i in snapshot.terminal_to_node.items() if i in local},
        nominal_kv=snapshot.nominal_kv[nodes],
        branches=tuple(replace(b, i=local[b.i], j=local[b.j]) for b in snapshot.branches if b.id in wanted),
        shunts=tuple((local[i], y) for i, y in snapshot.shunts if i in local),
        p=snapshot.p[nodes], q=snapshot.q[nodes], vm=snapshot.vm[nodes], va=snapshot.va[nodes],
        kinds=tuple(island.kinds[i] for i in range(len(nodes))),
        load_terms=tuple((local[t[0]], *t[1:]) for t in snapshot.load_terms if t[0] in local),
        q_low=pick(snapshot.q_low), q_high=pick(snapshot.q_high), generation=pick(snapshot.generation),
        grid_slack=tuple(snapshot.grid_slack[i] for i in nodes) if snapshot.grid_slack else (),
        remote=tuple((local[g], local[c]) for g, c in snapshot.remote if g in local and c in local),
        taps=tuple(replace(t, node=local[t.node]) for t in snapshot.taps if t.branch in wanted and t.node in local),
        banks=tuple(replace(b, bus=local[b.bus], node=local[b.node]) for b in snapshot.banks if b.bus in local and b.node in local),
    )
    return part


def _crossing_controls(snapshot, island):
    """Controls whose target is no longer connected to them."""
    inside, wanted = set(island.nodes), set(island.branches)
    broken = [snapshot.node_ids[g] for g, c in snapshot.remote if g in inside and c not in inside]
    broken += [t.id for t in snapshot.taps if t.branch in wanted and t.node not in inside]
    return broken + [b.id for b in snapshot.banks if b.bus in inside and b.node not in inside]


def solve_islands(snapshot, solve_one, automatic_reference=False, start=None):
    """Apply solve_one(island_snapshot, start_voltage) -> Result to each island with one reference."""
    voltage = np.full(len(snapshot.node_ids), complex(np.nan, np.nan))
    flows = {branch.id: None for branch in snapshot.branches}
    trace, notes, failures, iterations, solved, unsupplied = [], [], [], 0, 0, False
    has_voltage, state = False, {}
    for island in find_islands(snapshot, automatic_reference):
        names = ", ".join(snapshot.node_ids[i] for i in island.nodes)
        if island.status != "supplied":
            notes.append(f"{island.status}: {names}")
            if island.status == "unsupplied":
                unsupplied = True
            else:
                failures.append("invalid_topology")
            continue
        reference = snapshot.node_ids[island.reference]
        notes += island.notes
        broken = _crossing_controls(snapshot, island)
        if broken:
            notes.append(f"island {reference}: controlled terminal is in another island for " + ", ".join(broken))
            failures.append("invalid_topology")
            continue
        part = _subset(snapshot, island)
        guess = part.vm * np.exp(1j * start_angles(part, island.nodes.index(island.reference)))
        if start is not None:
            known = np.asarray(start)[list(island.nodes)]
            guess = np.where(np.isfinite(known), known, guess)
        result = solve_one(part, guess)
        for key, value in result.state.items():
            state.setdefault(key, {}).update(value)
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
                  flows if solved else {}, state)
