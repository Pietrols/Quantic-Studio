"""Operating point and linear model of a drawn model (WP-6.18).

    x' = f(x, u),  y = g(x, u)   -->   A = df/dx, B = df/du, C = dg/dx, D = dg/du   at the operating point

A model input is a small amount added to a line. An output is a line. With `open_at` a line is cut there: it keeps its value, so the
loop is open, and an output on the same line is read just before the cut: the result is the loop itself.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from qe_circuit.compile import compile_model
from qe_circuit.engine import Engine
from qe_circuit.errors import CircuitError

from .linear import LTI


@dataclass
class OperatingPoint:
    state: object
    signals: list
    residual: float
    iterations: int


@dataclass
class Linearised:
    system: LTI
    point: OperatingPoint
    states: list
    notes: list = field(default_factory=list)


class _Probe:
    """An engine whose lines can be nudged or cut."""

    def __init__(self, model, inputs=(), cuts=()):
        self.ir = compile_model(model)
        engine = Engine(self.ir)
        self.offset, self.cut, self.raw = {}, {}, {}     # raw: what arrives at a cut
        self.index = {(s["path"], s["port"]): i for i, s in enumerate(self.ir["signals"])}
        self.inputs, self.cuts = [self.line(e) for e in inputs], [self.line(e) for e in cuts]
        for i in {*self.inputs, *self.cuts}:
            if self.ir["signals"][i]["width"] != 1:
                raise CircuitError("SIGNAL_WIDTH", "A linear model starts and ends at lines with one value", self.ir["signals"][i]["path"], "outputs")
        for b in engine.blocks:
            if set(b.outs) & {*self.inputs, *self.cuts}:
                b.out = self._patched(b.out, b.outs)
        self.engine = Engine(self.ir, engine.blocks)     # looks the patched functions up again

    def line(self, end):
        path, _, port = end.partition(".") if isinstance(end, str) else (end[0], "", end[1])
        root = self.ir["schedule"] and self.ir["blocks"][0]["path"].split("/")[0]
        for candidate in ((path, port or "out"), (f"{root}/{path}", port or "out")):
            if candidate in self.index:
                return self.index[candidate]
        raise CircuitError("MISSING_LINK", f"No line starts at {end!r}", path, port or "out", "linearise")

    def _patched(self, out, outs):
        def run(t, x, d, u):
            values = list(out(t, x, d, u))
            for k, i in enumerate(outs):
                if i in self.cut:
                    self.raw[i] = values[k]
                    values[k] = self.cut[i]
                values[k] = values[k] + self.offset.get(i, 0.0)
            return tuple(values)
        return run


def operating_point(model, *, time=None, _probe=None):
    """A state in which nothing moves, by Newton from the initial state or from the state at `time`.

    Sampled blocks keep the value of their first sample. Raises NO_OPERATING_POINT when the slopes cannot all be zero.
    """
    probe = _probe or _Probe(model)
    e = probe.engine
    start = float(probe.ir["solver"].get("start_s", 0.0))
    if time is not None and time > start:
        from qe_circuit.engine import Run
        _, s = Run(e, {**probe.ir["solver"], "stop_s": time}, lambda *_: None).run()
    else:
        s, _ = e.settle(e.initial(start), frozenset(b.index for b in e.sampled))
    if time is not None or not e.size:
        y = e.signals(s)
        return OperatingPoint(s, y, float(np.abs(e.derivative(s)(s.t, s.x)).max(initial=0)), 0)
    from dataclasses import replace
    for turn in range(100):
        f = e.derivative(s)
        r = f(s.t, s.x)
        scale = 1 + np.abs(s.x).max()
        if np.abs(r).max() <= 1e-10 * scale:
            settled, y = e.settle(s, frozenset())
            if np.abs(e.derivative(settled)(settled.t, settled.x)).max() <= 1e-9 * scale:
                return OperatingPoint(settled, y, float(np.abs(r).max()), turn)
            s = settled
            continue
        jac = _jacobian(lambda x, f=f, s=s: f(s.t, x), s.x)
        change = np.linalg.lstsq(jac, -r, rcond=1e-12)[0]
        factor = 1.0
        while factor > 1e-6:
            trial, _ = e.settle(replace(s, x=s.x + factor * change), frozenset())
            new = e.derivative(trial)(trial.t, trial.x)
            if np.abs(new).max() < np.abs(r).max() * (1 - 1e-4 * factor) or np.abs(new).max() <= 1e-10 * scale:
                break
            factor /= 2
        else:
            break
        s = trial
    worst = int(np.argmax(np.abs(r)))
    block = next(b for b in e.dynamic if b.xs <= worst < b.xe)
    raise CircuitError("NO_OPERATING_POINT", f"No state was found in which nothing moves: {block.path} still changes by {r[worst]:.3g} per second. An integrator with a "
                       "constant input has none; linearise at a time instead.", block.path, "initial")


def _jacobian(f, x):
    """Central differences: exact for a linear model up to rounding, and of second order otherwise."""
    columns = []
    for j in range(x.size):
        h = 6e-6 * max(1.0, abs(x[j]))
        up, down = x.copy(), x.copy()
        up[j] += h
        down[j] -= h
        columns.append((np.atleast_1d(f(up)) - np.atleast_1d(f(down))) / (up[j] - down[j]))
    return np.array(columns).T if columns else np.zeros((len(np.atleast_1d(f(x))), 0))


def linearise(model, inputs, outputs, *, open_at=(), time=None):
    """Linear model between lines of a drawn model, named by the block and port they start at, such as 'controller' or 'plant.speed'."""
    inputs, outputs, open_at = ([v] if isinstance(v, str) else list(v) for v in (inputs, outputs, open_at))
    probe = _Probe(model, inputs, open_at)
    point = operating_point(model, time=time, _probe=probe)
    e, s = probe.engine, point.state
    ends = [probe.line(o) for o in outputs]
    notes = []
    for b in e.blocks:
        if b.sampled:
            raise CircuitError("NOT_LINEARISED", f"{b.type} is sampled: between its samples it does not react at all. Replace it by its continuous form for a linear model, "
                               "or design in discrete time with c2d.", b.path, "type")
        if b.type == "transport_delay":
            raise CircuitError("NOT_LINEARISED", "A dead time has no finite number of states. Take it out of the drawing and add it to the linear model, which keeps it exact.", b.path, "type")
        if b.sync is not None and b.type not in ("step", "ramp", "pulse", "time_table"):
            notes.append(f"{b.path} ({b.type}) is taken in its present mode; the linear model does not see it switch")
        elif b.crossings is not None:
            notes.append(f"{b.path} ({b.type}) has corners; the linear model holds up to the nearest one")
    for i in probe.cuts:
        probe.cut[i] = float(point.signals[i])
    n, m = e.size, len(inputs)
    f = e.derivative(s)

    def outputs_at(x):
        y = e.signals(s, s.t, x)
        return np.concatenate([np.atleast_1d(np.asarray(probe.raw[i] if i in probe.cut else y[i], dtype=float)) for i in ends])

    def nudged(function):
        def run(v):
            for i, value in zip(probe.inputs, v, strict=True):
                probe.offset[i] = float(value)
            try:
                return function(s.x)
            finally:
                probe.offset.clear()
        return run
    a = _jacobian(lambda x: f(s.t, x), s.x) if n else np.zeros((0, 0))
    b = _jacobian(nudged(lambda x: f(s.t, x)), np.zeros(m)) if n else np.zeros((0, m))
    c = _jacobian(outputs_at, s.x) if n else np.zeros((len(outputs_at(s.x)), 0))
    d = _jacobian(nudged(outputs_at), np.zeros(m))
    clean = [np.where(np.abs(v) < 1e-10 * max(1.0, np.abs(v).max(initial=0)), 0.0, v) for v in (a.reshape(n, n), b.reshape(n, m), c.reshape(-1, n) if n else c, d.reshape(-1, m))]
    names = [f"{b.path}.x{k + 1}" if b.xe - b.xs > 1 else f"{b.path}.x" for b in e.dynamic for k in range(b.xe - b.xs)]
    return Linearised(LTI(*clean), point, names, notes)
