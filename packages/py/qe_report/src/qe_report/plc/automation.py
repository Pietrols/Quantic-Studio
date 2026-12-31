"""Report of an automation study: what ran, when each signal changed, and the working of the scans that explain it."""

import json

MOST_CHANGES, MOST_WORKED = 400, 30


def _cell(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    return text if len(text) <= 160 else text[:160] + ".."


def _statement(step):
    where = f"{step['in']}: " if "in" in step else ""
    if step["kind"] == "call":
        return f"{where}{step['instance']} ({step['block']})", step["inputs"], step["outputs"]
    if step["kind"] == "function":
        return f"{where}{step['function']}", step["inputs"], step["value"]
    if step["kind"] in ("condition", "case"):
        return f"{where}{step['kind'].upper()}", step["expression"], step["value"]
    return f"{where}{step['target']}", step["expression"], step["value"]


def _working(rows):
    lines = ["| Scan | Line | Statement | Expression or inputs | Result |", "|---|---|---|---|---|"]
    for scan, step in rows:
        name, source, value = _statement(step)
        lines.append(f"| {scan} | {step.get('line', '')} | {_cell(name)} | {_cell(source)} | {_cell(value)} |")
    return lines


def _changed(scans):
    """The first detailed scan and every one that leaves an output or the process different from before."""
    before = None
    for scan in scans:
        state = scan["outputs"], {k: p["after"] for k, p in scan["processes"].items()}
        if state != before:
            yield scan
        before = state


def render_automation(result, trace, envelope, freshness):
    r = result
    profile = f"{r['profile']['profile_id']} {r['profile']['version']}"
    lines = [
        f"# PLC study: {_cell(r['study_name'])}", "",
        f"Program {_cell(r['program_name'])}, instance {_cell(r['instance_name'])} on controller {_cell(r['controller_name'])}.", "",
        "| Quantity | Value | Unit |", "|---|---|---|",
        f"| Outcome | {'every scan completed' if r['status'] == 'complete' else 'stopped by a fault'} | |",
        f"| Simulated time asked | {r['duration_ms']} | ms |", f"| Simulated time reached | {r['reached_ms']} | ms |",
        f"| Task period | {r['period_ms']} | ms |", f"| Completed scans | {r['scans']} of {r['scans_asked']} | |", f"| Language | {profile} | |", "",
        "Inputs are read at the start of a scan. Outputs count from its end, one period later. Then the motor starter moves, when there is one.", ""]
    lines += ["## Signals", "", "| Signal | Role | Type | Unit | First | Last | Changes |", "|---|---|---|---|---|---|---|"]
    for s in r["signals"]:
        kept = "" if s["kept_to_ms"] is None else f" (listed to {s['kept_to_ms']} ms)"
        lines.append(f"| {_cell(s['name'])} | {s['role']} | {_cell(s['type'])} | {_cell(r['units'].get(s['name'], ''))} | {_cell(s['first'])} | {_cell(s['last'])} | {s['count']}{kept} |")
    changes = sorted(((t, s["name"], s["role"], v) for s in trace["signals"] for t, v in s["changes"][1:]), key=lambda c: c[0])
    lines += ["", "## Changes in time", ""]
    if changes:
        lines += ["| Time (ms) | Signal | Role | New value |", "|---|---|---|---|"]
        lines += [f"| {t} | {_cell(name)} | {role} | {_cell(v)} |" for t, name, role, v in changes[:MOST_CHANGES]]
        if len(changes) > MOST_CHANGES:
            lines += ["", f"The first {MOST_CHANGES} of {len(changes)} changes. The table export (CSV) holds all of them."]
    else:
        lines.append("No signal changed.")
    if r["stopped"]:
        stop = r["stopped"]
        lines += ["", "## The scan that stopped", "", f"Scan {stop['scan']} at {stop['time_ms']} ms. Its outputs do not count.", ""]
        lines += ["| Input | Value |", "|---|---|", *(f"| {_cell(k)} | {_cell(v)} |" for k, v in stop["inputs"].items()), ""]
        if stop["steps_before"]:
            lines += [f"{stop['steps_before']} earlier statements of this scan are not listed.", ""]
        lines += _working((stop["scan"], step) for step in stop["steps"]) if stop["steps"] else ["No statement was completed."]
    worked = list(_changed(trace["scans"]))
    lines += ["", "## Working", ""]
    if worked:
        lines += [f"Each executed statement with its value, for the first detailed scan and every one that changed an output or the process{f' (the first {MOST_WORKED} of {len(worked)})' if len(worked) > MOST_WORKED else ''}. "
                  f"Detailed scans kept: {r['detail']['scans']}, from scan {r['detail']['from_scan']}.", ""]
        lines += _working((scan["scan"], step) for scan in worked[:MOST_WORKED] for step in scan["steps"])
    else:
        lines.append("No scan was kept in detail. Choose an earlier start of the details in the study.")
    lines += ["", "## Messages", ""]
    lines += [f"- {d['severity']} {d['code']}: {_cell(d['message'])}" for d in envelope["diagnostics"]] or ["None."]
    lines += ["", "## What this study leaves out", "",
              "- Program execution time, watchdog and jitter: every scan takes exactly one period.",
              "- Other programs, tasks and controllers. Tags they write keep their initial value and the events of the study.",
              "- A real controller. This is a simulation for learning and checking. It is no proof of functional safety and no claim of conformity with a standard.", "",
              "## Origin", "", f"- Run: {envelope['run_id']}", f"- Engine: {envelope['engine']} {envelope['engine_version']}, program form {r['ir_version']}",
              f"- Input SHA-256: {envelope['input_hash']}", f"- Result state at export: {freshness}"]
    return "\n".join(lines) + "\n"
