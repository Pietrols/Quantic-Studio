"""Loss-aware migration for the directly representable legacy subset."""
from copy import deepcopy

from qe_core.power import apply_scenario, validate_network_v1
from qe_core.validation import Diagnostic, diagnostic

MAP = {
    "lines": ("lines", "line_id", {"from_bus": "from", "to_bus": "to"}),
    "transformers": ("transformers_2w", "transformer_id", {"hv_bus": "hv", "lv_bus": "lv"}),
    "loads": ("loads", "load_id", {"bus_id": "bus"}),
    "generators": ("synchronous_machines", "generator_id", {"bus_id": "bus"}),
    "external_grids": ("external_grids", "external_grid_id", {"bus_id": "bus"}),
    "shunts": ("shunts", "shunt_id", {"bus_id": "bus"}),
}

UNBALANCED = ("r0_ohm_per_km", "x0_ohm_per_km", "b0_us_per_km", "r0_pu", "x0_pu", "b0_pu", "uk0_percent", "ur0_percent",
              "x0_magnetising_pu", "neutral", "neutral_hv", "neutral_lv", "x2_pu", "x2x1_max", "x2x1_min",
              "x0x1_max", "x0x1_min", "r0x0_max", "r0x0_min")


def network_v02_to_v1(doc, *, frequency_hz=None):
    """Frequency is an explicit migration input, not an inferred old-network field."""
    if frequency_hz not in (50, 60):
        return None, [diagnostic("MIGRATION_FREQUENCY", "Supply known grid frequency", "network", doc.get("network_id", "?"), "frequency_hz")]
    errors = []
    converted = {"schema_version": "1.0.0", "network_id": doc["network_id"],
                 "base_mva": doc["base_mva"], "types": {},
                 "grids": [{"id": "migration-grid", "name": "Migrated grid", "frequency_hz": frequency_hz}],
                 "terminals": [], "switches": [], "transformers_3w": [],
                 "asynchronous_machines": [], "static_generators": [], "series_reactors": [],
                 "scenarios": []}
    ids = {row["bus_id"]: row["bus_type"] for row in doc["buses"]}
    lost = [diagnostic("UNKNOWN_BUS", f"Unknown bus {row['bus_id']}", kind, row[MAP[kind][1]], "bus_id")
            for kind in ("generators", "external_grids") for row in doc.get(kind, []) if row["bus_id"] not in ids]
    if lost:
        return None, lost
    for row in doc["buses"]:
        target = {"id": row["bus_id"], "name": row.get("name") or row["bus_id"], "grid_id": "migration-grid",
                  "nominal_kv": row["vn_kv"], "phase_technology": "ABC", "usage": "busbar"}
        for old, new in (("vm_pu", "initial_vm_pu"), ("va_degree", "initial_va_degree")):
            if old in row:
                target[new] = row[old]
        converted["terminals"].append(target)
    for legacy, (kind, key, connections) in MAP.items():
        converted[kind] = []
        for row in doc.get(legacy, []):
            target = deepcopy(row)
            identifier = target.pop(key)
            target.update(id=identifier, name=identifier)
            for previous, current in connections.items():
                target[current] = {"terminal": target.pop(previous)}
            if legacy in {"lines", "transformers"}:
                target["model"] = "direct"
            if legacy == "loads":
                target["model"] = "constant_power"
            if legacy in {"generators", "external_grids"}:
                bus_type = ids[row["bus_id"]]
                target["control"] = {"slack": "slack", "pv": "voltage" if legacy == "generators" else "pv", "pq": "pq"}[bus_type]
                target["v_setpoint_pu"] = target.pop("vm_setpoint_pu")
                if bus_type == "pq":
                    errors.append(Diagnostic("MIGRATION_CONTROL", "Legacy PQ source requires explicit reactive dispatch", {"element_type": kind, "element_id": identifier, "field": "q_mvar"}, "warning"))
            converted[kind].append(target)
    allowed = {"schema_version", "network_id", "base_mva", "buses", *MAP}
    for key in doc.keys() - allowed:
        errors.append(Diagnostic("UNMAPPED_FIELD", "Legacy field was not mapped", {"element_type": "network", "element_id": doc["network_id"], "field": key}, "warning"))
    errors += validate_network_v1(converted)
    return converted, errors


def project_v1_to_v02(doc, scenario_id=None):
    """Reject unsupported v1 features rather than silently flattening them."""
    model, errors = apply_scenario(doc, scenario_id)
    if errors:
        return None, errors
    for kind in ("switches", "transformers_3w", "asynchronous_machines", "static_generators", "series_reactors"):
        if model[kind]:
            errors.append(diagnostic("UNSUPPORTED_PROJECTION", "Legacy adapter cannot represent this equipment", kind, model[kind][0]["id"], "id"))
    if errors:
        return None, errors
    result = {"schema_version": "0.2.0", "network_id": model["network_id"], "base_mva": model["base_mva"], "buses": []}
    modes = {row["id"]: "pq" for row in model["terminals"]}
    for group in ("external_grids", "synchronous_machines"):
        for row in model[group]:
            mode = row["control"]
            terminal = row["bus"]["terminal"]
            if mode == "slack" or (mode in ("pv", "voltage") and modes[terminal] != "slack"):
                modes[terminal] = "slack" if mode == "slack" else "pv"
    for row in model["terminals"]:
        value = {"bus_id": row["id"], "name": row["name"], "vn_kv": row["nominal_kv"], "bus_type": modes[row["id"]]}
        for old, new in (("vm_pu", "initial_vm_pu"), ("va_degree", "initial_va_degree")):
            if new in row:
                value[old] = row[new]
        result["buses"].append(value)
    for legacy, (kind, key, connections) in MAP.items():
        result[legacy] = []
        for row in model[kind]:
            if row.get("out_of_service") or "type_id" in row or row.get("overrides") or row.get("model") not in (None, "direct", "constant_power"):
                errors.append(diagnostic("UNSUPPORTED_PROJECTION", "Legacy adapter requires active direct equipment", kind, row["id"], "model"))
                continue
            value = deepcopy(row)
            value[key] = value.pop("id")
            # The legacy studies are balanced, so data for unbalanced faults has no use there.
            for field in ("name", "description", "out_of_service", "model", *UNBALANCED):
                value.pop(field, None)
            for previous, current in connections.items():
                value[previous] = value.pop(current)["terminal"]
            if legacy in ("generators", "external_grids"):
                value["vm_setpoint_pu"] = value.pop("v_setpoint_pu")
                value.pop("control")
            result[legacy].append(value)
    return (None, errors) if errors else (result, [])
