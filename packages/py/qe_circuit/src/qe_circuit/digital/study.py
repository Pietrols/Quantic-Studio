"""Runs of purely digital models, and what is told about the digital side of any run."""
from __future__ import annotations

import math
from pathlib import Path

from qe_circuit.base import show
from qe_circuit.errors import CircuitError
from qe_circuit.waveforms import WaveformWriter

from .library import Display
from .simulator import PS, Logic, Simulator, _short, picoseconds
from .values import NUMBER

SLICE = 4096          # events between two looks at the progress function
SHOWN = 200


def is_logic(part):
    return isinstance(part, Logic)


def build(ir, parts, on_change=None):
    """The simulator for the digital parts and nodes of a compiled model."""
    nodes = {n["id"]: [tuple(e) for e in n["terminals"]] for n in ir["nodes"] if n["kind"] == "digital"}
    return Simulator([p for p in parts if is_logic(p)], nodes, on_change)


def level_number(level):
    """For curves: 0, 1, and 0.5 for a level that is not known or that nobody drives."""
    return NUMBER.get(level, 0.5)


class Reader:
    """Values of recorded digital terminals and nodes."""

    def __init__(self, ir, sim):
        self.items = []
        for item in ir["record"]:
            if "probe" not in item:
                raise CircuitError("NOTHING_RECORDED", "A digital model records terminals of its parts", ir["model_id"], "record", "model")
            path, port = item["probe"]
            part = next((p for p in sim.parts if p.path == path), None)
            if port == "node" and path in sim.nodes:
                node = sim.nodes[path]
            elif part is not None and port in part.terminals:
                node = part.at.get(port)
            else:
                raise CircuitError("MISSING_LINK", f"There is no digital terminal {port!r} at {_short(path)!r} to read", path, port, "record")
            self.items.append((item["label"], f"{path}.{port}", node))
        self.watched = {id(n) for _, _, n in self.items if n is not None}

    def row(self):
        return [level_number(n.value) if n is not None else 0.5 for _, _, n in self.items]


def summary(sim):
    """(values, diagnostics) of the digital side."""
    levels = {_short(n.name): n.value for n in sim.nodes.values()}
    shown = {_short(p.path): [[t * PS, what] for t, what in p.history[-SHOWN:]] for p in sim.parts if isinstance(p, Display) and p.history}
    values = {"levels": dict(list(levels.items())[:SHOWN]), "displays": shown, "events": sim.count, "pulses_swallowed": sim.swallowed}
    groups = {}
    for r in sim.reports:
        groups.setdefault((r["code"], r["element"], r["field"]), []).append(r)
    notes = []
    for (code, element, field), found in groups.items():
        more = f" ({len(found)} times{' or more' if sim.missed else ''} in this run, first here)" if len(found) > 1 else ""
        notes.append({"code": code, "message": f"At t = {show(found[0]['t_ps'] * PS, 9)} s, {_short(element)}: {found[0]['message']}{more}", "severity": "warning",
                      "element_ref": {"element_type": "element", "element_id": element, "field": field}})
    return values, notes


def explain(sim):
    return [{"title": "levels at the end", "element": p.path, "equation": e, "substituted": s, "result": r} for p in sim.parts[:SHOWN] for e, s, r in [p.explain()]]


def span(solver):
    begin, end = solver.get("start_s", 0.0), solver["stop_s"]
    if begin != 0:
        raise CircuitError("START_TIME", "A digital run begins at 0", "solver", "start_s", "solver")
    if not math.isfinite(end) or end > 1e6:
        raise CircuitError("RUN_TOO_LONG", "A digital run may last at most 1e6 s", "solver", "stop_s", "solver")
    if end < PS:
        raise CircuitError("RUN_TOO_SHORT", "A digital run lasts at least 1 ps, its smallest unit of time", "solver", "stop_s", "solver")
    return picoseconds(end)


def transient(model, folder, ir, parts, *, progress=None, name="waveforms"):
    from qe_circuit.study import record_result
    folder = Path(folder)
    stop = span(ir["solver"])
    moved = []
    sim = build(ir, parts, lambda t, node: moved.append(node))
    reader = Reader(ir, sim)
    if not reader.items:
        raise CircuitError("NOTHING_RECORDED", "The model records nothing. Name the terminals to record.", ir["model_id"], "record", "model")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        writer = WaveformWriter(folder / name, [{"label": a, "source": b, "unit": "1"} for a, b, _ in reader.items])
    except FileExistsError as exc:                   # the same answer as the signal and circuit studies give
        raise CircuitError("RESULT_EXISTS", f"{exc.filename} already holds a run; choose another folder or name", "study", "folder", "study") from None
    status, notes, rounds = "failed", [], 0
    started = False
    try:
        sim.start()
        started = True
        before = reader.row()
        writer.append(0.0, before)
        status = "complete"
        while (time := sim.next_time()) is not None and time <= stop:
            rounds += 1
            if progress and rounds % SLICE == 0 and progress(time / stop) is False:
                status = "partial"
                notes.append({"code": "RUN_STOPPED", "message": f"The run stopped at t = {time * PS:.9g} s of {stop * PS:.9g} s", "severity": "warning", "element_ref": None})
                break
            moved.clear()
            sim.run(time)
            if any(id(n) in reader.watched for n in moved):
                row = reader.row()
                if row != before:
                    writer.append(time * PS, before)
                    writer.append(time * PS, row)
                    before = row
        if status == "complete":
            sim.finish(stop)
            writer.append(stop * PS, before)
        else:
            sim.finish(sim.now)
    except CircuitError as exc:
        notes.append(exc.diagnostic())
        status = "failed"
    finally:
        writer.close(status)
    if not started:                                   # parts that never began have nothing to tell
        return record_result(model, "transient", status, notes, ir=ir, solver={"method": "events", "events": 0}, reached=0.0, waveforms=name)
    values, found = summary(sim)
    return record_result(model, "transient", status, notes + found, ir=ir, values={"logic": values}, solver={"method": "events", "events": sim.count}, working=explain(sim), reached=sim.now * PS, waveforms=name,
                         fidelity=sorted({p.fidelity for p in sim.parts if p.fidelity} | {"digital parts: levels with strengths, delays as given and 0 otherwise"}))
