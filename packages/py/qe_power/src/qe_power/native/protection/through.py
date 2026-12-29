"""Three-phase fault current through any element of the network, not only next to the fault."""
import math

import numpy as np
from qe_core.validation import diagnostic

from qe_power.native.core.network import CONNECTIONS
from qe_power.native.fault.network import FaultNetwork
from qe_power.native.fault.sources import sources_of
from qe_power.native.loadflow.islands import start_angles
from qe_power.native.study import StudyError, prepared


class ThroughFault:
    """Balanced faults on one network, with the currents of every element. Load current is neglected."""

    def __init__(self, model, command, grid_ids):
        self.voltage = command["voltage_pu"]
        self.snapshot, self.notes = prepared(model, grid_ids)
        sources = sources_of(model, self.snapshot, command["case"], lambda kv: self.voltage, False)
        if sources.diagnostics:
            raise StudyError(diagnostics=sources.diagnostics)
        self.network = FaultNetwork(self.snapshot, sources.value)

    def at(self, terminal):
        """(fault current in kA, {(element, side): kA}). Zero when no source reaches the place."""
        net, shot = self.network, self.snapshot
        if terminal not in shot.terminal_to_node:
            raise StudyError(diagnostics=[diagnostic("UNKNOWN_TERMINAL", f"{terminal} is not in service in this study", "terminals", terminal, "id")])
        node = shot.terminal_to_node[terminal]
        if node not in net.island_of:
            return 0.0, {}
        angles = start_angles(shot, node)
        before = self.voltage * np.exp(1j * (angles - angles[node]))
        limited = {}
        for s in net.sources:
            if s.current_pu and net.island_of.get(s.node) == net.island_of[node]:
                limited[s.node] = limited.get(s.node, 0) - 1j * s.current_pu * before[s.node] / abs(before[s.node])
        lifted = net.one.solve(limited) if limited else np.zeros(len(before), dtype=complex)
        column = net.one.solve({node: 1})
        current = (before[node] + lifted[node]) / column[node]
        change = lifted - column * current
        ka = shot.base_mva / math.sqrt(3) / shot.nominal_kv
        found = {}
        for branch, (a, b, c, d) in zip(shot.branches, net.stamps1, strict=True):
            sides = (branch.id.split("#")[1], None) if "#" in branch.id else CONNECTIONS[branch.kind]
            found[branch.element, sides[0]] = float(abs(a * change[branch.i] + b * change[branch.j]) * ka[branch.i])
            if sides[1]:
                found[branch.element, sides[1]] = float(abs(c * change[branch.i] + d * change[branch.j]) * ka[branch.j])
        for s in net.sources:
            inside = net.island_of.get(s.node) == net.island_of[node]
            drawn = s.current_pu if s.z1 is None else abs(change[s.node] / s.z1)
            found[s.id, "bus"] = float(drawn * ka[s.node]) if inside else 0.0
        return float(abs(current) * ka[node]), found

    def level(self, device, model):
        """Nominal voltage where a device sits."""
        for kind in CONNECTIONS:
            for row in model[kind]:
                if row["id"] == device["element_id"] and device["side"] in row:
                    return next(t["nominal_kv"] for t in model["terminals"] if t["id"] == row[device["side"]]["terminal"])
        raise StudyError(f"{device['id']}: {device['element_id']} has no side {device['side']}")
