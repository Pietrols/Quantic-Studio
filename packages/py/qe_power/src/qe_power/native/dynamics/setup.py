"""Machines and loads at the moment before the fault, from the solved load flow."""
import math

import numpy as np

from qe_power.native.core import build_ybus
from qe_power.native.core.equipment import need, resolve
from qe_power.native.loadflow.loads import Demand
from qe_power.native.study import StudyError

PARTS = {"data": "rotor_circuits", "regulator": "regulators", "stabiliser": "stabilisers", "governor": "governors"}


def _grid_admittance(row, base):
    """Short-circuit impedance of the grid; without data the grid is stiff at its terminal."""
    level = row.get("s_sc_max_mva")
    if not level:
        return 1 / 1e-6j
    rx, = need(row, "rx_max")
    x = base / level / math.hypot(1, rx)
    return 1 / complex(rx * x, x)


def machines_at_start(model, snapshot, voltage, command):
    """(machines and grids with E', angle and power; {node name: admittance of everything else}).

    A node whose voltage is controlled has its reactive power from the load flow. Several machines there share it by rating,
    because only their sum is known.
    """
    base = snapshot.base_mva
    parts = {name: {row["machine_id"]: row for row in command.get(name) or []} for name in ("machines", *PARTS.values())}
    listed = parts["machines"]
    alive = np.isfinite(voltage)
    v = np.where(alive, voltage, 0)
    injected = v * np.conj(build_ybus(snapshot) @ v)
    drawn = Demand(snapshot).drawn(np.where(alive, np.abs(v), 1))
    passive = np.zeros(len(v), dtype=complex)  # demand of loads and motors less the converters, per unit
    for kind, sign in (("loads", 1), ("asynchronous_machines", 1), ("static_generators", -1)):
        for row in model[kind]:
            node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
            if row.get("out_of_service") or node is None or (kind == "loads" and row["model"] != "constant_power"):
                continue
            if kind == "static_generators" and row["control"] != "pq":
                raise StudyError(f"{row['id']}: a converter that controls voltage is not covered. Give it a fixed reactive power")
            passive[node] += sign * complex(row.get("p_mw") or 0, row.get("q_mvar") or 0) / base
    passive += drawn[0] + 1j * drawn[1]
    produced, sources = injected + passive, {}
    for kind in ("external_grids", "synchronous_machines"):
        for row in model[kind]:
            node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
            if not row.get("out_of_service") and node is not None and alive[node]:
                sources.setdefault(node, []).append((kind, row))
    found = []
    for node, rows in sources.items():
        grids = [r for k, r in rows if k == "external_grids"]
        own = [r for k, r in rows if k == "synchronous_machines"]
        if grids and (len(grids) > 1 or any(r["control"] != "pq" for r in own)):
            raise StudyError(f"{snapshot.node_ids[node]}: a grid and voltage-controlling machines share this node, so their reactive power is unknown. Put a transformer or line between them")
        rest, controlling = produced[node], []
        for row in own:
            if row["control"] == "pq":
                s = complex(row.get("p_mw") or 0, row.get("q_mvar") or 0) / base
                found.append(_machine(model, row, parts, s, node, snapshot, v))
                rest -= s
            else:
                controlling.append(row)
        for row in grids:
            y = _grid_admittance(row, base)
            force = v[node] + np.conj(rest / v[node]) / y
            found.append({"id": row["id"], "node": snapshot.node_ids[node], "y": y, "force": abs(force), "angle": float(np.angle(force)), "pm": rest.real, "h": None, "d": 0.0, "rotor": None})
        if controlling:
            sizes = np.array([need(resolve(model, "synchronous_machines", r), "sn_mva")[0] for r in controlling])
            planned = np.array([(r.get("p_mw") or 0) / base for r in controlling])
            # The reference machine also covers what its schedule does not: spread that by rating.
            active = planned + (rest.real - planned.sum()) * sizes / sizes.sum()
            for row, p, q in zip(controlling, active, rest.imag * sizes / sizes.sum(), strict=True):
                found.append(_machine(model, row, parts, complex(p, q), node, snapshot, v))
    unused = set(listed) - {m["id"] for m in found}
    if unused:
        raise StudyError(f"Not in service in this study: {', '.join(sorted(unused))}")
    loads = {snapshot.node_ids[k]: np.conj(passive[k]) / abs(v[k]) ** 2 for k in np.flatnonzero((passive != 0) & alive)}
    return found, loads


def _machine(model, row, parts, s, node, snapshot, v):
    data = parts["machines"].get(row["id"])
    if data is None:
        raise StudyError(f"{row['id']} is in service but has no inertia and transient reactance in the command")
    sn, vn = need(resolve(model, "synchronous_machines", row), "sn_mva", "vn_kv")
    base, share = snapshot.base_mva, sn / snapshot.base_mva
    more = {key: parts[name].get(row["id"]) for key, name in PARTS.items()}
    if more["data"]:
        more["data"] = more["data"] | {"xd_transient_pu": data["xd_transient_pu"]}
        return {"id": row["id"], "node": snapshot.node_ids[node], "y": 0.0, "force": abs(v[node]), "angle": float(np.angle(v[node])), "pm": s.real, "s": s,
                "h": data["inertia_h_s"], "d": data["damping_pu"], "rotor": more | {"a": float(snapshot.nominal_kv[node]) / vn, "share": share}}
    y = 1 / (1j * data["xd_transient_pu"] / share * (vn / float(snapshot.nominal_kv[node])) ** 2)
    force = v[node] + np.conj(s / v[node]) / y
    return {"id": row["id"], "node": snapshot.node_ids[node], "y": y, "force": abs(force), "angle": float(np.angle(force)), "pm": s.real,
            "h": data["inertia_h_s"] * sn / base, "d": data["damping_pu"] * share, "rotor": None}
