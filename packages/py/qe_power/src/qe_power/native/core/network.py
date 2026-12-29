"""Balanced direct-equipment compilation candidate; WP-3.1."""
from dataclasses import dataclass

import numpy as np
from qe_core.power import apply_scenario
from qe_core.validation import Outcome, diagnostic
from scipy.sparse import coo_matrix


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


def prepare(network, scenario_id=None, grid_ids=None):
    model, errors = apply_scenario(network, scenario_id)
    if errors:
        return Outcome(diagnostics=errors)
    base = model["base_mva"]
    def fail(kind, row, field, message):
        errors.append(diagnostic("UNSUPPORTED_NETWORK", message, kind, row["id"], field))
    grids = set(grid_ids) if grid_ids is not None else {g["id"] for g in model["grids"]}
    terminals = {r["id"]: r for r in model["terminals"] if r["grid_id"] in grids and not r.get("out_of_service")}
    parent = {i: i for i in terminals}
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for row in model["switches"]:
        if row.get("out_of_service") or not row["closed"]:
            continue
        a, b = row["from"]["terminal"], row["to"]["terminal"]
        if a not in terminals or b not in terminals:
            fail("switches", row, "terminal", "Closed switch crosses inactive or absent terminal")
        elif terminals[a]["nominal_kv"] != terminals[b]["nominal_kv"]:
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
    branches, shunts = [], []
    for kind in ("transformers_3w", "asynchronous_machines", "series_reactors"):
        for row in model[kind]:
            if not row.get("out_of_service"):
                fail(kind, row, "id", "Equipment not yet implemented in native core")
    for kind, sides in (("lines", ("from", "to")), ("transformers_2w", ("hv", "lv"))):
        for row in model[kind]:
            if row.get("out_of_service"):
                continue
            if row.get("model") != "direct" or row.get("overrides"):
                fail(kind, row, "model", "Type resolution not yet implemented")
                continue
            a, b = (row[side]["terminal"] for side in sides)
            if a not in mapping or b not in mapping:
                fail(kind, row, "terminal", "Inactive or absent terminal")
                continue
            i, j = mapping[a], mapping[b]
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
        for row in model[kind]:
            if row.get("out_of_service"):
                continue
            terminal = row["bus"]["terminal"]
            if terminal not in mapping:
                fail(kind, row, "bus", "Inactive or absent terminal")
                continue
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
                control = row["control"]
                if control in ("slack", "pv", "voltage"):
                    if kinds[i] != "pq":
                        fail(kind, row, "control", "Multiple voltage controls on one node")
                        continue
                    kinds[i] = "slack" if control == "slack" else "pv"
                    vm[i] = row["v_setpoint_pu"]
                    va[i] = np.deg2rad(row.get("va_setpoint_degree", 0))
                p[i] += row.get("p_mw", 0) / base
                q[i] += row.get("q_mvar", 0) / base
    if errors:
        return Outcome(diagnostics=errors)
    for array in (nominal, p, q, vm, va):
        array.flags.writeable = False
    return Outcome(value=Snapshot(base, nodes, mapping, nominal, tuple(branches), tuple(shunts), p, q, vm, va, tuple(kinds)))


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
