"""Solar projects: the contracts of the plant engine, then every rule that a schema cannot express.

    schema            types, units and ranges of each field
    names             ids are unique; every reference has a target
    equipment         voltages and currents in an order that can exist
    each design       one owner for each area; a racking with the fields it needs
"""
from zoneinfo import ZoneInfo

from .validation import diagnostic, validate

FILES = {"weather": "pv/solar-weather", "profile": "pv/solar-profile", "picture": "pv/solar-picture"}
VERSION = "1.0.0"
SERIES = {"weather": {"ghi": (0, 2000), "dhi": (0, 1500), "air_c": (-90, 70), "wind_ms": (0, 100)}, "profile": {"kw": (0, 1e6)}, "picture": {}}  # as in the schemas


def validate_solar_file(value):
    kind = value.get("kind") if isinstance(value, dict) else None
    if not isinstance(kind, str) or kind not in FILES:
        return [diagnostic("SCHEMA_INVALID", "A solar file holds weather, a profile or a picture", "solar_file", "file", "kind")]
    # A year of minutes has half a million values. The schema checks the form with one of each, a plain loop checks the rest.
    short = {k: v[:1] if isinstance(v, list) and k != "notes" else v for k, v in value.items()}
    errors = validate(short, FILES[kind])
    if errors:
        return errors
    for field, limits in SERIES[kind].items():
        k = next((k for k, x in enumerate(value[field] or []) if type(x) not in (int, float) or not limits[0] <= x <= limits[1]), None)
        if k is not None:
            errors.append(diagnostic("VALUE_RANGE", f"{field}, value {k + 1}: {value[field][k]!r} is not between {limits[0]} and {limits[1]}", kind, value["id"], field))
        if value[field] and len(value[field]) > 527040:
            errors.append(diagnostic("INPUT_LIMIT", f"{field} holds more than one leap year of minutes", kind, value["id"], field))
    if kind == "weather":
        count = len(value["ghi"])
        if count * value["step_minutes"] > 527040:  # every table, bill and performance ratio of a study is that of one year
            errors.append(diagnostic("INPUT_LIMIT", f"The weather covers {count * value['step_minutes'] / 1440:.0f} days. A study takes one year at most, so give each year its own file", "weather", value["id"], "ghi"))
        for field in ("dhi", "air_c", "wind_ms"):
            if value[field] is not None and len(value[field]) != count:
                errors.append(diagnostic("LENGTH_MISMATCH", f"{field} has {len(value[field])} values and ghi has {count}", "weather", value["id"], field))
    return errors


def zone_of(name):
    """The time zone of an IANA name. Raises ValueError with a sentence for the reader when there is no such zone."""
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError) as exc:  # unknown name, a path instead of a name, the name of a whole region
        raise ValueError(f"Unknown time zone {name!r}. Use an IANA name such as Africa/Lusaka") from exc


def validate_solar(value, files=None):
    """Problems of a solar document. `files`: {"weather": ids, "profile": ids, "picture": ids} when they are known."""
    errors = validate(value, "pv/solar")
    if errors:
        return errors

    def issue(code, message, kind, identifier, field):
        errors.append(diagnostic(code, message, kind, identifier, field))

    names = {}
    for kind in ("modules", "inverters", "designs", "conditions", "operations", "studies"):
        names[kind] = _unique(value[kind], kind, issue)
    names["output"] = {i["id"]: i.get("output", "ac") for i in value["inverters"]}
    for module in value["modules"]:
        _module(module, lambda message, field, name=module["id"]: issue("EQUIPMENT_DATA", message, "module", name, field))
    for inverter in value["inverters"]:
        _inverter(inverter, lambda message, field, name=inverter["id"]: issue("EQUIPMENT_DATA", message, "inverter", name, field))
    try:
        zone_of(value["site"]["time_zone"])
    except ValueError as exc:
        issue("UNKNOWN_TIME_ZONE", str(exc), "site", "site", "time_zone")
    if value["site"]["design_temperatures"]["cold_cell_c"] >= value["site"]["design_temperatures"]["hot_cell_c"]:
        issue("DESIGN_TEMPERATURE", "The cold design temperature must lie below the hot one", "site", "site", "design_temperatures")
    underlay = value["site"]["underlay"]
    if files and underlay and underlay["picture_id"] not in files["picture"]:
        issue("UNKNOWN_FILE", f"Unknown picture {underlay['picture_id']}", "site", "site", "underlay.picture_id")
    for design in value["designs"]:
        _design(design, names, issue)
    for conditions in value["conditions"]:
        low, high = conditions["spread"]["tolerance_percent"]
        if low > high:
            issue("RANGE", "The lower tolerance must not exceed the upper one", "conditions", conditions["id"], "spread.tolerance_percent")
    for operation in value["operations"]:
        _operation(operation, files, issue)
    for study in value["studies"]:
        for field, kind in (("design_id", "designs"), ("conditions_id", "conditions"), ("operation_id", "operations")):
            if study[field] is not None and study[field] not in names[kind]:
                issue("UNKNOWN_REFERENCE", f"Unknown {field.removesuffix('_id')} {study[field]}", "study", study["id"], field)
        if files is not None and study["weather_id"] not in files["weather"]:
            issue("UNKNOWN_FILE", f"Unknown weather {study['weather_id']}", "study", study["id"], "weather_id")
    return errors


def _unique(rows, kind, issue):
    names = [r["id"] for r in rows]
    for name in {n for n in names if names.count(n) > 1}:
        issue("DUPLICATE_ID", "ID is already in use", kind, name, "id")
    return set(names)


def _module(m, wrong):
    if m["i_mpp_a"] >= m["i_sc_a"]:
        wrong("The current at the best point must be smaller than the short-circuit current", "i_mpp_a")
    if m["v_mpp_v"] >= m["v_oc_v"]:
        wrong("The voltage at the best point must be smaller than the open-circuit voltage", "v_mpp_v")
    if abs(m["i_mpp_a"] * m["v_mpp_v"] / m["p_mpp_w"] - 1) > 0.02:
        wrong(f"Current times voltage at the best point gives {m['i_mpp_a'] * m['v_mpp_v']:.1f} W and not {m['p_mpp_w']:g} W", "p_mpp_w")
    if m["length_m"] < m["width_m"]:
        wrong("The length is the longer side", "length_m")
    if m["cells"]["across"] % m["cells"]["diodes"] and m["cells"]["diodes"] > 1:
        wrong("The cells across the module must divide evenly among the bypass diodes", "cells.diodes")
    if m["cells"]["half_cut"] and m["cells"]["along"] % 2:
        wrong("A module with half cells has an even number of cells along its length", "cells.along")


def _inverter(i, wrong):
    if not i["v_mpp_min_v"] < i["v_mpp_max_v"] <= i["v_dc_max_v"]:
        wrong("The tracking range must rise and end at or below the largest input voltage", "v_mpp_max_v")
    if i.get("p_ac_max_kw") and i["p_ac_max_kw"] < i["p_ac_kw"]:
        wrong("The largest output must not be smaller than the rated output", "p_ac_max_kw")
    if i.get("output") == "dc" and i.get("s_ac_max_kva"):
        wrong("A converter for direct current has no apparent power", "s_ac_max_kva")
    if i.get("i_sc_max_a") and i.get("i_dc_max_a") and i["i_sc_max_a"] < i["i_dc_max_a"]:
        wrong("The largest short-circuit current must not be smaller than the largest working current", "i_sc_max_a")
    volts = [c["v_dc_v"] for c in i["efficiency"]]
    if len(volts) > 1 and (None in volts or len(set(volts)) < len(volts)):
        wrong("Several efficiency curves need different voltages", "efficiency")
    for k, curve in enumerate(i["efficiency"]):
        loads = [p[0] for p in curve["points"]]
        output = sorted((p[0], p[0] / p[1]) for p in curve["points"] if p[1] > 0)
        if len(set(loads)) < len(loads) or any(not 0 < p[1] <= 100 or p[0] <= 0 for p in curve["points"]):
            wrong("Efficiency points need different loads above 0 and efficiencies above 0 and up to 100 percent", f"efficiency.{k}.points")
        elif any(b[1] <= a[1] for a, b in zip(output, output[1:], strict=False)):
            wrong("More output must need more input", f"efficiency.{k}.points")
    if i.get("derating"):
        hot = [p[0] for p in i["derating"]]
        if hot != sorted(set(hot)) or any(not 0 <= p[1] <= 100 for p in i["derating"]):
            wrong("Derating points need rising temperatures and 0 to 100 percent", "derating")


def _design(design, names, issue):
    name = design["id"]
    areas, _ = _unique(design["segments"], "area", issue), _unique(design["keepouts"], "obstacle", issue)
    _unique(design["zones"], "zone", issue)
    for s in design["segments"]:
        if s["module_id"] not in names["modules"]:
            issue("UNKNOWN_REFERENCE", f"Unknown module {s['module_id']}", "area", s["id"], "module_id")
        spacing = s["row_spacing"]
        need = {"pitch": ("pitch_m",), "ground_cover": ("ratio",), "shade_free": ("from_h", "to_h")}[spacing["mode"]] if s["racking"] != "flush" else ("gap_m",)
        for field in need:
            if spacing.get(field) is None:
                issue("MISSING_FIELD", f"{s['racking'].replace('_', '-')} racking needs {field}", "area", s["id"], f"row_spacing.{field}")
        if spacing["mode"] == "shade_free" and None not in (spacing.get("from_h"), spacing.get("to_h")) and spacing["from_h"] >= spacing["to_h"]:
            issue("RANGE", "The shade-free hours must rise", "area", s["id"], "row_spacing.to_h")
        if s["racking"] == "tracker":
            if not s.get("tracker"):
                issue("MISSING_FIELD", "A tracker needs its largest angle", "area", s["id"], "tracker")
            if spacing["mode"] == "shade_free":
                issue("NOT_SUPPORTED", "Give the distance or the ground cover of trackers. They avoid shade by turning back", "area", s["id"], "row_spacing.mode")
    for kind, rows in (("area", design["segments"]), ("obstacle", design["keepouts"])):
        for row in rows:
            if len({tuple(corner) for corner in row["polygon"]}) < 3:
                issue("POLYGON", "An outline needs three different corners", kind, row["id"], "polygon")
    for k in design["keepouts"]:
        if k.get("clear") and k["clear"]["from_h"] >= k["clear"]["to_h"]:
            issue("RANGE", "The hours without shade must rise", "obstacle", k["id"], "clear.to_h")
    kinds_of = {names["output"].get(z["inverter_id"]) for z in design["zones"]} - {None}
    if len(kinds_of) > 1:
        issue("MIXED_OUTPUT", "One design feeds either an alternating-current or a direct-current network. Make a second design for the other", "design", name, "zones")
    owner = {}
    for z in design["zones"]:
        if z["inverter_id"] not in names["inverters"]:
            issue("UNKNOWN_REFERENCE", f"Unknown inverter {z['inverter_id']}", "zone", z["id"], "inverter_id")
        for s in z["segment_ids"]:
            if s not in areas:
                issue("UNKNOWN_REFERENCE", f"Unknown area {s} in design {name}", "zone", z["id"], "segment_ids")
            elif s in owner:
                issue("DOUBLE_OWNER", f"Area {s} already belongs to zone {owner[s]}", "zone", z["id"], "segment_ids")
            owner[s] = z["id"]
        kinds = {s["module_id"] for s in design["segments"] if s["id"] in z["segment_ids"]}
        if len(kinds) > 1:
            issue("MIXED_MODULES", "One zone holds one kind of module. Make a second zone for the other kind", "zone", z["id"], "segment_ids")


def _operation(o, files, issue):
    name = o["id"]
    if files is not None and o["demand"]["kind"] == "file" and o["demand"]["profile_id"] not in files["profile"]:
        issue("UNKNOWN_FILE", f"Unknown profile {o['demand']['profile_id']}", "operation", name, "demand.profile_id")
    battery, generator = o["battery"], o["generator"]
    if battery:
        if battery["lowest_percent"] >= 100 or battery["reserve_percent"] < battery["lowest_percent"]:
            issue("RANGE", "The reserve must not lie below the lowest state of charge", "operation", name, "battery.reserve_percent")
        if battery["use"] == "export_peak" and battery.get("export_peak_kw") is None:
            issue("MISSING_FIELD", "Give the export above which the battery takes the sun", "operation", name, "battery.export_peak_kw")
        if battery["use"] == "hours" and not battery["discharge_hours"]:
            issue("MISSING_FIELD", "Choose the hours in which the battery gives energy", "operation", name, "battery.discharge_hours")
    pump = o.get("pump")
    if pump:
        points = sorted(pump["curve"])
        if len({p[0] for p in points}) < len(points) or any(b[1] >= a[1] for a, b in zip(points, points[1:], strict=False)):
            issue("PUMP_CURVE", "The head of a pump must fall when its flow rises", "operation", name, "pump.curve")
        if any(not 0 <= p[2] <= 100 for p in points) or all(p[2] == 0 for p in points):
            issue("PUMP_CURVE", "The efficiency of the pump lies between 0 and 100 percent and is not always 0", "operation", name, "pump.curve")
        if points[0][1] <= pump["static_head_m"]:
            issue("PUMP_CURVE", f"The pump reaches {points[0][1]:g} m and the water must rise {pump['static_head_m']:g} m", "operation", name, "pump.static_head_m")
    if o["grid"] is None and not (battery and battery["forms_island"]) and not generator and not (pump and pump["own_drive"]):
        issue("NO_VOLTAGE", "Without a grid the solar inverters need a battery that forms the voltage, a generator, or a pump with a drive of its own", "operation", name, "grid")
    if o["money"] and not o["tariff"]:
        issue("MISSING_FIELD", "Savings need a tariff", "operation", name, "tariff")


def pick(rows, identifier):
    return next(r for r in rows if r["id"] == identifier)


def resolve(value, study_id):
    """Everything that decides the result of one study, and nothing else: the input of the engine and of its hash."""
    study = pick(value["studies"], study_id)
    return resolve_design(value, study["design_id"]) | {"conditions": pick(value["conditions"], study["conditions_id"]), "operation": pick(value["operations"], study["operation_id"]) if study["operation_id"] else None}


def _ring(row):
    """The outline without a corner that repeats the one before it. Many programs close a ring by giving the first corner again at the end."""
    corners = row["polygon"]
    kept = [corner for k, corner in enumerate(corners) if k == 0 or corner != corners[k - 1]]
    while len(kept) > 1 and kept[-1] == kept[0]:
        kept.pop()
    return row if len(kept) == len(corners) else row | {"polygon": kept}


def resolve_design(value, design_id):
    """The part of it that the drawing needs."""
    design = pick(value["designs"], design_id)
    return {"site": {k: v for k, v in value["site"].items() if k != "underlay"} | {"meter_at": design["meter_at"]}, "segments": [_ring(s) for s in design["segments"]], "keepouts": [_ring(k) for k in design["keepouts"]], "zones": design["zones"],
            "modules": [m for m in value["modules"] if m["id"] in {s["module_id"] for s in design["segments"]}],
            "inverters": [i for i in value["inverters"] if i["id"] in {z["inverter_id"] for z in design["zones"]}]} | ({"ground": design["ground"]} if design.get("ground") else {})
