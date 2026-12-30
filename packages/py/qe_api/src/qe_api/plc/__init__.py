"""Run the bounded CC-6 scan engine using the validated snapshot."""

from qe_plc import run_scan_study

from ..responses import study_response


def execute(payload):
    result, diagnostics = run_scan_study(
        payload["model"], payload["request"], payload["series"],
        input_files=payload["input_files"],
    )
    if result is None:
        return {"error": True, "diagnostics": diagnostics}
    return study_response(payload, result)


def preview_events(inputs, rows, limit):
    """Create a run-local CC-6 scenario, with hashes for the actual simulated bytes."""
    import hashlib
    import json
    from copy import deepcopy

    from ..inputs import InputError

    snapshot = deepcopy(inputs)
    series = snapshot["series"]
    names = {s["signal_id"] for s in series["signals"]}
    samples = []
    for row in rows:
        if set(row.values) != names:
            raise InputError("PLC_EVENTS", "Every input must appear exactly once in each event")
        samples.append({"time": row.time_ms / 1000, "values": {
            name: {"value": value, "status": "valid", "diagnostics": []}
            for name, value in row.values.items()
        }})
    series["samples"] = samples

    def digest(value):
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        if len(encoded) > limit:
            raise InputError("INPUT_LIMIT", "Preview exceeds the local snapshot limit")
        return hashlib.sha256(encoded).hexdigest()

    hashes = {"data": digest(series)}
    snapshot["request"]["events"]["sha256"] = hashes["data"]
    hashes["request"] = digest(snapshot["request"])
    for record in snapshot["input_files"]:
        if record["role"] in hashes:
            record["sha256"] = hashes[record["role"]]
    snapshot["project_name"] = "Unsaved input-event preview | " + inputs["project_name"]
    return snapshot
