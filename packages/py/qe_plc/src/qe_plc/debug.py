"""Walks through a study statement by statement (docs/specs/plc-debugger.md).

A session is a position in the same deterministic run that the study makes. The position is the checkpoint before a cycle and the
number of statements that began in it. Every answer is calculated again from there, so nothing runs between two answers, the
service keeps no session, and the same commands always give the same answers. Nothing is stored in the project.

    state   = {checkpoint before cycle k, statements begun in k, overrides of k and of the cycle before}
    answer  = values at the position + the state from which the next command starts
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import zlib
from bisect import bisect_right
from collections import OrderedDict
from threading import Lock
from types import SimpleNamespace

from qe_core.validation import Outcome

from . import run as R
from . import values as T
from .errors import PlcError
from .ir.machine import DamagedState, Frame, LibraryBlock, SubsetBlock, shown
from .ir.model import LIBRARIES
from .overrides import Schedule
from .runtime import PORTS, Controller, Stopped
from .st.ladder import hidden, lit
from .st.project import locate

VERSION = "1.0.0"
COMMANDS = ("start", "stay", "into", "over", "out", "scan", "continue")
# Work of one answer of `continue`: the walk then goes on with the next question, so a session never blocks the service for long.
MOST_STATEMENTS, MOST_SECONDS, MOST_CHANGES = 200_000, 1.0, 2000
SLOWEST_CYCLE = 20.0  # s, for one cycle; the fault of an endless loop comes long before
MOST_BREAKPOINTS, MOST_FORCED, MOST_WATCHED = 200, 100, 50
STATE_BYTES = 64_000_000  # of an unpacked position
MOST_PREPARED = 4  # sessions whose prepared run is kept in memory
ROWS, VALUES = 500, 4000  # variables of one frame, and single values in one answer
BLOCKS = (Frame, LibraryBlock, SubsetBlock)


class Refused(Exception):
    """A part of the question that cannot be answered, with its field."""

    def __init__(self, code, field, message):
        super().__init__(message)
        self.code, self.field = code, field


class _Pause(Exception):
    def __init__(self, machine, frame, node, count, reason):
        super().__init__()
        self.machine, self.frame, self.node, self.count, self.reason = machine, frame, node, count, reason


class _Walk:
    """The probe of a cycle: counts statements and decides before which one to stop."""

    def __init__(self, command, start, stops):
        self.command, self.start, self.stops = command, start, stops
        self.count, self.total, self.origin, self.depth = 0, 0, None, float("inf") if command != "out" else 0
        self.until = time.monotonic() + SLOWEST_CYCLE
        self.nodes = {}  # depth of a call -> its statement that has begun or is next

    def __call__(self, machine, frame, node):
        self.count += 1
        self.total += 1
        self.nodes[len(machine.stack)] = node
        if self.count % 256 == 0 and time.monotonic() > self.until:
            raise Refused("DEBUG_LIMIT", "command", f"One scan needs more than {SLOWEST_CYCLE:.0f} s here. Run the study instead")
        if self.count < self.start:
            return
        if self.count == self.start:  # the statement where the session stands
            self.origin, self.depth = machine, len(machine.stack)
            if self.command == "stay":
                raise _Pause(machine, frame, node, self.count, "stay")
            return
        depth, reason = len(machine.stack), None
        if (frame.code.unit["name"].upper(), node["id"]) in self.stops:
            reason = "breakpoint"
        elif self.command == "into" or self.command == "over" and depth <= self.depth:
            reason = "step"
        elif self.command == "out" and self.origin is not None and (machine is not self.origin or depth < self.depth):
            reason = "step"
        if reason:
            raise _Pause(machine, frame, node, self.count, reason)

    def next_cycle(self):
        self.start = self.count = 0
        self.origin, self.depth = None, float("inf") if self.command != "out" else 0
        self.until = time.monotonic() + SLOWEST_CYCLE


# preparation -----------------------------------------------------------------------------------
_ready = OrderedDict()  # the last prepared runs by their inputs: a session asks for the same one at every step
_lock = Lock()


def _prepared(model, study) -> Outcome:
    """The prepared run of a session. Nothing in the walk changes it, so the next step can use it again."""
    try:
        key = hashlib.sha256(json.dumps([model, study], allow_nan=False).encode()).digest()
    except (TypeError, ValueError, RecursionError):
        return _prepare(model, study)  # no JSON; the check of the inputs says what is wrong
    with _lock:
        if key in _ready:
            _ready.move_to_end(key)
            return _ready[key]
    found = _prepare(model, study)
    with _lock:
        _ready[key] = found
        while len(_ready) > MOST_PREPARED:
            _ready.popitem(last=False)
    return found


def _prepare(model, study) -> Outcome:
    """The run of the study in the form of a task. A program that runs alone becomes the only program of its task."""
    ready = R.prepare(model, study)
    if ready.value is not None and study["kind"] == "resource":
        return Outcome(diagnostics=[R._issue("NEEDS_RUNTIME", "kind", "The debugger walks through one task. Choose or make a study of the task that you want to see", study["id"])])
    if ready.value is None or study["kind"] == "controller":
        return ready
    alone, instance = study["instance_id"], next(i for c in model["controllers"] for r in c["resources"] for i in r["program_instances"] if i["id"] == study["instance_id"])
    unit = next(u for u in model["program_units"] if u["id"] == instance["unit_id"])
    own = {v["id"] for v in unit["variables"]}
    model = {**model, "controllers": [{**c, "resources": [{**r, "program_instances": [i for i in r["program_instances"] if i["id"] == alone]} for r in c["resources"]], "io_modules": []} for c in model["controllers"]]}
    events = [{**e, "target_id": alone, "port": e["target_id"]} if e["target_id"] in own else e for e in study["events"]]
    task = R.prepare(model, {**{k: v for k, v in study.items() if k != "instance_id"}, "kind": "controller", "task_id": instance["task_id"], "events": events})
    return Outcome(task.value, ready.diagnostics) if task.value else task


def statements(body):
    """Every statement of a list, with those inside it."""
    for node in body:
        yield node
        for inside in (node.get("body"), node.get("otherwise"), *(b["body"] for b in node.get("branches", ()))):
            if inside:
                yield from statements(inside)


def _bind(breakpoints, model, run):
    """(places where the walk stops, where each breakpoint ended up). A line without a statement leads to the next one that has."""
    if not isinstance(breakpoints, list) or len(breakpoints) > MOST_BREAKPOINTS:
        raise Refused("SCHEMA_INVALID", "breakpoints", f"A list of at most {MOST_BREAKPOINTS} breakpoints")
    units = {u["id"]: u["name"].upper() for u in model["program_units"]}
    starts = {}  # unit -> line -> first statement on it
    for document in run["documents"].values():
        for key, unit in document["units"].items():
            if key not in starts:
                lines = starts[key] = {}
                for node in statements(unit["body"]):
                    line, column = node["span"][:2]
                    if line not in lines or column < lines[line]["span"][1]:
                        lines[line] = node
    stops, bound = set(), []
    for i, row in enumerate(breakpoints):
        if not isinstance(row, dict) or set(row) != {"unit_id", "line"} or not isinstance(row["unit_id"], str) or type(row["line"]) is not int or row["line"] < 1:
            raise Refused("SCHEMA_INVALID", f"breakpoints.{i}", "A breakpoint has unit_id and line")
        lines = starts.get(units.get(row["unit_id"]), {})
        at = min((line for line in lines if line >= row["line"]), default=None)
        bound.append({**row, "at": at})
        if at is not None:
            stops.add((units[row["unit_id"]], lines[at]["id"]))
    return stops, bound


class _Outside:
    """What a user can hold at a value: tags, open inputs and outputs, and the relay of a motor starter."""

    def __init__(self, prepared, study):
        self.run = run = prepared["run"]
        self.tags = {t["id"]: t for t in run["tags"]}
        self.starters = {p["id"] for p in run["processes"]}
        self.alone = study.get("instance_id")
        self.labels = {tag: label for tag, label, _ in prepared["signals"]}
        self.asked = []  # (key, engine value) of each override of the question
        self.times, self.values = {}, {}  # target -> times and values of its events
        for at, target, value in run["events"]:
            self.times.setdefault(target, []).append(at)
            self.values.setdefault(target, []).append(value)
        self.hand = Schedule(run)  # what the study itself holds
        self.written = {tag for p in run["programs"] for _, tag in p["writes"]} | {p[port] for p in run["processes"] for port in ("contactor_feedback", "overload_ok")} \
            | {c[part] for c in run.get("channels", ()) if c["direction"] == "input" for part in ("tag", "quality_tag")}

    def target(self, key):
        """The key of an event as the controller takes it."""
        return tuple(key[1:].rsplit(".", 1)) if key[0] == "." else key

    def fitting(self, key, value):
        """True for a complete engine value of this target."""
        if key in self.tags:
            tag = self.tags[key]
            return T.held(value, tag["type"], self.run["documents"][tag["document"]]["types"])
        return key[:1] == "." and tuple(key[1:].rsplit(".", 1)) in {(p, port) for p in self.starters for port in PORTS} and isinstance(value, bool)

    def read(self, rows):
        """The overrides of a question as {key: engine value}."""
        if not isinstance(rows, list) or len(rows) > MOST_FORCED:
            raise Refused("SCHEMA_INVALID", "forces", f"A list of at most {MOST_FORCED} overrides")
        found = {}
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) not in ({"target_id", "value"}, {"target_id", "port", "value"}) or not all(isinstance(row.get(k, ""), str) for k in ("target_id", "port")):
                raise Refused("SCHEMA_INVALID", f"forces.{i}", "An override has target_id and value, and a port for an open input or a motor starter")
            name, port = row["target_id"], row.get("port")
            keys = [f"{name}.{port}", f".{name}.{port}"] if port is not None else [name, f"{self.alone}.{name}"] if self.alone else [name]
            key = next((k for k in keys if k in self.tags or k[:1] == "." and name in self.starters and port in PORTS), None)
            if key is None:
                raise Refused("FORCE_TARGET", f"forces.{i}", "This run has no such tag, open input or motor starter")
            if key in self.tags:
                tag = self.tags[key]
                value = T.given(row["value"], tag["type"], self.run["documents"][tag["document"]]["types"])
                if value is None:
                    raise Refused("FORCE_VALUE", f"forces.{i}", f"The override of {self.labels[key]} does not fit {T.text(tag['type'])}")
            else:
                value = row["value"]
                if not isinstance(value, bool):
                    raise Refused("FORCE_VALUE", f"forces.{i}", f"The override of {name} {port.replace('_', ' ')} must be true or false")
            found[key] = value
            self.asked.append((key, value))
        return found

    def echo(self, rows, held):
        """The overrides of the question, each with whether it acts at the position of the answer."""
        return [{**row, "acting": key in held and type(held[key]) is type(value) and held[key] == value} for row, (key, value) in zip(rows, self.asked)]

    def due(self, cycle):
        """The events that cycle `cycle` samples: after the start of the cycle before, up to its own start."""
        period, events = self.run["period_ms"], self.run["events"]
        low = 0 if cycle == 0 else bisect_right(events, (cycle - 1) * period, key=lambda e: e[0])
        return [(self.target(t), v) for _, t, v in events[low:bisect_right(events, cycle * period, key=lambda e: e[0])]]

    def value(self, key, time_ms):
        """The value that the outside gives this target at a time, without any override."""
        k = bisect_right(self.times.get(key, ()), time_ms)
        return self.values[key][k - 1] if k else self.tags[key]["value"] if key in self.tags else False

    def cycle(self, controller, before, held):
        """One cycle with the overrides `held` of the session, which come before those of the study. What was held in the cycle `before` and is
        released now goes back to the outside. A tag that a program or a motor starter writes keeps its value until the next time it is written."""
        k = controller.cycles
        before, held = {**(self.hand.at((k - 1) * controller.period_ms) if k else {}), **before}, {**self.hand.at(k * controller.period_ms), **held}
        changes = [(self.target(key), self.value(key, k * controller.period_ms)) for key in before if key not in held and key not in self.written]
        changes += self.due(k) + [(self.target(key), value) for key, value in held.items() if key[0] == "."]
        return controller.cycle(changes, {key: value for key, value in held.items() if key[0] != "."})


# state -----------------------------------------------------------------------------------------
def _pack(checkpoint, count, before, held):
    """One packed text. A browser would round large whole numbers inside an object, a text stays as it is."""
    text = json.dumps({"debug_version": VERSION, "checkpoint": checkpoint, "statements": count, "before": before, "held": held}, allow_nan=False)
    return base64.b64encode(zlib.compress(text.encode(), 1)).decode()


def _unpack(text, outside):
    try:
        reader = zlib.decompressobj()
        plain = reader.decompress(base64.b64decode(text, validate=True), STATE_BYTES) if isinstance(text, str) else b""
        state = json.loads(plain) if plain and reader.eof else None
    except (ValueError, RecursionError, zlib.error):
        state = None
    if not isinstance(state, dict) or set(state) != {"debug_version", "checkpoint", "statements", "before", "held"} or state["debug_version"] != VERSION:
        raise DamagedState("This is not a position of a debug session")
    if type(state["statements"]) is not int or state["statements"] < 0:
        raise DamagedState("The position has no number of statements")
    for part in ("before", "held"):
        if not isinstance(state[part], dict) or len(state[part]) > MOST_FORCED or not all(key and outside.fitting(key, value) for key, value in state[part].items()):
            raise DamagedState("The position holds an override that does not fit this run")
    return state


# values ----------------------------------------------------------------------------------------
class _Shown:
    """Values for the answer, with a limit on how many."""

    def __init__(self):
        self.left = VALUES

    def value(self, value):
        self.left -= 1
        if isinstance(value, BLOCKS):
            if self.left < 0:
                return {"elements": len(value.values)}
            if isinstance(value, Frame):
                return {row["name"]: self.value(value.values[key]) for key, row in value.code.rows.items() if key in value.values and not hidden(row)}
            return {**(value.given if isinstance(value, LibraryBlock) else {}), **value.values}
        if isinstance(value, list) and value and isinstance(value[0], BLOCKS):
            return {"elements": len(value)} if len(value) > 64 or self.left < 0 else [self.value(v) for v in value]
        found = shown(value)
        self.left -= len(found) if isinstance(found, (list, dict)) else 0
        return found if self.left >= 0 or not isinstance(value, (list, dict)) else {"elements": len(value)}

    def frame(self, frame, active):
        """The variables of a frame. An in-out variable belongs to the caller, so it has a value only while the call is open."""
        rows = []
        for key, row in [item for item in frame.code.rows.items() if not hidden(item[1])][:ROWS]:
            item = {"name": row["name"], "section": row["section"], "type": T.text(row["type"])}
            if row["section"] != "in_out":
                rows.append(item | {"value": self.value(frame.values[key])})
            elif active and key in frame.references:
                container, place = frame.references[key]
                rows.append(item | {"value": self.value(container[place])})
        return rows


WORD = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)")
INDEX = re.compile(r"\s*\[\s*(-?\d{1,9}(?:\s*,\s*-?\d{1,9})*)\s*\]")


def _look(text, controller, programs, names):
    """(value, type) of a watched name: a tag, or Program.Variable with fields, blocks and indices behind it. ValueError says what is wrong."""
    match = WORD.match(text)
    if not match:
        raise ValueError("Write a tag, or a program with its variable, such as Tank_1.Level")
    first, at = match[1].upper(), match.end()
    behind = text[at:].lstrip()
    if first in programs and (behind.startswith(".") or first not in names):
        machine = programs[first]
        value, kind, types = machine.frame, {"unit": ""}, machine.types
        if not behind:
            raise ValueError("Write the variable behind the program, such as " + match[1] + ".Level")
    elif first in names:
        value, (kind, types) = controller.tags[names[first]], controller.types[names[first]]
    else:
        raise ValueError(f"{match[1]} is no tag and no program of this run")
    while text[at:].strip():
        if index := INDEX.match(text, at):
            at = index.end()
            if not isinstance(kind, dict) or "array" not in kind:
                raise ValueError(f"{text[:index.start()].strip()} is no array")
            given, offset = [int(p) for p in index[1].split(",")], 0
            if len(given) != len(kind["array"]) or any(not low <= g <= high for g, (low, high) in zip(given, kind["array"])):
                raise ValueError(f"The index is outside {T.text(kind)}")
            for g, (low, high) in zip(given, kind["array"]):
                offset = offset * (high - low + 1) + g - low
            value, kind = value[offset], kind["of"]
            continue
        dot = re.compile(r"\s*\.").match(text, at)
        word = WORD.match(text, dot.end()) if dot else None
        if not word:
            raise ValueError("After a name comes a point and a name, or an index in brackets")
        key, at = word[1].upper(), word.end()
        if isinstance(value, Frame):
            row = value.code.rows.get(key)
            if row is None:
                raise ValueError(f"{value.code.unit['name']} has no variable {word[1]}")
            if row["section"] == "in_out":
                raise ValueError(f"{word[1]} is an in-out variable; watch the variable that the caller gives")
            value, kind = value.values[key], row["type"]
        elif isinstance(value, (LibraryBlock, SubsetBlock)):
            inputs, outputs = LIBRARIES[kind["library"]][0][kind["block"]]
            known = {**(value.given if isinstance(value, LibraryBlock) else {}), **value.values}
            if key not in known:
                raise ValueError(f"{kind['block']} has no {word[1]}")
            value, kind = known[key], {**inputs, **outputs}[key]
        elif isinstance(kind, dict) and "structure" in kind:
            field = next((f for f in types[kind["structure"]]["fields"] if f["key"] == key), None)
            if field is None:
                raise ValueError(f"{T.text(kind)} has no field {word[1]}")
            value, kind = value[key], field["type"]
        else:
            raise ValueError(f"{text[:dot.start()].strip()} has no parts")
    return value, kind


def _beside(machine, path):
    """What the statements of one frame gave in this scan: the last value of each statement, by line and then in the order in which they ran."""
    last = {}
    for step in [*machine.steps, *(machine.tail if machine.omitted else ())]:
        if step.get("in", "") == path and step["kind"] != "function" and not hidden({"name": step.get("target") or ""}):
            last.pop((step["line"], step["node"]), None)
            last[step["line"], step["node"]] = step
    return [{"line": line, "name": step.get("target") or step.get("instance"), "value": step["value"] if "value" in step else step.get("outputs")}
            for (line, _), step in sorted(last.items(), key=lambda item: item[0][0])][:ROWS]


class _Timeline:
    """The changes of the watched single values, at the times that a study gives its signals: what comes from outside counts from the
    start of the scan that reads it, what a program calculates from the end of its scan."""

    def __init__(self, watch, prepared, controller, programs, names):
        self.watch, self.controller, self.programs, self.names = watch, controller, programs, names
        self.rows, self.size = [[] for _ in watch], 0
        roles = {tag: role for tag, _, role in prepared["signals"]}
        inputs = {(about["instance_name"].upper(), port.upper()): tag for about, program in zip(prepared["about"]["programs"], prepared["run"]["programs"]) for port, tag in program["reads"]}
        self.sources = []  # for each name: (its tag or None, whether it comes from outside)
        for text in watch:
            first = WORD.match(text)
            name, behind = (first[1].upper(), text[first.end():].lstrip()) if first else ("", "")
            if name in programs and behind.startswith("."):
                port = WORD.match(behind, 1)
                # An input that another program of the task writes changes with that program's values.
                self.sources.append((None, roles.get(inputs.get((name, port[1].upper() if port else ""))) == "input"))
            else:
                self.sources.append((names.get(name), roles.get(names.get(name)) == "input"))

    def _point(self, row, text, at, tags=None):
        view = self.controller if tags is None else SimpleNamespace(tags=tags, types=self.controller.types)
        try:
            value = _look(text, view, self.programs, self.names)[0]
        except ValueError:
            return
        if isinstance(value, (list, dict, *BLOCKS)):
            return
        value = R.portable(value)
        if row and row[-1][0] == at:  # of two values at one moment the last one counts
            row.pop()
            self.size -= 1
        if not row or type(row[-1][1]) is not type(value) or row[-1][1] != value:
            row.append([at, value])
            self.size += 1

    def stand(self):
        """The values where the walk starts."""
        for row, text in zip(self.rows, self.watch):
            self._point(row, text, self.controller.time_ms)

    def commit(self, sampled):
        """The values of the scan that has just ended. `sampled` are the tags that were set at its start."""
        end = self.controller.time_ms
        start = end - self.controller.period_ms
        for row, text, (tag, from_outside) in zip(self.rows, self.watch, self.sources):
            if from_outside:
                self._point(row, text, start)
                continue
            if tag in sampled:  # an event on a tag that a program writes later in the scan
                self._point(row, text, start, {**self.controller.tags, tag: sampled[tag]})
            self._point(row, text, end)


# the walk --------------------------------------------------------------------------------------
def debug(model, study, state=None, command="start", breakpoints=(), forces=(), watch=()) -> Outcome:
    """The answer to one command of a debug session, or diagnostics. `state` is the one of the answer before; `start` needs none."""
    name = study.get("id") if isinstance(study, dict) else None
    ready = _prepared(model, study)
    if ready.value is None:
        return ready
    try:
        if command not in COMMANDS:
            raise Refused("SCHEMA_INVALID", "command", f"Known commands: {', '.join(COMMANDS)}")
        if not isinstance(watch, (list, tuple)) or len(watch) > MOST_WATCHED or not all(isinstance(w, str) and len(w) <= 300 for w in watch):
            raise Refused("SCHEMA_INVALID", "watch", f"A list of at most {MOST_WATCHED} names")
        return Outcome(_answer(model, study, ready, state, command, list(breakpoints) if isinstance(breakpoints, tuple) else breakpoints, list(forces) if isinstance(forces, tuple) else forces, watch))
    except Refused as error:
        return Outcome(diagnostics=[R._issue(error.code, error.field, str(error), name)])
    except DamagedState as error:
        return Outcome(diagnostics=[R._issue("DEBUG_POSITION", "state", f"{error}. Start the session again", name)])


def _answer(model, study, ready, state, command, breakpoints, forces, watch):
    prepared = ready.value
    run, outside = prepared["run"], _Outside(prepared, study)
    stops, bound = _bind(breakpoints, model, run)
    wanted = outside.read(forces)
    total = -(-run["duration_ms"] // run["period_ms"])
    if command == "start":
        state, command = {"statements": 0, "before": {}, "held": {}}, "stay"
        walk = _Walk(command, 0, stops)
        controller = Controller(run, walk)
    else:
        state = _unpack(state, outside)
        walk = _Walk(command, state["statements"], stops)
        controller = Controller.resume(run, state["checkpoint"], walk)
    if controller.cycles > total or controller.cycles == total and state["statements"]:
        raise DamagedState("The position is behind the end of the study")
    count, before, held = state["statements"], state["before"], state["held"]
    programs = {p["instance_name"].upper(): m for p, (_, m) in zip(prepared["about"]["programs"], controller.programs)}
    names = {label.upper(): tag for tag, label, _ in prepared["signals"] if "." not in tag}
    timeline = _Timeline(watch, prepared, controller, programs, names)

    pause = fault = None
    checkpoint, began = controller.checkpoint(), time.monotonic()
    if count == 0:
        timeline.stand()
    moving = not (command == "stay" and count == 0)
    status = "finished" if controller.cycles == total else "boundary"
    while moving and controller.cycles < total:
        if count == 0:
            before, held = held, wanted  # an override of the user acts from the next scan
        for _, machine in controller.programs:
            machine.recorded = 0
        try:
            scan = outside.cycle(controller, before, held)
        except _Pause as stop:
            pause, count, status = stop, stop.count, "statement"
            break
        except Stopped as stop:
            fault, status = stop, "fault"
            break
        if count and walk.count < count:
            raise DamagedState("The scan has no such statement")
        count = 0
        walk.next_cycle()
        checkpoint = controller.checkpoint()
        timeline.commit(scan["sampled"])
        status = "finished" if controller.cycles == total else "boundary"
        if command != "continue":
            break
        if status != "finished" and (walk.total >= MOST_STATEMENTS or time.monotonic() - began > MOST_SECONDS or timeline.size > MOST_CHANGES):
            status = "working"
            break
    return _report(model, prepared, controller, status, pause, fault, watch, timeline.rows, bound, look_all=(programs, names), held=held, study_holds=outside.hand.at((controller.cycles - (not pause and not fault)) * run["period_ms"]), total=total, nodes=walk.nodes) | {
        "forces": outside.echo(forces, held),
        "state": None if fault else _pack(checkpoint, count, before if count else {}, held), "diagnostics": [d.to_dict() for d in ready.diagnostics]}


def _report(model, prepared, controller, status, pause, fault, watch, trail, bound, look_all, held, study_holds, total, nodes):
    run, about, seen = prepared["run"], prepared["about"], _Shown()
    ids = {u["name"].upper(): u["id"] for u in model["program_units"]}
    rungs = {u["name"].upper() for u in model["program_units"] if u["body"]["language"] == "ld"}
    owner = {id(m): p for p, (_, m) in zip(about["programs"], controller.programs)}
    machine = pause.machine if pause else controller.programs[fault.number][1] if fault else None

    def power(frame):
        """Where a ladder program has power: the places [rung, element] that let it pass in the last run, or so far in this one."""
        ladder = frame.code.unit["name"].upper() in rungs  # by the language of the unit: unconditional rungs make no temporaries
        return {"power": lit(frame.code.rows, frame.values)} if ladder else {}

    def place(frame, node=None, span=None):
        span = node["span"] if node else span
        return {"unit_id": ids[frame.code.unit["name"].upper()], "unit_name": frame.code.unit["name"], "span": span}

    answer = {"debug_version": VERSION, "status": status, "scan": controller.cycles, "scans": total, "period_ms": run["period_ms"], "time_ms": controller.time_ms,
              "reason": pause.reason if pause else None, "place": None, "fault": None, "program": owner[id(machine)] | {"number": [m for _, m in controller.programs].index(machine) + 1} if machine else None}
    if machine:  # the open calls, the program first
        frames = [{**place(frame, nodes.get(depth)), "path": owner[id(machine)]["instance_name"] + ("." + frame.path[:-1] if frame.path else ""), "variables": seen.frame(frame, True), "beside": _beside(machine, frame.path[:-1]), **power(frame)}
                  for depth, frame in enumerate(machine.stack, 1)]
        answer["statement"] = pause.count if pause else None
    else:  # between two scans: every program with its memory
        frames = [{**place(m.frame), "path": owner[id(m)]["instance_name"], "variables": seen.frame(m.frame, False), "beside": _beside(m, ""), **power(m.frame)} for _, m in controller.programs]
    if pause:
        answer["place"] = place(pause.frame, pause.node)
    if fault:
        error: PlcError = fault.fault
        diagnostic = locate(error, model)
        answer["fault"] = diagnostic.to_dict()
        answer["place"] = {"unit_id": ids.get(error.unit), "unit_name": machine.stack[-1].code.unit["name"], "span": [error.line, error.column, error.line, error.column]}
    programs, names = look_all
    rows = []
    for text in watch:
        try:
            value, kind = _look(text, controller, programs, names)
            rows.append({"name": text, "type": T.text(kind), "value": seen.value(value)})
        except ValueError as error:
            rows.append({"name": text, "error": str(error)})
    kinds, tags = {t["id"]: t["type"] for t in run["tags"]}, []
    held_value = lambda key: {"forced": True, "held": seen.value(held[key])} if key in held else {"forced": True, "held": seen.value(study_holds[key]), "by": "study"} if key in study_holds else {"forced": False}  # noqa: E731
    for number, (tag, label, role) in enumerate(prepared["signals"]):
        if number >= ROWS and tag not in held and tag not in study_holds:
            continue
        target, _, port = tag.partition(".")
        tags.append({"target_id": target, **({"port": port} if port else {}), "name": label, "role": role, "type": T.text(kinds[tag]), "value": seen.value(controller.tags[tag]), **held_value(tag)})
    for process, starter, ports in controller.starters:
        tags += [{"target_id": process["id"], "port": port, "name": f"{process['id']} {port.replace('_', ' ')}", "role": "input", "type": "BOOL", "value": ports[port], **held_value(f".{process['id']}.{port}")} for port in PORTS]
        tags += [{"target_id": process["id"], "name": f"{process['id']} {state.replace('_', ' ')}", "role": "process", "type": "BOOL", "value": value, "forced": False} for state, value in starter.state().items()]
    about = {c["id"]: c for c in prepared["about"].get("channels", ())}
    for channel in controller.channels:
        label = about[channel.id]["label"]
        tags += [{"target_id": channel.id, "name": f"{label} {what}", "role": "channel", "type": kind, "value": value, "forced": False} for what, kind, value in (("raw", "LREAL", channel.raw), ("quality", "STRING", channel.why))]
    return R.portable(answer | {"frames": frames, "tags": tags, "watch": [row | {"changes": changes} for row, changes in zip(rows, trail)], "breakpoints": bound})
