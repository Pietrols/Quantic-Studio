"""Controller runtime for one task: several programs in a fixed order over shared tags (docs/specs/controller-runtime.md).

One cycle k at t = k T:
1. sample    values from outside go into the tags: what a user or a test sets, what the channels give, and what the processes report;
2. execute   each program in its order: copy its inputs from the tags, run once, copy its outputs to the tags;
3. commit    after the last program the tags are what the outside sees, from t + T on;
4. process   the motor starters move with the committed coils; the programs see it in the next cycle.

A fault in step 2 stops the controller. The tags go back to the last commit, so nothing of the broken cycle reaches the outside.
"""
from __future__ import annotations

from qe_core.studies import canonical_input_hash

from . import values as T
from .channels import Input
from .errors import PlcError
from .ir import Machine
from .ir.machine import DamagedState
from .process import MotorStarter

CHECKPOINT = "1.0.0"
PORTS = ("overload_event", "overload_reset")


class Stopped(Exception):
    """A program stopped the controller. It carries what the report of the broken cycle needs."""

    def __init__(self, fault: PlcError, number: int, report: dict):
        super().__init__(str(fault))
        self.fault, self.number, self.report = fault, number, report


class Controller:
    """`run` is the prepared run of qe_plc.controller: documents, programs with their links, tags and processes."""

    def __init__(self, run: dict, probe=None):
        self.run, self.period_ms, self.cycles, self.broken = run, run["period_ms"], 0, False
        self._identity = None
        self.tags = {tag["id"]: T.copy(tag["value"]) for tag in run["tags"]}
        self.types = {tag["id"]: (tag["type"], run["documents"][tag["document"]]["types"]) for tag in run["tags"]}
        self.programs = [(p, Machine(run["documents"][p["document"]], self.period_ms, probe)) for p in run["programs"]]
        self.starters = [(p, MotorStarter(**p["initial"]), dict.fromkeys(PORTS, False)) for p in run["processes"]]
        self.outside = {p["id"]: held for p, _, held in self.starters}

        self.channels = [Input(row) for row in run.get("channels", ()) if row["direction"] == "input"]

    @property
    def time_ms(self):
        return self.cycles * self.period_ms

    def record(self, on: bool):
        """Whether the next cycle keeps every statement, or only the last ones for a fault."""
        for _, machine in self.programs:
            machine.recording = on

    def cycle(self, changes=(), forced=None) -> dict:
        """One cycle. `changes` are the values from outside that are due, as (tag, value) or ((process, port), value), in their order.
        `forced` holds tags at a value: it is written after the inputs were read and again after the last program."""
        if self.broken:
            raise RuntimeError("The controller stopped with a fault; start a new one or resume from a checkpoint")
        before, tags, trace = {}, self.tags, {"scan": self.cycles, "time_ms": self.time_ms, "programs": [], "processes": {}}

        def write(tag, value):
            before.setdefault(tag, tags[tag])
            tags[tag] = value
        for target, value in changes:
            if isinstance(target, tuple):
                self.outside[target[0]][target[1]] = value
            else:
                write(target, T.copy(value))
        for channel in self.channels:
            channel.until(self.time_ms)
            value = channel.look(self.time_ms)
            for tag, now in ((channel.tag, value), (channel.quality_tag, channel.good)):
                if tag is not None and now is not None and (type(tags[tag]) is not type(now) or tags[tag] != now):
                    write(tag, now)
        for process, starter, _ in self.starters:
            for port, value in (("contactor_feedback", starter.contactor_closed), ("overload_ok", not starter.overload_tripped)):
                if process[port] is not None:
                    write(process[port], value)
        if forced:
            trace["wanted"] = {tag: tags[tag] for tag in forced}  # what there is without the override; for a tag that only the outside gives the caller knows it
            for tag, value in forced.items():
                write(tag, T.copy(value))
        trace["sampled"] = {tag: T.copy(tags[tag]) for tag in before}
        for number, (program, machine) in enumerate(self.programs):
            image = {port: tags[tag] for port, tag in program["reads"]}
            try:
                scan = machine.scan(image)
            except PlcError as fault:
                self.broken = True
                values = {port.name: T.copy(machine.frame.values[key]) for key, port in machine.inputs.items()}
                tags.update(before)
                raise Stopped(fault, number, {"scan": self.cycles, "time_ms": self.time_ms, "inputs": values, "steps": list(machine.tail),
                                              "steps_before": len(machine.steps) + machine.omitted - len(machine.tail)}) from None
            for port, tag in program["writes"]:
                write(tag, T.copy(scan["outputs"][port]))
            trace["programs"].append({"instance": program["id"], "executed": machine.executed} | {k: v for k, v in scan.items() if k not in ("scan", "time_ms")})
        if forced:
            given = {tag for program, _ in self.programs for _, tag in program["writes"]}
            trace["wanted"] |= {tag: tags[tag] for tag in forced if tag in given}
            for tag, value in forced.items():
                write(tag, T.copy(value))
        for process, starter, held in self.starters:
            trace["processes"][process["id"]] = starter.advance(tags[process["coil"]], **held)
        self.cycles += 1
        return trace

    # checkpoints -------------------------------------------------------------------------------
    def identity(self) -> str:
        """What a checkpoint belongs to: programs, order, links, tags, processes and period. The events and the length of a run may differ."""
        if self._identity is None:
            parts = {k: self.run[k] for k in ("period_ms", "documents", "programs", "tags", "processes")}
            if "channels" in self.run:
                parts["channels"] = [{k: v for k, v in row.items() if k != "events"} for row in self.run["channels"]]
            self._identity = canonical_input_hash(parts)
        return self._identity

    def checkpoint(self) -> dict:
        """The complete state between two cycles as JSON. `resume` goes on from it with the same results."""
        if self.broken:
            raise RuntimeError("A controller that stopped inside a cycle has no complete state")
        return {"checkpoint_version": CHECKPOINT, "identity": self.identity(), "cycles": self.cycles, "tags": T.copy(self.tags),
                "programs": [machine.state() for _, machine in self.programs],
                "processes": [{"state": starter.state(), "held": dict(held)} for _, starter, held in self.starters],
                **({"channels": [channel.state() for channel in self.channels]} if self.channels else {})}

    @classmethod
    def resume(cls, run: dict, state, probe=None) -> Controller:
        """A controller that goes on where the checkpoint was made. DamagedState names what does not fit."""
        new = cls(run, probe)
        if not isinstance(state, dict) or set(state) != {"checkpoint_version", "identity", "cycles", "tags", "programs", "processes"} | ({"channels"} if new.channels else set()):
            raise DamagedState("This is not a checkpoint")
        if state["checkpoint_version"] != CHECKPOINT:
            raise DamagedState(f"Checkpoint version {str(state['checkpoint_version'])[:40]} is not supported; supported: {CHECKPOINT}")
        if state["identity"] != new.identity():
            raise DamagedState("The checkpoint belongs to another controller, or the controller changed since")
        for part, size in (("programs", len(new.programs)), ("processes", len(new.starters)), *([("channels", len(new.channels))] if new.channels else [])):
            if not isinstance(state[part], list) or len(state[part]) != size:
                raise DamagedState(f"The checkpoint does not hold {size} {part}")
        if type(state["cycles"]) is not int or state["cycles"] < 0:
            raise DamagedState("cycles is not a number of cycles")
        if not isinstance(state["tags"], dict) or set(state["tags"]) != set(new.tags):
            raise DamagedState("The checkpoint does not hold the tags of this controller")
        for tag, value in state["tags"].items():
            kind, types = new.types[tag]
            if not T.held(value, kind, types):
                raise DamagedState(f"Tag {tag} has a value outside {T.text(kind)}")
            new.tags[tag] = T.copy(value)
        for (program, machine), saved in zip(new.programs, state["programs"]):
            machine.load(saved, program["id"])
            if machine.scan_count != state["cycles"]:
                raise DamagedState(f"{program['id']} stands at another cycle than the controller")
        for (process, starter, held), saved in zip(new.starters, state["processes"]):
            if not isinstance(saved, dict) or set(saved) != {"state", "held"} or any(
                    not isinstance(saved[part], dict) or set(saved[part]) != set(now) or not all(isinstance(v, bool) for v in saved[part].values())
                    for part, now in (("state", starter.state()), ("held", held))):
                raise DamagedState(f"Process {process['id']} has a wrong state")
            for name, value in saved["state"].items():
                setattr(starter, name, value)
            held.update(saved["held"])
        for channel, saved in zip(new.channels, state.get("channels", ())):
            channel.load(saved)
        new.cycles = state["cycles"]
        return new
