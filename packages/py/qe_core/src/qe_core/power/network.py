"""Structural and cross-object validation for the independent v1 network contract."""
import json
import math
import re
import sys
from copy import deepcopy

from jsonschema import Draft202012Validator

from qe_core.validation import contract_root, diagnostic

TYPE_GROUPS = {
    "lines": "line", "transformers_2w": "transformer_2w",
    "transformers_3w": "transformer_3w", "loads": "load",
    "synchronous_machines": "synchronous_machine",
    "asynchronous_machines": "asynchronous_machine",
}
SIDES = ("from", "to", "hv", "lv", "tv", "bus")
OPERATING_FIELDS = {
    "switches": {"closed"},
    "terminals": set(), "lines": set(), "series_reactors": set(),
    "loads": {"p_mw", "q_mvar"},
    "synchronous_machines": {"p_mw", "q_mvar", "v_setpoint_pu", "va_setpoint_degree"},
    "asynchronous_machines": {"p_mw", "q_mvar"},
    "static_generators": {"p_mw", "q_mvar", "v_setpoint_pu"},
    "external_grids": {"p_mw", "q_mvar", "v_setpoint_pu", "va_setpoint_degree"},
    "transformers_2w": {"tap_position"}, "transformers_3w": {"tap_position"},
    "shunts": {"p_mw", "q_mvar", "steps_on"}, "earthing_transformers": set(),
}
# 1.0.0 stays valid against its own archived schema. 1.1.0 only adds optional fields (CC-12).
SCHEMAS = {"1.0.0": "v1.0/power/network-v1.schema.json", "1.1.0": "power/network-v1.schema.json"}
LATEST = "1.1.0"
WINDINGS = re.compile(r"(YN|Y|D|ZN|Z)(?:(yn|y|d|zn|z)\d+)(?:(yn|y|d|zn|z)\d+)?")


def windings(vector_group):
    """Winding connections of a vector group in the order HV, LV, TV: Dyn11 gives ["D", "YN"]."""
    match = WINDINGS.fullmatch(vector_group)
    if match is None:
        raise ValueError(f"Vector group {vector_group} is not understood; write it like Dyn11 or YNyn0d5")
    return [w.upper() for w in match.groups() if w]


def _rows(doc):
    for kind, rows in doc.items():
        if isinstance(rows, list):
            for row in rows:
                yield kind, row
    for kind, rows in doc["types"].items():
        for row in rows:
            yield "types." + kind, row


def _finite(value, kind, identifier, field, errors):
    if isinstance(value, (int, float)) and not abs(value) <= sys.float_info.max:  # also false for NaN, and Python's integers have no end
        errors.append(diagnostic("NONFINITE", "Numbers must be finite", kind, identifier, field))
    elif isinstance(value, dict):
        for k, v in value.items():
            _finite(v, kind, identifier, f"{field}.{k}".strip("."), errors)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _finite(v, kind, identifier, f"{field}.{i}", errors)


def validate_network_v1(doc):
    version = doc.get("schema_version") if isinstance(doc, dict) else None
    path = SCHEMAS.get(version if isinstance(version, str) else LATEST, SCHEMAS[LATEST])
    schema = json.loads((contract_root() / path).read_text())
    errors = []
    for error in Draft202012Validator(schema).iter_errors(doc):
        path = list(error.absolute_path)
        kind = str(path[0]) if path else "network"
        identifier = doc.get("network_id", "?") if isinstance(doc, dict) else "?"
        if len(path) > 1 and isinstance(path[1], int):
            row = doc[kind][path[1]]
            if isinstance(row, dict):
                identifier = row.get("id", identifier)
        field = ".".join(str(p) for p in path[2:]) or kind
        if error.validator == "required":
            # One error arrives per missing key; its message starts with the quoted key.
            missing = next(key for key in error.validator_value if error.message.startswith(repr(key)))
            field = f"{field}.{missing}"
        errors.append(diagnostic("SCHEMA_INVALID", error.message, kind, identifier, field))
    if errors:
        return errors
    _finite(doc, "network", doc["network_id"], "", errors)
    if errors:
        return errors
    index = {}
    for kind, row in _rows(doc):
        identifier = row["id"]
        if identifier in index:
            errors.append(diagnostic("DUPLICATE_ID", "ID is already in use", kind, identifier, "id"))
        index[identifier] = (kind, row)
    terminals = {r["id"] for r in doc["terminals"]}
    grids = {r["id"] for r in doc["grids"]}
    for kind, row in _rows(doc):
        identifier = row["id"]
        def issue(code, field, message):
            errors.append(diagnostic(code, message, kind, identifier, field))
        if kind == "terminals" and row["grid_id"] not in grids:
            issue("UNKNOWN_GRID", "grid_id", "Unknown grid")
        for side in SIDES:
            if side in row and isinstance(row[side], dict) and row[side]["terminal"] not in terminals:
                issue("UNKNOWN_TERMINAL", side + ".terminal", "Unknown terminal")
        remote = row.get("controlled_terminal")
        if remote is not None and remote not in terminals:
            issue("UNKNOWN_TERMINAL", "controlled_terminal", "Unknown controlled terminal")
        if kind == "terminals" and row.get("v_min_pu", 0) > row.get("v_max_pu", math.inf):
            issue("VOLTAGE_LIMITS", "v_min_pu", "Minimum exceeds maximum")
        controller = row.get("tap_controller")
        if controller and controller["controlled_terminal"] not in terminals:
            issue("UNKNOWN_TERMINAL", "tap_controller.controlled_terminal", "Unknown controlled terminal")
        if kind == "shunts":
            if row.get("steps_on", 0) > row.get("steps_max", 1):
                issue("SHUNT_STEPS", "steps_on", "More steps are on than the bank has")
            bank = row.get("shunt_controller")
            if bank and bank["controlled_terminal"] not in terminals:
                issue("UNKNOWN_TERMINAL", "shunt_controller.controlled_terminal", "Unknown controlled terminal")
            if bank and bank["lower_pu"] >= bank["upper_pu"]:
                issue("VOLTAGE_LIMITS", "shunt_controller.lower_pu", "The band needs a positive width")
        if row.get("type_id") is not None and kind in TYPE_GROUPS:
            type_kind = row.get("type_kind", TYPE_GROUPS[kind])
            if index.get(row["type_id"], (None,))[0] != "types." + type_kind:
                issue("UNKNOWN_TYPE", "type_id", "Unknown or incompatible equipment type")
        if kind == "lines" and row.get("model") == "direct":
            per_unit = {"r_pu", "x_pu"} <= row.keys()
            ohmic = {"r_ohm_per_km", "x_ohm_per_km"} <= row.keys()
            if per_unit == ohmic:
                issue("LINE_REPRESENTATION", "model", "Specify exactly one impedance representation")
        if kind in {"transformers_2w", "transformers_3w"} and row.get("model") == "direct":
            required = ({"sn_mva", "vn_hv_kv", "vn_lv_kv"} if kind == "transformers_2w"
                        else {"sn_hv_mva", "sn_lv_mva", "sn_tv_mva", "vn_hv_kv", "vn_lv_kv", "vn_tv_kv",
                              "r_hl_pu", "x_hl_pu", "r_ht_pu", "x_ht_pu", "r_lt_pu", "x_lt_pu"})
            if kind == "transformers_2w":
                if not ({"r_pu", "x_pu"} <= row.keys() or {"uk_percent", "pcu_kw"} <= row.keys()):
                    issue("TRANSFORMER_DATA", "model", "Specify direct impedance or nameplate losses and impedance")
            for field in sorted(required - row.keys()):
                issue("TRANSFORMER_DATA", field, "Required direct transformer parameter")
        if kind in {"transformers_2w", "transformers_3w"}:
            _check_neutrals(doc, kind, row, issue)
        for side in ("neutral", "neutral_hv", "neutral_lv", "neutral_tv"):
            point = row.get(side) or {}
            if point.get("earthing") == "impedance" and point["r_ohm"] == 0 == point["x_ohm"]:
                issue("NEUTRAL_IMPEDANCE", side, "A zero earthing impedance is solid earthing; choose solid")
        if row.get("ur0_percent") is not None and row.get("uk0_percent") is not None and row["ur0_percent"] > row["uk0_percent"]:
            issue("TRANSFORMER_DATA", "ur0_percent", "The resistive part exceeds the zero-sequence impedance")
        if kind in {"external_grids", "synchronous_machines", "static_generators"}:
            if row["control"] in {"slack", "pv", "voltage"} and "v_setpoint_pu" not in row:
                issue("CONTROL_SETPOINT", "v_setpoint_pu", "Voltage control requires a setpoint")
            if row.get("q_min_mvar", -math.inf) > row.get("q_max_mvar", math.inf):
                issue("REACTIVE_LIMITS", "q_min_mvar", "Minimum exceeds maximum")
        if kind == "loads" and row["model"] == "zip":
            for field in ("p_zip", "q_zip"):
                if field not in row or not math.isclose(sum(row[field]), 1):
                    issue("ZIP_COEFFICIENTS", field, "ZIP fractions must sum to one")
        if kind == "loads" and row["model"] == "exponential":
            for field in ("p_exponent", "q_exponent"):
                if field not in row:
                    issue("LOAD_EXPONENT", field, "Exponent must be specified")
        if kind == "scenarios":
            seen = set()
            for entry in row["overrides"]:
                target = index.get(entry["element_id"])
                if target is None or target[0] not in OPERATING_FIELDS:
                    issue("SCENARIO_TARGET", "overrides", "Unknown or non-operating target")
                    continue
                if entry["element_id"] in seen:
                    issue("DUPLICATE_OVERRIDE", "overrides", "Duplicate scenario target")
                seen.add(entry["element_id"])
                for field in entry["fields"]:
                    if field not in OPERATING_FIELDS[target[0]] | {"out_of_service"}:
                        issue("SCENARIO_FIELD", field, "Field cannot be overridden for target")
    return errors


def _check_neutrals(doc, kind, row, issue):
    """An earthed star point needs a winding that has one brought out."""
    earthed = [s for s in ("hv", "lv", "tv") if (row.get(f"neutral_{s}") or {}).get("earthing") in ("solid", "impedance")]
    if not earthed:
        return
    group = row.get("vector_group") or (row.get("overrides") or {}).get("vector_group")
    if not group and row.get("type_id"):
        rows = doc["types"].get(TYPE_GROUPS[kind], [])
        group = next((t.get("vector_group") for t in rows if t["id"] == row["type_id"]), None)
    if not group:
        issue("VECTOR_GROUP", f"neutral_{earthed[0]}", "An earthed neutral needs the vector group of the transformer")
        return
    try:
        connection = dict(zip(("hv", "lv", "tv"), windings(group), strict=False))
    except ValueError as exc:
        issue("VECTOR_GROUP", "vector_group", str(exc))
        return
    for side in earthed:
        if not connection.get(side, "").endswith("N"):
            issue("NEUTRAL_CONTRADICTION", f"neutral_{side}", f"Vector group {group} brings out no neutral on the {side.upper()} side")


def apply_scenario(doc, scenario_id=None):
    """Return a fresh effective model; never mutate stored equipment or scenarios."""
    errors = validate_network_v1(doc)
    if errors:
        return None, errors
    result = deepcopy(doc)
    result.setdefault("base_mva", 100)  # PLAN.md WP-3.4, step 11.
    if scenario_id is None:
        return result, []
    scenario = next((s for s in result["scenarios"] if s["id"] == scenario_id), None)
    if scenario is None:
        return None, [diagnostic("UNKNOWN_SCENARIO", "Unknown scenario", "scenarios", scenario_id, "id")]
    index = {row["id"]: row for kind, row in _rows(result) if kind in OPERATING_FIELDS}
    for entry in scenario["overrides"]:
        index[entry["element_id"]].update(entry["fields"])
    errors = validate_network_v1(result)
    return (None, errors) if errors else (result, [])
