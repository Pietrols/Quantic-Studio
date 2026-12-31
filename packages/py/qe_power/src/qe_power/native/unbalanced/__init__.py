"""Load flow with unequal loads per phase (WP-3.30).

Most lines, transformers and machines are alike in all phases, so the three sequence networks do not touch each other. Only the
unequal loads couple them, and lines that are not transposed:

    repeat
        phase voltages from V0, V1, V2                  -> current of every phase of every load -> I0, I1, I2
        positive sequence   ordinary load flow, each load drawing the power V1 conj(I1)
        negative sequence   Y2 V2 = -I2                  grid and machines are only impedances here
        zero sequence       Y0 V0 = -I0                  needs a path to earth
    until no voltage changes any more

A line that is not transposed stays in the three networks with its mean values. What its real matrix carries beyond that is one
more current drawn at one end and returned at the other:

    dI = (A^-1 Y_abc A - diag(y0, y1, y2)) (V_from - V_to)

The networks and the winding shifts are those of the fault engine, see docs/learning/sequence-networks-and-faults.md.
"""
import math
from dataclasses import replace

import numpy as np
from qe_core.validation import diagnostic
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core.equipment import flat
from qe_power.native.core.network import CONNECTIONS
from qe_power.native.fault import PHASES
from qe_power.native.fault.network import FaultNetwork, Sequence, turned
from qe_power.native.fault.sources import sources_of
from qe_power.native.fault.zero import zero_parts
from qe_power.native.guard import above
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.study import StudyError, column, fact, prepared, table

ROUNDS, TOLERANCE = 200, 1e-9
MATRIX_MARGIN = 1e-6  # numerical, not a rule of any standard: an eigenvalue this small beside the largest counts as zero
RESISTANCE_ROUNDOFF = 32 * np.finfo(float).eps  # allow only eigensolver roundoff relative to R, not to reactance
SEQUENCES = np.linalg.inv(PHASES)
DELTA = np.array([[1, -1, 0], [0, 1, -1], [-1, 0, 1]])  # a to b, b to c, c to a
EXPONENT = {"constant_impedance": 2.0, "constant_current": 1.0, "constant_power": 0.0}
ASSUMPTIONS = [
    "Transformers, machines and all lines without a matrix of their own are the same in every phase. Single-phase branches are not covered",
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


def _not_a_line(z):
    """Why this symmetric phase impedance matrix cannot belong to a line, or an empty text.

    With any currents I the losses are I* R I and the energy in the magnetic field is proportional to I* X I. Losses cannot be
    negative, so R has no negative eigenvalue. A field needs energy, so every eigenvalue of X is above zero, and then Z has an inverse.
    """
    if not np.all(np.isfinite(z)):
        return "the impedance matrix holds values that are not finite"
    r, x = np.linalg.eigvalsh(z.real), np.linalg.eigvalsh(z.imag)
    if x[0] <= MATRIX_MARGIN * x[-1]:
        return f"the reactances do not fit together. Some set of currents would need no magnetic field (smallest eigenvalue {x[0]:.3g} ohm/km, largest {x[-1]:.3g}). Check the values between the phases"
    # Losses depend on R alone. A large X must not hide a negative resistance mode.
    if r[0] < -RESISTANCE_ROUNDOFF * np.max(np.abs(r)):
        return f"the resistances do not fit together. Some set of currents would produce power instead of losses (smallest eigenvalue {r[0]:.3g} ohm/km). Check the values between the phases"
    return ""


class _Untransposed:
    """Lines with a phase impedance matrix, as the difference from their mean."""

    def __init__(self, command):
        self.rows = {row["line_id"]: np.array([[complex(row[f"r_{k}_ohm_per_km"], row[f"x_{k}_ohm_per_km"]) for k in line] for line in (("aa", "ab", "ca"), ("ab", "bb", "bc"), ("ca", "bc", "cc"))])
                     for row in command.get("untransposed_lines") or []}
        problems = [diagnostic("LINE_MATRIX", f"{name}: {why}", "line", name, "untransposed_lines") for name, z in self.rows.items() if (why := _not_a_line(z))]
        if problems:
            raise StudyError(diagnostics=problems)

    def averaged(self, model):
        """The network with mean values in these lines: self minus mutual, and self plus twice the mutual in zero sequence."""
        if not self.rows:
            return model
        lines = []
        for row in model["lines"]:
            if row["id"] in self.rows:
                z = self.rows[row["id"]]
                own, mutual = np.trace(z) / 3, (z.sum() - np.trace(z)) / 6
                data = flat(model, "lines", row)
                if data.get("length_km") is None:
                    raise StudyError(f"{row['id']}: an impedance matrix per km needs the length of the line")
                charge = {"b_us_per_km": data.get("b_us_per_km") or 0, "b0_us_per_km": data.get("b0_us_per_km") or 0}
                if data.get("b_pu"):
                    raise StudyError(f"{row['id']}: give its charging in uS/km beside an impedance matrix per km")
                data = {k: v for k, v in data.items() if not k.endswith("_pu") and k != "operating_temperature_celsius"} | charge
                row = data | {"r_ohm_per_km": (own - mutual).real, "x_ohm_per_km": (own - mutual).imag, "r0_ohm_per_km": (own + 2 * mutual).real, "x0_ohm_per_km": (own + 2 * mutual).imag}
            lines.append(row)
        return {**model, "lines": lines}

    def place(self, model, snapshot):
        self.parts = []
        for row in model["lines"]:
            z = self.rows.get(row["id"])
            branch = next((b for b in snapshot.branches if b.element == row["id"]), None)
            if z is None or branch is None:
                continue
            scale = row.get("parallel", 1) * float(snapshot.nominal_kv[branch.i]) ** 2 / snapshot.base_mva / row["length_km"]
            mean = np.diag([1 / complex(row["r0_ohm_per_km"], row["x0_ohm_per_km"]), *[1 / complex(row["r_ohm_per_km"], row["x_ohm_per_km"])] * 2])
            self.parts.append((row["id"], branch.i, branch.j, scale * (SEQUENCES @ np.linalg.inv(z) @ PHASES - mean)))

    def drawn(self, voltages, alive):
        total = np.zeros_like(voltages)
        for _, i, j, y in self.parts:
            if alive[i] and alive[j]:
                current = y @ (voltages[:, i] - voltages[:, j])
                total[:, i] += current
                total[:, j] -= current
        return total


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
            parts, solved, nodes, entries = self.network.zero_at(node)
            missing = [f"{p.element}: {p.missing}" for p in parts if p.missing]
            if missing:
                raise StudyError(f"The neutral current at {names[node]} needs zero-sequence data. " + "; ".join(missing))
            if entries and not any(p.to_earth for p in parts) and abs(sum(drawn[n] for n in nodes)) < 1e-9:
                # Nothing flows to earth: the lines only shift the star point. The mean of its voltage is set to zero.
                solved = Sequence(nodes, len(drawn), [*entries, *((n, n, 1e-7) for n in nodes)])
            if solved is None or not (any(p.to_earth for p in parts) or abs(sum(drawn[n] for n in nodes)) < 1e-9):
                raise StudyError(f"The star-connected load at {names[node]} has no path for its neutral current. Earth a star point of its supply, or connect the load in delta")
            voltage += solved.solve({n: -drawn[n] for n in nodes})
        return voltage


def unbalanced_study(model, command, grid_ids, progress):
    matrices = _Untransposed(command)
    model = matrices.averaged(model)
    snapshot, notes = prepared(model, grid_ids)
    matrices.place(model, snapshot)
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
        drawn = loads.drawn(voltages, alive) + matrices.drawn(voltages, alive)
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
    return _present(model, snapshot, network, command, voltages, alive, number, matrices), notes


def _branch_currents(snapshot, network, voltages, loads_zero, matrices):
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
    for element, i, j, y in matrices.parts:
        more = y @ (voltages[:, i] - voltages[:, j])
        for sequence in range(3):
            add((element, "from"), sequence, more[sequence] * ka[i])
            add((element, "to"), sequence, -more[sequence] * ka[j])
    return {key: (PHASES @ value, 3 * value[0]) for key, value in found.items()}


def _present(model, snapshot, network, command, voltages, alive, rounds, matrices):
    limit, terminals, violations, angles = command["max_unbalance_percent"], [], [], []
    for name, node in snapshot.terminal_to_node.items():
        if not alive[node]:
            terminals.append((name, [name, *[None] * 5]))
            angles.append((name, [name, *[None] * 6]))
            continue
        own = PHASES @ voltages[:, node]
        v = np.abs(own)
        angles.append((name, [name, *(float(x) for u in own for x in (abs(u), math.degrees(np.angle(u))))]))
        unbalance, zero = (100 * float(abs(voltages[k, node]) / abs(voltages[1, node])) for k in (2, 0))
        terminals.append((name, [name, *map(float, v), unbalance, zero]))
        if limit is not None and above(unbalance, limit):
            violations.append({"element_id": name, "kind": "voltage unbalance", "value": unbalance, "limit": limit, "unit": "%"})
    rated = {}
    for b in snapshot.branches:
        sides = (b.id.split("#")[1], None) if "#" in b.id else CONNECTIONS[b.kind]
        rated.update({(b.element, side): ka for side, ka in zip(sides, b.rated_ka, strict=True) if side})
    branches = []
    for (element, side), (phases, earth) in _branch_currents(snapshot, network, voltages, np.any(voltages[0]), matrices).items():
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
            table("Phase voltages with their angles", [column("Terminal"), *(c for p in "abc" for c in (column(f"Phase {p}", "pu", 4), column(f"Angle {p}", "deg", 2)))], angles,
                  "Phase to earth. The difference of two phases gives the voltage between them."),
        ],
        "working": ["Unbalance = V2 / V1", "S1 = V1 conj(I1), Y2 V2 = -I2, Y0 V0 = -I0"], "assumptions": ASSUMPTIONS,
    }
