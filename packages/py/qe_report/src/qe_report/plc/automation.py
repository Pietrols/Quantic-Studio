"""Report of an automation study: what ran, when each signal changed, and the working of the scans that explain it."""

import json

MOST_CHANGES, MOST_WORKED, MOST_RUNS = 400, 30, 100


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


def _working(rows, word="Scan"):
    rows = list(rows)
    place = "Rung" if any(step.get("target", "").startswith("power ") for _, step, *_ in rows) else "Line"  # steps of a ladder program
    lines = [f"| {word} | {place} | Statement | Expression or inputs | Result |", "|---|---|---|---|---|"]
    for scan, step, *program in rows:
        name, source, value = _statement(step)
        name = f"{program[0]}: {name}" if program and program[0] else name
        lines.append(f"| {scan} | {step.get('line', '')} | {_cell(name)} | {_cell(source)} | {_cell(value)} |")
    return lines


def _parts(result, scan):
    """The programs that ran in a detailed scan, as (name, part). A study of one program has no names to tell apart."""
    if result.get("kind") not in ("controller", "resource"):
        return [("", scan)]
    names = {p["instance_id"]: p["instance_name"] for p in result["programs"]}
    return [(names[part["instance"]], part) for part in scan["programs"]]


def _changed(result, scans):
    """The first detailed scan and every one that leaves an output or the process different from before."""
    before = {}  # of each task: with several tasks two scans in a row need not belong together
    for scan in scans:
        state = [part["outputs"] for _, part in _parts(result, scan)], {k: p["after"] for k, p in scan["processes"].items()}
        if state != before.get(scan.get("task")):
            yield scan
        before[scan.get("task")] = state


def _tasks(r):
    """Tasks, their answer times and the first runs of a CPU."""
    names = {p["instance_id"]: p["instance_name"] for p in r["programs"]}
    lines = ["## Tasks", "", "| Task | Starts | Priority | Programs, in their order | Assumed time of a run | Releases | Runs | Skipped | Interrupted | Longest run (ms) | Worst answer time (ms) | Released at (ms) |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in r["tasks"]:
        starts = f"every {t['period_ms']} ms" if t["kind"] == "cyclic" else f"when {_cell(t['trigger'])} becomes TRUE"
        lines.append(f"| {_cell(t['name'])} | {starts} | {t['priority']} | {_cell(', '.join(names[i] for i in t['programs']))} | {t['run_us']} us and {t['statement_ns']} ns for each statement | {t['releases']} | {t['runs']} | {t['skipped']} "
                     f"| {t['interrupted']} | {t['longest_run_ms']} | {'' if t['worst_response_ms'] is None else t['worst_response_ms']} | {'' if t['worst_at_ms'] is None else t['worst_at_ms']} |")
    busy = " + ".join(str(t["busy_ms"]) for t in r["tasks"])
    lines += ["", f"Load of the CPU: ({busy}) ms / {r['reached_ms']} ms = {r['load_percent']} %." if r["reached_ms"] else "The CPU did not run.", "",
              "A smaller priority number is more urgent. A more urgent task interrupts. The answer time goes from the release of a task to its end. The execution times are assumptions of this study, not times of a real controller.", "",
              "## Schedule", "", "| Task | Released (ms) | Started (ms) | Ended (ms) | On the CPU (ms) | Statements |", "|---|---|---|---|---|---|"]
    rows = r["schedule"]["rows"]
    for task, release, start, end, executed, parts in rows[:MOST_RUNS]:
        lines.append(f"| {_cell(r['tasks'][task]['name'])} | {release} | {'waited' if start is None else start} | {'not ended' if end is None else end} | {', '.join(f'{a} to {b}' for a, b in parts) or 'no time'} | {executed} |")
    if len(rows) > MOST_RUNS or r["schedule"]["listed_to_ms"] is not None:
        lines += ["", f"The first {min(len(rows), MOST_RUNS)} of {r['scans'] + r['unfinished']} runs."]
    return [*lines, ""]


def _limits(r):
    """What the study watched, and what was violated."""
    names = {t["task_id"]: t["name"] for t in r["tasks"]}

    def show(value, first=None):
        return "none" if value is None else f"{value}, first at {first} ms" if first is not None else value

    lines = ["## Limits", "", "| Task | Deadline (ms) | Missed | Smallest margin (ms) | Budget (us) | Runs over it | Watchdog (ms) | Longest run with interruptions (ms) | Queue | Most in it | Lost releases |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in r["limits"]["tasks"]:
        lines.append(f"| {_cell(names[t['task_id']])} | {show(t['deadline_ms'])} | {show(t['missed'], t['first_missed_ms'])} | {'' if t['margin_ms'] is None else t['margin_ms']} | {show(t['budget_us'])} | {show(t['over_budget'], t['first_over_ms'])} "
                     f"| {show(t['watchdog_ms'])} | {t['longest_elapsed_ms']} | {t['queue']} | {t['most_queued']} | {show(t['lost'], t['first_lost_ms'])} |")
    return [*lines, "", "All limits were kept in this study." if r["limits"]["kept"] and r["status"] == "complete" else "**A limit was violated.**" if not r["limits"]["kept"] else "The controller stopped before the end, so the limits are not proven for the whole time.",
            "This holds for the assumed times and the events of this study. It is no guarantee about a real controller.", ""]


def _restarts(r):
    """When the controller was off, what stopped it before, and what it kept to the end."""
    names, lines = {t["task_id"]: t["name"] for t in r["tasks"]}, []
    if r["stops"]:
        lines += ["## Stops before a restart", "", "| Stopped (ms) | Task | Message |", "|---|---|---|", *(f"| {s['time_ms']} | {_cell(names[s['task']])} | {_cell(s['code'])}: {_cell(s['message'])} |" for s in r["stops"]), ""]
    if r["restarts"]:
        lines += ["## Restarts", "", "| Off (ms) | On again (ms) | Kind | Before it | Runs cut or waiting | Values kept | Contactors that closed again in the first run |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {o['time_ms']} | {'not in this study' if o['on_ms'] is None else o['on_ms']} | {o['mode']} | {o['was']} | {o['dropped']} | {o['kept']} | {_cell(', '.join(o['motors']) or 'none')} |" for o in r["restarts"]]
        lines += ["", "A warm restart keeps the values marked retain, a cold restart keeps nothing. While the controller is off the contactors are open.", ""]
    if r["memory"] is None:
        return [*lines, "## Values that a warm restart would keep at the end", "", "They are too many for a document.", ""]
    rows = [(t["name"], t["type"], t["value"]) for t in r["memory"]["tags"]]
    called = {p["instance_id"]: p["instance_name"] for p in r["programs"]}
    rows += [(f"{called[p['instance_id']]}.{v['path']}", v["type"], v.get("value", v.get("state", {}).get("block"))) for p in r["memory"]["programs"] for v in p["values"] if len(v) > 2]
    lines += ["## Values that a warm restart would keep at the end", ""]
    if not rows:
        return [*lines, "Nothing is marked retain.", ""]
    lines += ["| Name | Type | Value |", "|---|---|---|", *(f"| {_cell(n)} | {_cell(t)} | {_cell(json.dumps(v) if isinstance(v, (dict, list)) else v)[:300]} |" for n, t, v in rows[:MOST_RUNS]), ""]
    return lines + ([f"The first {MOST_RUNS} of {len(rows)}.", ""] if len(rows) > MOST_RUNS else [])


def _overrides(rows):
    """What the study held by hand. It stands before all results, so that nobody reads them without it."""
    lines = ["## Overrides", "", f"**This study holds {len(rows)} signal{'s' if len(rows) > 1 else ''} by hand. The result shows the controller with {'them' if len(rows) > 1 else 'it'} and is no evidence for the program without.**", "",
             "| Signal | Held at | Asked from (ms) | Until (ms) | Acted from (ms) | Until (ms) | Something else wanted |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        acted = "never" if r["acted_from_ms"] is None else r["acted_from_ms"]
        until = "" if r["acted_from_ms"] is None else "the end" if r["acted_until_ms"] is None else r["acted_until_ms"]
        wanted = f"{r['differed']} times, first at {r['first_differed_ms']} ms" if r["differed"] else "never"
        lines.append(f"| {_cell(r['label'])} | {_cell(r['value'])} | {r['from_ms']} | {'the end' if r['until_ms'] is None else r['until_ms']} | {acted} | {until} | {wanted} |")
    return [*lines, ""]


def _channels(rows):
    """What the channels of the controller did, and with which settings."""
    def number(value):
        return "" if value is None else f"{value:.7g}" if isinstance(value, float) else str(value)

    def settings(row):
        p, found = row["parts"], []
        if s := p.get("scaling"):
            found.append(f"raw {number(s['raw_low'])} to {number(s['raw_high'])} is {number(s['low'])} to {number(s['high'])} {s.get('unit', '')}".strip())
        if g := p.get("limits"):
            sides = [f"below {number(g['under'])}"] * ("under" in g) + [f"above {number(g['over'])}"] * ("over" in g)
            answer = {"last": "the last good value", "low": "the low end", "high": "the high end"}.get(g["answer"]) or number(g["value"])
            found.append(f"bad {' or '.join(sides)}, then {answer}")
        found += [text.format(p[key]) for key, text in (("filter_ms", "filter {} ms"), ("deadband", "deadband {}"), ("stale_after_ms", "stale after {} ms")) if key in p]
        return "; ".join(found)
    lines = ["## Channels", "", "| Channel | Direction | Tag | Settings | Last raw value | Last value | Unit |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {_cell(c['label'])} | {c['direction']} | {_cell(c['tag'])} | {_cell(settings(c))} | {number(c['raw'])} | {_cell(number(c['value']))} | {_cell(c['unit'] or '')} |" for c in rows]
    inputs = [c for c in rows if c["direction"] == "input"]
    if inputs:
        lines += ["", "| Input | Quality at the end | Bad in all (ms) | First bad (ms) | By reason (ms) | Last value arrived (ms) | Quality tag |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {_cell(c['label'])} | {c['quality']} | {c['bad_ms']} | {'never' if c['first_bad_ms'] is None else c['first_bad_ms']} | {', '.join(f'{k} {v}' for k, v in c['reasons'].items())} | {'never' if c['updated_ms'] is None else c['updated_ms']} | {_cell(c['quality_tag'] or 'none')} |" for c in inputs]
        lines += ["", "value = low + (raw - raw_low) (high - low) / (raw_high - raw_low). A setting that is not named was not given, so nothing was checked for it.", ""]
    return [*lines, ""]


def render_automation(result, trace, envelope, freshness):
    r = result
    profile = f"{r['profile']['profile_id']} {r['profile']['version']}"
    task, cpu = r.get("kind") == "controller", r.get("kind") == "resource"
    word = "Run" if cpu else "Scan"
    lines = [
        f"# PLC study: {_cell(r['study_name'])}", "",
        f"All tasks of CPU {_cell(r['resource_name'])} on controller {_cell(r['controller_name'])}." if cpu
        else f"Task {_cell(r['task_name'])} on controller {_cell(r['controller_name'])}, all programs together." if task
        else f"Program {_cell(r['program_name'])}, instance {_cell(r['instance_name'])} on controller {_cell(r['controller_name'])}.", "",
        "| Quantity | Value | Unit |", "|---|---|---|",
        f"| Outcome | {('the whole time simulated' if cpu else 'every scan completed') if r['status'] == 'complete' else 'stopped by a fault' if r['stopped'].get('steps') is not None else 'stopped by a watchdog' if r['stopped']['code'] == 'WATCHDOG' else 'stopped, the schedule could not go on'} | |",
        f"| Simulated time asked | {r['duration_ms']} | ms |", f"| Simulated time reached | {r['reached_ms']} | ms |",
        *([f"| Completed task runs | {r['scans']} | |"] if cpu else [f"| Task period | {r['period_ms']} | ms |", f"| Completed scans | {r['scans']} of {r['scans_asked']} | |"]), f"| Language | {profile} | |", "",
        "A task copies the tags it reads when it starts, and gives its outputs when it ends. Then the motor starter that it drives moves, when there is one." if cpu
        else "Inputs are read at the start of a scan. Outputs count from its end, one period later. Then the motor starter moves, when there is one.", ""]
    if "overrides" in r:
        lines += _overrides(r["overrides"])
    if cpu:
        lines += _tasks(r)
        if "limits" in r:
            lines += _limits(r)
        if "restarts" in r:
            lines += _restarts(r)
    if task:
        lines += ["## Programs in their order", "", "| Order | Program | Program unit | Most statements in one scan | At scan | Limit |", "|---|---|---|---|---|---|"]
        lines += [f"| {k + 1} | {_cell(p['instance_name'])} | {_cell(p['program_name'])} | {w['most_statements']} | {w['at_scan']} | {w['limit'] or 'none'} |" for k, (p, w) in enumerate(zip(r["programs"], r["work"]))]
        lines += ["", "Each program copies its inputs from the tags, runs once, and writes its outputs to the tags. A later program sees them in the same scan, an earlier one in the next.", ""]
    if "channels" in r:
        lines += _channels(r["channels"])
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
        if cpu:
            who = next(t["name"] for t in r["tasks"] if t["task_id"] == stop["task"])
            lines += ["", "## The run that stopped", "", f"Task {_cell(who)}, {'not started' if stop['started_ms'] is None else 'started at ' + str(stop['started_ms']) + ' ms'}, stopped the controller at {stop['time_ms']} ms. Its outputs do not count, and no other task goes on.", ""]
        else:
            lines += ["", "## The scan that stopped", "", f"Scan {stop['scan']} at {stop['time_ms']} ms. Its outputs do not count.", ""]
        if (task or cpu) and "program" in stop:
            names = {p["instance_id"]: _cell(p["instance_name"]) for p in r["programs"]}
            before = ", ".join(names[i] for i in stop["finished"])
            lines += [f"Stopped by {names[stop['program']]}. {f'Before it ran: {before}. What they wrote in this scan does not count either.' if before else 'It was the first program of the scan.'}", ""]
        if "steps" not in stop:
            stop = {**stop, "inputs": {}, "steps": [], "steps_before": 0}
        lines += ["| Input | Value |", "|---|---|", *(f"| {_cell(k)} | {_cell(v)} |" for k, v in stop["inputs"].items()), ""] if stop["inputs"] else []
        if stop["steps_before"]:
            lines += [f"{stop['steps_before']} earlier statements of this scan are not listed.", ""]
        lines += _working((stop["scan"], step) for step in stop["steps"]) if stop["steps"] else ["No statement was completed."]
    worked = list(_changed(r, trace["scans"]))
    lines += ["", "## Working", ""]
    if worked:
        lines += [f"Each executed statement with its value, for the first detailed scan and every one that changed an output or the process{f' (the first {MOST_WORKED} of {len(worked)})' if len(worked) > MOST_WORKED else ''}. "
                  f"Detailed {word.lower()}s kept: {r['detail']['scans']}, from {word.lower()} {r['detail']['from_scan']}.", ""]
        lines += _working(((scan["scan"], step, name) for scan in worked[:MOST_WORKED] for name, part in _parts(r, scan) for step in part["steps"]), word)
    else:
        lines.append("No scan was kept in detail. Choose an earlier start of the details in the study.")
    lines += ["", "## Messages", ""]
    lines += [f"- {d['severity']} {d['code']}: {_cell(d['message'])}" for d in envelope["diagnostics"]] or ["None."]
    lines += ["", "## What this study leaves out", "",
              f"- The execution time of a real controller{'' if 'limits' in r else ', the watchdogs of the tasks'} and jitter. The times here follow from the assumptions above." if cpu else "- Program execution time, watchdog and jitter: every scan takes exactly one period.",
              "- Other CPUs and controllers. Tags they write keep their initial value and the events of the study." if cpu else f"- Other {'' if task else 'programs, '}tasks and controllers. Tags they write keep their initial value and the events of the study.",
              "- A real controller. This is a simulation for learning and checking. It is no proof of functional safety and no claim of conformity with a standard.", "",
              "## Origin", "", f"- Run: {envelope['run_id']}", f"- Engine: {envelope['engine']} {envelope['engine_version']}, program form {r['ir_version']}",
              f"- Input SHA-256: {envelope['input_hash']}", f"- Result state at export: {freshness}"]
    return "\n".join(lines) + "\n"
