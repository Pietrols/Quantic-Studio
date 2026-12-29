"""Balanced three-phase fault currents on network v1 (first part of WP-3.20).

Classical method: every source is a voltage behind its subtransient impedance and the
network before the fault is at one voltage with no load. This is not IEC 60909: there are
no correction factors, no peak and no thermal current (WP-3.21).

    build Y1 from branches without charging, plus 1/Z of every source
    factor Y1 once for all fault places
    for each faulted node k:
        z      = column k of inverse(Y1)          # one sparse solve
        Ik     = V / z[k]                         # Thevenin
        dV     = -z * Ik                          # change of every node voltage
        flows  = branch stamps times dV           # contribution of each branch and source

The equations are derived, with a case worked by hand, in
docs/learning/sequence-networks-and-faults.md.
"""
import math
from dataclasses import dataclass

import numpy as np
from qe_core.power import apply_scenario
from qe_core.validation import Diagnostic, Outcome, diagnostic
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core import compile_model
from qe_power.native.core.equipment import need, resolve
from qe_power.native.core.network import CONNECTIONS
from qe_power.native.loadflow.islands import start_angles
from qe_power.native.topology import find_islands

# Sources network v1 cannot describe yet. Leaving them out lowers the calculated current.
NOT_MODELLED = {
    "asynchronous_machines": "network v1 has no locked-rotor current",
    "static_generators": "network v1 has no converter fault current",
}


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    node: int
    z_pu: complex


def _grid_impedance(row, case, voltage_pu, base):
    """|Z| = V base / S, so a fault at the grid's own terminal gives the declared fault level."""
    level, rx = need(row, f"s_sc_{case}_mva", f"rx_{case}")
    x = voltage_pu * base / level / math.hypot(1, rx)
    return complex(rx * x, x)


def _machine_impedance(data, nominal_kv, base):
    """rdss_ohm + j xdss_pu on the machine rating, referred to the system base and node voltage."""
    sn, vn, x = need(data, "sn_mva", "vn_kv", "xdss_pu")
    r = (data.get("rdss_ohm") or 0) / (vn ** 2 / sn)
    return complex(r, x) * base / sn * (vn / nominal_kv) ** 2


def sources_of(model, snapshot, case="max", voltage_pu=1.0):
    """Fault sources in the study. A source without its data is an error, never a guess."""
    found, problems = [], []
    for kind in ("external_grids", "synchronous_machines", *NOT_MODELLED):
        for row in model[kind]:
            node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
            if node is None or row.get("out_of_service"):
                continue
            if kind in NOT_MODELLED:
                problems.append(Diagnostic(
                    "SOURCE_NOT_MODELLED", f"{row['id']} feeds no current into the fault here, because {NOT_MODELLED[kind]}. The real current is higher",
                    {"element_type": kind, "element_id": row["id"], "field": "bus"}, "warning"))
                continue
            try:
                if kind == "external_grids":
                    z = _grid_impedance(row, case, voltage_pu, snapshot.base_mva)
                else:
                    z = _machine_impedance(resolve(model, kind, row), snapshot.nominal_kv[node], snapshot.base_mva)
                if z == 0:
                    raise ValueError("Zero source impedance gives an infinite fault current")
                found.append(Source(row["id"], kind, node, z))
            except ValueError as exc:
                problems.append(diagnostic("MISSING_FAULT_DATA", f"{exc}, needed for the fault contribution", kind, row["id"], "short_circuit"))
    return Outcome(value=found, diagnostics=problems)


def series_stamp(branch):
    """The branch stamp without line charging, which the no-load assumption leaves out."""
    a, b, c, d = branch.stamp
    half = 0.5j * branch.charge_b_pu
    return a - half / branch.tap_ratio ** 2, b, c, d - half


def _side_names(branch):
    if "#" in branch.id:  # leg of a three-winding transformer; the other end is internal
        return branch.id.split("#")[1], None
    return CONNECTIONS[branch.kind]


class FaultNetwork:
    """The factored positive-sequence network, reused for every fault place."""

    def __init__(self, snapshot, sources):
        self.snapshot, self.sources = snapshot, sources
        self.stamps = [series_stamp(b) for b in snapshot.branches]
        self.island_of, fed = {}, {s.node for s in sources}
        for number, island in enumerate(find_islands(snapshot)):
            if fed & set(island.nodes):
                self.island_of.update((node, number) for node in island.nodes)
        self.nodes = sorted(self.island_of)
        self.local = {node: k for k, node in enumerate(self.nodes)}
        rows, cols, values = [], [], []
        for branch, stamp in zip(snapshot.branches, self.stamps, strict=True):
            if branch.i in self.local:
                i, j = self.local[branch.i], self.local[branch.j]
                rows += (i, i, j, j)
                cols += (i, j, i, j)
                values += stamp
        for source in sources:
            k = self.local[source.node]
            rows.append(k)
            cols.append(k)
            values.append(1 / source.z_pu)
        size = len(self.nodes)
        self.factor = splu(coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsc()) if size else None

    def fault(self, node, voltage_pu=1.0):
        """(Thevenin impedance, fault current, voltage change of every node), per unit."""
        unit = np.zeros(len(self.nodes), dtype=complex)
        unit[self.local[node]] = 1
        column = self.factor.solve(unit)
        z = column[self.local[node]]
        current = voltage_pu / z
        change = np.zeros(len(self.snapshot.node_ids), dtype=complex)
        change[self.nodes] = -column * current
        return complex(z), complex(current), change


def _current(value, kv, base):
    return {"i_ka": float(abs(value) * base / (math.sqrt(3) * kv)), "i_degree": float(np.degrees(np.angle(value))) if value else 0.0}


def _present(network, terminal, voltage_pu):
    snapshot = network.snapshot
    node, base = snapshot.terminal_to_node[terminal], snapshot.base_mva
    if node not in network.island_of:
        return {"terminal_id": terminal, "status": "no_source", "ik_ka": None, "sk_mva": None}
    z, current, change = network.fault(node, voltage_pu)
    kv = float(snapshot.nominal_kv[node])
    zbase = kv ** 2 / base
    branches = []
    for branch, (a, b, c, d) in zip(snapshot.branches, network.stamps, strict=True):
        if node not in (branch.i, branch.j):
            continue
        # Current out of the branch into the faulted node, hence the minus signs.
        ends = (-(a * change[branch.i] + b * change[branch.j]), -(c * change[branch.i] + d * change[branch.j]))
        for end, side, value in zip((branch.i, branch.j), _side_names(branch), ends, strict=True):
            if end == node and side:
                branches.append({"element_id": branch.element, "side": side} | _current(value, kv, base))
    sources = [{"element_id": s.id} | _current(-change[s.node] / s.z_pu, float(snapshot.nominal_kv[s.node]), base)
               for s in network.sources if network.island_of.get(s.node) == network.island_of[node]]
    before = voltage_pu * np.exp(1j * start_angles(snapshot, node))
    before *= np.conj(before[node]) / abs(before[node])  # the prefault voltage at the fault is the angle reference
    remaining = {t: float(abs(before[k] + change[k])) for t, k in snapshot.terminal_to_node.items()
                 if network.island_of.get(k) == network.island_of[node]}
    return {
        "terminal_id": terminal, "status": "solved", "ik_ka": _current(current, kv, base)["i_ka"],
        "sk_mva": float(abs(current) * base), "r_ohm": z.real * zbase, "x_ohm": z.imag * zbase,
        "at_fault": {"branches": branches, "sources": [s for s in sources if _node(network, s) == node]},
        "sources": sources, "remaining_voltage_pu": remaining,
        "working": {"voltage_pu": voltage_pu, "base_mva": base, "base_kv": kv, "base_ka": base / (math.sqrt(3) * kv),
                    "z_pu": [z.real, z.imag], "ik_pu": float(abs(current))},
    }


def _node(network, contribution):
    return next(s.node for s in network.sources if s.id == contribution["element_id"])


def three_phase_faults(network, terminal_ids=None, *, case="max", voltage_pu=1.0, scenario_id=None, grid_ids=None):
    """A bolted three-phase fault at each terminal, one at a time.

    case picks the declared maximum or minimum fault level of the external grids.
    voltage_pu is the voltage before the fault. Taps stay at their stored positions.
    """
    if case not in ("max", "min"):
        raise ValueError("case must be max or min")
    if not (math.isfinite(voltage_pu) and voltage_pu > 0):
        raise ValueError("voltage_pu must be above zero")
    model, errors = apply_scenario(network, scenario_id)
    if errors:
        return Outcome(diagnostics=errors)
    prepared = compile_model(model, grid_ids)
    if prepared.value is None:
        return prepared
    snapshot = prepared.value
    wanted = list(snapshot.terminal_to_node) if terminal_ids is None else list(terminal_ids)
    unknown = [diagnostic("UNKNOWN_TERMINAL", "This terminal is not in service in the study", "terminals", t, "id")
               for t in wanted if t not in snapshot.terminal_to_node]
    sources = sources_of(model, snapshot, case, voltage_pu)
    notes = [*prepared.diagnostics, *sources.diagnostics]
    if unknown or any(d.severity == "error" for d in notes):
        return Outcome(diagnostics=[*unknown, *notes])
    solved = FaultNetwork(snapshot, sources.value)
    faults = [_present(solved, terminal, voltage_pu) for terminal in wanted]
    notes += [Diagnostic("NO_FAULT_SOURCE", f"No modelled source reaches {f['terminal_id']}, so no current is given",
                         {"element_type": "terminals", "element_id": f["terminal_id"], "field": "id"}, "warning")
              for f in faults if f["status"] == "no_source"]
    return Outcome(value={"fault_type": "three_phase", "method": "classical_no_load", "case": case, "faults": faults}, diagnostics=notes)
