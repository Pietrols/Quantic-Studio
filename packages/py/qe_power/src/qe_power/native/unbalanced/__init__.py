"""Load flow with unequal loads per phase (WP-3.30).

Lines, transformers and machines are alike in all phases, so the three sequence networks do not touch each other. Only the
unequal loads couple them:

    repeat
        phase voltages from V0, V1, V2                  -> current of every phase of every load -> I0, I1, I2
        positive sequence   ordinary load flow, each load drawing the power V1 conj(I1)
        negative sequence   Y2 V2 = -I2                  grid and machines are only impedances here
        zero sequence       Y0 V0 = -I0                  needs a path to earth
    until no voltage changes any more

The networks and the winding shifts are those of the fault engine, see docs/learning/sequence-networks-and-faults.md.
"""
import math
from dataclasses import replace

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core.network import CONNECTIONS
from qe_power.native.fault import PHASES
from qe_power.native.fault.network import FaultNetwork, turned
from qe_power.native.fault.sources import sources_of
from qe_power.native.fault.zero import zero_parts
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.study import StudyError, column, fact, prepared, table

ROUNDS, TOLERANCE = 200, 1e-9
SEQUENCES = np.linalg.inv(PHASES)
DELTA = np.array([[1, -1, 0], [0, 1, -1], [-1, 0, 1]])  # a to b, b to c, c to a
EXPONENT = {"constant_impedance": 2.0, "constant_current": 1.0, "constant_power": 0.0}
ASSUMPTIONS = [
    "Lines, transformers and machines are the same in every phase; only loads differ. Untransposed lines and single-phase branches are not covered",
    "The reference source holds a balanced positive-sequence voltage. In negative and zero sequence, grid and machines are their short-circuit impedances",
    "Motors draw their scheduled power in positive sequence and have their locked-rotor impedance in negative sequence",
    "Loads that are not listed are balanced and connected in delta. Shunt banks have no earthed star point",
]


def _terms(row):
    """[(P, Q, P exponent, Q exponent)] of one load, in MW and Mvar."""
    p, q = row["p_mw"], row["q_mvar"]
    if row["model"] == "exponential":
        return [(p, q, row["p_exponent"], row["q_exponent"])]
    if row["model"] == "zip":
        return [(p * a, q * b, e, e) for a, b, e in zip(row["p_zip"], row["q_zip"], (2.0, 1.0, 0.0), strict=True)]
    e = EXPONENT[row["model"]]
    return [(p, q, e, e)]


def _load_currents(load, phases):
    """Line currents drawn in phases a, b, c per unit, for phase voltages to earth per unit."""
    star, shares, terms = load["star"], load["shares"], load["terms"]
    across = phases if star else DELTA @ phases
    size = np.abs(across) / (1 if star else math.sqrt(3))
    # Three-phase power per unit is the mean of the three phase products, hence the factor 3.
    power = sum(3 * shares * (p * size ** a + 1j * q * size ** b) for p, q, a, b in terms)
    current = np.conj(power / across)
    return current if star else DELTA.T @ current


class _Loads:
    def __init__(self, model, snapshot, command):
        listed, base = {row["load_id"]: row for row in command["phase_loads"]}, snapshot.base_mva
        self.rows = []
        for row in model["loads"]:
            node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
            own = listed.get(row["id"])
            if row.get("out_of_service") or node is None:
                if own:
                    raise StudyError(f"{row['id']} is not in service in this study")
                continue
            shares = np.array([own[f"share_{p}_percent"] for p in "abc"]) / 100 if own else np.full(3, 1 / 3)
            self.rows.append({"id": row["id"], "node": node, "star": bool(own) and own["connection"] == "star", "shares": shares,
                              "terms": [(p / base, q / base, a, b) for p, q, a, b in _terms(row)]})

    def drawn(self, sequence_voltages, alive):
        """Sequence currents (3, nodes) of all loads, columns in the order zero, positive, negative."""
        total = np.zeros((3, sequence_voltages.shape[1]), dtype=complex)
        for load in self.rows:
            if alive[load["node"]]:
                total[:, load["node"]] += SEQUENCES @ _load_currents(load, PHASES @ sequence_voltages[:, load["node"]])
        return total


def _negative(snapshot, sources, alive):
    rows, cols, values = [], [], []

    def put(i, j, y):
        rows.append(i)
        cols.append(j)
        values.append(y)

    for b in snapshot.branches:
        a, c, d, e = turned(b.stamp)
        for i, j, y in ((b.i, b.i, a), (b.i, b.j, c), (b.j, b.i, d), (b.j, b.j, e)):
            put(i, j, y)
    for node, y in snapshot.shunts:
        put(node, node, y)
    for s in sources:
        if s.z2 is not None:
            put(s.node, s.node, 1 / s.z2)
    for node in np.flatnonzero(~alive):  # without supply nothing flows
        put(node, node, 1.0)
    size = len(snapshot.node_ids)
    return splu(coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsc())


class _Zero:
    """Voltages of the zero-sequence networks that carry current. Each needs a path to earth."""

    def __init__(self, network):
        self.network = network

    def solve(self, drawn, names):
        voltage, done = np.zeros(len(drawn), dtype=complex), set()
        for node in np.flatnonzero(np.abs(drawn) > 1e-12):
            group = self.network.zero_of[node]
            if group in done:
                continue
            done.add(group)
            parts, solved, nodes, _ = self.network.zero_at(node)
            missing = [f"{p.element}: {p.missing}" for p in parts if p.missing]
            if missing:
                raise StudyError(f"The neutral current at {names[node]} needs zero-sequence data. " + "; ".join(missing))
            if solved is None or not any(p.to_earth for p in parts):
                raise StudyError(f"The star-connected load at {names[node]} has no path for its neutral current. Earth a star point of its supply, or connect the load in delta")
            voltage += solved.solve({n: -drawn[n] for n in nodes})
        return voltage


def unbalanced_study(model, command, grid_ids, progress):
    snapshot, notes = prepared(model, grid_ids)
    fault_level = "max" if all(g.get("s_sc_max_mva") for g in model["external_grids"]) else "min"
    sources = sources_of(model, snapshot, fault_level, lambda kv: 1.0, True)
    if sources.diagnostics:
        raise StudyError(diagnostics=sources.diagnostics)
    options, loads = Options(1e-9 * snapshot.base_mva, 50), _Loads(model, snapshot, command)
    first = solve_nr(snapshot, options)
    if not first.valid:
        raise StudyError("The balanced load flow does not converge: " + "; ".join(first.diagnostics))
    alive = np.isfinite(first.voltage)
    # Everything but the loads keeps its place in the positive-sequence network; the loads are put in again every round.
    p, q = snapshot.p.copy(), snapshot.q.copy()
    for row in model["loads"]:
        node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
        if not row.get("out_of_service") and node is not None and row["model"] == "constant_power":
            p[node] += row["p_mw"] / snapshot.base_mva
            q[node] += row["q_mvar"] / snapshot.base_mva
    network = FaultNetwork(snapshot, sources.value, True, zero_parts(model, snapshot, sources.value, fault_level))
    zero, negative = _Zero(network), _negative(snapshot, sources.value, alive)
    voltages = np.zeros((3, len(first.voltage)), dtype=complex)
    voltages[1] = first.voltage
    for number in range(1, ROUNDS + 1):
        drawn = loads.drawn(voltages, alive)
        power = np.where(alive, np.nan_to_num(voltages[1]), 0) * np.conj(drawn[1])
        positive = solve_nr(replace(snapshot, p=p - power.real, q=q - power.imag, load_terms=()), options, voltages[1])
        if not positive.valid:
            raise StudyError("No solution: the positive-sequence load flow stops converging with the unbalanced loads")
        fresh = np.array([zero.solve(drawn[0], snapshot.node_ids), positive.voltage, negative.solve(np.where(alive, -drawn[2], 0))])
        change = float(np.nanmax(np.abs(fresh - voltages)))
        voltages = fresh
        progress(number, ROUNDS, f"largest voltage change {change:.1e} pu")
        if change < TOLERANCE:
            break
    else:
        raise StudyError(f"The voltages still move by {change:.1e} pu after {ROUNDS} rounds. The unbalanced load is too large for this network")
    return _present(model, snapshot, network, command, voltages, alive, number, positive), notes


def _branch_currents(snapshot, network, voltages, loads_zero):
    """{(element, side): phase currents in kA leaving the terminal into the element}."""
    found, ka = {}, snapshot.base_mva / math.sqrt(3) / snapshot.nominal_kv

    def add(key, sequence, value):
        found.setdefault(key, np.zeros(3, dtype=complex))[sequence] += value

    for b in snapshot.branches:
        sides = (b.id.split("#")[1], None) if "#" in b.id else CONNECTIONS[b.kind]
        for sequence, (a, c, d, e) in ((1, b.stamp), (2, turned(b.stamp))):
            v = voltages[sequence]
            add((b.element, sides[0]), sequence, (a * v[b.i] + c * v[b.j]) * ka[b.i])
            if sides[1]:
                add((b.element, sides[1]), sequence, (d * v[b.i] + e * v[b.j]) * ka[b.j])
    if loads_zero:
        for part in network.parts:
            if part.y is not None and part.kind in ("lines", "series_reactors", "transformers_2w", "transformers_3w"):
                for k, node in enumerate(part.nodes):
                    add((part.element, part.sides[k]), 0, sum(part.y[k, m] * voltages[0][other] for m, other in enumerate(part.nodes)) * ka[node])
    return {key: (PHASES @ value, 3 * value[0]) for key, value in found.items()}


def _present(model, snapshot, network, command, voltages, alive, rounds, positive):
    limit, terminals, violations = command["max_unbalance_percent"], [], []
    for name, node in snapshot.terminal_to_node.items():
        if not alive[node]:
            terminals.append((name, [name, *[None] * 5]))
            continue
        v = np.abs(PHASES @ voltages[:, node])
        unbalance, zero = (100 * float(abs(voltages[k, node]) / abs(voltages[1, node])) for k in (2, 0))
        terminals.append((name, [name, *map(float, v), unbalance, zero]))
        if limit is not None and unbalance > limit:
            violations.append({"element_id": name, "kind": "voltage unbalance", "value": unbalance, "limit": limit, "unit": "%"})
    rated = {}
    for b in snapshot.branches:
        sides = (b.id.split("#")[1], None) if "#" in b.id else CONNECTIONS[b.kind]
        rated.update({(b.element, side): ka for side, ka in zip(sides, b.rated_ka, strict=True) if side})
    branches = []
    for (element, side), (phases, earth) in _branch_currents(snapshot, network, voltages, np.any(voltages[0])).items():
        if not np.all(np.isfinite(phases)):
            continue
        size = np.abs(phases) * 1000
        most = float(size.max())
        branches.append((element, [element, side, *map(float, size), float(abs(earth) * 1000), 100 * most / rated[element, side] / 1000 if rated.get((element, side)) else None]))
    dead = without_supply(model, {"terminals": [{"terminal_id": t, "supplied": bool(alive[k])} for t, k in snapshot.terminal_to_node.items()]})
    worst = max((t for t in terminals if t[1][4] is not None), key=lambda t: t[1][4])
    return {
        "method": "sequence_components", "limits_checked": limit is not None or bool(dead), "violations": dead + violations,
        "summary": [fact("Largest voltage unbalance", worst[1][4], "%", 3), fact("at", worst[0]), fact("Rounds", str(rounds))],
        "tables": [
            table("Terminal voltages", [column("Terminal"), column("Phase a", "pu", 4), column("Phase b", "pu", 4), column("Phase c", "pu", 4), column("Unbalance V2 / V1", "%", 3), column("Zero sequence V0 / V1", "%", 3)],
                  terminals, "Phase to earth, per unit of nominal voltage over sqrt(3). A dash means no supply."),
            table("Branch currents", [column("Element"), column("Side"), column("Phase a", "A", 1), column("Phase b", "A", 1), column("Phase c", "A", 1), column("Neutral or earth", "A", 1), column("Loading", "%", 1)], branches,
                  "Loading is that of the phase with the largest current."),
        ],
        "working": ["Unbalance = V2 / V1", "S1 = V1 conj(I1), Y2 V2 = -I2, Y0 V0 = -I0"], "assumptions": ASSUMPTIONS,
    }
