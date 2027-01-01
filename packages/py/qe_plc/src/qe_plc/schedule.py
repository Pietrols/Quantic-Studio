"""One CPU that runs several tasks over shared tags in simulated time (docs/specs/controller-tasks.md).

Time is whole nanoseconds. What happens at one moment happens in this order:
1. a task that has used up its execution time ends: it gives its outputs to the tags, then the motor starters that it drives move;
2. values from outside reach the tags;
3. cyclic tasks are released;
4. the most urgent released task gets the CPU. When it takes it from another task, that one waits and goes on later.

A task copies the tags it reads when it first gets the CPU and calculates with this copy to its end. So the result does not depend on
where it was interrupted. A rising edge of a trigger tag, from 1 or 2, releases its event tasks at the same moment.

A study can ask for limits (docs/specs/controller-limits.md). An event task then keeps releases that come while it runs in a queue of a
stated length, and a run that has not ended when its watchdog time is over stops the controller at that moment, after 1.

A study can also switch the controller off and on (docs/specs/controller-restart.md): off comes after 1, on comes after 2. While it is off, values from
outside reach the tags and start nothing.
"""
from __future__ import annotations

import math

from . import values as T
from .channels import Input
from .errors import PlcError
from .ir import Machine
from .memory import count, keep, read, recall
from .overrides import Schedule, same
from .process import MotorStarter

PORTS = ("overload_event", "overload_reset")
NS = 1_000_000  # nanoseconds in a millisecond
MOST_AT_ONCE = 1000  # task runs at one moment: more is a chain of events that never lets time go on


def ms(ns: int):
    """Milliseconds for people: whole when they are whole."""
    return ns // NS if ns % NS == 0 else round(ns / NS, 6)


class Halt(Exception):
    """The controller stopped: by a fault of a program (`job.fault`), or because the schedule cannot go on (`code`)."""

    def __init__(self, job, code=None, message=""):
        super().__init__(message or str(job.fault))
        self.job, self.code, self.message = job, code, message


class Job:
    """One run of a task, from its release to its end."""

    def __init__(self, task: Task, release: int):
        self.task, self.release, self.start, self.end = task, release, None, None
        self.key = (task.priority, release, task.number)
        self.left = self.cost = self.executed = 0
        self.segments, self.writes, self.programs, self.reads, self.fault, self.report = [], [], [], {}, None, None
        self.before = None  # the kept values from before this run, when the study can need them
        self.told: set = set()  # shared values whose change during this run was already remarked


class Task:
    def __init__(self, row: dict, number: int, programs: list):
        self.id, self.number, self.priority = row["id"], number, row["priority"]
        self.period = row["period_ms"] * NS if row.get("period_ms") else None
        self.trigger = row.get("trigger")
        self.run_ns, self.statement_ns = row["run_us"] * 1000, row["statement_ns"]
        self.programs, self.active = programs, None
        self.read = {tag for p, _, _ in programs for _, tag in p["reads"]}
        self.releases = self.runs = self.skipped = self.busy = 0
        self.first_skipped = None
        self.room, self.queue = row.get("queue", 0), []  # releases that wait until the present run has ended
        self.watchdog = row["watchdog_ms"] * NS if row.get("watchdog_ms") else None


class Cpu:
    """`run` is a prepared run of qe_plc.resource. `watch` hears what happens, see qe_plc.resource._Watch."""

    def __init__(self, run: dict, watch):
        self.run, self.watch, self.now = run, watch, 0
        self.tags = {tag["id"]: T.copy(tag["value"]) for tag in run["tags"]}
        machines = [(p, Machine(run["documents"][p["document"]], 1), n) for n, p in enumerate(run["programs"])]
        self.tasks = [Task(row, k, [m for m in machines if m[0]["task"] == row["id"]]) for k, row in enumerate(run["tasks"])]
        self.triggers = {}
        for task in self.tasks:
            if task.trigger:
                self.triggers.setdefault(task.trigger, []).append(task)
        self.starters = [(p, MotorStarter(**p["initial"]), dict.fromkeys(PORTS, False)) for p in run["processes"]]
        self.outside = {p["id"]: held for p, _, held in self.starters}
        self.running, self.waiting = None, []
        # Restarts. The controller is on when `wake` is None; math.inf means that it stopped and waits for its next restart.
        self.restarts, self.wake, self.mode, self.saved = list(run.get("restarts", ())), None, None, None
        self.remembers = "restarts" in run or "memory" in run
        self.clock = 0  # the clock of the timers minus the time of the study: it stands while the controller does not run
        self.written = {tag for p in run["programs"] for _, tag in p["writes"]}
        self.rows = {tag["id"]: tag for tag in run["tags"]}
        self.asleep_since = None
        self.remarks = []
        if run.get("memory"):  # it starts as after a warm restart: what another run kept, where it still fits
            rows, tags = {p["instance_id"]: p["values"] for p in run["memory"]["programs"]}, {t["id"]: t for t in run["memory"]["tags"]}
            for program, machine, _ in machines:
                self.remarks += [(program["id"], *remark) for remark in recall(machine, rows.pop(program["id"], []), 0)]
            self.remarks += [(None, "gone", name) for name in rows]
            for tag in [t for t in self.rows if t in self.written and self.rows[t].get("retain")]:  # in the order of the run, never of a set
                row, kind = tags.pop(tag, None), self.rows[tag]["type"]
                if row is None:
                    self.remarks.append((None, "new", tag))
                else:
                    self.tags[tag], found = read(row, kind, self.tags[tag], run["documents"][self.rows[tag]["document"]]["types"])
                    self.remarks += [(tag, word, where) for word, where in found]
            self.remarks += [(None, "gone", row["name"]) for row in tags.values()]
        self.at_once, self.program_runs = 0, 0
        # Overrides. `under` is what a held tag would have, and comes back at the end for a tag that no program writes.
        self.hand, self.held, self.under = Schedule(run), {}, {}
        self.bounds = sorted({t * NS for r in self.hand.rows for t in (r["from_ms"], r["until_ms"]) if t is not None})
        self.channels = [Input(row) for row in run.get("channels", ()) if row["direction"] == "input"]

    # tags --------------------------------------------------------------------------------------
    def put(self, tag, value):
        """Something gives a tag a value. While the study holds the tag it does not get there."""
        if tag in self.held:
            self.under[tag] = value
            self.watch.overrides.wanted(tag, value, ms(self.now))
        else:
            self.set(tag, value)

    def hold(self):
        """The overrides that begin or end at this moment."""
        before, self.held = self.held, self.hand.at(ms(self.now))
        self.watch.overrides.see(ms(self.now), self.held)
        for tag in before:
            if tag not in self.held:
                value = self.under.pop(tag)
                if tag not in self.hand.programs and not same(self.tags[tag], value):
                    self.set(tag, value)
        for tag, value in self.held.items():
            if tag not in before:
                self.under[tag] = self.tags[tag]
                self.watch.overrides.wanted(tag, self.tags[tag], ms(self.now))
            if not same(self.tags[tag], value):
                if self.wake is not None and tag in self.triggers and value is True:
                    self.watch.edge_while_off(tag)
                self.set(tag, T.copy(value))

    def set(self, tag, value):
        """A new value of a tag, seen by every task that starts from now on."""
        rising = tag in self.triggers and value is True and self.tags[tag] is False
        self.tags[tag] = value
        self.watch.put(tag, value)
        if rising and self.wake is None:
            for task in self.triggers[tag]:
                self.release(task)

    def feedback(self, process, starter):
        for port, value in (("contactor_feedback", starter.contactor_closed), ("overload_ok", not starter.overload_tripped)):
            if process[port] is not None:
                self.put(process[port], value)

    # tasks -------------------------------------------------------------------------------------
    def release(self, task):
        task.releases += 1
        if task.active and len(task.queue) < task.room:
            task.queue.append(self.now)
            self.watch.queued(task)
            return
        if task.active:  # it has not ended yet, so this release has no run of its own
            task.skipped += 1
            task.first_skipped = self.now if task.first_skipped is None else task.first_skipped
            self.watch.skipped(task)
            return
        self.admit(task, self.now)

    def admit(self, task, release):
        task.active = job = Job(task, release)
        self.waiting.append(job)

    def begin(self, job):
        """Reads the tags and calculates. What it gives counts when its execution time is over."""
        task, local = job.task, {}
        self.at_once += 1
        if self.at_once > MOST_AT_ONCE:
            raise Halt(job, "EVENT_LOOP", f"More than {MOST_AT_ONCE} task runs at {ms(self.now)} ms. Tasks release each other without an end; give them an execution time or break the chain")
        self.program_runs += max(1, len(task.programs))  # a run without a program is work too
        if self.program_runs > self.run["most_program_runs"]:
            raise Halt(job, "RUN_LIMIT", f"More than {self.run['most_program_runs']} program runs, reached at {ms(self.now)} ms. Make the study shorter")
        job.start = self.now
        self.look()
        self.watch.start(job)
        if self.remembers:
            job.before = {p["id"]: keep(m) for p, m, _ in task.programs}
        job.reads = {tag: self.tags[tag] for tag in task.read}
        for program, machine, number in task.programs:
            image = {port: local.get(tag, self.tags[tag]) for port, tag in program["reads"]}
            try:
                scan = machine.scan(image, (self.now + self.clock) // NS)  # timers read the clock at the start of the task, in whole milliseconds
            except PlcError as fault:
                job.fault, job.executed = fault, job.executed + machine.executed
                job.report = {"program": program["id"], "finished": [p["instance"] for p in job.programs], "steps": list(machine.tail),
                              "inputs": {port.name: T.copy(machine.frame.values[key]) for key, port in machine.inputs.items()},
                              "steps_before": len(machine.steps) + machine.omitted - len(machine.tail)}
                break
            job.executed += machine.executed
            for port, tag in program["writes"]:
                local[tag] = T.copy(scan["outputs"][port])
            job.programs.append({"instance": program["id"], "number": number, "executed": machine.executed} | {k: v for k, v in scan.items() if k not in ("scan", "time_ms")})
        job.writes = list(local.items())
        job.left = job.cost = task.run_ns + job.executed * task.statement_ns

    def look(self):
        """The controller reads its channels whenever a task starts."""
        for channel in self.channels:
            channel.until(ms(self.now))
            value = channel.look(ms(self.now))
            for tag, now in ((channel.tag, value), (channel.quality_tag, channel.good)):
                if tag is not None and now is not None and (type(self.tags[tag]) is not type(now) or self.tags[tag] != now):
                    self.put(tag, now)
        self.watch.looked()

    def finish(self, job):
        task, moved = job.task, {}
        job.end, task.active, self.running = self.now, None, None
        if job.fault:
            raise Halt(job)
        task.runs += 1
        if task.queue:  # before its outputs: an edge that this run causes comes behind those that wait already
            self.admit(task, task.queue.pop(0))
        for tag, value in job.writes:
            for other in self.waiting:  # tasks that were interrupted and still calculate with the old value
                if tag not in self.held and other.start is not None and tag in other.reads and other.reads[tag] != value and (tag, task.id) not in other.told:  # once for each run
                    other.told.add((tag, task.id))
                    self.watch.changed_under(other, tag, job)
            self.watch.overwrites(tag, value)
            self.put(tag, value)
        for process, starter, held in self.starters:
            if process["task"] == task.id:
                moved[process["id"]] = starter.advance(self.tags[process["coil"]], **held)
                self.watch.moved(process["id"], moved[process["id"]]["after"])
                self.feedback(process, starter)
        self.watch.end(job, moved)

    def dispatch(self):
        """The most urgent task gets the CPU. Tasks without execution time end at once, so several can run at one moment."""
        while True:
            if self.running and self.running.left == 0:
                self.finish(self.running)
            best = min(self.waiting, key=lambda j: j.key, default=None)
            if best is None or self.running and self.running.key < best.key:
                return
            if self.running:
                self.waiting.append(self.running)
            self.waiting.remove(best)
            self.running = best
            if best.start is None:
                self.begin(best)

    def expiry(self):
        """The run whose watchdog time is over first, and when: (time, run), or None."""
        started = [(j.start + j.task.watchdog, j.key, j) for j in ([self.running] if self.running else []) + self.waiting if j.start is not None and j.task.watchdog]
        return min(started, default=None, key=lambda e: e[:2])

    # restart -----------------------------------------------------------------------------------
    def memory(self):
        """The kept values as of the last completed run of each task: (rows of each program, kept tags)."""
        if self.saved:
            return self.saved
        active = [job for job in [self.running, *self.waiting] if job and job.before is not None]
        rows = {p["id"]: keep(m) for task in self.tasks for p, m, _ in task.programs}
        for job in active:
            rows |= job.before
        return rows, {tag: T.copy(self.tags[tag]) for tag in self.rows if tag in self.written and self.rows[tag].get("retain")}

    def time(self):
        """The clock of the timers in milliseconds."""
        return ((self.now if self.asleep_since is None else self.asleep_since) + self.clock) // NS

    def remember(self, rows, tags):
        """Every program and written tag gets its start value, then what was kept."""
        for task in self.tasks:
            for program, machine, _ in task.programs:
                machine.restart()
                lost = recall(machine, rows[program["id"]], self.time()) if program["id"] in rows else []
                if lost:  # the same program takes its own values back, so this is a mistake of the engine and no result
                    raise RuntimeError(f"Kept values of {program['id']} did not come back: {lost[:3]}")
        for tag in self.rows:
            if tag in self.written:
                self.put(tag, T.copy(tags.get(tag, self.rows[tag]["value"])))

    def drop(self):
        """All runs that have not ended are gone, and so are the releases that wait."""
        gone = [job for job in [self.running, *self.waiting] if job] + [Job(task, release) for task in self.tasks for release in task.queue]
        self.running, self.waiting = None, []
        for task in self.tasks:
            task.active, task.queue = None, []
        return gone

    def note_memory(self, halt):
        """At a stop: the run that caused it has calculated, but nothing of it counts, so its values from before count."""
        if self.remembers:
            if halt.job.fault and halt.job is not self.running and halt.job not in self.waiting:
                self.waiting.append(halt.job)
            self.saved = self.memory()

    def stop(self, halt):
        """A fault or a watchdog. The tags stay as they are until the next restart."""
        self.wake = math.inf
        self.asleep_since = self.now if self.asleep_since is None else self.asleep_since
        self.watch.stopped(halt, [job for job in self.drop() if job is not halt.job])

    def switch_off(self, row):
        """Runs end without a result, the contactors open, and every value that is not kept is gone."""
        warm = row["mode"] == "warm"
        rows, tags = self.memory() if warm else ({}, {})
        self.watch.off(row, self.drop(), {p["id"]: s.contactor_closed for p, s, _ in self.starters}, sum(map(count, rows.values())) + len(tags))
        self.asleep_since = self.now if self.asleep_since is None else self.asleep_since
        self.wake, self.mode, self.saved = self.now + row["off_ms"] * NS, row["mode"], None
        self.remember(rows, tags)
        for channel in self.channels:
            channel.until(ms(self.now), on=False)
            channel.forget()
            for tag in (channel.tag, channel.quality_tag):
                if tag is not None:
                    self.put(tag, T.copy(self.rows[tag]["value"]))
        self.watch.looked()
        for process, starter, held in self.starters:
            self.watch.moved(process["id"], starter.advance(False, **held)["after"])
            self.feedback(process, starter)

    def switch_on(self):
        self.clock -= self.now - self.asleep_since
        self.wake = self.asleep_since = None
        self.due = [self.now if task.period else None for task in self.tasks]
        for channel in self.channels:
            channel.until(ms(self.now), on=False)
            channel.switch_on(ms(self.now))
        self.watch.on()

    # time --------------------------------------------------------------------------------------
    def walk(self, until: int):
        """Runs to the time `until`. Releases, events and restarts count before it, the end of a task counts at it as well."""
        self.position, self.watched = 0, any(task.watchdog for task in self.tasks)
        for process, starter, _ in self.starters:  # how the motor starters stand when the CPU starts; this is no change, so it releases nothing
            for port, value in (("contactor_feedback", starter.contactor_closed), ("overload_ok", not starter.overload_tripped)):
                if process[port] is not None:
                    self.tags[process[port]] = value
                    self.watch.put(process[port], value)
        self.due = [0 if task.period else None for task in self.tasks]
        going = True
        while going:
            try:
                going = self.step(until)
            except Halt as halt:
                self.note_memory(halt)
                if halt.code == "RUN_LIMIT" or not self.restarts:
                    raise
                self.stop(halt)

    def step(self, until: int) -> bool:
        """To the next moment at which something happens. False when the time is over."""
        events, on = self.run["events"], self.wake is None
        times = [t for t in self.due if t is not None] if on else [self.wake]
        times += [events[self.position][0] * NS] if self.position < len(events) else []
        times += [self.restarts[0]["time_ms"] * NS] if self.restarts else []
        times += self.bounds[:1]
        at = min((t for t in times if t < until), default=until)
        if self.running and self.now + self.running.left <= at:
            at = self.now + self.running.left
        limit = self.expiry() if self.watched else None
        if limit and limit[0] < at:
            at = limit[0]
        if at > self.now:
            self.at_once = 0
            if self.running:
                job, spent = self.running, at - self.now
                job.left -= spent
                job.task.busy += spent
                if job.segments and job.segments[-1][1] == self.now:
                    job.segments[-1][1] = at
                else:
                    job.segments.append([self.now, at])
            self.now = at
            self.watch.time(at)
        if self.running and self.running.left == 0:
            self.finish(self.running)
        if self.now >= until:
            return False
        if self.watched and (limit := self.expiry()) and limit[0] <= self.now:  # a run that ends at this very moment was in time
            raise Halt(limit[2], "WATCHDOG")
        if self.restarts and self.restarts[0]["time_ms"] * NS <= self.now:
            self.switch_off(self.restarts.pop(0))
        while self.position < len(events) and events[self.position][0] * NS <= self.now:
            _, target, value = events[self.position]
            self.position += 1
            if target[0] == ".":
                process, port = target[1:].rsplit(".", 1)
                self.outside[process][port] = value
            else:
                if self.wake is not None and target in self.triggers and value is True and self.tags[target] is False:
                    self.watch.edge_while_off(target)
                if target not in self.held:
                    self.watch.outside(target, value)
                self.put(target, T.copy(value))
        if self.bounds and self.bounds[0] <= self.now:
            self.bounds.pop(0)
            self.hold()
        if self.wake is not None and self.wake <= self.now:
            self.switch_on()
        if self.wake is None:
            for k, task in enumerate(self.tasks):
                if self.due[k] is not None and self.due[k] <= self.now:
                    self.due[k] += task.period
                    self.release(task)
            self.dispatch()
        return True
