"""The automation document of a project: one CC-22 model and the studies that run it (docs/specs/automation-studies.md).

A study says which program instance or which task runs, for how long, and what happens to its inputs. It never changes the model.
Links of a study are checked when it runs, so a program can be saved while it is being written.
"""
from __future__ import annotations

import json
import math
import re

from qe_core.validation import diagnostic

from .project import validate_project
from .types import MAX_TYPE_NESTING

VERSION = "1.0.0"
KINDS = ("scan", "controller", "resource")  # one program alone, all programs of a task, or all tasks of a controller CPU
STUDY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
MOST_STUDIES, MOST_EVENTS, LONGEST_MS = 200, 10_000, 10**9
FIELDS = {"id", "name", "kind", "instance_id", "duration_ms", "detail_from_ms", "events"}
TASK_FIELDS = FIELDS - {"instance_id"} | {"task_id"}
RESOURCE_FIELDS = FIELDS - {"instance_id"} | {"resource_id", "costs"}
COST = {"task_id", "run_us", "statement_ns"}
LIMITS = {"deadline_ms": (1, 10**6), "budget_us": (1, 60_000_000), "queue": (0, 100)}  # of a task; each one can be left out
LONGEST_RUN_US, LONGEST_STATEMENT_NS = 60_000_000, 1_000_000  # one minute for a run, one millisecond for a statement
EVENT = {"time_ms", "target_id", "value"}
OVERRIDE, MOST_OVERRIDES = {"target_id", "value", "from_ms"}, 100  # and, when needed, port and until_ms
# Kept values of a controller, see docs/specs/controller-restart.md. Every document that the engine writes must pass here: a level of a type is an array
# of structures at most, which is three levels of its shape, and a path goes through as many blocks as types can be nested, each with a name and an index.
MEMORY_VERSION, MOST_MEMORY, KEPT_DEPTH, KEPT_TEXT = "1.0.0", 4_000_000, 3 * MAX_TYPE_NESTING + 16, 10_000


def empty_document():
    return {"schema_version": VERSION, "studies": [], "model": {
        "schema_version": "1.0.0", "project_id": "automation", "name": "Automation", "data_types": [], "program_units": [],
        "controllers": [], "devices": [], "processes": []}}


def _whole(value, low, high):
    return type(value) is int and low <= value <= high


def _plain(value, deepest=32):
    """JSON without infinite numbers and not nested without end."""
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > deepest or isinstance(item, float) and not math.isfinite(item):
            return False
        stack += [(v, depth + 1) for v in (item.values() if isinstance(item, dict) else item if isinstance(item, list) else ())]
    return True


def _costs(rows, issue):
    """Assumed execution times: at most one row for a task, whole microseconds for each run and whole nanoseconds for each statement."""
    if not isinstance(rows, list) or len(rows) > 32:
        return [issue("SCHEMA_INVALID", "costs", "A list with at most one row for each of 32 tasks")]
    errors, seen = [], set()
    for i, cost in enumerate(rows):
        if not isinstance(cost, dict) or set(cost) != COST or not isinstance(cost["task_id"], str):
            errors.append(issue("SCHEMA_INVALID", f"costs.{i}", "An execution time has task_id, run_us and statement_ns"))
            continue
        for part, most in (("run_us", LONGEST_RUN_US), ("statement_ns", LONGEST_STATEMENT_NS)):
            if not _whole(cost[part], 0, most):
                errors.append(issue("SCHEMA_INVALID", f"costs.{i}.{part}", f"A whole number from 0 to {most}"))
        if cost["task_id"] in seen:
            errors.append(issue("DUPLICATE_LINK", f"costs.{i}.task_id", "This task has an execution time already"))
        seen.add(cost["task_id"])
    return errors


def _limits(rows, issue):
    """What a study watches: at most one row for a task with a deadline, a budget and the length of its event queue."""
    if not isinstance(rows, list) or len(rows) > 32:
        return [issue("SCHEMA_INVALID", "limits", "A list with at most one row for each of 32 tasks")]
    errors, seen = [], set()
    for i, limit in enumerate(rows):
        if not isinstance(limit, dict) or not {"task_id"} <= set(limit) <= {"task_id", *LIMITS} or not isinstance(limit["task_id"], str):
            errors.append(issue("SCHEMA_INVALID", f"limits.{i}", "A limit has task_id and can have deadline_ms, budget_us and queue"))
            continue
        for part, (low, high) in LIMITS.items():
            if part in limit and not _whole(limit[part], low, high):
                errors.append(issue("SCHEMA_INVALID", f"limits.{i}.{part}", f"A whole number from {low} to {high}"))
        if limit["task_id"] in seen:
            errors.append(issue("DUPLICATE_LINK", f"limits.{i}.task_id", "This task has limits already"))
        seen.add(limit["task_id"])
    return errors


def _restarts(rows, issue):
    if not isinstance(rows, list) or len(rows) > 100:
        return [issue("SCHEMA_INVALID", "restarts", "A list of at most 100 restarts")]
    errors = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {"time_ms", "mode", "off_ms"}:
            errors.append(issue("SCHEMA_INVALID", f"restarts.{i}", "A restart has time_ms, mode and off_ms"))
            continue
        if row["mode"] not in ("warm", "cold"):
            errors.append(issue("SCHEMA_INVALID", f"restarts.{i}.mode", "warm keeps the values marked retain, cold keeps nothing"))
        for part, low in (("time_ms", 1), ("off_ms", 0)):
            if not _whole(row[part], low, LONGEST_MS):
                errors.append(issue("SCHEMA_INVALID", f"restarts.{i}.{part}", f"A whole number from {low} to {LONGEST_MS}"))
    return errors


def _overrides(rows, issue):
    """Values that a study holds by hand. Without until_ms one acts to the end."""
    if not isinstance(rows, list) or len(rows) > MOST_OVERRIDES:
        return [issue("SCHEMA_INVALID", "overrides", f"A list of at most {MOST_OVERRIDES} overrides")]
    errors = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not OVERRIDE <= set(row) <= OVERRIDE | {"port", "until_ms"} or not isinstance(row["target_id"], str) or not isinstance(row.get("port", ""), str) \
                or not _plain(row["value"]) or row["value"] is None:
            errors.append(issue("SCHEMA_INVALID", f"overrides.{i}", "An override has target_id, value and from_ms. It can have until_ms, and port for an input or output without a tag"))
            continue
        if not _whole(row["from_ms"], 0, LONGEST_MS):
            errors.append(issue("SCHEMA_INVALID", f"overrides.{i}.from_ms", f"A whole number from 0 to {LONGEST_MS}"))
        elif "until_ms" in row and not _whole(row["until_ms"], row["from_ms"] + 1, LONGEST_MS):
            errors.append(issue("SCHEMA_INVALID", f"overrides.{i}.until_ms", "A whole number later than from_ms. Leave it out when the override acts to the end"))
    return errors


def _memory(kept, issue):
    """The form of kept values. Whether each one fits the program is found when the study runs, because the program may have changed."""
    def text(value):
        return isinstance(value, str) and len(value) <= KEPT_TEXT

    if not isinstance(kept, dict) or set(kept) != {"memory_version", "source", "tags", "programs"}:
        return [issue("SCHEMA_INVALID", "memory", "Kept values have memory_version, source, tags and programs")]
    if kept["memory_version"] != MEMORY_VERSION:
        return [issue("MEMORY_VERSION", "memory.memory_version", f"Kept values of version {str(kept['memory_version'])[:40]} cannot be read; known: {MEMORY_VERSION}")]
    if not text(kept["source"]):
        return [issue("SCHEMA_INVALID", "memory", "source is a text")]
    if not isinstance(kept["tags"], list) or not isinstance(kept["programs"], list) or not _plain(kept, KEPT_DEPTH):
        return [issue("SCHEMA_INVALID", "memory", "tags and programs are lists of plain values")]
    if len(json.dumps(kept)) > MOST_MEMORY:
        return [issue("SCHEMA_INVALID", "memory", f"At most {MOST_MEMORY} characters")]
    seen = set()
    for i, row in enumerate(kept["tags"]):
        if not isinstance(row, dict) or set(row) - {"shape"} != {"id", "name", "type", "value"} or not all(text(row[k]) for k in ("id", "name", "type")) or row["id"] in seen:
            return [issue("SCHEMA_INVALID", f"memory.tags.{i}", "A kept tag has id, name, type and value, once for each tag")]
        seen.add(row["id"])
    seen = set()
    for i, row in enumerate(kept["programs"]):
        if not isinstance(row, dict) or set(row) != {"instance_id", "values"} or not text(row["instance_id"]) or row["instance_id"] in seen or not isinstance(row["values"], list):
            return [issue("SCHEMA_INVALID", f"memory.programs.{i}", "Kept values of a program have instance_id and values, once for each program")]
        seen.add(row["instance_id"])
        paths = set()
        for k, value in enumerate(row["values"]):
            if not isinstance(value, dict) or set(value) not in ({"path", "type"}, {"path", "type", "value"}, {"path", "type", "state"}, {"path", "type", "value", "shape"}) or not text(value["path"]) or not text(value["type"]) or value["path"].upper() in paths:
                return [issue("SCHEMA_INVALID", f"memory.programs.{i}.values.{k}", "A kept value has path, type and value or state, once for each path. A function block has path and type")]
            paths.add(value["path"].upper())
    return []


def validate_study_row(row):
    """Shape of one study. The kind of study is checked by name, so an unknown one is refused before any engine starts."""
    if not isinstance(row, dict):
        return [diagnostic("SCHEMA_INVALID", "A study is an object", "automation_study", "studies", "$")]
    name = str(row.get("id", "studies"))[:100]

    def issue(code, field, message):
        return diagnostic(code, message, "automation_study", name, field)

    fields, runs, what = {"controller": (TASK_FIELDS, "task_id", "a task"), "resource": (RESOURCE_FIELDS, "resource_id", "a controller CPU")}.get(
        row["kind"] if isinstance(row.get("kind"), str) else "", (FIELDS, "instance_id", "a program instance"))
    given = set(row) - ({"limits", "restarts", "memory", "overrides"} if fields is RESOURCE_FIELDS else {"overrides"} if fields is TASK_FIELDS else set())  # what a study of a CPU or of a task can have
    if given != fields:
        wrong = sorted(given ^ fields, key=str)[0]
        return [issue("SCHEMA_INVALID", str(wrong)[:60], "This field is missing or not known")]
    errors = []
    if not isinstance(row["id"], str) or not STUDY_ID.fullmatch(row["id"]):
        errors.append(issue("ID_CHARACTERS", "id", "Use letters, digits, dot, dash and underscore"))
    if row["kind"] not in KINDS:
        errors.append(issue("UNKNOWN_COMMAND", "kind", f"Unknown kind of study {str(row['kind'])[:40]}; known: {', '.join(KINDS)}"))
    if not isinstance(row["name"], str) or not 1 <= len(row["name"]) <= 200:
        errors.append(issue("SCHEMA_INVALID", "name", "A name has 1 to 200 characters"))
    if not isinstance(row[runs], str):
        errors.append(issue("SCHEMA_INVALID", runs, f"Must be the ID of {what}"))
    if "costs" in fields:
        errors += _costs(row["costs"], issue)
        errors += _limits(row.get("limits", []), issue) + _restarts(row.get("restarts", []), issue) + (_memory(row["memory"], issue) if "memory" in row else [])
    errors += _overrides(row.get("overrides", []), issue)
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
