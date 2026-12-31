"""The automation document of a project: one CC-22 model and the studies that run it (docs/specs/automation-studies.md).

A study says which program instance or which task runs, for how long, and what happens to its inputs. It never changes the model.
Links of a study are checked when it runs, so a program can be saved while it is being written.
"""
from __future__ import annotations

import math
import re

from qe_core.validation import diagnostic

from .project import validate_project

VERSION = "1.0.0"
KINDS = ("scan", "controller")  # one program alone, or all programs of a task
STUDY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
MOST_STUDIES, MOST_EVENTS, LONGEST_MS = 200, 10_000, 10**9
FIELDS = {"id", "name", "kind", "instance_id", "duration_ms", "detail_from_ms", "events"}
TASK_FIELDS = FIELDS - {"instance_id"} | {"task_id"}
EVENT = {"time_ms", "target_id", "value"}


def empty_document():
    return {"schema_version": VERSION, "studies": [], "model": {
        "schema_version": "1.0.0", "project_id": "automation", "name": "Automation", "data_types": [], "program_units": [],
        "controllers": [], "devices": [], "processes": []}}


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _plain(value):
    """JSON without infinite numbers and not nested without end."""
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > 32 or isinstance(item, float) and not math.isfinite(item):
            return False
        stack += [(v, depth + 1) for v in (item.values() if isinstance(item, dict) else item if isinstance(item, list) else ())]
    return True


def validate_study_row(row):
    """Shape of one study. The kind of study is checked by name, so an unknown one is refused before any engine starts."""
    if not isinstance(row, dict):
        return [diagnostic("SCHEMA_INVALID", "A study is an object", "automation_study", "studies", "$")]
    name = str(row.get("id", "studies"))[:100]

    def issue(code, field, message):
        return diagnostic(code, message, "automation_study", name, field)

    fields, runs = (TASK_FIELDS, "task_id") if row.get("kind") == "controller" else (FIELDS, "instance_id")
    if set(row) != fields:
        wrong = sorted(set(row) ^ fields, key=str)[0]
        return [issue("SCHEMA_INVALID", str(wrong)[:60], "This field is missing or not known")]
    errors = []
    if not isinstance(row["id"], str) or not STUDY_ID.fullmatch(row["id"]):
        errors.append(issue("ID_CHARACTERS", "id", "Use letters, digits, dot, dash and underscore"))
    if row["kind"] not in KINDS:
        errors.append(issue("UNKNOWN_COMMAND", "kind", f"Unknown kind of study {str(row['kind'])[:40]}; known: {', '.join(KINDS)}"))
    if not isinstance(row["name"], str) or not 1 <= len(row["name"]) <= 200:
        errors.append(issue("SCHEMA_INVALID", "name", "A name has 1 to 200 characters"))
    if not isinstance(row[runs], str):
        errors.append(issue("SCHEMA_INVALID", runs, "Must be the ID of a task" if runs == "task_id" else "Must be the ID of a program instance"))
    if not _whole(row["duration_ms"], 1, LONGEST_MS):
        errors.append(issue("SCHEMA_INVALID", "duration_ms", f"A whole number from 1 to {LONGEST_MS}"))
    if not _whole(row["detail_from_ms"], 0, LONGEST_MS):
        errors.append(issue("SCHEMA_INVALID", "detail_from_ms", f"A whole number from 0 to {LONGEST_MS}"))
    if not isinstance(row["events"], list) or len(row["events"]) > MOST_EVENTS:
        return [*errors, issue("SCHEMA_INVALID", "events", f"A list of at most {MOST_EVENTS} events")]
    for i, event in enumerate(row["events"]):
        if not isinstance(event, dict) or set(event) not in (EVENT, EVENT | {"port"}) or not isinstance(event["target_id"], str) \
                or not isinstance(event.get("port", ""), str) or not _plain(event["value"]) or event["value"] is None:
            errors.append(issue("SCHEMA_INVALID", f"events.{i}", "An event has time_ms, target_id and value; an event of a process or of an open input of a task also has port"))
        elif not _whole(event["time_ms"], 0, LONGEST_MS):
            errors.append(issue("SCHEMA_INVALID", f"events.{i}.time_ms", f"A whole number from 0 to {LONGEST_MS}"))
    return errors


def validate_automation(document):
    """Diagnostics of an automation document, warnings of the model included. The document is not changed."""
    if not isinstance(document, dict) or set(document) != {"schema_version", "model", "studies"} or not isinstance(document["studies"], list) \
            or len(document["studies"]) > MOST_STUDIES:
        return [diagnostic("SCHEMA_INVALID", f"The automation document has schema_version, model and a list of at most {MOST_STUDIES} studies", "automation", "automation", "$")]
    if document["schema_version"] != VERSION:
        return [diagnostic("SCHEMA_VERSION", f"Version {str(document['schema_version'])[:40]} is not supported; supported: {VERSION}", "automation", "automation", "schema_version")]
    errors, seen = validate_project(document["model"]), set()
    for row in document["studies"]:
        problems = validate_study_row(row)
        errors += problems
        if not problems:
            if row["id"] in seen:
                errors.append(diagnostic("DUPLICATE_ID", "ID is already in use", "automation_study", row["id"], "id"))
            seen.add(row["id"])
    return errors
