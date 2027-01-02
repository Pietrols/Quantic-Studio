"""Commands and the shared result of the plant studies (CC-9): schema first, then every name against the network."""
import math

from qe_core.validation import diagnostic, validate

SCHEMAS = {"motor_starting": "motor-starting-command", "harmonic": "harmonic-command", "protection": "protection-command", "arc_flash": "arc-flash-command",
           "ansi_duty": "ansi-duty-command", "voltage_stability": "voltage-stability-command", "unbalanced_load_flow": "unbalanced-load-flow-command",
           "transient_stability": "transient-stability-command", "optimal_power_flow": "optimal-power-flow-command",
           "capacitor_placement": "capacitor-placement-command", "battery_sizing": "battery-sizing-command"}
SIDES = {"lines": ("from", "to"), "series_reactors": ("from", "to"), "transformers_2w": ("hv", "lv"), "transformers_3w": ("hv", "lv", "tv"),
         "external_grids": ("bus",), "synchronous_machines": ("bus",), "asynchronous_machines": ("bus",), "static_generators": ("bus",)}


def validate_plant_command(command, network=None):
    study = command.get("study") if isinstance(command, dict) else None
    if not isinstance(study, str) or study not in SCHEMAS:
        return [diagnostic("SCHEMA_INVALID", f"Unknown study {study}", "command", "command", "study")]
    errors = validate(command, f"studies/{SCHEMAS[study]}")
    if errors:
        return errors
    if network is None:
        return []

    def issue(code, message, field):
        errors.append(diagnostic(code, message, study, command["id"], field))

    terminals = {row["id"] for row in network["terminals"]}

    def terminal(name, field):
        if name not in terminals:
            issue("UNKNOWN_TERMINAL", f"Unknown terminal {name}", field)

    if study == "motor_starting":
        if command["motor_id"] not in {m["id"] for m in network["asynchronous_machines"]}:
            issue("UNKNOWN_ELEMENT", f"Unknown motor {command['motor_id']}", "motor_id")
    elif study == "harmonic":
        loads = {row["id"] for row in network["loads"]}
        for k, source in enumerate(command["sources"]):
            if source["load_id"] not in loads:
                issue("UNKNOWN_ELEMENT", f"Unknown load {source['load_id']}", f"sources.{k}.load_id")
            for entry in source["spectrum"]:
                if entry["order"] % 3 == 0:
                    issue("TRIPLEN_ORDER", f"Order {entry['order']} flows in zero sequence, which this study does not solve", f"sources.{k}.spectrum")
        names = [source["load_id"] for source in command["sources"]]
        if len(set(names)) < len(names):
            issue("DUPLICATE_ID", "One load has two spectra", "sources")
        for k, name in enumerate(command["scan_terminal_ids"]):
            terminal(name, f"scan_terminal_ids.{k}")
        if not command["sources"] and not command["scan_terminal_ids"]:
            issue("NOTHING_TO_STUDY", "Give at least one distorting load, or a terminal for the frequency scan", "sources")
        if command["scan_from"] >= command["scan_to"]:
            issue("SCAN_RANGE", "The scan must end above its start", "scan_to")
        elif (command["scan_to"] - command["scan_from"]) / command["scan_step"] > 5000:
            issue("SCAN_RANGE", "The scan has more than 5000 points", "scan_step")
    elif study in ("protection", "arc_flash"):
        if study == "protection" and not command["devices"] and not command.get("differentials"):
            issue("NOTHING_TO_STUDY", "Give at least one relay or differential zone", "devices")
        _devices(command, network, issue, study == "protection")
        _faults(command.get("faults", []), network, issue)
        if study == "protection":
            _zones(command, network, issue)
        known = {device["id"] for device in command["devices"]}
        for k, pair in enumerate(command.get("pairs", [])):
            terminal(pair["fault_terminal_id"], f"pairs.{k}.fault_terminal_id")
            for field in ("primary_id", "backup_id"):
                if pair[field] not in known:
                    issue("UNKNOWN_DEVICE", f"Unknown device {pair[field]}", f"pairs.{k}.{field}")
                elif command["devices"][[d["id"] for d in command["devices"]].index(pair[field])]["curve"] is None:
                    issue("NO_CURVE", f"{pair[field]} has no overcurrent element, so it has no curve to grade. Use a fault instead", f"pairs.{k}.{field}")
            if pair["primary_id"] == pair["backup_id"]:
                issue("SAME_DEVICE", f"{pair['primary_id']} cannot back itself up", f"pairs.{k}.backup_id")
        for k, place in enumerate(command.get("locations", [])):
            terminal(place["terminal_id"], f"locations.{k}.terminal_id")
            if (place["device_id"] is None) == (place["clearing_s"] is None):
                issue("ARCING_TIME", f"{place['terminal_id']}: give either a device or a fixed arcing time", f"locations.{k}.clearing_s")
            elif place["device_id"] is not None and place["device_id"] not in known:
                issue("UNKNOWN_DEVICE", f"Unknown device {place['device_id']}", f"locations.{k}.device_id")
    else:
        _network_study(command, network, issue, terminal)
    return errors


def _network_study(command, network, issue, terminal):
    """ANSI duties and the studies of the whole network."""
    study = command["study"]

    def known(kinds, name, field, what):
        if name not in {row["id"] for kind in kinds for row in network[kind]}:
            issue("UNKNOWN_ELEMENT", f"Unknown {what} {name}", field)

    def once(rows, key, field):
        names = [row[key] for row in rows]
        for name in sorted({n for n in names if names.count(n) > 1}):
            issue("DUPLICATE_ID", f"{name} is listed twice", field)

    for k, name in enumerate(command.get("terminal_ids") or []):
        terminal(name, f"terminal_ids.{k}")
    if study == "ansi_duty":
        once(command["motor_classes"], "motor_id", "motor_classes")
        for k, row in enumerate(command["motor_classes"]):
            known(("asynchronous_machines",), row["motor_id"], f"motor_classes.{k}.motor_id", "motor")
        for k, row in enumerate(command["breakers"]):
            terminal(row["terminal_id"], f"breakers.{k}.terminal_id")
    elif study == "voltage_stability":
        for k, name in enumerate(command["load_ids"] or []):
            known(("loads",), name, f"load_ids.{k}", "load")
    elif study == "unbalanced_load_flow":
        once(command["phase_loads"], "load_id", "phase_loads")
        for k, row in enumerate(command["phase_loads"]):
            known(("loads",), row["load_id"], f"phase_loads.{k}.load_id", "load")
            if abs(sum(row[f"share_{p}_percent"] for p in "abc") - 100) > 0.01:
                issue("PHASE_SHARES", f"{row['load_id']}: the three shares must add up to 100 %", f"phase_loads.{k}.share_a_percent")
        once(command.get("untransposed_lines", []), "line_id", "untransposed_lines")
        for k, row in enumerate(command.get("untransposed_lines", [])):
            known(("lines",), row["line_id"], f"untransposed_lines.{k}.line_id", "line")
            for a, b in ("ab", "bc", "ca"):
                if abs(complex(row[f"r_{a}{b}_ohm_per_km"], row[f"x_{a}{b}_ohm_per_km"])) >= min(abs(complex(row[f"r_{p}{p}_ohm_per_km"], row[f"x_{p}{p}_ohm_per_km"])) for p in (a, b)):
                    issue("LINE_MATRIX", f"{row['line_id']}: the impedance between phases {a} and {b} must be smaller than that of each phase", f"untransposed_lines.{k}.x_{a}{b}_ohm_per_km")
    elif study == "transient_stability":
        terminal(command["fault_terminal_id"], "fault_terminal_id")
        once(command["machines"], "machine_id", "machines")
        for k, name in enumerate(command["opened_element_ids"]):
            known(("lines", "transformers_2w", "transformers_3w", "series_reactors"), name, f"opened_element_ids.{k}", "line, transformer or reactor")
        for k, row in enumerate(command["machines"]):
            known(("synchronous_machines",), row["machine_id"], f"machines.{k}.machine_id", "synchronous machine")
        named = {row["machine_id"] for row in command["machines"]}
        for part, needs, what in (("rotor_circuits", "machines", "machine data"), ("regulators", "rotor_circuits", "rotor circuits"), ("governors", "rotor_circuits", "rotor circuits"), ("stabilisers", "regulators", "a voltage regulator")):
            there = named if needs == "machines" else {row["machine_id"] for row in command.get(needs, [])}
            once(command.get(part, []), "machine_id", part)
            for k, row in enumerate(command.get(part, [])):
                if row["machine_id"] not in there:
                    issue("MISSING_PART", f"{row['machine_id']} also needs {what}", f"{part}.{k}.machine_id")
        for k, row in enumerate(command.get("regulators", [])):
            if row["field_min_pu"] >= row["field_max_pu"]:
                issue("LIMITS", "The lowest field voltage must be below the ceiling", f"regulators.{k}.field_min_pu")
        for k, row in enumerate(command.get("governors", [])):
            if row["gate_min_pu"] >= row["gate_max_pu"]:
                issue("LIMITS", "The smallest opening must be below the largest", f"governors.{k}.gate_min_pu")
        if command["clearing_s"] >= command["duration_s"]:
            issue("DURATION", "Simulate longer than the fault lasts", "duration_s")
    elif study == "capacitor_placement":
        once(command["places"], "terminal_id", "places")
        for k, row in enumerate(command["places"]):
            terminal(row["terminal_id"], f"places.{k}.terminal_id")
        if sum(row["hours"] for row in command["levels"]) > 8784:
            issue("HOURS", "The load levels add up to more hours than a year has", "levels")
        if command["v_min_pu"] >= command["v_max_pu"]:
            issue("VOLTAGE_LIMITS", "The voltage band needs a positive width", "v_min_pu")
    elif study == "battery_sizing":
        minutes = [row["minutes"] for row in command["curve"]]
        if len(set(minutes)) < len(minutes):
            issue("DUPLICATE_POINT", "The cell curve has two points for the same time", "curve")
        if command["v_min_v"] >= command["v_max_v"]:
            issue("VOLTAGE_LIMITS", "The lowest voltage must be below the highest", "v_min_v")
    else:
        once(command["sources"], "element_id", "sources")
        for k, row in enumerate(command["sources"]):
            known(("external_grids", "synchronous_machines", "static_generators"), row["element_id"], f"sources.{k}.element_id", "source")
            for quantity in ("p_min_mw", "q_min_mvar"):
                if row[quantity] > row[quantity.replace("min", "max")]:
                    issue("SOURCE_LIMITS", f"{row['element_id']}: the minimum exceeds the maximum", f"sources.{k}.{quantity}")
        if command["v_min_pu"] >= command["v_max_pu"]:
            issue("VOLTAGE_LIMITS", "The voltage band needs a positive width", "v_min_pu")


def _faults(faults, network, issue):
    names, terminals, lines = [fault["id"] for fault in faults], {row["id"] for row in network["terminals"]}, {row["id"] for row in network["lines"]}
    windings = {row["id"]: SIDES[kind] for kind in ("transformers_2w", "transformers_3w") for row in network[kind]}
    if len(set(names)) < len(names):
        issue("DUPLICATE_ID", "Two faults have the same id", "faults")
    for k, fault in enumerate(faults):
        place, position, side = fault["element_id"], fault["position_percent"], fault.get("side")
        if place in windings:
            if side not in windings[place] or position is not None:
                issue("FAULT_POSITION", f"{fault['id']}: a fault at transformer {place} needs a side ({' or '.join(windings[place])}) and no position", f"faults.{k}.side")
            continue
        if side is not None:
            issue("FAULT_POSITION", f"{fault['id']}: only a transformer has a side", f"faults.{k}.side")
        if place in terminals and position is not None:
            issue("FAULT_POSITION", f"{fault['id']}: {place} is a terminal, so a position along it has no meaning", f"faults.{k}.position_percent")
        elif place in lines and position is None:
            issue("FAULT_POSITION", f"{fault['id']}: give the position on line {place} in percent of its length", f"faults.{k}.position_percent")
        elif place not in terminals and place not in lines:
            issue("UNKNOWN_ELEMENT", f"{fault['id']}: {place} is no terminal, line or transformer", f"faults.{k}.element_id")


def _zones(command, network, issue):
    """Differential zones, thermal limits and currents that must pass."""
    sides = SIDES | {"switches": ("from", "to")}
    everything = {row["id"]: kind for kind in sides for row in network[kind]}
    for k, load in enumerate(command.get("must_pass", [])):
        kind = everything.get(load["element_id"])
        if kind is None:
            issue("UNKNOWN_ELEMENT", f"{load['name']}: {load['element_id']} is no line, reactor, transformer, switch or source", f"must_pass.{k}.element_id")
        elif load["side"] not in sides[kind]:
            issue("UNKNOWN_SIDE", f"{load['name']}: {load['element_id']} has no side {load['side']}", f"must_pass.{k}.side")
    zones, kinds = command.get("differentials", []), {row["id"]: kind for kind in ("lines", "transformers_2w", "transformers_3w", "terminals") for row in network[kind]}
    names = [device["id"] for device in command["devices"]] + [zone["id"] for zone in zones]
    if len(set(names)) < len(names):
        issue("DUPLICATE_ID", "Two relays or differential zones have the same id", "differentials")
    for k, zone in enumerate(zones):
        if zone["element_id"] not in kinds:
            issue("UNKNOWN_ELEMENT", f"{zone['id']}: {zone['element_id']} is no line, transformer or terminal", f"differentials.{k}.element_id")
        if zone["slope_2_percent"] < zone["slope_1_percent"]:
            issue("SLOPES", f"{zone['id']}: the second slope must not be flatter than the first", f"differentials.{k}.slope_2_percent")
    for k, limit in enumerate(command.get("withstands", [])):
        kind = kinds.get(limit["element_id"])
        if kind in (None, "terminals"):
            issue("UNKNOWN_ELEMENT", f"{limit['element_id']} is no line or transformer", f"withstands.{k}.element_id")
        elif limit["side"] not in SIDES[kind]:
            issue("UNKNOWN_SIDE", f"{limit['element_id']} has no side {limit['side']}; use {' or '.join(SIDES[kind])}", f"withstands.{k}.side")


def _points(name, stage, path, issue):
    """Does this element go wrong as a curve of points? True when nothing else about it can be checked."""
    fast, slow = stage.get("points"), stage.get("clearing_points")
    if stage["curve"] != "points":
        if fast or slow:
            issue("CURVE_POINTS", f"{name}: points belong to the curve type points", path + "points")
        elif stage["curve"] is not None and "pickup_a" in stage and path.endswith("earth.") and (stage["pickup_a"] is None or stage["time_setting"] is None):
            issue("OVERCURRENT", f"{name}: the earth element needs a setting and a time setting", path + "pickup_a")
            return True
        return bool(fast or slow)
    if not fast:
        issue("CURVE_POINTS", f"{name}: type at least two points of the curve", path + "points")
        return True
    if any(stage[key] is not None for key in ("pickup_a", "time_setting", "instantaneous_a")):
        issue("CURVE_POINTS", f"{name}: the points already say when it acts, so the setting, time setting and instantaneous element stay empty", path + "pickup_a")
        return True
    for field, points in (("points", fast), ("clearing_points", slow or [])):
        for a, b in zip(points, points[1:], strict=False):
            if b["amperes"] <= a["amperes"] or b["seconds"] > a["seconds"]:
                issue("CURVE_POINTS", f"{name}: from point to point the current must rise and the time must not", path + field)
                return True
    if slow and any(time_on(slow, a) is not None and time_on(slow, a) < time_on(fast, a) * (1 - 1e-9) for a in {p["amperes"] for p in [*fast, *slow]} if a >= fast[0]["amperes"]):
        issue("CURVE_POINTS", f"{name}: the slow edge lies below the fast one", path + "clearing_points")
        return True
    if slow and slow[0]["amperes"] < fast[0]["amperes"]:
        issue("CURVE_POINTS", f"{name}: the slow edge starts at a smaller current than the fast one", path + "clearing_points")
        return True
    return False


def time_on(points, amperes):
    """Time on a line of points, straight on logarithmic scales. None below the first point; above the last one its time goes on."""
    if amperes < points[0]["amperes"]:
        return None
    for a, b in zip(points, points[1:], strict=False):
        if amperes <= b["amperes"]:
            share = math.log(amperes / a["amperes"]) / math.log(b["amperes"] / a["amperes"])
            return a["seconds"] * (b["seconds"] / a["seconds"]) ** share
    return points[-1]["seconds"]


def _devices(command, network, issue, at_switches=False):
    """at_switches: the protection study also knows the current through a closed switch."""
    sides = SIDES | {"switches": ("from", "to")} if at_switches else SIDES
    elements = {row["id"]: kind for kind in sides for row in network[kind]}
    names = [device["id"] for device in command["devices"]]
    if len(set(names)) < len(names):
        issue("DUPLICATE_ID", "Two devices have the same id", "devices")
    for k, device in enumerate(command["devices"]):
        kind = elements.get(device["element_id"])
        if kind is None:
            issue("UNKNOWN_ELEMENT", f"{device['id']}: {device['element_id']} is no line, reactor, transformer or source", f"devices.{k}.element_id")
        elif device["side"] not in sides[kind]:
            issue("UNKNOWN_SIDE", f"{device['id']}: {device['element_id']} has no side {device['side']}; use {' or '.join(sides[kind])}", f"devices.{k}.side")
        broken = [_points(device["id"], stage, f"devices.{k}.{field}", issue) for stage, field in ((device, ""), (device.get("earth"), "earth.")) if stage]
        if any(broken):
            continue
        given = [device["curve"] is not None] * 3 if device["curve"] == "points" else [device[key] is not None for key in ("curve", "pickup_a", "time_setting")]
        if any(given) and not all(given):
            issue("OVERCURRENT", f"{device['id']}: the overcurrent element needs a curve, a setting and a time setting", f"devices.{k}.curve")
            continue
        if not all(given) and (device["instantaneous_a"] is not None or not (device.get("earth") or device.get("distance"))):
            issue("OVERCURRENT", f"{device['id']}: without an overcurrent curve a relay needs an earth or a distance element and has no instantaneous setting", f"devices.{k}.curve")
            continue
        if device.get("direction") and not all(given):
            issue("DIRECTION", f"{device['id']}: a direction needs an overcurrent curve", f"devices.{k}.direction")
        for stage, field in ((device if all(given) else None, ""), (device.get("earth"), "earth.")):
            if stage and stage["instantaneous_a"] is not None and stage["pickup_a"] is not None and stage["instantaneous_a"] < stage["pickup_a"]:
                issue("INSTANTANEOUS", f"{device['id']}: the instantaneous element is below the setting current", f"devices.{k}.{field}instantaneous_a")


def validate_study_result(result):
    return validate(result, "studies/study-result")
