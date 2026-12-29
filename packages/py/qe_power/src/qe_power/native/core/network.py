"""Balanced direct-equipment compilation candidate; WP-3.1."""
import math
from dataclasses import dataclass

import numpy as np
from qe_core.power import apply_scenario
from qe_core.validation import Diagnostic, Outcome, diagnostic
from scipy.sparse import coo_matrix


CONNECTIONS = {
    "switches": ("from", "to"), "lines": ("from", "to"), "series_reactors": ("from", "to"),
    "transformers_2w": ("hv", "lv"), "transformers_3w": ("hv", "lv", "tv"),
    "loads": ("bus",), "shunts": ("bus",), "synchronous_machines": ("bus",),
    "asynchronous_machines": ("bus",), "static_generators": ("bus",), "external_grids": ("bus",),
}


@dataclass(frozen=True)
class Branch:
    id: str
    i: int
    j: int
    stamp: tuple[complex, complex, complex, complex]
    dc_b: float | None = None
    shift_rad: float = 0.0
    series_z_pu: complex | None = None
    charge_b_pu: float = 0.0
    tap_ratio: float = 1.0


@dataclass(frozen=True)
class Snapshot:
    base_mva: float
    node_ids: tuple[str, ...]
    terminal_to_node: dict[str, int]
    nominal_kv: np.ndarray
    branches: tuple[Branch, ...]
    shunts: tuple[tuple[int, complex], ...]
    p: np.ndarray
    q: np.ndarray
    vm: np.ndarray
    va: np.ndarray
    kinds: tuple[str, ...]
    excluded: tuple[str, ...] = ()  # in-service equipment left out, each with a warning


def _select(model, grids):
    """Active terminals, active equipment per kind, and a warning per dropped element.

    Equipment wholly inside unselected grids is not part of the study and is
    skipped silently. Equipment that is in service but touches a terminal that is
    out of service, or that ties to an unselected grid, is disconnected at every
    side and named in a warning, because leaving it out can change the answer.
    """
    location = {r["id"]: r["grid_id"] for r in model["terminals"]}
    terminals = {r["id"]: r for r in model["terminals"] if r["grid_id"] in grids and not r.get("out_of_service")}
    active, warnings = {}, []
    for kind, sides in CONNECTIONS.items():
        active[kind] = []
        for row in model[kind]:
            ends = [row[side]["terminal"] for side in sides]
            if row.get("out_of_service") or not any(location[end] in grids for end in ends):
                continue
            missing = [end for end in ends if end not in terminals]
            if not missing:
                active[kind].append(row)
            elif kind != "switches" or row["closed"]:
                outside = any(location[end] not in grids for end in missing)
                reason = "a terminal in an unselected grid" if outside else "an out-of-service terminal"
                warnings.append(Diagnostic(
                    "ELEMENT_EXCLUDED", f"{row['id']} is left out of the study: it connects to {reason} ({', '.join(missing)})",
                    {"element_type": kind, "element_id": row["id"], "field": "terminal"}, "warning"))
    return terminals, active, warnings


def _voltage_controls(controls, vm, va, kinds, fail):
    """One control per node from any number of agreeing sources.

    Machines in parallel on one busbar regulate the same voltage, so their
    setpoints must agree; a slack source also fixes the angle. Only the total
    reactive power of the node is determined, not its split between machines.
    """
    for i, sources in controls.items():
        first = sources[0][1]
        slacks = [(kind, row) for kind, row in sources if row["control"] == "slack"]
        for kind, row in sources[1:]:
            if not math.isclose(row["v_setpoint_pu"], first["v_setpoint_pu"], rel_tol=0, abs_tol=1e-9):
                fail(kind, row, "v_setpoint_pu", f"Voltage setpoint differs from {first['id']} on the same node")
        for kind, row in slacks[1:]:
            if not math.isclose(row.get("va_setpoint_degree", 0), slacks[0][1].get("va_setpoint_degree", 0), rel_tol=0, abs_tol=1e-9):
                fail(kind, row, "va_setpoint_degree", f"Slack angle differs from {slacks[0][1]['id']} on the same node")
        vm[i] = first["v_setpoint_pu"]
        kinds[i] = "slack" if slacks else "pv"
        if slacks:
            va[i] = np.deg2rad(slacks[0][1].get("va_setpoint_degree", 0))


def prepare(network, scenario_id=None, grid_ids=None):
    model, errors = apply_scenario(network, scenario_id)
    if errors:
        return Outcome(diagnostics=errors)
    base = model["base_mva"]
    def fail(kind, row, field, message):
        errors.append(diagnostic("UNSUPPORTED_NETWORK", message, kind, row["id"], field))
    known = {g["id"] for g in model["grids"]}
    grids = set(grid_ids) if grid_ids is not None else known
    if grids - known:
        return Outcome(diagnostics=[diagnostic("UNKNOWN_GRID", "Unknown grid", "grids", i, "id") for i in sorted(grids - known)])
    terminals, active, warnings = _select(model, grids)
    parent = {i: i for i in terminals}
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for row in active["switches"]:
        if not row["closed"]:
            continue
        a, b = row["from"]["terminal"], row["to"]["terminal"]
        if terminals[a]["nominal_kv"] != terminals[b]["nominal_kv"]:
            fail("switches", row, "terminal", "Ideal switch cannot join unequal voltage bases")
        else:
            parent[root(b)] = root(a)
    nodes = tuple(dict.fromkeys(root(i) for i in terminals))
    if not nodes:
        return Outcome(diagnostics=[diagnostic("EMPTY_NETWORK", "No active terminals", "network", model["network_id"], "terminals")])
    index = {node: i for i, node in enumerate(nodes)}
    mapping = {i: index[root(i)] for i in terminals}
    nominal = np.array([terminals[i]["nominal_kv"] for i in nodes])
    p, q, vm, va = np.zeros(len(nodes)), np.zeros(len(nodes)), np.ones(len(nodes)), np.zeros(len(nodes))
    kinds = ["pq"] * len(nodes)
    branches, shunts, controls = [], [], {}
    for kind in ("transformers_3w", "asynchronous_machines", "series_reactors"):
        for row in active[kind]:
            fail(kind, row, "id", "Equipment not yet implemented in native core")
    for kind in ("lines", "transformers_2w"):
        for row in active[kind]:
            if row.get("model") != "direct" or row.get("overrides"):
                fail(kind, row, "model", "Type resolution not yet implemented")
                continue
            i, j = (mapping[row[side]["terminal"]] for side in CONNECTIONS[kind])
            try:
                if kind == "lines":
                    if nominal[i] != nominal[j]:
                        raise ValueError("Line voltage bases differ")
                    if "r_pu" in row:
                        z = complex(row["r_pu"], row["x_pu"])
                        charge = row.get("b_pu", 0)
                    else:
                        zbase = nominal[i] ** 2 / base
                        z = complex(row["r_ohm_per_km"], row["x_ohm_per_km"]) * row["length_km"] / zbase
                        charge = row.get("b_us_per_km", 0) * 1e-6 * row["length_km"] * zbase
                    parallel = row.get("parallel", 1)
                    y = parallel / z
                    diagonal = y + 0.5j * charge * parallel
                    stamp = (diagonal, -y, -y, diagonal)
                    dc_b = parallel / z.imag if z.imag else None
                    shift = 0.0
                    dc_z = z / parallel
                    dc_charge = charge * parallel
                    dc_ratio = 1.0
                else:
                    if not {"r_pu", "x_pu"} <= row.keys() or "tap_position" in row or row.get("tap_controller"):
                        raise ValueError("Only explicit transformer direct impedance and ratio supported")
                    z = complex(row["r_pu"], row["x_pu"]) * base / row["sn_mva"] * (row["vn_lv_kv"] / nominal[j]) ** 2
                    ratio = row.get("tap_ratio", 1) * row["vn_hv_kv"] / row["vn_lv_kv"] * nominal[j] / nominal[i]
                    tap = ratio * np.exp(1j * np.deg2rad(row.get("phase_shift_degree", 0)))
                    y = 1 / z
                    stamp = (y / abs(tap) ** 2, -y / np.conj(tap), -y / tap, y)
                    dc_b = 1 / (z.imag * ratio) if z.imag and ratio else None
                    shift = float(np.angle(tap))
                    dc_z = z
                    dc_charge = 0.0
                    dc_ratio = ratio
                branches.append(Branch(row["id"], i, j, stamp, dc_b, shift, dc_z, dc_charge, dc_ratio))
            except (KeyError, ZeroDivisionError, ValueError) as exc:
                fail(kind, row, "impedance", str(exc))
    for kind in ("loads", "shunts", "synchronous_machines", "static_generators", "external_grids"):
        for row in active[kind]:
            terminal = row["bus"]["terminal"]
            i = mapping[terminal]
            if row.get("type_id") or row.get("controlled_terminal") not in (None, terminal):
                fail(kind, row, "control", "Typed or remote-control equipment not yet supported")
                continue
            if kind == "loads":
                if row["model"] != "constant_power":
                    fail(kind, row, "model", "Voltage-dependent load is not yet supported")
                    continue
                p[i] -= row["p_mw"] / base
                q[i] -= row["q_mvar"] / base
            elif kind == "shunts":
                shunts.append((i, complex(row["p_mw"], -row["q_mvar"]) / base))
            else:
                if row["control"] in ("slack", "pv", "voltage"):
                    controls.setdefault(i, []).append((kind, row))
                p[i] += row.get("p_mw", 0) / base
                q[i] += row.get("q_mvar", 0) / base
    _voltage_controls(controls, vm, va, kinds, fail)
    if errors:
        return Outcome(diagnostics=errors + warnings)
    for array in (nominal, p, q, vm, va):
        array.flags.writeable = False
    snapshot = Snapshot(base, nodes, mapping, nominal, tuple(branches), tuple(shunts), p, q, vm, va, tuple(kinds),
                        tuple(w.element_ref["element_id"] for w in warnings))
    return Outcome(value=snapshot, diagnostics=warnings)


def build_ybus(snapshot):
    """COO assembly of original pi and off-nominal transformer stamps."""
    rows, cols, values = [], [], []
    for branch in snapshot.branches:
        rows.extend((branch.i, branch.i, branch.j, branch.j))
        cols.extend((branch.i, branch.j, branch.i, branch.j))
        values.extend(branch.stamp)
    for i, value in snapshot.shunts:
        rows.append(i)
        cols.append(i)
        values.append(value)
    size = len(snapshot.node_ids)
    return coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsr()
