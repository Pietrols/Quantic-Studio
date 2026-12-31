"""Runs a compiled signal model.

Trial and commit. `State` holds everything that a step can change. A step is computed from a state and gives another state; the
run keeps the new one only when the error is small enough and no event lies inside the step. So a rejected step leaves no trace.

At one instant (docs/specs/circuit/simulation-semantics.md):
  1. values just before: everything as the step left it;
  2. sampled blocks that are due compute their outputs from the inputs of this instant;
  3. modes and resets change together, and everything is computed again until nothing changes;
  4. values just after are recorded;
  5. the due sampled blocks store their new state, all from the values of point 4.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np

from .compile import build
from .errors import CircuitError
from .ode import ERROR_ORDER, METHODS

SETTLE_LIMIT = 100
EVENT_LIMIT = 30            # events inside a window of 1e-9 of the run: the model switches without end


@dataclass(frozen=True)
class State:
    t: float
    x: np.ndarray
    d: tuple            # stored state of each block
    held: tuple         # outputs of each sampled block since its last sample
    guess: tuple        # last solution of each algebraic loop


class Engine:
    def __init__(self, ir, blocks=None):
        self.ir = ir
        self.blocks = blocks or build(ir)
        self.count = len(ir["signals"])
        at = 0
        for i, b in enumerate(self.blocks):
            b.index, b.xs, b.xe = i, at, at + len(b.x0)
            at = b.xe
        self.size = at
        self.loops = ir["loops"]
        self.dynamic = [b for b in self.blocks if b.xe > b.xs]
        self.sampled = [b for b in self.blocks if b.rate]
        self.syncing = [b for b in self.blocks if b.sync is not None]
        self.crossing = [b for b in self.blocks if b.crossings is not None]
        self.breaking = [b for b in self.blocks if b.next_break is not None]
        self.rates = sorted({b.rate for b in self.sampled})
        self.due = {r: frozenset(b.index for b in self.sampled if b.rate == r) for r in self.rates}
        self.evaluations, self.checked = 0, set()
        self.given = [i for p in ir["parts"] for i in p["outputs"]]      # signals that a circuit computes
        self.reading = [0.0] * len(self.given)
        # What the inner loop needs, looked up once: this loop runs millions of times.
        by_path = {b.path: b for b in self.blocks}
        for b in self.blocks:
            b.guards = tuple(by_path[g] for g in b.guard_paths)
        self.guarded = [b for b in self.blocks if b.guards]
        self.on_trigger = frozenset(b.index for b in self.blocks if b.sampled and not b.rate)
        self.triggers = [b for b in self.blocks if b.type == "trigger"]
        self.tracking = [b for b in self.blocks if b.track is not None]
        self.longest_step = min((b.longest_step for b in self.blocks if b.longest_step), default=math.inf)
        self.plan = [(item, *((b.out, b.xs, b.xe, b.ins, b.outs, b.outs[0] if len(b.outs) == 1 else None, b.sampled)
                              if item >= 0 and (b := self.blocks[item]) is not None else (None,) * 7)) for item in ir["schedule"]]
        self.slopes = [(b.der, b.xs, b.xe, b.index, b.ins) for b in self.dynamic]

    # ---- values of all signals -------------------------------------------------------------------------------------------

    def initial(self, t):
        x = np.array([v for b in self.blocks for v in b.x0], dtype=float)
        held = tuple(tuple(0.0 if self.ir["signals"][i]["width"] == 1 else np.zeros(self.ir["signals"][i]["width"]) for i in b.outs)
                     if b.sampled or b.guards else None for b in self.blocks)
        guess = tuple(np.zeros(sum(self.ir["signals"][s]["width"] for s in loop["unknowns"])) for loop in self.loops)
        return State(t, x, tuple(b.d0 for b in self.blocks), held, guess)

    @staticmethod
    def runs(b, d):
        """Whether every condition around a block holds: each enable is on, each trigger fires at this instant."""
        return all(d[g.index][1] for g in b.guards)

    def _run_block(self, b, t, x, s, active, y):
        if (b.sampled and b.index not in active) or (b.guards and not self.runs(b, s.d)):
            values = s.held[b.index]
        else:
            values = b.out(t, x[b.xs:b.xe], s.d[b.index], [y[i] for i in b.ins])
        for i, v in zip(b.outs, values, strict=True):
            y[i] = v

    def signals(self, s, t=None, x=None, active=frozenset(), guesses=None):
        """All signals for a state, or for a trial point (t, x) that keeps the stored states of `s`."""
        t = s.t if t is None else t
        x = (s.x if x is None else x).tolist()
        y = [None] * self.count
        for i, v in zip(self.given, self.reading, strict=True):
            y[i] = v
        self.evaluations += 1
        d, held = s.d, s.held
        resting = frozenset(b.index for b in self.guarded if not self.runs(b, d)) if self.guarded else frozenset()
        for item, out, xs, xe, ins, outs, single, sampled in self.plan:
            if item >= 0:
                if (sampled and item not in active) or item in resting:
                    values = held[item]
                else:
                    values = out(t, x[xs:xe], d[item], [y[i] for i in ins])
                if single is not None:
                    y[single] = values[0]
                else:
                    for i, v in zip(outs, values, strict=True):
                        y[i] = v
            else:
                solution = self._loop(-1 - item, t, x, s, active, y)
                if guesses is not None:
                    guesses[-1 - item] = solution
        return y

    def _loop(self, number, t, x, s, active, y):
        """Newton on the signals that a loop uses before it computes them: find z with g(z) = z."""
        loop = self.loops[number]
        blocks, unknowns = [self.blocks[i] for i in loop["blocks"]], loop["unknowns"]
        widths = [self.ir["signals"][u]["width"] for u in unknowns]

        def g(z):
            at = 0
            for u, w in zip(unknowns, widths, strict=True):
                y[u] = float(z[at]) if w == 1 else z[at:at + w].copy()
                at += w
            for b in blocks:
                self._run_block(b, t, x, s, active, y)
            return np.concatenate([np.atleast_1d(np.asarray(y[u], dtype=float)) for u in unknowns])

        def slopes(z, r):
            jac = np.empty((z.size, z.size))
            for k in range(z.size):
                step = 1e-7 * max(1.0, abs(z[k]))
                moved = z.copy()
                moved[k] += step
                jac[:, k] = (g(moved) - moved - r) / step
            return jac, np.maximum(np.abs(jac).max(axis=1, keepdims=True), 1e-300)

        def free(z, r, jac, scale):
            """A direction in which the remaining error does not change at all, near or far: only then is a count of solutions known.

            A singular slope alone proves nothing: y = y - y^3 has slope 0 at its only solution.
            """
            _, sv, vt = np.linalg.svd(jac / scale)
            for n in vt[sv <= 1e-6 * max(sv[0], 1.0) if np.abs(jac).max() > 1e-6 else slice(None)]:
                if all(np.abs(g(z + far * n) - (z + far * n) - r).max() <= 1e-7 * (1 + far * far) ** 0.5 for far in (1.0, -1.0, 0.37, 10.0, -7.3)):
                    return True
            return False

        z = s.guess[number]
        r = g(z) - z
        for _ in range(60):
            tolerance = 1e-12 * (1 + np.abs(z).max())
            if np.abs(r).max() <= tolerance:
                if number not in self.checked:      # once: a guess that fits may be one of many
                    self.checked.add(number)
                    jac, scale = slopes(z, r)
                    many = (np.abs(jac).max() <= 1e-6 or np.linalg.svd(jac / scale, compute_uv=False)[-1] <= 1e-6) and free(z, r, jac, scale)
                    g(z)
                    if many:
                        self._loop_fault(loop, "ALGEBRAIC_LOOP_MANY", "has infinitely many solutions", t)
                return z
            jac, scale = slopes(z, r)
            u, sv, vt = np.linalg.svd(jac / scale)
            rank = int((sv > 1e-6 * max(sv[0], 1e-300)).sum()) if np.abs(jac).max() > 1e-6 else 0
            if rank < z.size and free(z, r, jac, scale):
                target = (-r[:, None] / scale)[:, 0]
                left = target - u[:, :rank] @ (u[:, :rank].T @ target)
                many = np.abs(left).max() <= 1e-6 * max(1.0, np.abs(target).max())
                self._loop_fault(loop, "ALGEBRAIC_LOOP_MANY" if many else "ALGEBRAIC_LOOP_NONE",
                                 "has infinitely many solutions" if many else "has no solution", t)
            # Where the slope vanishes without a free direction, a small push leaves the flat spot.
            change = np.linalg.solve(jac, -r) if rank == z.size else np.linalg.lstsq(jac, -r, rcond=1e-6)[0] + 1e-3 * (1 + np.abs(z))
            size, factor = np.abs(r).max(), 1.0
            for _ in range(30):
                candidate = z + factor * change
                new = g(candidate) - candidate
                if np.abs(new).max() < size or np.abs(new).max() <= tolerance:
                    break
                factor /= 2
            else:
                if size <= 1e-9 * (1 + np.abs(z).max()):    # rounding is all that is left
                    g(z)
                    return z
                break
            z, r = candidate, new
        self._loop_fault(loop, "ALGEBRAIC_LOOP_FAILED", f"was not solved: remaining error {np.abs(r).max():.3g}", t)

    def _loop_fault(self, loop, code, text, t):
        names = [self.blocks[i].path for i in loop["blocks"]]
        raise CircuitError(code, f"The algebraic loop through {', '.join(names)} {text} at t = {t:.9g} s. Every block in it passes its input on "
                           "at once; a block with a state or a delay in the loop would break it.", names[0], "inputs")

    def derivative(self, s):
        resting = frozenset(b.index for b in self.guarded if not self.runs(b, s.d))

        def f(t, x):
            y = self.signals(s, t, x)
            values = x.tolist()
            out, d = [], s.d
            for der, xs, xe, index, ins in self.slopes:
                if index in resting:
                    out += [0.0] * (xe - xs)
                    continue
                out += der(t, values[xs:xe], d[index], [y[i] for i in ins])
            return np.array(out)
        return f

    # ---- one instant -----------------------------------------------------------------------------------------------------

    def settle(self, s, active):
        """Points 2 and 3: a state whose modes agree with its signals. Returns (state, signals)."""
        timed = active
        for turn in range(SETTLE_LIMIT):
            guesses = list(s.guess)
            if self.on_trigger:
                active = timed | self.on_trigger
            y = self.signals(s, active=active, guesses=guesses)
            x, d, changed = None, None, []
            values = s.x.tolist()
            for b in self.syncing:
                if b.guards and not self.runs(b, s.d):
                    continue
                new = b.sync(s.t, values[b.xs:b.xe], s.d[b.index], [y[i] for i in b.ins])
                if new is not None:
                    if x is None:
                        x, d = s.x.copy(), list(s.d)
                    was = s.d[b.index]
                    x[b.xs:b.xe], d[b.index] = new
                    changed.append(b.path)
                    if b.type == "enable" and new[1][1] and not was[1] and b.p["states"] == "reset":
                        for inner in self.blocks:
                            if b in inner.guards:
                                x[inner.xs:inner.xe] = inner.x0
                                if inner is not b and inner.type not in ("enable", "trigger"):
                                    d[inner.index] = inner.d0
            if not changed:
                held = s.held
                if active or self.guarded:
                    held = tuple(tuple(y[i] for i in b.outs) if (b.index in active or (b.guards and not b.sampled)) and self.runs(b, s.d) else h
                                 for b, h in zip(self.blocks, held, strict=True))
                return replace(s, guess=tuple(guesses), held=held), y
            s = replace(s, x=x, d=tuple(d))
        raise CircuitError("MODES_DO_NOT_SETTLE", f"At t = {s.t:.9g} s these blocks switch each other without end: {', '.join(changed[:6])}. "
                           "A delay or a hysteresis between them would settle it.", changed[0], "inputs")

    def store(self, s, active, y):
        """Point 5. Triggers have done their work after it."""
        active = active | self.on_trigger
        if not active and not self.tracking and not self.triggers:
            return s
        values, out = s.x.tolist(), list(s.d)
        for b in self.blocks:
            if b.index in active and self.runs(b, s.d):
                out[b.index] = b.update(s.t, values[b.xs:b.xe], s.d[b.index], [y[i] for i in b.ins])
        for b in self.tracking:
            out[b.index] = b.track(s.t, values[b.xs:b.xe], out[b.index], [y[i] for i in b.ins])
        for b in self.triggers:
            out[b.index] = (out[b.index][0], False)
        return replace(s, d=tuple(out))

    def note(self, s, y):
        """Blocks that remember their input see the values before an instant here, and those after it in `store`."""
        if not self.tracking:
            return s
        values, out = s.x.tolist(), list(s.d)
        for b in self.tracking:
            out[b.index] = b.track(s.t, values[b.xs:b.xe], out[b.index], [y[i] for i in b.ins])
        return replace(s, d=tuple(out))

    def keep(self, s, y):
        """Outputs of the running conditional blocks at the end of a step: they stay when the condition ends at this instant."""
        if not self.guarded:
            return s
        return replace(s, held=tuple(tuple(y[i] for i in b.outs) if b.guards and not b.sampled and self.runs(b, s.d) else h
                                     for b, h in zip(self.blocks, s.held, strict=True)))

    def zeros(self, s, t, x, y):
        out, values = [], x.tolist()
        for b in self.crossing:
            if b.guards and not self.runs(b, s.d):
                out.extend([1.0] * len(b.crossings(t, values[b.xs:b.xe], s.d[b.index], [y[i] for i in b.ins])))
                continue
            out.extend(b.crossings(t, values[b.xs:b.xe], s.d[b.index], [y[i] for i in b.ins]))
        return np.array(out, dtype=float)


SHORTEST = 1e-30          # s; far below every use, and far above the numbers of which a computer cannot form a fiftieth


def run_length(start, stop):
    """Length of a run in seconds. Refuses one that cannot be divided into steps."""
    if stop - start < SHORTEST:
        raise CircuitError("RUN_TOO_SHORT", f"The run from {start:.6g} s to {stop:.6g} s is shorter than {SHORTEST:g} s and cannot be divided into steps", "solver", "stop_s", "solver")
    return stop - start


def enough_steps(span, longest, limit, field, what="steps of at most"):
    """Refuses a run before its first step when even the longest steps are too many."""
    steps = span / longest if longest > 0 else math.inf
    if not steps <= limit * (1 + 1e-9):
        raise CircuitError("RUN_TOO_LONG", f"The run cannot reach its end: {span:.6g} s with {what} {longest:.6g} s are {steps:.3g} steps, and at most {limit} are allowed. "
                           "Choose an earlier end or a longer step.", "solver", field, "solver")


class Run:
    """A run from start to stop. `emit(t, signals)` receives every recorded instant, `progress(share)` may return False to stop."""

    def __init__(self, engine, solver, emit, progress=None):
        self.e, self.emit, self.progress = engine, emit, progress
        self.start, self.stop = float(solver.get("start_s", 0.0)), float(solver["stop_s"])
        self.span = run_length(self.start, self.stop)
        self.method = solver["method"]
        if self.method not in METHODS:
            raise CircuitError("SOLVER_METHOD", f"Method {self.method!r} is for circuits; signal models use {', '.join(METHODS)}", "solver", "method", "solver")
        self.adaptive = self.method in ERROR_ORDER
        self.rtol, self.atol = solver.get("relative_tolerance", 1e-6), solver.get("absolute_tolerance", 1e-9)
        if not self.adaptive and "step_s" not in solver:
            raise CircuitError("SOLVER_STEP", f"Method {self.method!r} needs a step", "solver", "step_s", "solver")
        self.h = float(solver.get("step_s", self.span / 1000))
        self.h_max = min(float(solver.get("max_step_s", self.span / 50)), engine.longest_step) if self.adaptive else self.h
        self.h_min = float(solver.get("min_step_s", 1e-14 * max(abs(self.start), abs(self.stop))))
        self.max_steps = int(solver.get("max_steps", 10_000_000))
        self.refine = int(solver.get("refine", 1))
        enough_steps(self.span, self.h_max, self.max_steps, "max_step_s" if self.adaptive else "step_s")
        for period, _ in engine.rates:
            enough_steps(self.span, float(period), self.max_steps, "stop_s", "one sample every")
        for b in engine.blocks:
            if hasattr(b, "rhythm") and b.rhythm():
                period, first = b.rhythm()
                enough_steps(self.stop - max(self.start, first), period, self.max_steps, "stop_s", f"{b.path} with a period of")
        if not engine.size:
            self.h = self.h_max if self.adaptive else self.h
        self.steps = self.rejected = self.events = 0
        self.event_times = []

    def run(self):
        """Returns (status, state). Raises CircuitError when the model cannot continue; `self.state` is then the last accepted one."""
        e = self.e
        self.state = s = e.initial(self.start)
        hits = {r: self._first(r) for r in e.rates}
        due = self._due(hits, s.t)
        s, y = e.settle(s, due)
        self._row(s.t, y)
        s = self.state = e.store(s, due, y)
        zero = e.zeros(s, s.t, s.x, y)
        step = METHODS[self.method]
        h, grid, slope = min(self.h, self.h_max), 0, None
        while s.t < self.stop:
            if self.steps >= self.max_steps:
                return "partial", s
            if self.progress and self.steps % 256 == 0 and self.progress((s.t - self.start) / self.span) is False:
                return "partial", s
            limit = self._limit(hits, s)
            if self.adaptive:
                target = s.t + min(h, self.h_max)
            else:
                while self.start + (grid + 1) * self.h <= s.t + 1e-9 * self.h:
                    grid += 1
                target = self.start + (grid + 1) * self.h
            # A last crumb of a step would only add rounding.
            target = min(target, s.t + e.longest_step)
            end = limit if target >= limit - 1e-9 * (limit - s.t) else target
            f = e.derivative(s)
            slope = f(s.t, s.x) if e.size else s.x
            end, x, error = self._accepted(step, f, s, slope, end)
            if error is not None:
                h = (end - s.t) * min(5.0, max(0.2, 0.9 * max(error, 1e-10) ** (-1 / ERROR_ORDER[self.method])))
            y_new = e.signals(s, end, x)
            zero_new = e.zeros(s, end, x, y_new)
            located = self._crossed(zero, zero_new)
            if not located and zero.size:
                # Two changes inside one step leave no trace at its ends, as when a ball leaves the floor and comes back.
                middle = s.t + (end - s.t) / 2
                x_mid = step(f, s.t, s.x, slope, middle - s.t)[0] if e.size else s.x
                y_mid = e.signals(s, middle, x_mid)
                zero_mid = e.zeros(s, middle, x_mid, y_mid)
                if self._crossed(zero, zero_mid):
                    end, x, y_new, zero_new, located = middle, x_mid, y_mid, zero_mid, True
            if located:
                end, x, y_new, zero_new = self._locate(step, f, s, slope, zero, end, x, y_new, zero_new)
                # Events that come closer and closer together need steps that follow them.
                h = min(h, max(0.1 * (end - (self.event_times[-1] if self.event_times else self.start)), 100 * np.spacing(end)))
                self._count_event(end)
            self._refined(f, s, slope, end, x)
            before = e.note(e.keep(replace(s, t=end, x=x), y_new), y_new)
            due = self._due(hits, end)
            s, y = e.settle(before, due)
            self._row(end, y_new)
            if not _same(y_new, y):
                self._row(end, y)
            s = self.state = e.store(s, due, y)
            fresh = e.zeros(s, s.t, s.x, y)
            # A value of exactly zero has no sign: keep the last one, so that leaving zero again is no crossing.
            changed = s.d != before.d if not _has_arrays(s.d) else True
            zero = np.where(fresh == 0, 0.0 if changed else zero, fresh) if fresh.size == zero.size else fresh
            self.steps += 1
        return "complete", s

    def _row(self, t, y):
        """Records an instant. A value that is not finite stops the run at the block that made it."""
        total = 0.0
        for v in y:
            total += v if isinstance(v, float) else float(np.sum(v))
        if not math.isfinite(total):
            for i, v in enumerate(y):
                if not np.isfinite(v).all():
                    # The first in the order of computation is the origin; the others only pass it on.
                    order = [k for item in self.e.ir["schedule"] for k in ([item] if item >= 0 else self.e.loops[-1 - item]["blocks"])]
                    bad = next((self.e.blocks[k] for k in order if any(not np.isfinite(y[o]).all() for o in self.e.blocks[k].outs)), None)
                    where = bad.path if bad else self.e.ir["signals"][i]["path"]
                    raise CircuitError("NOT_FINITE", f"The output of {where} is no longer a finite number at t = {t:.9g} s", where, "outputs")
        self.emit(t, y)

    def _accepted(self, step, f, s, slope, end):
        """A step whose error estimate passes, at most up to `end`."""
        if not self.e.size:
            return end, s.x, None
        while True:
            h = end - s.t
            x, error = step(f, s.t, s.x, slope, h)
            if error is None:
                if not np.isfinite(x).all():
                    self._diverged(s, x)
                return end, x, None
            norm = np.inf
            if np.isfinite(x).all():
                scale = self.atol + self.rtol * np.maximum(np.abs(s.x), np.abs(x))
                norm = float(np.sqrt(np.mean((error / scale) ** 2)))
            if norm <= 1:
                return end, x, norm
            self.rejected += 1
            factor = 0.1 if not math.isfinite(norm) else max(0.1, 0.9 * norm ** (-1 / ERROR_ORDER[self.method]))
            if h * factor < max(self.h_min, 4 * np.spacing(abs(s.t))):
                self._diverged(s, x if not np.isfinite(x).all() else error / scale)
            end = s.t + h * factor

    def _diverged(self, s, x):
        worst = int(np.argmax(np.where(np.isfinite(x), np.abs(x), np.inf)))
        block = next(b for b in self.e.dynamic if b.xs <= worst < b.xe)
        raise CircuitError("STEP_TOO_SMALL", f"At t = {s.t:.9g} s no step meets the tolerance. The state of {block.path} changes fastest; "
                           "it may grow without limit, or the model may be stiff (method rosenbrock23).", block.path, "initial")

    @staticmethod
    def _crossed(a, b):
        return bool(a.size) and bool(np.any(a * b < 0))

    def _locate(self, step, f, s, slope, zero, end, x, y, zero_end):
        """The end of the shortest step that contains a change of sign. Each probe is a real step from the same start."""
        e, a, z_a, tolerance = self.e, s.t, zero, max(8 * np.spacing(max(abs(s.t), abs(end))), 1e-13 * self.span)
        side = 0
        for turn in range(200):
            if end - a <= tolerance:
                break
            moved = np.flatnonzero(zero * zero_end < 0)
            share = min(z_a[k] / (z_a[k] - zero_end[k]) if z_a[k] != zero_end[k] else 0.5 for k in moved)
            t = a + min(max(share, 0.0), 1.0) * (end - a)
            if turn % 3 == 2:                                   # bisection now and then, so that the bracket always shrinks
                t = a + (end - a) / 2
            else:                                               # just beside the estimate, so that both ends close in
                t += (0.5 if side >= 0 else -0.5) * tolerance
            t = min(max(t, a + tolerance / 4), end - tolerance / 4)
            x_t = step(f, s.t, s.x, slope, t - s.t)[0] if e.size else s.x
            y_t = e.signals(s, t, x_t)
            z_t = e.zeros(s, t, x_t, y_t)
            if self._crossed(zero, z_t):
                end, x, y, zero_end, side = t, x_t, y_t, z_t, -1
            else:
                a, z_a, side = t, z_t, 1
        return end, x, y, zero_end

    def _count_event(self, t):
        self.events += 1
        self.event_times.append(t)
        if len(self.event_times) > EVENT_LIMIT:
            window = t - self.event_times[-EVENT_LIMIT]
            if window < 1e-9 * self.span:
                raise CircuitError("ENDLESS_SWITCHING", f"{EVENT_LIMIT} events within {window:.3g} s before t = {t:.9g} s. The model switches "
                                   "faster and faster; a hysteresis, a dead time or a rest state is missing.", "solver", "events", "solver")

    def _refined(self, f, s, slope, end, x):
        """Extra points inside a step for a smooth plot, from the cubic through both ends."""
        if self.refine < 2 or not self.e.size:
            return
        h, last = end - s.t, f(end, x)
        for k in range(1, self.refine):
            q = k / self.refine
            inner = ((1 + 2 * q) * (1 - q) ** 2 * s.x + q * (1 - q) ** 2 * h * slope + q * q * (3 - 2 * q) * x + q * q * (q - 1) * h * last)
            self._row(s.t + q * h, self.e.signals(s, s.t + q * h, inner))

    def _time(self, rate, count):
        period, offset = rate
        return float(offset + count * period)

    def _first(self, rate):
        """Samples lie at offset + k period on the time axis of the model, wherever the run begins."""
        period, offset = rate
        return max(0, math.ceil(float((Fraction(self.start) - offset) / period) - 1e-9))

    def _due(self, hits, t):
        due = frozenset()
        for rate, count in hits.items():
            if self._time(rate, count) <= t:
                due |= self.e.due[rate]
                hits[rate] = count + 1
        return due

    def _limit(self, hits, s):
        times = [self.stop, *(self._time(r, c) for r, c in hits.items())]
        for b in self.e.breaking:
            if b.guards and not self.e.runs(b, s.d):
                continue
            t = b.next_break(s.t, s.d[b.index])
            if t is not None and t > s.t:
                times.append(t)
        return min(t for t in times if t > s.t)


def _has_arrays(d):
    return any(isinstance(v, np.ndarray) for v in d)


def _same(a, b):
    return all(np.array_equal(p, q) if isinstance(p, np.ndarray) else p == q for p, q in zip(a, b, strict=True))
