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
"""
from __future__ import annotations

from . import values as T
from .errors import PlcError
from .ir import Machine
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
        self.at_once, self.program_runs = 0, 0

    # tags --------------------------------------------------------------------------------------
    def put(self, tag, value):
        """A new value of a tag, seen by every task that starts from now on."""
        rising = tag in self.triggers and value is True and self.tags[tag] is False
        self.tags[tag] = value
        self.watch.put(tag, value)
        if rising:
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
        self.watch.start(job)
        job.reads = {tag: self.tags[tag] for tag in task.read}
        for program, machine, number in task.programs:
            image = {port: local.get(tag, self.tags[tag]) for port, tag in program["reads"]}
            try:
                scan = machine.scan(image, self.now // NS)  # timers read the clock at the start of the task, in whole milliseconds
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
                if other.start is not None and tag in other.reads and other.reads[tag] != value and (tag, task.id) not in other.told:  # once for each run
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

    # time --------------------------------------------------------------------------------------
    def walk(self, until: int):
        """Runs to the time `until`. Releases and events count before it, the end of a task counts at it as well."""
        events, position = self.run["events"], 0
        for process, starter, _ in self.starters:  # how the motor starters stand when the CPU starts; this is no change, so it releases nothing
            for port, value in (("contactor_feedback", starter.contactor_closed), ("overload_ok", not starter.overload_tripped)):
                if process[port] is not None:
                    self.tags[process[port]] = value
                    self.watch.put(process[port], value)
        due, watched = [0 if task.period else None for task in self.tasks], any(task.watchdog for task in self.tasks)
        while True:
            times = [t for t in due if t is not None] + ([events[position][0] * NS] if position < len(events) else [])
            at = min((t for t in times if t < until), default=until)
            if self.running and self.now + self.running.left <= at:
                at = self.now + self.running.left
            limit = self.expiry() if watched else None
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
                return
            if watched and (limit := self.expiry()) and limit[0] <= self.now:  # a run that ends at this very moment was in time
                raise Halt(limit[2], "WATCHDOG")
            while position < len(events) and events[position][0] * NS <= self.now:
                _, target, value = events[position]
                position += 1
                if target[0] == ".":
                    process, port = target[1:].rsplit(".", 1)
                    self.outside[process][port] = value
                else:
                    self.watch.outside(target, value)
                    self.put(target, T.copy(value))
            for k, task in enumerate(self.tasks):
                if due[k] is not None and due[k] <= self.now:
                    due[k] += task.period
                    self.release(task)
            self.dispatch()
