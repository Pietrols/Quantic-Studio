"""A fault at a busbar or along a line, and the current of every element in all three sequences.

    a line with a fault at x percent becomes two lines of x and 100 - x percent with a new terminal between them
    an open breaker moves its end of the element to a terminal of its own, so the other end stays alive
    change of every node voltage = - (column of the inverse) * current of the fault, once per sequence
    current into an element = its stamp * that change
"""
import copy
import math

import numpy as np
from qe_core.validation import diagnostic

from qe_power.native.core.equipment import resolve
from qe_power.native.core.network import CONNECTIONS, _select
from qe_power.native.fault import EARTH, PHASES, _earth_problems, sequence_currents
from qe_power.native.fault.network import FaultNetwork
from qe_power.native.fault.sources import sources_of
from qe_power.native.fault.zero import zero_parts
from qe_power.native.loadflow.islands import start_angles
from qe_power.native.study import StudyError, prepared

TINY = 1e-9  # kA; below it nothing flows
CLOSED_SWITCH = 1e-7  # per unit of the network base: a switch with a relay needs an impedance, or its current has no value
WINDING = "~winding"  # the side of a transformer behind a fault at its terminals
PLACE, NEAR, FAR = "~fault", "~from", "~to"
PER_LENGTH = ("r_pu", "x_pu", "b_pu", "r0_pu", "x0_pu", "b0_pu")


def with_relay_switches(model, devices):
    """Closed switches that carry a relay become reactors too small to change any current."""
    chosen = {d["element_id"] for d in devices} & {row["id"] for row in model["switches"] if row["closed"] and not row.get("out_of_service")}
    if not chosen:
        return model
    model, level = copy.deepcopy(model), {t["id"]: t["nominal_kv"] for t in model["terminals"]}
    for row in [row for row in model["switches"] if row["id"] in chosen]:
        a, b = row["from"]["terminal"], row["to"]["terminal"]
        if level[a] != level[b]:
            raise StudyError(f"{row['id']}: a switch cannot join {level[a]:g} and {level[b]:g} kV")
        model["switches"].remove(row)
        ohm = CLOSED_SWITCH * level[a] ** 2 / model["base_mva"]
        model["series_reactors"].append({"id": row["id"], "name": row["name"], "from": row["from"], "to": row["to"], "r_ohm": 0.0, "x_ohm": ohm})
    return model


def _tap(model, fault):
    """A fault between the busbar and a winding: a piece without impedance carries the relay and ends at the fault."""
    kind, row = next((kind, row) for kind in ("transformers_2w", "transformers_3w") for row in model[kind] if row["id"] == fault["element_id"])
    if row.get("out_of_service"):
        raise StudyError(f"{fault['name']}: {row['id']} is out of service")
    side = fault["side"]
    busbar = next(t for t in model["terminals"] if t["id"] == row[side]["terminal"])
    model["terminals"].append(busbar | {"id": PLACE, "name": fault["name"]})
    model["series_reactors"].append({"id": row["id"] + NEAR, "name": row["name"], "from": row[side], "to": {"terminal": PLACE}, "r_ohm": 0.0,
                                     "x_ohm": CLOSED_SWITCH * busbar["nominal_kv"] ** 2 / model["base_mva"]})
    row[side] = row[side] | {"terminal": PLACE}
    return {(row["id"], side): (row["id"] + NEAR, "from")}


def active_rows(model, grid_ids):
    """The equipment that the calculation uses, per kind: nothing in other grids, and nothing that touches a terminal out of service."""
    return _select(model, {g["id"] for g in model["grids"]} if grid_ids is None else set(grid_ids))[1]


def _split(model, fault):
    """The faulted line as two lines. Returns {(line, side): (new id, side)}."""
    line = next(row for row in model["lines"] if row["id"] == fault["element_id"])
    if line.get("out_of_service"):
        raise StudyError(f"{fault['name']}: {line['id']} is out of service")
    data = resolve(model, "lines", line)
    if data.get("parallel", 1) > 1:
        raise StudyError(f"{fault['name']}: {line['id']} stands for {data['parallel']} circuits in parallel. Enter them as separate lines to put a fault on one of them")
    model["lines"].remove(line)
    ends = {t["id"]: t for t in model["terminals"]}
    middle = ends[line["from"]["terminal"]] | {"id": PLACE, "name": fault["name"]}
    model["terminals"].append(middle)
    share, moved = fault["position_percent"] / 100, {}
    for part, name, side in ((share, NEAR, "from"), (1 - share, FAR, "to")):
        row = copy.deepcopy(line) | {"id": line["id"] + name, "from": {"terminal": PLACE}, "to": {"terminal": PLACE}}
        row[side] = copy.deepcopy(line[side])
        if data.get("r_pu") is not None:
            source = data if "type_id" in line else row
            row = {k: v for k, v in source.items() if k not in ("type_id", "type_kind")} | {k: row[k] for k in ("id", "name", "from", "to")}
            row |= {k: row[k] * part for k in PER_LENGTH if row.get(k) is not None}
        else:
            row["length_km"] = data["length_km"] * part
        model["lines"].append(row)
        moved[line["id"], side] = row["id"], side
    return moved


class FaultPlace:
    """One fault, solved again for every set of open breakers. Motors no longer feed it."""

    def __init__(self, model, command, fault, grid_ids):
        self.command, self.fault, self.grid_ids = command, fault, grid_ids
        self.model = copy.deepcopy(model)
        for motor in self.model["asynchronous_machines"]:
            motor["out_of_service"] = True
        self.original, self.moved, self.terminal = model, {}, fault["element_id"]
        if fault["position_percent"] is not None:
            self._check_in_use()
            self.moved, self.terminal = _split(self.model, fault), PLACE
        elif fault.get("side"):
            self._check_in_use()
            self.moved, self.terminal = _tap(self.model, fault), PLACE
        self.back = {new: old for old, new in self.moved.items()}
        self.solved, self.voltages, self.notes, self.feeding = {}, {}, [], None

    def _check_in_use(self):
        """Half of a divided line would touch active terminals only, and take part although the whole line does not. A transformer as well."""
        name = self.fault["element_id"]
        rows = [(kind, row) for kind in CONNECTIONS for row in self.model[kind] if row["id"] == name and not row.get("out_of_service")]
        if rows and not any(row["id"] == name for row in active_rows(self.model, self.grid_ids)[rows[0][0]]):
            raise StudyError(f"{self.fault['name']}: {name} is left out of this study, because one of its terminals is out of service or in a grid that is not chosen")

    def row(self, element, side):
        """(kind, row, side) of an end of an element, in the network with the split line."""
        name, side = self.moved.get((element, side), (element, side))
        for kind in CONNECTIONS:
            for row in self.model[kind]:
                if row["id"] == name:
                    return kind, row, side
        raise StudyError(f"{element} is not part of this study")

    def outer(self, element, side):
        """The name in the undivided network of an end in the divided one."""
        return self.back.get((element, side), (element, side))

    def _opened(self, opened):
        model = copy.deepcopy(self.model)
        ends, new = {t["id"]: t for t in model["terminals"]}, []
        for element, side in opened:
            name, side = self.moved.get((element, side), (element, side))
            row = next(row for kind in CONNECTIONS for row in model[kind] if row["id"] == name)
            if side == "bus":
                row["out_of_service"] = True
                continue
            loose = ends[row[side]["terminal"]] | {"id": f"{name}~{side}~open"}
            new.append(loose)
            row[side] = row[side] | {"terminal": loose["id"]}
        model["terminals"] += new
        return model

    def at(self, opened=frozenset()):
        """(fault current in kA, {(element, side): (I0, I1, I2) in kA}, is the place still under voltage)."""
        if opened not in self.solved:
            self.solved[opened] = self._solve(self._opened(opened), opened)
        return self.solved[opened]

    def voltage_at(self, element, side, opened=frozenset()):
        """((V0, V1, V2) during the fault, V1 before it) in kV to earth at the busbar of a relay. None when the place is dead."""
        self.at(opened)
        _, row, end = self.row(element, side)
        return self.voltages.get(opened, {}).get(row[end]["terminal"])

    def _solve(self, model, opened):
        shot, notes = prepared(model, self.grid_ids)
        self.notes = self.notes or notes
        if self.terminal not in shot.terminal_to_node:
            raise StudyError(diagnostics=[diagnostic("UNKNOWN_TERMINAL", f"{self.terminal} is not in service in this study", "terminals", self.terminal, "id")])
        kind, voltage, case = self.fault["fault_type"], self.command["voltage_pu"], self.command["case"]
        earth, unbalanced = kind in EARTH, kind != "three_phase"
        sources = sources_of(model, shot, case, lambda kv: voltage, unbalanced)
        if sources.diagnostics:
            raise StudyError(diagnostics=sources.diagnostics)
        net = FaultNetwork(shot, sources.value, unbalanced, zero_parts(model, shot, sources.value, case) if earth else ())
        if self.feeding is None:  # a converter without fault current, or in the minimum case, feeds nothing
            self.feeding = {(s.kind, s.id) for s in net.sources if s.z1 is not None or s.current_pu}
        node = shot.terminal_to_node[self.terminal]
        if node not in net.island_of:
            return 0.0, {}, False
        if earth:
            errors, _ = _earth_problems(net, [self.terminal])
            if errors:
                raise StudyError(diagnostics=errors)
        angles = start_angles(shot, node)
        before, limited = voltage * np.exp(1j * (angles - angles[node])), {}
        for s in net.sources:
            if s.current_pu and net.island_of.get(s.node) == net.island_of[node]:
                limited[s.node] = limited.get(s.node, 0) - 1j * s.current_pu * before[s.node] / abs(before[s.node])
        lifted = net.one.solve(limited) if limited else np.zeros(len(before), dtype=complex)
        columns, zero = [net.one.solve({node: 1}), net.two.solve({node: 1})], net.zero_at(node)[1] if earth else None
        columns.insert(0, zero.solve({node: 1}) if zero else None)
        z0, z1, z2 = (None if c is None else c[node] for c in columns)
        zf = self.fault["fault_r_ohm"] / (float(shot.nominal_kv[node]) ** 2 / shot.base_mva)
        i1, i2, i0 = sequence_currents(kind, before[node] + lifted[node], z1, z2, z0, zf)
        if not all(np.isfinite([i0, i1, i2])):
            raise StudyError(f"{self.fault['name']}: the impedances add up to zero, so the current has no limit")
        nothing = np.zeros(len(before), dtype=complex)
        changes = [nothing if columns[0] is None else -columns[0] * i0, lifted - columns[1] * i1, -columns[2] * i2]
        if earth and zero is None:
            # Nothing flows to earth, so the fault moves the voltage of the whole network instead: Va = 0, or Vb = Vc = 0.
            v1, v2 = before[node] + changes[1][node], changes[2][node]
            changes[0] = net.floating(node, -(v1 + v2) if kind == "phase_to_earth" else v1)
        phase_kv = shot.nominal_kv / math.sqrt(3)
        self.voltages[opened] = {t: (np.array([changes[0][k], before[k] + changes[1][k], changes[2][k]]) * phase_kv[k], before[k] * phase_kv[k])
                                 for t, k in shot.terminal_to_node.items() if net.island_of.get(k) == net.island_of[node]}
        ka = shot.base_mva / math.sqrt(3) / shot.nominal_kv
        total = float(max(abs(PHASES @ np.array([i0, i1, i2]))) * ka[node])
        return total, self._through(net, changes, node, before, ka), True

    def _through(self, net, changes, node, before, ka):
        found = {}

        def put(element, side, sequence, value, at):
            if (element, side) in self.moved:
                place = element, side + WINDING  # behind the fault; the relay sits in front of it
            else:
                place = self.outer(element, side)
            found.setdefault(place, np.zeros(3, dtype=complex))[sequence] += value * ka[at]

        for branch, one, two in zip(net.snapshot.branches, net.stamps1, net.stamps2, strict=True):
            sides = (branch.id.split("#")[1], None) if "#" in branch.id else CONNECTIONS[branch.kind]
            for sequence, (a, b, c, d) in ((1, one), (2, two)):
                u, v = changes[sequence][branch.i], changes[sequence][branch.j]
                put(branch.element, sides[0], sequence, a * u + b * v, branch.i)
                if sides[1]:
                    put(branch.element, sides[1], sequence, c * u + d * v, branch.j)
        for s in net.sources:
            if net.island_of.get(s.node) == net.island_of[node]:
                if s.z1 is None:
                    put(s.id, "bus", 1, 1j * s.current_pu * before[s.node] / abs(before[s.node]), s.node)
                else:
                    put(s.id, "bus", 1, changes[1][s.node] / s.z1, s.node)
                    put(s.id, "bus", 2, changes[2][s.node] / s.z2, s.node)
        for part in net.zero_at(node)[0] if net.parts else ():
            for k, at in enumerate(part.nodes if part.y is not None else ()):
                put(part.element, part.sides[k], 0, sum(part.y[k, m] * changes[0][other] for m, other in enumerate(part.nodes)), at)
        return found


def amperes(sequence):
    """(largest phase current, residual current 3 I0) in A from (I0, I1, I2) in kA."""
    return float(max(abs(PHASES @ sequence))) * 1000, float(3 * abs(sequence[0])) * 1000
