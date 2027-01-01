"""Runs one automation study of a CC-22 project over simulated time (docs/specs/automation-studies.md): a program instance here, all
programs of a task in qe_plc.controller.

`prepare` turns model and study into a complete, self-contained run: the checked program, the input events in engine values, the
period and the length. Everything that decides the result is in it, so its hash identifies the calculation. API, worker and
command line all go through `run_study`.
"""
from __future__ import annotations

import json
from collections import defaultdict

from qe_core.automation import (
    load_profile,
    validate_automation,
    validate_project,
    validate_study_row,
)
from qe_core.plc_contracts import LANGUAGE as SUBSET
from qe_core.studies import canonical_input_hash
from qe_core.validation import Diagnostic, Outcome, diagnostic

from . import channels as C
from . import values as T
from .errors import PlcError
from .ir import Machine, build_subset, load_ir
from .ir.machine import shown
from .library.control import changed
from .process import MotorStarter
from .scan import MAX_SCANS
from .st import build_project, locate
from .st.build import LANGUAGE, VERSION
from .st.project import build_units
from .study import compose
from .values import portable

ENGINE = "qe_plc.ir"
PORTS = ("overload_event", "overload_reset")
DETAIL_BYTES = 16_000_000  # working that is kept, scan by scan
CHANGE_BYTES = 8_000_000  # changes of signals that are kept


def _issue(code, field, message, identifier):
    return diagnostic(code, message, "automation_study", identifier, field)


def _subset(model, unit):
    """IR of a program of the first language. Its lines are those of the stored body, not of the composed text."""
    blocks = set(load_profile(SUBSET, "0.1.0")["library"]["blocks"])
    rows = [{**v, "type": v["type"].upper() if isinstance(v["type"], str) else v["type"]} for v in unit["variables"]]
    odd = next((v for v in rows if v.get("constant") or v.get("retain") or v["section"] not in ("input", "output", "internal")), None)
    if odd:
        return Outcome(diagnostics=[diagnostic("NOT_REPRESENTABLE", f"{SUBSET} has only plain input, output and internal variables", "variables", odd["id"], "section")])
    source, header = compose({"program": {"program_id": unit["name"], "body": unit["body"]["text"]},
                              "variables": [v for v in rows if v["type"] not in blocks],
                              "instances": [{"name": v["name"], "block": v["type"]} for v in rows if v["type"] in blocks]})
    try:
        document = build_subset(source)
    except PlcError as error:
        error.line, error.unit = max(1, error.line - header), unit["name"].upper()
        return Outcome(diagnostics=[locate(error, model)])
    program = document["units"][document["entry"]]
    for row in program["variables"]:
        row["span"] = [1, 1, 1, 1]
    stack = [program["body"]]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if "span" in node:
                a, b, c, d = node["span"]
                node["span"] = [a - header, b, c - header, d]
            stack += [v for k, v in node.items() if k not in ("span", "type")]
        elif isinstance(node, list):
            stack += node
    return Outcome(load_ir(document))


def build_instance(model, instance_id) -> Outcome:
    """IR of the program behind an instance, in the language of its controller. `model` is valid."""
    for controller in model["controllers"]:
        for resource in controller["resources"]:
            for instance in resource["program_instances"]:
                if instance["id"] == instance_id and controller["profile"]["profile_id"] == SUBSET:
                    return _subset(model, next(u for u in model["program_units"] if u["id"] == instance["unit_id"]))
    return build_project(model, instance_id, checked=True)


def check_model(model, builds=None):
    """Diagnostics of a model with every program instance built. Nothing runs. `builds` collects what was built."""
    found, seen = list(validate_project(model)), {} if builds is None else builds
    if any(d.severity == "error" for d in found):
        return found
    for controller in model["controllers"]:
        for instance in (i for r in controller["resources"] for i in r["program_instances"]):
            key = instance["unit_id"], *controller["profile"].values()
            if key not in seen:
                seen[key] = build_instance(model, instance["id"])
                found += [d for d in seen[key].diagnostics if d not in found]
    return found if seen else found + _unused(model)


def _unused(model):
    """Messages of programs while nothing runs them yet, so that a user need not make a controller first to see a mistake."""
    first = next((u for u in model["program_units"] if u["kind"] == "program"), None)
    if first is None:
        return []
    return build_units(model, first["id"], load_profile(LANGUAGE, VERSION)).diagnostics


def _processes(model, links, others, study):
    """The motor starters whose coil this program drives, or the reason why one of them cannot be part of the run."""
    found, drivers = [], {}

    def refuse(row, text):
        return [], _issue("NEEDS_RUNTIME", "instance_id", f"Process {row['id']}: {text}. Run the whole task instead, there the programs work together", study["id"])

    for row in model["processes"]:
        wiring = row["wiring"]
        wires = {port: links.get(tag, []) for port, tag in wiring.items()}
        if not any(wires.values()):
            continue
        outputs = [v["name"] for v in wires["coil"] if v["section"] == "output"]
        signals = {port: [v["name"] for v in wires[port] if v["section"] == "input"] for port in ("contactor_feedback", "overload_ok")}
        if not outputs:
            return refuse(row, "this program is connected to it but does not drive its coil")
        if len(outputs) > 1 or wiring["coil"] in others:
            return refuse(row, "its coil has several writers")
        for port, names in signals.items():
            tag = wiring[port]
            if len(names) != len(wires[port]) or tag in others or drivers.setdefault(tag, row["id"]) != row["id"]:
                return refuse(row, f"the tag of its {port.replace('_', ' ')} is written by something else as well")
        found.append({"id": row["id"], "coil": outputs[0], **signals, "initial": dict(row["initial"])})
    return found, None


def check_document(document):
    """Diagnostics of an automation document: its form, every program built and every study prepared. Nothing runs."""
    found = validate_automation(document)
    if any(d.severity == "error" for d in found):
        return found
    builds = {}
    found = check_model(document["model"], builds) + changed(document["model"])
    for study in document["studies"]:
        found += [d for d in _prepare(document["model"], study, builds).diagnostics if d not in found]
    return found


def prepare(model, study) -> Outcome:
    """The complete run of a study, or the reasons why it cannot run. Neither argument is changed."""
    errors = validate_study_row(study) or [d for d in validate_project(model) if d.severity == "error"]
    return Outcome(diagnostics=errors) if errors else _prepare(model, study, {})


def _prepare(model, study, builds):
    if study["kind"] == "controller":
        from .controller import prepare_task  # it uses the parts of this module

        return prepare_task(model, study, builds)
    if study["kind"] == "resource":
        from .resource import prepare_resource

        return prepare_resource(model, study, builds)
    name = study["id"]
    found = next(((c, r, i) for c in model["controllers"] for r in c["resources"] for i in r["program_instances"] if i["id"] == study["instance_id"]), None)
    if found is None:
        return Outcome(diagnostics=[_issue("MISSING_LINK", "instance_id", "The program instance does not exist", name)])
    controller, resource, instance = found
    task = next(t for t in resource["tasks"] if t["id"] == instance["task_id"])
    if task["kind"] != "cyclic":
        return Outcome(diagnostics=[_issue("NEEDS_RUNTIME", "instance_id", "Only a program in a cyclic task can run alone. Run all tasks of the controller together to see an event task", name)])
    if (scans := -(-study["duration_ms"] // task["period_ms"])) > MAX_SCANS:
        return Outcome(diagnostics=[_issue("RUN_LIMIT", "duration_ms", f"{scans} scans exceed the limit of {MAX_SCANS}", name)])
    key = instance["unit_id"], *controller["profile"].values()
    built = builds[key] if key in builds else build_instance(model, instance["id"])
    if built.value is None:
        return built
    document, unit = built.value, next(u for u in model["program_units"] if u["id"] == instance["unit_id"])
    ports = {v["key"]: v for v in document["units"][document["entry"]]["variables"] if v["section"] in ("input", "output")}
    variables = {v["id"]: v for v in unit["variables"] if v["section"] in ("input", "output")}
    tags = {t["id"]: t for t in resource["tags"]}
    links, connected = defaultdict(list), {}
    for link in instance["connections"]:
        links[link["tag_id"]].append(variables[link["variable_id"]])
        connected[link["variable_id"]] = link["tag_id"]
    for tag, rows in links.items():
        if {v["section"] for v in rows} == {"input", "output"}:
            return Outcome(diagnostics=[_issue("NEEDS_RUNTIME", "instance_id", f"The program writes and reads tag {tags[tag]['name']}. Run its whole task instead, there tags are shared", name)])
    warnings = [d for d in built.diagnostics if d.severity != "error"]
    rows = C.active(controller)
    told, analog = C.labels(rows), {c["id"] for _, c in rows}
    warnings += [Diagnostic("CHANNEL_NOT_USED", f"This study sets tag {tags[tag]['name']} itself, so channel {told[c['id']]} with its scaling and limits takes no part. Run the whole task to see it",
                            {"element_type": "automation_study", "element_id": name, "field": "instance_id"}, "warning")
                 for tag in links for _, c in rows if c["direction"] == "input" and tag in (c["tag_id"], c.get("quality_tag_id"))]
    others = {link["tag_id"] for i in resource["program_instances"] if i is not instance for link in i["connections"]
              if any(v["id"] == link["variable_id"] and v["section"] == "output" for u in model["program_units"] if u["id"] == i["unit_id"] for v in u["variables"])}
    processes, error = _processes(model, links, others, study)
    if error:
        return Outcome(diagnostics=[error])
    driven, starters = {n for p in processes for n in p["contactor_feedback"] + p["overload_ok"]}, {p["id"] for p in processes}
    events, errors = [], []
    for tag, rows in links.items():  # an input starts with the value of its tag
        for v in rows:
            if v["section"] == "input" and v["name"] not in driven:
                kind = ports[v["name"].upper()]["type"]
                value = T.given(tags[tag]["initial"], kind, document["types"]) if "initial" in tags[tag] else T.start(kind, document["types"])
                if value is None:
                    return Outcome(diagnostics=[_issue("EVENT_VALUE", "instance_id", f"The initial value of tag {tags[tag]['name']} does not fit {T.text(kind)}", name)])
                events.append([0, v["name"], value])
                if tag in others:
                    warnings.append(Diagnostic("OTHER_WRITER", f"Another program writes tag {tags[tag]['name']}. This run does not contain that program; the tag keeps its initial value and the events of the study. Run the whole task to see them together",
                                               {"element_type": "automation_study", "element_id": name, "field": "instance_id"}, "warning"))
    for i, event in enumerate(study["events"]):
        target, value = event["target_id"], event["value"]
        if target in starters:
            if event.get("port") not in PORTS or not isinstance(value, bool):
                errors.append(_issue("EVENT_TARGET", f"events.{i}.port", f"An event of a motor starter has the port {' or '.join(PORTS)} and the value true or false", name))
            else:
                events.append([event["time_ms"], f"@{target}@{event['port']}", value])
            continue
        rows = [variables[target]] if target in variables and target not in connected else links.get(target, [])
        rows = [v for v in rows if v["section"] == "input"]
        if not rows or "port" in event:
            text = "Its value comes from the tag it is connected to; name the tag" if target in connected else "A study of one program sets the tags itself. Run the whole task to use its channels" if target in analog else "Must name a tag or an open input of this program, or its process"
            errors.append(_issue("EVENT_TARGET", f"events.{i}.target_id", text, name))
        for v in rows:
            kind = ports[v["name"].upper()]["type"]
            fitting = T.given(value, kind, document["types"])
            if v["name"] in driven:
                errors.append(_issue("EVENT_TARGET", f"events.{i}.target_id", "The process gives this signal its value", name))
            elif fitting is None:
                errors.append(_issue("EVENT_VALUE", f"events.{i}.value", f"The value does not fit {T.text(kind)}", name))
            else:
                events.append([event["time_ms"], v["name"], fitting])
    if errors:
        return Outcome(diagnostics=errors)
    run = {"document": document, "period_ms": task["period_ms"], "duration_ms": study["duration_ms"], "detail_from_ms": study["detail_from_ms"],
           "events": sorted(events, key=lambda e: e[0]), "processes": processes}
    about = {"study_id": name, "study_name": study["name"], "instance_id": instance["id"], "instance_name": instance["name"],
             "controller_name": controller["name"], "program_unit_id": unit["id"], "program_name": unit["name"], "profile": dict(controller["profile"]),
             "tags": {v["name"]: tags[connected[k]]["name"] for k, v in variables.items() if k in connected},
             "units": {v["name"]: v["unit"] for v in variables.values() if "unit" in v}}
    return Outcome({"run": run, "about": about}, warnings)


def input_hash(run) -> str:
    """Identity of a calculation: program, events, period, length, processes and engine. Names and drawings are not part of it."""
    return canonical_input_hash({"engine": ENGINE, "run": run})


class _Signals:
    """Changes of every single-valued signal, up to a limit that the result names."""

    def __init__(self):
        self.rows, self.left = {}, CHANGE_BYTES

    def add(self, name, role, kind, value):
        if not isinstance(value, (list, dict)):
            self.rows[role, name] = {"name": name, "role": role, "type": T.text(kind), "changes": [[0, portable(value)]], "count": 0, "kept_to_ms": None}
            self.rows[role, name]["last"] = value

    def see(self, name, role, time_ms, value):
        row = self.rows.get((role, name))
        if row is None or type(value) is type(row["last"]) and value == row["last"]:
            return
        row["last"] = value
        if time_ms:
            row["count"] += 1
        elif row["changes"][-1][0] == 0:
            row["changes"].pop()
        if row["kept_to_ms"] is None:
            self.left -= 24 + (len(value) if isinstance(value, str) else 0)
            if self.left < 0:
                row["kept_to_ms"] = time_ms
            else:
                row["changes"].append([time_ms, portable(value)])

    def done(self):
        return [{k: portable(v) for k, v in row.items()} for row in self.rows.values()]


def simulate(prepared, progress=None):
    """(result, trace, fault). Inputs are read at the start of a scan, outputs count from its end, then the process moves."""
    run, about = prepared["run"], prepared["about"]
    if run.get("kind") == "controller":
        from .controller import simulate_task

        return simulate_task(prepared, progress)
    if run.get("kind") == "resource":
        from .resource import simulate_resource

        return simulate_resource(prepared, progress)
    machine = Machine(run["document"], run["period_ms"])
    period, total = run["period_ms"], -(-run["duration_ms"] // run["period_ms"])
    values, wires = machine.frame.values, run["processes"]
    starters = [(w, MotorStarter(**w["initial"]), dict.fromkeys(PORTS, False)) for w in wires]
    held = {f"@{w['id']}@{port}": (events, port) for w, _, events in starters for port in PORTS}
    signals, image = _Signals(), {}
    for key, port in machine.inputs.items():
        signals.add(port.name, "input", port.type, values[key])
    for key, name in machine.output_names.items():
        signals.add(name, "output", machine.frame.code.rows[key]["type"], values[key])
    for w, starter, _ in starters:
        for name, value in {**starter.state(), "motor_running": starter.contactor_closed}.items():
            signals.add(f"{w['id']}.{name}", "process", "BOOL", value)
    kept, budget, position, last, fault, stopped = [], DETAIL_BYTES, 0, None, None, None
    for k in range(total):
        start, end = k * period, (k + 1) * period
        while position < len(run["events"]) and run["events"][position][0] <= start:
            _, name, value = run["events"][position]
            if name in held:
                events, port = held[name]
                events[port] = value
            else:
                image[name] = value
            position += 1
        for w, starter, _ in starters:
            image |= dict.fromkeys(w["contactor_feedback"], starter.contactor_closed) | dict.fromkeys(w["overload_ok"], not starter.overload_tripped)
        # The working is kept from the chosen time while there is room, and for the last scan.
        wanted = start >= run["detail_from_ms"] and budget > 0
        machine.recording = wanted or k == total - 1
        try:
            scan = machine.scan(image)
        except PlcError as error:
            fault = error
            stopped = portable({"scan": k, "time_ms": start, "inputs": {p.name: shown(values[key]) for key, p in machine.inputs.items()},
                                "steps": list(machine.tail), "steps_before": len(machine.steps) + machine.omitted - len(machine.tail)})
            break
        scan["processes"] = {}
        for w, starter, events in starters:
            scan["processes"][w["id"]] = moved = starter.advance(scan["outputs"][w["coil"]], **events)
            for name, value in moved["after"].items():
                signals.see(f"{w['id']}.{name}", "process", end, value)
        for name, value in scan["inputs"].items():
            signals.see(name, "input", start, value)
        for name, value in scan["outputs"].items():
            signals.see(name, "output", end, value)
        scan |= {part: {k: shown(v) for k, v in scan[part].items()} for part in ("inputs", "outputs")}
        if wanted:
            scan = portable(scan)
            budget -= len(json.dumps(scan))
            kept.append(scan)
        last = scan
        if progress and total >= 50 and k % (total // 50) == 0:
            progress(k / total)
    done = machine.scan_count
    rows = signals.done()
    result = {
        "result_version": "1.0.0", **about, "engine": ENGINE, "ir_version": run["document"]["ir_version"],
        "period_ms": period, "duration_ms": run["duration_ms"], "status": "complete" if fault is None else "stopped",
        "scans": done, "scans_asked": total, "reached_ms": done * period,
        "signals": [{k: v for k, v in row.items() if k != "changes"} | {"first": row["changes"][0][1]} for row in rows],
        "last_scan": portable(last), "stopped": stopped, "processes": [{"id": w["id"], "coil": w["coil"]} for w in wires],
        "detail": {"from_scan": kept[0]["scan"] if kept else None, "scans": len(kept), "complete": bool(kept) and kept[-1]["scan"] == done - 1}}
    return result, {"signals": rows, "scans": kept}, fault


def run_study(model, study, progress=None):
    """(result, trace, diagnostics). Result and trace are None when the study cannot start."""
    prepared = prepare(model, study)
    if prepared.value is None:
        return None, None, prepared.diagnostics
    result, trace, fault = simulate(prepared.value, progress)
    seen = [Diagnostic(n["code"], n["message"], {"element_type": "automation_study", "element_id": study["id"], "field": n["field"]}, n["severity"]) for n in result.get("notes", ())]
    return result, trace, [*prepared.diagnostics, *seen, *([locate(fault, model)] if fault else [])]


def limit_assessment(result):
    """The word of a result envelope for the limits of a study: only a study that has limits is assessed."""
    limits = result.get("limits")
    return "not_evaluated" if limits is None else "passed" if limits["kept"] and result["status"] == "complete" else "violated"


def differences(old, new, most=20):
    """The first places where two results differ, as (path, old value, new value)."""
    found, stack = [], [("", old, new)]
    while stack and len(found) < most:
        path, a, b = stack.pop()
        if isinstance(a, dict) and isinstance(b, dict):
            stack += [(f"{path}.{k}".lstrip("."), a.get(k), b.get(k)) for k in sorted(set(a) | set(b), reverse=True)]
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            stack += [(f"{path}[{i}]", x, y) for i, (x, y) in reversed(list(enumerate(zip(a, b))))]
        elif type(a) is not type(b) or a != b:
            found.append({"where": path or "$", "stored": _brief(a), "now": _brief(b)})
    return found


def _brief(value):
    text = json.dumps(value)
    return value if len(text) <= 200 else text[:200] + ".."
