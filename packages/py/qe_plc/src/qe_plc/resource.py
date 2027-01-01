"""Study of the kind `resource`: all tasks of one controller CPU together (docs/specs/controller-tasks.md).

`prepare_resource` builds the complete run, `simulate_resource` calculates it with the CPU of qe_plc.schedule and keeps what people
look at: when each task ran, when each signal changed, and what other controllers could do differently.
"""
from __future__ import annotations

import json

from qe_core.automation.study import MOST_MEMORY
from qe_core.validation import Outcome

from . import channels as C
from . import memory as M
from . import overrides as O
from . import run as R
from . import values as T
from .controller import (
    MOST_WARNINGS,
    _names,
    _said,
    _warning,
    _wire,
    link_programs,
    linked_channels,
)
from .errors import PlcError
from .ir.machine import shown
from .scan import MAX_SCANS
from .schedule import NS, PORTS, Cpu, Halt, Job, ms

MOST_RUNS_LISTED = 2000


def prepare_resource(model, study, builds) -> Outcome:
    """The complete run of a CPU, or the reasons why it cannot run. The model is valid and is not changed."""
    name = study["id"]

    def refuse(code, field, message):
        return Outcome(diagnostics=[R._issue(code, field, message, name)])

    found = next(((c, r) for c in model["controllers"] for r in c["resources"] if r["id"] == study["resource_id"]), None)
    if found is None:
        return refuse("MISSING_LINK", "resource_id", "The controller CPU does not exist")
    controller, resource = found
    costs = {c["task_id"]: c for c in study["costs"]}
    unknown = next((i for i, c in enumerate(study["costs"]) if c["task_id"] not in {t["id"] for t in resource["tasks"]}), None)
    if unknown is not None:
        return refuse("MISSING_LINK", f"costs.{unknown}.task_id", "This CPU has no such task")
    instances = resource["program_instances"]
    if not instances:
        return refuse("EMPTY_TASK", "resource_id", f"No program runs on {resource['name']}")
    amount, total = {t["id"]: max(1, sum(i["task_id"] == t["id"] for i in instances)) for t in resource["tasks"]}, 0  # a task without a program still runs
    for task in resource["tasks"]:
        if task["kind"] == "cyclic":
            total += -(-study["duration_ms"] // task["period_ms"]) * amount[task["id"]]
    if total > MAX_SCANS:
        return refuse("RUN_LIMIT", "duration_ms", f"{total} program runs exceed the limit of {MAX_SCANS}")

    parts = link_programs(model, controller, resource, instances, builds, name, "resource_id")
    if isinstance(parts, Outcome):
        return parts
    rows, warnings, readers, writers, ports = parts.rows, parts.warnings, parts.readers, parts.writers, parts.ports
    owner, called = [i["task_id"] for i in instances], [i["name"] for i in instances]
    names = {t["id"]: t["name"] for t in resource["tasks"]}
    signals, watched = parts.signals, {t["trigger_tag_id"] for t in resource["tasks"] if t["kind"] == "event"}
    for tag in [t["id"] for t in reversed(resource["tags"]) if t["id"] in watched and t["id"] not in ports]:  # a trigger that no program is connected to; in the order of the project, never of a set
        first = instances[0]["unit_id"]
        ports[tag] = {"id": tag, "document": first, "type": "BOOL", "value": bool(rows[tag].get("initial", False))}
        signals = [(tag, rows[tag]["name"], "input", "BOOL", rows[tag].get("unit")), *signals]
    for program, instance in zip(parts.programs, instances):
        program["task"] = instance["task_id"]

    for tag, numbers in writers.items():
        if len(numbers) < 2:
            continue
        who, tasks = _names(list(dict.fromkeys(called[n] for n in numbers))), {owner[n] for n in numbers}
        text = f"in each run the last one, {called[numbers[-1]]}, wins" if len(tasks) == 1 else "they belong to different tasks, so the one that ended last wins. On a real controller the value is not defined"
        warnings.append(_warning("SEVERAL_WRITERS", "resource_id", f"Tag {rows[tag]['name']} is written by {who}; {text}", name))
    for row in model["processes"]:
        if len({owner[n] for n in writers.get(row["wiring"]["coil"], ())}) > 1:
            return refuse("NEEDS_RUNTIME", "resource_id", f"Process {row['id']}: programs of several tasks write its coil. Let one task drive it")
    processes, error = _wire(model, resource, readers, writers, (), rows, study, "resource_id", "a program of this CPU", "Correct the links of the motor starter")
    if error:
        return Outcome(diagnostics=[error])
    for process in processes:
        process["task"] = owner[writers[process["coil"]][0]]
        wiring = next(p["wiring"] for p in model["processes"] if p["id"] == process["id"])
        process |= {port: wiring[port] if wiring[port] in ports else None for port in ("contactor_feedback", "overload_ok")}
    driven, starters = {p[port] for p in processes for port in ("contactor_feedback", "overload_ok")}, {p["id"] for p in processes}

    labels, events = {t: label for t, label, *_ in signals}, []
    channels, channel_rows, analog, given, errors = linked_channels(model, controller, ports, writers, driven, labels)
    if errors:
        return Outcome(diagnostics=errors)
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
        tag, text = parts.open_inputs.get((target, port)) if port is not None else target if target in rows and target in ports else None, None
        first = {owner[n]: n for n in reversed(readers.get(tag, ()))}  # the first program of each task that reads the tag
        if tag is None:
            text = "Must name a tag that a program reads or that starts a task, an open input (the running program, with the variable as port), or a process"
        elif tag in given:
            text = given[tag]
        elif tag in driven:
            text = "The process gives this signal its value"
        elif tag in watched or any(all(owner[w] != task or w >= n for w in writers.get(tag, ())) for task, n in first.items()):
            pass
        elif not first:
            text = f"No program reads {labels[tag]}, and it starts no task"
        else:
            text = f"{called[min(writers[tag])]} writes {labels[tag]} in each run before a program reads it, so this event would change nothing"
        if text:
            errors.append(R._issue("EVENT_TARGET", f"events.{i}.target_id", text, name))
            continue
        fitting = T.given(value, ports[tag]["type"], parts.documents[ports[tag]["document"]]["types"])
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
    if late := [t for t, _, _ in events if t >= study["duration_ms"]]:
        warnings.append(_warning("EVENT_TOO_LATE", "events", f"The study ends at {study['duration_ms']} ms. The {len(late)} event{'s' if len(late) > 1 else ''} from {late[0]} ms on change{'' if len(late) > 1 else 's'} nothing", name))
    limits, problem = _limits(study, resource["tasks"], refuse)
    if problem:
        return problem
    restarts, problem = _restarts(study, refuse)
    if problem:
        return problem
    if restarts:
        for tag, port in ports.items():
            if rows.get(tag, {}).get("retain") and tag in writers:
                port["retain"] = True
        warnings += _short_lived(parts, rows, writers, instances, name)
    tasks = [{"id": t["id"], "priority": t["priority"], "period_ms": t.get("period_ms"), "trigger": t.get("trigger_tag_id"),
              "run_us": costs.get(t["id"], {}).get("run_us", 0), "statement_ns": costs.get(t["id"], {}).get("statement_ns", 0), **limits.get(t["id"], {})} for t in resource["tasks"]]
    run = {"kind": "resource", "duration_ms": study["duration_ms"], "detail_from_ms": study["detail_from_ms"], "most_program_runs": MAX_SCANS,
           **restarts, "documents": parts.documents, "tasks": tasks, "programs": parts.programs, "tags": list(ports.values()), "processes": processes, "events": events, **({"channels": channels} if channels else {}), **({"overrides": forced} if forced else {})}
    about = {"kind": "resource", "study_id": name, "study_name": study["name"], "resource_id": resource["id"], "resource_name": resource["name"], "controller_name": controller["name"],
             "profile": dict(controller["profile"]), "units": {label: unit for _, label, _, _, unit in signals if unit},
             "programs": [{"instance_id": i["id"], "instance_name": i["name"], "program_unit_id": i["unit_id"], "program_name": parts.units[i["unit_id"]]["name"], "task_id": i["task_id"],
                           "ports": [v["name"] for v in parts.units[i["unit_id"]]["variables"] if v["section"] in ("input", "output")]} for i in instances],
             **({"channels": channel_rows} if channels else {}), **({"overrides": told} if forced else {}), "task_names": names, "triggers": {t["id"]: labels[t["trigger"]] for t in tasks if t["trigger"]}}
    return Outcome({"run": run, "about": about, "signals": [[t, label, role] for t, label, role, *_ in signals]}, warnings)


def _limits(study, tasks, refuse):
    """({task: its limits}, None), or (None, refusal). A study without `limits` watches nothing, not even the watchdog times of the model."""
    if "limits" not in study:
        return {}, None
    known, found = {t["id"]: t for t in tasks}, {t["id"]: {"deadline_ms": t.get("period_ms"), "budget_us": None, "queue": 0, "watchdog_ms": t.get("watchdog_ms")} for t in tasks}
    for i, row in enumerate(study["limits"]):
        task = known.get(row["task_id"])
        if task is None:
            return None, refuse("MISSING_LINK", f"limits.{i}.task_id", "This CPU has no such task")
        if row.get("queue") and task["kind"] != "event":
            return None, refuse("QUEUE_KIND", f"limits.{i}.queue", "Only an event task has a queue. A cyclic task that is late goes on with its next release")
        found[task["id"]] |= {k: v for k, v in row.items() if k != "task_id" and v is not None}
    return found, None


def _restarts(study, refuse):
    """({restarts and kept values of the run}, None), or (None, refusal). A study without both keeps nothing and says nothing about it."""
    found = {k: study[k] for k in ("restarts", "memory") if k in study}
    free = 1
    for i, row in enumerate(found.get("restarts", ())):
        if row["time_ms"] < free or row["time_ms"] >= study["duration_ms"]:
            return None, refuse("RESTART_TIME", f"restarts.{i}.time_ms", f"A restart lies inside the study and not before {free} ms, when the one before it has ended" if i else "A restart lies inside the study, after its first moment")
        free = row["time_ms"] + row["off_ms"] + 1
    return found, None


def _short_lived(parts, rows, writers, instances, name):
    """Kept tags that a program overwrites with a variable that is not kept."""
    found = []
    for tag, numbers in writers.items():
        for n in numbers if rows.get(tag, {}).get("retain") else ():
            linked = {c["variable_id"] for c in instances[n]["connections"] if c["tag_id"] == tag}
            loose = [v["name"] for v in parts.units[instances[n]["unit_id"]]["variables"] if v["id"] in linked and v["section"] == "output" and not v.get("retain")]
            if loose:
                found.append(_warning("RETAIN_SHORT", "restarts", f"Tag {rows[tag]['name']} is kept, but {instances[n]['name']} writes it from {loose[0]}, which is not kept. The kept value lasts only until the first run after a restart ends", name))
    return found[:MOST_WARNINGS]


class _Watch:
    """Hears the CPU and keeps signals, runs, details and remarks, each with a limit that the result names."""

    def __init__(self, prepared, progress):
        self.prepared, self.run, self.about, self.progress = prepared, prepared["run"], prepared["about"], progress
        self.labels, self.roles = {t: label for t, label, _ in prepared["signals"]}, {t: role for t, _, role in prepared["signals"]}
        self.signals, self.at = R._Signals(), 0
        self.names, self.called = self.about["task_names"], {p["instance_id"]: p["instance_name"] for p in self.about["programs"]}
        self.rows, self.listed_to = [], {}
        self.kept, self.budget, self.last, self.numbers = [], R.DETAIL_BYTES, None, 0
        self.work = [{"most": 0, "scan": 0} for _ in self.run["programs"]]
        self.stats = {t["id"]: {"worst": -1, "worst_at": None, "delay": 0, "longest": 0, "interrupted": 0} for t in self.run["tasks"]}
        self.pending, self.unseen, self.changed, self.told = {}, [], {}, 0.0
        self.overrides = O.Book(prepared)
        self.gone, self.offs, self.stops, self.motors, self.closed, self.edges, self.dogs = [], [], [], {}, [], {}, 0
        self.limited = {t["id"]: t for t in self.run["tasks"] if "deadline_ms" in t}
        self.limits = {t: {"missed": 0, "first_missed": None, "over": 0, "first_over": None, "queued": 0, "elapsed": 0, "margin": None} for t in self.limited}

    def begin(self, cpu):
        self.cpu, kinds = cpu, {t["id"]: t["type"] for t in self.run["tags"]}
        for tag, label in self.labels.items():
            self.signals.add(label, self.roles[tag], kinds[tag], cpu.tags[tag])
        for process, starter, _ in cpu.starters:
            for state, value in {**starter.state(), "motor_running": starter.contactor_closed}.items():
                self.signals.add(f"{process['id']}.{state}", "process", "BOOL", value)
        self.book = C.Book(self.prepared, cpu.channels, self.signals, cpu.tags)

    def looked(self):
        self.book.see(self.at)

    def time(self, now):
        self.at = ms(now)
        if self.progress and now / (self.run["duration_ms"] * NS) >= self.told + 0.02:
            self.told = now / (self.run["duration_ms"] * NS)
            self.progress(self.told)

    def put(self, tag, value):
        self.signals.see(self.labels[tag], self.roles[tag], self.at, value)

    def moved(self, process, state):
        for name, value in state.items():
            self.signals.see(f"{process}.{name}", "process", self.at, value)

    def outside(self, tag, value):
        """Remembers a value from outside until a task reads it. One that is replaced before that was never seen."""
        if not any(tag in task.read for task in self.cpu.tasks):  # it only starts tasks, and they start at each of its edges
            return
        if tag in self.pending and self.pending[tag][1] != value and self.pending[tag][1] != self.pending[tag][2]:
            self.unseen.append((tag, *self.pending[tag][:2], self.at, value))
        known = self.pending[tag][2] if tag in self.pending else self.cpu.tags[tag]
        self.pending[tag] = (self.at, value, known)  # also of a trigger: its task is released now, but it reads when it starts

    def overwrites(self, tag, value):
        """A program gives its output to a tag. A value from outside that waited there is gone."""
        when, lost, known = self.pending.pop(tag, (None, None, None))
        if when is not None and lost != value and lost != known:
            self.unseen.append((tag, when, lost, self.at, value))

    def start(self, job):
        for tag in job.task.read:
            self.pending.pop(tag, None)
        late = job.start - job.release
        self.stats[job.task.id]["delay"] = max(self.stats[job.task.id]["delay"], late)
        job.recorded = job.start >= self.run["detail_from_ms"] * NS and self.budget > 0
        for _, machine, _ in job.task.programs:
            machine.recording = job.recorded

    def skipped(self, task):
        pass  # the task counts it

    def queued(self, task):
        self.limits[task.id]["queued"] = max(self.limits[task.id]["queued"], len(task.queue))

    def judge(self, job, now=None):
        """Compares a run with its limits: when it ended, or at the end of the study (`now`) as far as it is known then."""
        row = self.limited.get(job.task.id)
        if row is None:
            return
        seen, end, spent = self.limits[job.task.id], job.end if now is None else now, job.cost if now is None else sum(b - a for a, b in job.segments)
        deadline = None if row["deadline_ms"] is None else job.release + row["deadline_ms"] * NS
        late = deadline is not None and (end > deadline or now is not None and end == deadline)
        if deadline is not None and (now is None or late):  # a run that goes on after the study and is not late yet says nothing
            seen["margin"] = deadline - end if seen["margin"] is None else min(seen["margin"], deadline - end)
        if late:
            seen["missed"] += 1
            seen["first_missed"] = deadline if seen["first_missed"] is None else min(seen["first_missed"], deadline)
        if row["budget_us"] is not None and spent > row["budget_us"] * 1000:
            seen["over"] += 1
            seen["first_over"] = end if seen["first_over"] is None else min(seen["first_over"], end)
        if job.start is not None:
            seen["elapsed"] = max(seen["elapsed"], end - job.start)

    def changed_under(self, job, tag, by):
        row = self.changed.setdefault((job.task.id, tag, by.task.id), [0, self.at])
        row[0] += 1

    def end(self, job, moved):
        self.book.give(self.at, self.cpu.tags)
        stats, response = self.stats[job.task.id], job.end - job.release
        if response > stats["worst"]:
            stats |= {"worst": response, "worst_at": job.release}
        stats["longest"] = max(stats["longest"], job.cost)
        self.judge(job)
        stats["interrupted"] += len(job.segments) > 1
        for process in [p for p in moved if p in self.motors]:
            if self.motors.pop(process) and moved[process]["after"]["contactor_closed"]:
                self.offs[-1]["motors"].append(process)
        for program in job.programs:
            most = self.work[program.pop("number")]
            if program["executed"] > most["most"]:
                most |= {"most": program["executed"], "scan": self.numbers}
        self.list(job)
        parts = [{**p, **{part: {k: shown(v) for k, v in p[part].items()} for part in ("inputs", "outputs")}} for p in job.programs]
        if not job.recorded:  # it began before the details, or after the room for them was used up
            parts = [{**p, "steps": [], "steps_omitted": p["executed"]} for p in parts]
        scan = R.portable({"scan": self.numbers, "task": job.task.id, "time_ms": ms(job.start), "end_ms": ms(job.end), "release_ms": ms(job.release), "sampled": {}, "programs": parts, "processes": moved})
        if self.budget > 0 and (job.recorded or self.kept):
            self.budget -= len(json.dumps(scan))
            self.kept.append(scan)
        self.last, self.numbers = scan, self.numbers + 1

    def list(self, job):
        """A line of the schedule: [task, release, start, end, executed statements, [[from, to], ..]]. Without an end the study stopped before it."""
        if len(self.rows) < MOST_RUNS_LISTED:
            self.rows.append([job.task.number, ms(job.release), None if job.start is None else ms(job.start), None if job.end is None else ms(job.end), job.executed, [[ms(a), ms(b)] for a, b in job.segments]])
        else:  # the first run of this task that is missing in the list; the runs of one task end in their order
            self.listed_to[job.task.id] = min(self.listed_to.get(job.task.id, ms(job.release)), ms(job.release))

    # restarts -----------------------------------------------------------------------------------
    def leave(self, jobs):
        for job in jobs:
            job.end = None  # a run that a fault ended gave nothing either
            self.judge(job, self.cpu.now)
        self.gone += jobs

    def stopped(self, halt, jobs):
        self.stops.append(_stop_row(halt, self.names, self.numbers, ms(self.cpu.now)) | {"until_ms": self.cpu.restarts[0]["time_ms"]})
        self.dogs += halt.code == "WATCHDOG"
        self.leave([halt.job, *jobs])

    def off(self, row, jobs, motors, kept):
        was = self.stops and self.stops[-1]["until_ms"] == row["time_ms"]
        self.offs.append({"time_ms": row["time_ms"], "mode": row["mode"], "off_ms": row["off_ms"], "on_ms": None, "was": "stopped" if was else "running", "dropped": len(jobs),
                          "kept": kept, "motors": []})
        self.leave(jobs)
        self.motors = {p: on for p, on in motors.items() if on}

    def on(self):
        self.offs[-1]["on_ms"] = self.at

    def edge_while_off(self, tag):
        self.edges.setdefault(tag, []).append(self.at)

    # remarks ------------------------------------------------------------------------------------
    def notes(self, tasks, too_many=False):
        """In the order of the time when each thing happened first, then of the tasks in the project."""
        found = []

        def note(at, code, field, message):
            found.append((at, {"code": code, "severity": "warning", "field": field, "message": message}))

        for program, word, path in self.cpu.remarks[:MOST_WARNINGS]:
            who = self.labels.get(path, path) if program is None else f"{self.called[program]}.{path}" if program in self.called else self.labels[program] + path
            note(0, {"new": "KEPT_NEW", "gone": "KEPT_GONE"}.get(word, "KEPT_TYPE"), "memory", {
                "new": f"{who} has no kept value and starts with its start value", "gone": f"The kept value of {who} has no place in this program any more and is not used",
                "type": f"{who} has another type than its kept value and starts with its start value", "value": f"The kept value of {who} does not fit its place, so it starts with its start value"}[word])
        for row in self.stops:
            note(row["time_ms"], row["code"], "restarts", f"{row['message']} It went on with the restart at {row['until_ms']} ms")
        for row in self.offs:
            for process in row["motors"]:
                note(row["on_ms"], "MOTOR_RESTARTS", "restarts", f"The contactor of {process} was closed before the restart at {row['time_ms']} ms and closed again in the first run after it. "
                     "Check that this is wanted: a machine that starts by itself can hurt people")
        for tag, times in list(self.edges.items())[:MOST_WARNINGS]:
            note(times[0], "EVENT_WHILE_OFF", "events", f"{self.labels[tag]} became TRUE at {times[0]} ms while the controller did not run{f', and {len(times) - 1} more times' if len(times) > 1 else ''}. The task that it starts did not run for it")
        for at, code, field, message in [*self.hints, *self.outside_cards]:
            note(at, code, field, message)
        for task in tasks:
            if task.skipped:
                note(ms(task.first_skipped), "RELEASE_SKIPPED", "costs", f"Task {self.names[task.id]} still ran when it was released again, {task.skipped} time{'s' if task.skipped > 1 else ''}, first at {ms(task.first_skipped)} ms. "
                     + (f"Its queue of {task.room} was full then. " if task.room else "") + "Such a release has no run of its own. Real controllers report this as an overlap or a missed cycle")
        for task in tasks:
            row, seen = self.limited.get(task.id), self.limits.get(task.id)
            if row and seen["missed"]:
                note(ms(seen["first_missed"]), "DEADLINE_MISSED", "limits", f"Task {self.names[task.id]} had not ended {row['deadline_ms']} ms after its release, {seen['missed']} time{'s' if seen['missed'] > 1 else ''}, first at {ms(seen['first_missed'])} ms")
            if row and seen["over"]:
                note(ms(seen["first_over"]), "OVER_BUDGET", "limits", f"Task {self.names[task.id]} needed more than its budget of {row['budget_us']} us on the CPU, in {seen['over']} run{'s' if seen['over'] > 1 else ''}, first in the one until {ms(seen['first_over'])} ms")
        for (task, tag, by), (count, first) in list(self.changed.items())[:MOST_WARNINGS]:
            note(first, "CHANGED_WHILE_INTERRUPTED", "resource_id", f"Task {self.names[by]} changed {self.labels[tag]} while task {self.names[task]} was interrupted, in {count} of its runs, first at {first} ms. "
                 f"Here {self.names[task]} goes on with the value from its start. On a controller without such a copy the value can change in the middle of its calculation")
        for tag, when, lost, at, value in self.unseen[:MOST_WARNINGS]:
            note(at, "EVENT_TOO_SHORT", "events", f"{self.labels[tag]} becomes {_said(lost)} at {when} ms and {_said(value)} at {at} ms, but no task that reads it started between. No program sees the first value")
        for rows, what in ((self.changed, "tags changed while a task was interrupted"), (self.unseen, "events are replaced before a task reads them"), (self.cpu.remarks, "kept values did not fit")):
            if len(rows) > MOST_WARNINGS:
                note(self.at, "MORE_REMARKS", "events", f"{len(rows) - MOST_WARNINGS} more {what}")
        if too_many:
            note(self.at, "KEPT_TOO_MANY", "restarts", f"The kept values at the end are more than the {MOST_MEMORY:,} characters of a document, so no other study can begin with them. Restarts inside a study keep them all")
        return [row for _, row in sorted(found, key=lambda n: n[0])]


def _stop_row(halt, names, number, time_ms):
    """What stopped the controller, with the statements when a program did."""
    job, row = halt.job, {"scan": number, "time_ms": time_ms, "task": halt.job.task.id, "started_ms": None if halt.job.start is None else ms(halt.job.start)}
    if halt.code is None:
        text = f"Task {names[job.task.id]} stopped the controller at {time_ms} ms: line {job.fault.line} of {job.report['program']}: {job.fault.message}."
        return row | {"code": job.fault.code, "message": text, **job.report, "inputs": {n: shown(v) for n, v in job.report["inputs"].items()}}
    text = halt.message if halt.code != "WATCHDOG" else f"Task {names[job.task.id]} started at {ms(job.start)} ms and had not ended after {job.task.watchdog // NS} ms. Its watchdog stopped the controller at {time_ms} ms."
    return row | {"code": halt.code, "message": text}


def _memory(cpu, run, about, labels):
    """The kept values at the end as a document that another study can begin with (docs/specs/controller-restart.md), or None when they are too many for one."""
    rows, tags = cpu.memory()
    kept = R.portable({"memory_version": M.VERSION, "source": f"{about['study_name'][:150]}, until {ms(cpu.now)} ms",
                       "tags": [{"id": t["id"], "name": labels[t["id"]], **M.write(tags[t["id"]], t["type"], run["documents"][t["document"]]["types"])} for t in run["tags"] if t["id"] in tags],
                       "programs": [{"instance_id": p["id"], "values": M.rebase(rows[p["id"]], cpu.time())} for p in run["programs"] if rows[p["id"]]]})
    return kept if len(json.dumps(kept)) <= MOST_MEMORY else None


def simulate_resource(prepared, progress=None):
    """(result, trace, fault) of a prepared CPU."""
    run, about = prepared["run"], prepared["about"]
    watch = _Watch(prepared, progress)
    cpu = Cpu(run, watch)
    watch.begin(cpu)
    halt = None
    try:
        cpu.walk(run["duration_ms"] * NS)
    except Halt as stop:
        halt = stop
    queued = [Job(task, release) for task in cpu.tasks for release in task.queue]
    left = sorted([*watch.gone, *cpu.waiting, *queued, *([cpu.running] if cpu.running else []), *([halt.job] if halt and halt.job not in cpu.waiting and halt.job is not cpu.running else [])], key=lambda j: (j.release, j.key))
    for job in left:
        watch.list(job)
        if job not in watch.gone:
            watch.judge(job, cpu.now)
    reached, notes, stopped, fault = ms(cpu.now), None, None, None
    channels, watch.outside_cards = watch.book.done(reached, cpu.tags)
    forced, watch.hints = watch.overrides.done()
    memory = _memory(cpu, run, about, watch.labels) if cpu.remembers else None
    notes = watch.notes(cpu.tasks, too_many=cpu.remembers and memory is None)
    if halt:
        job = halt.job
        stopped = {"scan": watch.numbers, "time_ms": reached, "task": job.task.id, "started_ms": None if job.start is None else ms(job.start), "code": halt.code}
        if halt.code is None:
            fault = job.fault
            stopped |= {**job.report, "inputs": {n: shown(v) for n, v in job.report["inputs"].items()}}
        else:
            text = halt.message or (f"Task {about['task_names'][job.task.id]} started at {ms(job.start)} ms and had not ended after {job.task.watchdog // NS} ms. Its watchdog stopped the controller at {reached} ms. "
                                    "Find out why the run was so long before you give the watchdog more time")
            notes.append({"code": halt.code, "severity": "error", "field": {"EVENT_LOOP": "costs", "WATCHDOG": "limits"}.get(halt.code, "duration_ms"), "message": text})
        stopped = R.portable(stopped)
    rows, tasks = watch.signals.done(), []
    for task, row in zip(cpu.tasks, run["tasks"]):
        s = watch.stats[task.id]
        tasks.append({"task_id": task.id, "name": about["task_names"][task.id], "kind": "cyclic" if task.period else "event", "period_ms": row["period_ms"], "trigger": about["triggers"].get(task.id),
                      "priority": task.priority, "run_us": row["run_us"], "statement_ns": row["statement_ns"], "programs": [p["id"] for p, _, _ in task.programs],
                      "releases": task.releases, "runs": task.runs, "skipped": task.skipped, "interrupted": s["interrupted"], "worst_response_ms": ms(s["worst"]) if task.runs else None,
                      "worst_at_ms": None if s["worst_at"] is None else ms(s["worst_at"]), "longest_delay_ms": ms(s["delay"]), "longest_run_ms": ms(s["longest"]), "listed_to_ms": watch.listed_to.get(task.id), "busy_ms": ms(task.busy)})
    kept, busy = watch.kept, sum(t.busy for t in cpu.tasks)
    limits = {} if not watch.limited else {"limits": {"kept": not watch.dogs and not (halt and halt.code == "WATCHDOG") and not any(s["missed"] or s["over"] for s in watch.limits.values()) and not any(t.skipped for t in cpu.tasks), "tasks": [
        {"task_id": t.id, "deadline_ms": (row := watch.limited[t.id])["deadline_ms"], "missed": (seen := watch.limits[t.id])["missed"], "first_missed_ms": None if seen["first_missed"] is None else ms(seen["first_missed"]),
         "margin_ms": None if seen["margin"] is None else ms(seen["margin"]), "budget_us": row["budget_us"], "over_budget": seen["over"], "first_over_ms": None if seen["first_over"] is None else ms(seen["first_over"]),
         "watchdog_ms": row["watchdog_ms"], "longest_elapsed_ms": ms(seen["elapsed"]), "queue": t.room, "most_queued": seen["queued"], "lost": t.skipped, "first_lost_ms": None if t.first_skipped is None else ms(t.first_skipped)} for t in cpu.tasks]}}
    result = {
        "result_version": "1.0.0", **{k: v for k, v in about.items() if k not in ("task_names", "triggers")}, "engine": R.ENGINE, "ir_version": next(iter(run["documents"].values()))["ir_version"],
        "duration_ms": run["duration_ms"], "status": "stopped" if halt else "complete", "scans": watch.numbers, "reached_ms": reached,
        "tasks": tasks, "load_percent": round(100 * busy / cpu.now, 4) if cpu.now else 0.0, "schedule": {"rows": watch.rows, "listed_to_ms": min(watch.listed_to.values(), default=None)}, "unfinished": sum(job.end is None for job in left if job not in watch.gone),
        **limits, **({"restarts": watch.offs, "stops": [R.portable(row) for row in watch.stops], "memory": memory} if cpu.remembers else {}),
        **channels, **forced, "signals": [{k: v for k, v in row.items() if k != "changes"} | {"first": row["changes"][0][1]} for row in rows],
        "work": [{"instance_id": p["id"], "most_statements": w["most"], "at_scan": w["scan"], "limit": run["documents"][p["document"]]["step_limit"]} for p, w in zip(run["programs"], watch.work)],
        "last_scan": watch.last, "stopped": stopped, "notes": notes, "processes": [{"id": p["id"], "coil": watch.labels[p["coil"]], "task": p["task"]} for p in run["processes"]],
        "detail": {"from_scan": kept[0]["scan"] if kept else None, "scans": len(kept), "complete": bool(kept) and kept[-1]["scan"] == watch.numbers - 1}}
    return result, {"signals": rows, "scans": kept}, fault if isinstance(fault, PlcError) else None
