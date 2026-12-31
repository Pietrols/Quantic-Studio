"""Transient study: model in, result with waveforms and working out."""
from __future__ import annotations

import re
from importlib.metadata import version
from pathlib import Path

import numpy as np
from qe_core.provenance import provenance

from .base import show
from .compile import ModelFault, compile_model, make_part
from .engine import Engine, Run
from .errors import CircuitError
from .waveforms import WaveformWriter

NAME = "qe_circuit"
_IDENTITY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .-]{0,119}")       # the form that the contract asks of a name


def record_result(model, study, status, diagnostics, *, ir=None, working=(), solver=None, reached=None, waveforms=None, values=None, fidelity=()):
    """A result in the CC-24 form. The model may be the damaged one that was refused, so nothing about its form is taken for granted."""
    model = model if isinstance(model, dict) else {}
    asked = model.get("solver")
    name, method = model.get("model_id"), asked.get("method") if isinstance(asked, dict) else None
    out = {"schema_version": "1.0.0", "model_id": name if isinstance(name, str) and _IDENTITY.fullmatch(name) else "unnamed", "study": study, "status": status, "fidelity": list(fidelity),
           "solver": {"method": method if isinstance(method, str) and method else "none", **(solver or {})}, "waveforms": waveforms,
           "diagnostics": [d.to_dict() if hasattr(d, "to_dict") else d for d in diagnostics], "working": list(working),
           "provenance": provenance(NAME, version("qe-circuit"), ir["model_sha256"] if ir else "not computed")}
    if reached is not None:
        out["reached_s"] = float(reached)
    if values is not None:
        out["values"] = values
    return out


def failed(model, study, exc, **extra):
    found = exc.diagnostics if isinstance(exc, ModelFault) else [exc.diagnostic()]
    return record_result(model, study, "failed", found, **extra)


def columns(ir):
    """Labels, sources and units of the recorded values: a wide signal has one column per element."""
    out = []
    for item in ir["record"]:
        signal = ir["signals"][item["signal"]]
        source = f"{signal['path']}.{signal['port']}"
        for k in range(signal["width"]):
            tail = "" if signal["width"] == 1 else f"[{k + 1}]"
            out.append({"label": item["label"] + tail, "source": source + tail, "unit": item["unit"]})
    return out


def transient(model, folder, *, progress=None, working_at=(), name="waveforms", start="auto"):
    """Runs a model and writes `<name>.bin` and `<name>.json` into `folder`. Returns the result.

    `start` counts for models with a circuit: from its point of rest, or from the `given` start values of its parts.
    """
    try:
        ir = compile_model(model)
        if ir["parts"]:
            from .digital import study as digital
            parts = [make_part(item) for item in ir["parts"]]
            if not ir["blocks"] and all(digital.is_logic(p) for p in parts):
                return digital.transient(model, folder, ir, parts, progress=progress, name=name)
            from .circuit.studies import transient as circuit_transient
            return circuit_transient(model, folder, progress=progress, name=name, start=start)
        engine = Engine(ir)
        labels = columns(ir)
        if not labels:
            raise CircuitError("NOTHING_RECORDED", "The model has no scope and no list of signals to record", ir["model_id"], "record", "model")
    except CircuitError as exc:
        return failed(model, "transient", exc)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    slots = [item["signal"] for item in ir["record"]]
    wanted, working = sorted(working_at), []

    def emit(t, y):
        writer.append(t, [v for i in slots for v in (y[i].tolist() if isinstance(y[i], np.ndarray) else (y[i],))])

    diagnostics, status, run = [], "failed", None
    try:
        writer = WaveformWriter(folder / name, labels)
    except FileExistsError as exc:
        return failed(model, "transient", CircuitError("RESULT_EXISTS", f"{exc.filename} already holds a run; choose another folder or name", "study", "folder", "study"))
    try:
        run = Run(engine, ir["solver"], emit, progress)
        status, state = run.run()
        if status == "partial":
            diagnostics.append({"code": "RUN_STOPPED", "message": f"The run stopped at t = {state.t:.9g} s of {run.stop:.9g} s", "severity": "warning", "element_ref": None})
        working = explain_instant(engine, state)
        for t in wanted:
            working += explain_at(ir, t)
    except CircuitError as exc:
        diagnostics.append(exc.diagnostic())
        status = "failed"
    finally:
        writer.close(status)
    reached = run.state.t if run and hasattr(run, "state") else None
    solver = {} if run is None else {"steps": run.steps, "rejected_steps": run.rejected, "events": run.events, "evaluations": engine.evaluations,
                                     "relative_tolerance": run.rtol if run.adaptive else None, "absolute_tolerance": run.atol if run.adaptive else None,
                                     "step_s": None if run.adaptive else run.h}
    fidelity = sorted({b.fidelity for b in engine.blocks if b.fidelity})
    return record_result(model, "transient", status, diagnostics, ir=ir, working=working, solver=solver, reached=reached, waveforms=name, fidelity=fidelity)


def explain_instant(engine, state):
    """Working of every block at one accepted instant (D11)."""
    y = engine.signals(state)
    values, out = state.x.tolist(), []
    for item in engine.ir["schedule"]:
        members = [item] if item >= 0 else engine.loops[-1 - item]["blocks"]
        for i in members:
            b = engine.blocks[i]
            if not b.outs:
                continue
            u, own = [y[k] for k in b.ins], [y[k] for k in b.outs]
            equation, substituted, result = b.explain(state.t, values[b.xs:b.xe], state.d[i], u, own)
            if b.sampled:
                result = f"held since the last sample: {show(own[0])}"
            out.append({"title": f"t = {show(state.t, 9)} s", "element": b.path, "equation": equation, "substituted": substituted, "result": result})
        if item < 0:
            loop = engine.loops[-1 - item]
            names = [f"{engine.ir['signals'][s]['path']}.{engine.ir['signals'][s]['port']}" for s in loop["unknowns"]]
            out.append({"title": f"t = {show(state.t, 9)} s", "element": engine.blocks[loop["blocks"][0]].path, "equation": "algebraic loop: g(z) - z = 0",
                        "substituted": ", ".join(names), "result": f"z = {show([y[s] for s in loop['unknowns']])}"})
    return out


def explain_at(ir, t):
    """The same at another instant: the model runs again up to there, so the state is the exact one of that time."""
    solver = {**ir["solver"], "stop_s": t}
    if t <= solver.get("start_s", 0.0) or t > ir["solver"]["stop_s"]:
        return []
    engine = Engine(ir)
    _, state = Run(engine, solver, lambda *_: None).run()
    return explain_instant(engine, state)


def first_step(ir):
    """The slopes of the first step of a method with a fixed step, by hand to follow: k1 to k4 of rk4 (D11)."""
    from .ode import METHODS
    engine = Engine(ir)
    state = engine.settle(engine.initial(float(ir["solver"].get("start_s", 0.0))), frozenset(b.index for b in engine.sampled))[0]
    if not engine.size or "step_s" not in ir["solver"]:
        return []
    seen, base = [], engine.derivative(state)

    def f(t, x):
        out = base(t, x)
        seen.append((t, x.copy(), out))
        return out
    k1 = f(state.t, state.x)
    x, _ = METHODS[ir["solver"]["method"]](f, state.t, state.x, k1, ir["solver"]["step_s"])
    rows = [{"title": "first step", "equation": f"k{n} = f(t, x)", "substituted": f"t = {show(t)}, x = {show(v.tolist())}", "result": f"k{n} = {show(k.tolist(), 9)}"}
            for n, (t, v, k) in enumerate(seen, 1)]
    rule = {"euler": "x1 = x0 + h k1", "heun": "x1 = x0 + h (k1 + k2) / 2", "rk4": "x1 = x0 + h (k1 + 2 k2 + 2 k3 + k4) / 6"}.get(ir["solver"]["method"])
    return [*rows, {"title": "first step", "equation": rule, "substituted": f"h = {show(ir['solver']['step_s'])}, x0 = {show(state.x.tolist())}", "result": f"x1 = {show(x.tolist(), 9)}"}] if rule else []
