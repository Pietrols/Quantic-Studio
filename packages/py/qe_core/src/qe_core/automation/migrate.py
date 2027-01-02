"""CC-6 controller model to CC-22 project and back, always on a copy.

The old model held one program, one task and its I/O in one object. The project keeps each apart:
an old input or output becomes a program variable, a tag and an I/O channel that share its name.
IDs are the old names behind a prefix, so the same model always gives the same project.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy

from qe_core.plc_contracts import LANGUAGE, validate_plc_model
from qe_core.validation import Outcome, diagnostic

from .profiles import load_profile
from .project import newer_parts, validate_project

PROFILE = {"profile_id": LANGUAGE, "version": "0.1.0"}
KEYS = ("type", "initial", "description")


def fingerprint(value) -> str:
    """SHA-256 of the canonical JSON text."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def migrate_plc_model(model) -> Outcome:
    """A new CC-22 project with the behaviour of a CC-6 model."""
    errors = validate_plc_model(model)
    if errors:
        return Outcome(diagnostics=errors)
    model = deepcopy(model)
    variables, tags, connections, channels = [], [], [], []
    for row in model["variables"]:
        name, section = row["name"], row["section"]
        rest = {k: row[k] for k in KEYS if k in row}
        variables.append({"id": "variable:" + name, "name": name, "section": section, **rest})
        if section == "internal":
            continue
        tags.append({"id": "tag:" + name, "name": name, **rest})
        connections.append({"variable_id": "variable:" + name, "tag_id": "tag:" + name})
        channels.append({"id": "channel:" + name, "name": name, "direction": section, "signal": "digital", "tag_id": "tag:" + name})
    variables += [{"id": "variable:" + i["name"], "name": i["name"], "section": "internal", "type": i["block"]}
                  for i in model["instances"]]
    program, task, process = model["program"], model["task"], model["process"]
    taken = {row["name"].upper() for row in tags}
    label = next(n for i in range(1, len(taken) + 2) if (n := f"{program['program_id'][:58]}_{i}").upper() not in taken)
    controller = {
        "id": "controller:" + model["controller_id"], "name": model["name"], "profile": dict(PROFILE),
        "resources": [{
            "id": "resource:main", "name": "Main", "tags": tags,
            "tasks": [{"id": "task:" + task["task_id"], "name": task["task_id"], "kind": "cyclic",
                       "period_ms": task["period_ms"], "priority": 0}],
            "program_instances": [{"id": "instance:" + program["program_id"], "name": label,
                                   "unit_id": "program:" + program["program_id"], "task_id": "task:" + task["task_id"],
                                   "connections": connections}],
        }],
        "io_modules": [{"id": "module:main", "name": "Digital I/O", "channels": channels}] if channels else [],
    }
    project = {
        "schema_version": "1.0.0", "project_id": "project:" + model["controller_id"], "name": model["name"],
        "data_types": [],
        "program_units": [{"id": "program:" + program["program_id"], "name": program["program_id"], "kind": "program",
                           "variables": variables, "body": {"language": "st", "text": program["body"]}}],
        "controllers": [controller],
        "devices": [{"id": "device:" + d["device_id"], "label": d["label"], "tag_ids": ["tag:" + n for n in d["io"]]}
                    for d in model["devices"]],
        "processes": [] if process is None else [{
            "id": "process:" + process["process_id"], "kind": process["kind"],
            "wiring": {port: "tag:" + name for port, name in process["wiring"].items()}, "initial": process["initial"]}],
        "migrated_from": {"contract": "automation/plc-model", "schema_version": model["schema_version"],
                          "sha256": fingerprint(model)},
    }
    errors = validate_project(project)
    return Outcome(None if errors else project, errors)


def to_plc_model(project) -> Outcome:
    """The CC-6 model of a project that uses nothing newer, so today's scan engine can run it."""
    errors = [d for d in validate_project(project) if d.severity == "error"]
    if errors:
        return Outcome(diagnostics=errors)

    def refuse(kind, identifier, field, message):
        return Outcome(diagnostics=[diagnostic("NOT_REPRESENTABLE", message, kind, identifier, field)])

    if part := next(newer_parts(project), None):
        return refuse(*part, "CC-6 has no ladder programs and no analog channels")
    pid = project["project_id"]
    for kind, rows, most in (("controllers", project["controllers"], 1), ("program_units", project["program_units"], 1),
                             ("processes", project["processes"], 1), ("data_types", project["data_types"], 0)):
        if len(rows) > most or most and kind != "processes" and not rows:
            return refuse("project", pid, kind, f"A CC-6 model has {'exactly' if most else 'no'} {most or ''} {kind}".replace("  ", " "))
    controller, unit = project["controllers"][0], project["program_units"][0]
    if controller["profile"] != PROFILE:
        return refuse("controllers", controller["id"], "profile", f"Only profile {LANGUAGE} can be written as a CC-6 model")
    if len(controller["resources"]) != 1:
        return refuse("controllers", controller["id"], "resources", "A CC-6 model has one resource")
    resource = controller["resources"][0]
    if len(resource["program_instances"]) != 1 or len(resource["tasks"]) != 1 or resource["tasks"][0]["kind"] != "cyclic":
        return refuse("resources", resource["id"], "tasks", "A CC-6 model has one program in one cyclic task")
    instance, task = resource["program_instances"][0], resource["tasks"][0]
    links = {c["variable_id"]: c["tag_id"] for c in instance["connections"]}
    blocks = {b.upper() for b in load_profile(**PROFILE)["library"]["blocks"]}
    tags = {t["id"]: t for t in resource["tags"]}
    variables, instances, names = [], [], {}
    for row in unit["variables"]:
        if row.get("constant") or row.get("retain") or row["section"] not in ("input", "output", "internal"):
            return refuse("variables", row["id"], "section", "CC-6 has only plain input, output and internal variables")
        if row["type"].upper() in blocks:
            instances.append({"name": row["name"], "block": row["type"].upper()})
            continue
        if row["section"] != "internal":
            tag = tags.get(links.get(row["id"]))
            if tag is None:
                return refuse("variables", row["id"], "section", "Every input and output needs a tag")
            if tag.get("initial") != row.get("initial"):
                return refuse("tags", tag["id"], "initial", "The tag and the program variable start differently")
            names[tag["id"]] = row["name"]
        variables.append({"name": row["name"], "section": row["section"], **{k: row[k] for k in KEYS if k in row}})
    if set(tags) - set(names):
        return refuse("tags", min(set(tags) - set(names)), "id", "A CC-6 model has no tag without a program variable")

    def bare(identifier):
        return identifier.split(":", 1)[-1]

    process = project["processes"][0] if project["processes"] else None
    model = {
        "schema_version": "0.1.0", "controller_id": bare(controller["id"]), "name": controller["name"], "language": LANGUAGE,
        "program": {"program_id": unit["name"], "body": unit["body"]["text"]}, "variables": variables, "instances": instances,
        "task": {"task_id": bare(task["id"]), "kind": "cyclic", "period_ms": task["period_ms"]},
        "devices": [{"device_id": bare(d["id"]), "label": d["label"], "io": [names[t] for t in d["tag_ids"]]} for d in project["devices"]],
        "process": None if process is None else {
            "process_id": bare(process["id"]), "kind": process["kind"],
            "wiring": {port: names[tag] for port, tag in process["wiring"].items()}, "initial": dict(process["initial"])},
    }
    model = deepcopy(model)
    errors = validate_plc_model(model)
    return Outcome(None if errors else model, errors)
