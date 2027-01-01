"""Study of the kind `controller`: all programs of one cyclic task together (docs/specs/controller-runtime.md).

`prepare_task` builds the complete run, `simulate_task` calculates it. qe_plc.run calls both, so a study of a task goes the same way
through API, command line, result store and replay as a study of one program.
"""
from __future__ import annotations

import json
from collections import defaultdict
from types import SimpleNamespace

from qe_core.validation import Diagnostic, Outcome

from . import channels as C
from . import overrides as O
from . import run as R
from . import values as T
from .ir.machine import shown
from .runtime import PORTS, Controller, Stopped
from .scan import MAX_SCANS

MOST_WARNINGS = 20


def _warning(code, field, message, name):
    return Diagnostic(code, message, {"element_type": "automation_study", "element_id": name, "field": field}, "warning")


def _names(rows):
    return rows[0] if len(rows) == 1 else f"{', '.join(rows[:-1])} and {rows[-1]}"


def _wire(model, resource, readers, writers, other_writers, tags, study, field="task_id", what="the task", advice="Run all tasks of the controller together instead"):
    """The motor starters whose coil a program of the task drives, or the reason why one cannot be part of the run."""
    found, drivers = [], {}

    def refuse(row, text):
        return [], R._issue("NEEDS_RUNTIME", field, f"Process {row['id']}: {text}. {advice}", study["id"])

    for row in model["processes"]:
        wiring = row["wiring"]
        if not any(tag in readers or tag in writers for tag in wiring.values()):
            continue
        if wiring["coil"] not in writers:
            return refuse(row, f"{what} is connected to it but does not drive its coil")
        if wiring["coil"] in other_writers:
            return refuse(row, "another task writes its coil as well")
        for port in ("contactor_feedback", "overload_ok"):
            tag = wiring[port]
            if tag in writers or tag in other_writers or drivers.setdefault(tag, row["id"]) != row["id"]:
                return refuse(row, f"the tag of its {port.replace('_', ' ')} is written by something else as well")
        # A signal that no program of the task reads is still simulated; it has no tag in this run.
        found.append({"id": row["id"], "coil": wiring["coil"], "initial": dict(row["initial"]),
                      **{port: wiring[port] if wiring[port] in readers else None for port in ("contactor_feedback", "overload_ok")}})
    return found, None


def _said(value):
    text = json.dumps(value).upper() if isinstance(value, bool) else json.dumps(value)
    return text if len(text) <= 40 else text[:40] + ".."


def linked_channels(model, controller, ports, writers, driven, labels):
    """(rows for the run, rows for the result, {id: row of an input}, {tag: why an event cannot set it}, diagnostics)."""
    rows, about, errors = C.link(model, controller, ports, writers, driven)
    inputs = {row["id"]: row for row in rows if row["direction"] == "input"}
    names = {a["id"]: a["label"] for a in about}
    given = {tag: f"Channel {names[row['id']]} gives {labels[tag]} its value. Give the raw value to the channel" for row in inputs.values() for tag in (row["tag"], row["quality_tag"]) if tag is not None}
    return rows, about, inputs, given, errors


def _unseen(events, period, total, labels, start, name):
    """Warnings for events that no scan can see: after the last scan, or replaced before the next scan starts."""
    last, found, more = (total - 1) * period, [], 0
    late = [time for time, _, _ in events if time > last]
    if late:
        found.append(_warning("EVENT_TOO_LATE", "events", f"The last scan starts at {last} ms. No program sees the {len(late)} event{'s' if len(late) > 1 else ''} from {late[0]} ms on", name))
    waiting, seen = {}, dict(start)
    for time, target, value in events:
        if time > last:
            break
        scan = -(-time // period) * period
        if target in waiting:
            when, at, lost = waiting[target]
            if when != scan:
                seen[target] = lost
            elif lost != value and lost != seen[target]:
                more += 1
                if more <= MOST_WARNINGS:
                    found.append(_warning("EVENT_TOO_SHORT", "events", f"{labels[target]} becomes {_said(lost)} at {at} ms and {_said(value)} at {time} ms, but the next scan starts at {scan} ms. No program sees the first value", name))
        waiting[target] = scan, time, value
    if more > MOST_WARNINGS:
        found.append(_warning("EVENT_TOO_SHORT", "events", f"{more - MOST_WARNINGS} more events are replaced before a scan sees them", name))
    return found


def link_programs(model, controller, resource, instances, builds, name, field):
    """The built programs of a run with their links to the tags, or an Outcome with the reasons why they cannot run together."""
    units, rows, warnings, errors = {u["id"]: u for u in model["program_units"]}, {t["id"]: t for t in resource["tags"]}, [], []
    documents, programs = {}, []
    readers, writers = defaultdict(list), defaultdict(list)  # tag -> numbers of the programs, in their order
    ports, open_inputs, signals = {}, {}, []
    for number, instance in enumerate(instances):
        key = instance["unit_id"], *controller["profile"].values()
        built = builds[key] if key in builds else builds.setdefault(key, R.build_instance(model, instance["id"]))
        if built.value is None:
            errors += [d for d in built.diagnostics if d not in errors]
            continue
        warnings += [d for d in built.diagnostics if d.severity != "error" and d not in warnings]
        document, linked = built.value, {c["variable_id"]: c["tag_id"] for c in instance["connections"]}
        documents[instance["unit_id"]] = document
        declared = {v["key"]: v for v in document["units"][document["entry"]]["variables"]}
        program = {"id": instance["id"], "document": instance["unit_id"], "reads": [], "writes": []}
        for v in units[instance["unit_id"]]["variables"]:
            if v["section"] not in ("input", "output"):
                continue
            tag, row, kind = linked.get(v["id"]), declared[v["name"].upper()], None
            kind, reads = row["type"], v["section"] == "input"
            if tag is None:  # a place of its own, so that a study can set it and a result can show it. No ID holds a "."
                tag = f"{instance['id']}.{v['id']}"
                ports[tag] = {"id": tag, "document": instance["unit_id"], "type": kind, "value": row["initial"]}
                signals.append((tag, f"{instance['name']}.{v['name']}", "input" if reads else "output", kind, v.get("unit")))
                if reads:
                    open_inputs[instance["id"], v["id"]] = tag
            elif tag not in ports:
                value = T.given(rows[tag]["initial"], kind, document["types"]) if "initial" in rows[tag] else T.start(kind, document["types"])
                if value is None:
                    return Outcome(diagnostics=[R._issue("EVENT_VALUE", field, f"The initial value of tag {rows[tag]['name']} does not fit {T.text(kind)}", name)])
                ports[tag] = {"id": tag, "document": instance["unit_id"], "type": kind, "value": value}
            program["reads" if reads else "writes"].append([v["name"], tag])
            (readers if reads else writers)[tag].append(number)
        programs.append(program)
    if errors:
        return Outcome(diagnostics=errors)
    # The tags first, in the order of the tag table; then what has no tag.
    signals = [(t, rows[t]["name"], "output" if t in writers else "input", ports[t]["type"], rows[t].get("unit")) for t in rows if t in ports] + signals
    return SimpleNamespace(units=units, rows=rows, warnings=warnings, documents=documents, programs=programs, readers=readers, writers=writers,
                           ports=ports, open_inputs=open_inputs, signals=signals)


def prepare_task(model, study, builds) -> Outcome:
    """The complete run of a task, or the reasons why it cannot run. The model is valid and is not changed."""
    name = study["id"]

    def refuse(code, field, message):
        return Outcome(diagnostics=[R._issue(code, field, message, name)])

    found = next(((c, r, t) for c in model["controllers"] for r in c["resources"] for t in r["tasks"] if t["id"] == study["task_id"]), None)
    if found is None:
        return refuse("MISSING_LINK", "task_id", "The task does not exist")
    controller, resource, task = found
    if task["kind"] != "cyclic":
        return refuse("NEEDS_RUNTIME", "task_id", "Only a cyclic task can run alone. Run all tasks of the controller together to see an event task")
    instances = [i for i in resource["program_instances"] if i["task_id"] == task["id"]]
    if not instances:
        return refuse("EMPTY_TASK", "task_id", f"No program runs in task {task['name']}")
    total = -(-study["duration_ms"] // task["period_ms"])
    if total * len(instances) > MAX_SCANS:
        return refuse("RUN_LIMIT", "duration_ms", f"{total} scans of {len(instances)} program{'s' if len(instances) > 1 else ''} exceed the limit of {MAX_SCANS} program scans")

    parts = link_programs(model, controller, resource, instances, builds, name, "task_id")
    if isinstance(parts, Outcome):
        return parts
    units, rows, warnings, documents, programs = parts.units, parts.rows, parts.warnings, parts.documents, parts.programs
    readers, writers, ports, open_inputs, signals, errors = parts.readers, parts.writers, parts.ports, parts.open_inputs, parts.signals, []

    others = {link["tag_id"] for i in resource["program_instances"] if i["task_id"] != task["id"] for link in i["connections"]
              if any(v["id"] == link["variable_id"] and v["section"] == "output" for v in units[i["unit_id"]]["variables"])}
    called = [i["name"] for i in instances]
    for tag, numbers in writers.items():
        if len(numbers) > 1:
            who = list(dict.fromkeys(called[n] for n in numbers))
            warnings.append(_warning("SEVERAL_WRITERS", "task_id", f"Tag {rows[tag]['name']} is written by {_names(who)}{' more than once' if len(who) < len(numbers) else ''}; in each scan the last one, {called[numbers[-1]]}, wins", name))
    for tag in rows:
        if tag in others and (tag in readers or tag in writers):
            warnings.append(_warning("OTHER_WRITER", "task_id", f"A program of another task writes tag {rows[tag]['name']}. This run does not contain that program; run all tasks of the controller to see them together", name))
    processes, error = _wire(model, resource, readers, writers, others, rows, study)
    if error:
        return Outcome(diagnostics=[error])
    driven = {p[port] for p in processes for port in ("contactor_feedback", "overload_ok")}
    starters = {p["id"] for p in processes}
    channels, channel_rows, analog, given, errors = linked_channels(model, controller, ports, writers, driven, {t: label for t, label, *_ in signals})
    if errors:
        return Outcome(diagnostics=errors)

    events, labels = [], {t: label for t, label, *_ in signals} | {f".{p}.{port}": f"{p} {port.replace('_', ' ')}" for p in starters for port in PORTS}
    for i, event in enumerate(study["events"]):
        target, value, port = event["target_id"], event["value"], event.get("port")
        if target in starters:
            if port not in PORTS or not isinstance(value, bool):
                errors.append(R._issue("EVENT_TARGET", f"events.{i}.port", f"An event of a motor starter has the port {' or '.join(PORTS)} and the value true or false", name))
            else:
                events.append([event["time_ms"], f".{target}.{port}", value])
            continue
        if target in analog:
            if wrong := C.take(analog[target], i, event, name, R._issue):
                errors.append(wrong)
            continue
        tag, text = open_inputs.get((target, port)) if port is not None else target if target in rows and target in ports else None, None
        if tag is None:
            text = "Must name a tag that the task reads, an open input (the running program, with the variable as port), or a process"
        elif tag in given:
            text = given[tag]
        elif tag in driven:
            text = "The process gives this signal its value"
        elif tag not in readers:
            text = f"No program of the task reads {labels[tag]}"
        elif tag in writers and min(writers[tag]) < min(readers[tag]):
            text = f"{called[min(writers[tag])]} writes {labels[tag]} in each scan before a program reads it, so this event would change nothing"
        if text:
            errors.append(R._issue("EVENT_TARGET", f"events.{i}.target_id", text, name))
            continue
        fitting = T.given(value, ports[tag]["type"], documents[ports[tag]["document"]]["types"])
        if fitting is None:
            errors.append(R._issue("EVENT_VALUE", f"events.{i}.value", f"The value does not fit {T.text(ports[tag]['type'])}", name))
        else:
            events.append([event["time_ms"], tag, fitting])
    forced, told, wrong = O.take(study, parts, labels, lambda code, field, text: R._issue(code, field, text, name))
    errors += wrong
    if errors:
        return Outcome(diagnostics=errors)
    events.sort(key=lambda e: e[0])  # events of one time keep the order of the study
    C.sort(channels)
    warnings += _unseen(events, task["period_ms"], total, labels, {t: p["value"] for t, p in ports.items()} | dict.fromkeys((f".{p}.{port}" for p in starters for port in PORTS), False), name)
    warnings += C.late(channels, (total - 1) * task["period_ms"], name, _warning)
    run = {"kind": "controller", "period_ms": task["period_ms"], "duration_ms": study["duration_ms"], "detail_from_ms": study["detail_from_ms"],
           "documents": documents, "programs": programs, "tags": list(ports.values()), "processes": processes, "events": events, **({"channels": channels} if channels else {}), **({"overrides": forced} if forced else {})}
    about = {"kind": "controller", "study_id": name, "study_name": study["name"], "task_id": task["id"], "task_name": task["name"], "controller_name": controller["name"],
             "profile": dict(controller["profile"]), "units": {label: unit for _, label, _, _, unit in signals if unit},
             "programs": [{"instance_id": i["id"], "instance_name": i["name"], "program_unit_id": i["unit_id"], "program_name": units[i["unit_id"]]["name"],
                          "ports": [v["name"] for v in units[i["unit_id"]]["variables"] if v["section"] in ("input", "output")]} for i in instances], **({"channels": channel_rows} if channels else {}), **({"overrides": told} if forced else {})}
    return Outcome({"run": run, "about": about, "signals": [[t, label, role] for t, label, role, *_ in signals]}, warnings)


def _brief(scan, labels):
    """A cycle as it is stored: tags by their name, large values by their size."""
    parts = [{**p, **{part: {k: shown(v) for k, v in p[part].items()} for part in ("inputs", "outputs")}} for p in scan["programs"]]
    if "wanted" in scan:
        scan = {**{k: v for k, v in scan.items() if k != "wanted"}, "wanted": {labels[t]: shown(v) for t, v in scan["wanted"].items()}}
    return R.portable({**scan, "sampled": {labels[t]: shown(v) for t, v in scan["sampled"].items()}, "programs": parts})


def _notes(remarks):
    """Remarks that only the run can make. A result without any does not mention them."""
    return {"notes": [{"code": code, "severity": "warning", "field": field, "message": text} for _, code, field, text in remarks]} if remarks else {}


def simulate_task(prepared, progress=None):
    """(result, trace, fault) of a prepared task."""
    run, about = prepared["run"], prepared["about"]
    controller, period, total = Controller(run), run["period_ms"], -(-run["duration_ms"] // run["period_ms"])
    labels, kinds = {t: label for t, label, _ in prepared["signals"]}, {t["id"]: t["type"] for t in run["tags"]}
    signals = R._Signals()
    for tag, label, role in prepared["signals"]:
        signals.add(label, role, kinds[tag], controller.tags[tag])
    for process, starter, _ in controller.starters:
        for state, value in {**starter.state(), "motor_running": starter.contactor_closed}.items():
            signals.add(f"{process['id']}.{state}", "process", "BOOL", value)
    book = C.Book(prepared, controller.channels, signals, controller.tags)
    hand, overrides, before = O.Schedule(run), O.Book(prepared), {}
    targets = {f".{p['id']}.{port}": (p["id"], port) for p in run["processes"] for port in PORTS}
    events, work = run["events"], [{"most": 0, "scan": 0} for _ in run["programs"]]
    kept, budget, position, last, fault, stopped = [], R.DETAIL_BYTES, 0, None, None, None
    for k in range(total):
        start, end, due = k * period, (k + 1) * period, []
        while position < len(events) and events[position][0] <= start:
            due.append((targets.get(events[position][1], events[position][1]), events[position][2]))
            position += 1
        held = hand.at(start)
        if held or before:
            due = [*hand.released(before, held, start), *due]
            overrides.see(start, held)
        before = held
        wanted = start >= run["detail_from_ms"] and budget > 0
        controller.record(wanted or k == total - 1)
        try:
            scan = controller.cycle(due, held)
        except Stopped as stop:
            fault = stop.fault
            stopped = R.portable({**stop.report, "inputs": {n: shown(v) for n, v in stop.report["inputs"].items()}, "program": run["programs"][stop.number]["id"],
                                  "finished": [p["id"] for p in run["programs"][:stop.number]]})
            break
        if held:
            scan["wanted"] |= {tag: hand.outside(tag, start) for tag in held if tag not in hand.written}
            for tag, value in scan["wanted"].items():
                overrides.wanted(tag, value, start)
        book.see(start)
        book.give(end, controller.tags)
        for tag, value in scan["sampled"].items():
            signals.see(labels[tag], "output" if ("output", labels[tag]) in signals.rows else "input", start, value)
        for tag, label, role in prepared["signals"]:
            if role == "output":
                signals.see(label, role, end, controller.tags[tag])
        for process, moved in scan["processes"].items():
            for state, value in moved["after"].items():
                signals.see(f"{process}.{state}", "process", end, value)
        for most, program in zip(work, scan["programs"]):
            if program["executed"] > most["most"]:
                most |= {"most": program["executed"], "scan": k}
        if wanted:
            scan = _brief(scan, labels)
            budget -= len(json.dumps(scan))
            kept.append(scan)
        last = scan
        if progress and total >= 50 and k % (total // 50) == 0:
            progress(k / total)
    done = controller.cycles
    channels, remarks = book.done(done * period, controller.tags)
    forced, hints = overrides.done()
    rows = signals.done()
    if last is not None and (not kept or kept[-1] is not last):
        last = _brief(last, labels)
    result = {
        "result_version": "1.0.0", **about, "engine": R.ENGINE, "ir_version": next(iter(run["documents"].values()))["ir_version"],
        "period_ms": period, "duration_ms": run["duration_ms"], "status": "complete" if fault is None else "stopped",
        "scans": done, "scans_asked": total, "reached_ms": done * period,
        **channels, **forced, **_notes([*hints, *remarks]), "signals": [{k: v for k, v in row.items() if k != "changes"} | {"first": row["changes"][0][1]} for row in rows],
        "work": [{"instance_id": p["id"], "most_statements": w["most"], "at_scan": w["scan"], "limit": run["documents"][p["document"]]["step_limit"]} for p, w in zip(run["programs"], work)],
        "last_scan": last, "stopped": stopped, "processes": [{"id": p["id"], "coil": labels[p["coil"]]} for p in run["processes"]],
        "detail": {"from_scan": kept[0]["scan"] if kept else None, "scans": len(kept), "complete": bool(kept) and kept[-1]["scan"] == done - 1}}
    return result, {"signals": rows, "scans": kept}, fault
