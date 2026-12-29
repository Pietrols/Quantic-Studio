"""Commands and the shared result of the plant studies (CC-9): schema first, then every name against the network."""
from qe_core.validation import diagnostic, validate

SCHEMAS = {"motor_starting": "motor-starting-command", "harmonic": "harmonic-command", "protection": "protection-command", "arc_flash": "arc-flash-command"}
SIDES = {"lines": ("from", "to"), "series_reactors": ("from", "to"), "transformers_2w": ("hv", "lv"), "transformers_3w": ("hv", "lv", "tv"),
         "external_grids": ("bus",), "synchronous_machines": ("bus",), "asynchronous_machines": ("bus",), "static_generators": ("bus",)}


def validate_plant_command(command, network=None):
    study = command.get("study") if isinstance(command, dict) else None
    if study not in SCHEMAS:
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
    else:
        if study == "protection" and not command["devices"]:
            issue("NOTHING_TO_STUDY", "Give at least one device", "devices")
        _devices(command, network, issue)
        known = {device["id"] for device in command["devices"]}
        for k, pair in enumerate(command.get("pairs", [])):
            terminal(pair["fault_terminal_id"], f"pairs.{k}.fault_terminal_id")
            for field in ("primary_id", "backup_id"):
                if pair[field] not in known:
                    issue("UNKNOWN_DEVICE", f"Unknown device {pair[field]}", f"pairs.{k}.{field}")
            if pair["primary_id"] == pair["backup_id"]:
                issue("SAME_DEVICE", f"{pair['primary_id']} cannot back itself up", f"pairs.{k}.backup_id")
        for k, place in enumerate(command.get("locations", [])):
            terminal(place["terminal_id"], f"locations.{k}.terminal_id")
            if (place["device_id"] is None) == (place["clearing_s"] is None):
                issue("ARCING_TIME", f"{place['terminal_id']}: give either a device or a fixed arcing time", f"locations.{k}.clearing_s")
            elif place["device_id"] is not None and place["device_id"] not in known:
                issue("UNKNOWN_DEVICE", f"Unknown device {place['device_id']}", f"locations.{k}.device_id")
    return errors


def _devices(command, network, issue):
    elements = {row["id"]: kind for kind in SIDES for row in network[kind]}
    names = [device["id"] for device in command["devices"]]
    if len(set(names)) < len(names):
        issue("DUPLICATE_ID", "Two devices have the same id", "devices")
    for k, device in enumerate(command["devices"]):
        kind = elements.get(device["element_id"])
        if kind is None:
            issue("UNKNOWN_ELEMENT", f"{device['id']}: {device['element_id']} is no line, reactor, transformer or source", f"devices.{k}.element_id")
        elif device["side"] not in SIDES[kind]:
            issue("UNKNOWN_SIDE", f"{device['id']}: {device['element_id']} has no side {device['side']}; use {' or '.join(SIDES[kind])}", f"devices.{k}.side")
        if device["instantaneous_a"] is not None and device["instantaneous_a"] < device["pickup_a"]:
            issue("INSTANTANEOUS", f"{device['id']}: the instantaneous element is below the setting current", f"devices.{k}.instantaneous_a")


def validate_study_result(result):
    return validate(result, "studies/study-result")
