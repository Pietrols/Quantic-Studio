"""Pure report for a CC-6 PLC scan, including partial or failed execution."""

import json


def _cell(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True).replace("|", "\\|")


def render_report(*, project_name, model, request, result):
    execution = result["execution"]
    provenance = execution["provenance"]
    lines = [
        "# PLC scan report", "", f"Project: {project_name}",
        f"Controller: {model['controller_id']}",
        f"Study: {execution['study_id']}",
        f"Status: **{execution['status']}**",
        f"Requested time: {execution['requested_end_time_s']} s; reached: {execution['reached_time_s']} s",
        f"Scan period: {model['task']['period_ms']} ms; completed scans: {len(result['scans'])}",
        "", "## Execution order", "",
        "Capture inputs at the scan start, execute statements in order, commit outputs, then advance the discrete process.",
        "", "## Scan timeline", "",
        "| Scan | Start (ms) | Commit (ms) | Input image | Output image | Block state | Process state |",
        "|---|---|---|---|---|---|---|",
    ]
    for scan in result["scans"]:
        lines.append("| " + " | ".join([
            str(scan["scan"]), str(scan["start_ms"]), str(scan["commit_ms"]),
            _cell(scan["inputs"]), _cell(scan["outputs"]), _cell(scan["blocks"]),
            _cell(scan["process"]["after"] if scan["process"] else None),
        ]) + " |")
    lines.extend(["", "## Input event trace", "", "| Signal | Time (ms) | Value | First scan |", "|---|---|---|---|"])
    for event in result["events"]:
        lines.append(f"| {event['signal_id']} | {event['time_ms']} | {_cell(event['value'])} | {event['first_scan']} |")
    lines.extend(["", "## Diagnostics", ""])
    for item in execution["diagnostics"]:
        lines.append(f"- {item['code']}: {item['message']}")
    if not execution["diagnostics"]:
        lines.append("No execution diagnostics.")
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {item}" for item in result["limitations"])
    lines.extend(["", "## Provenance", "", f"- Solver: {provenance['solver_name']} {provenance['solver_version']}",
                  f"- Input SHA-256: {provenance['input_hash_sha256']}",
                  f"- Program SHA-256: {result['program']['body_sha256']}",
                  f"- Timestamp: {provenance['timestamp']}"])
    lines.extend(f"- {item['role']}: {item['path']} ({item['sha256']})" for item in execution["input_files"])
    return "\n".join(lines) + "\n"
