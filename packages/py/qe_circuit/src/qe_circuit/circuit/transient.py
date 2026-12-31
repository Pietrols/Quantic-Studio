"""Circuits over time.

    G z + dQ/dt + i(z) + s(t) = 0,   Q = C z + q(z)

The change of the charges Q (charges at nodes, magnetic flux in branches) is replaced by a formula on the last points:

    start      Q' = (Q1 - Q0) / h                          backward Euler, two half steps against one whole step
    trapezoidal Q' = 2 (Q1 - Q0) / h - Q0'                  order 2, no damping of its own
    gear2      Q' from the parabola through three points    order 2, damps

Every corner of a source is a point of the grid and starts anew, because the formulas assume a smooth past. The error of a step
comes from the third difference of Q. It is turned into volts and amperes with the matrix of the step.
"""
from __future__ import annotations

import numpy as np

from qe_circuit.engine import enough_steps, run_length
from qe_circuit.errors import CircuitError

from .solve import NotFound, factor, newton, operating_point

STEP_LIMIT = 5_000_000
LONGEST = 1e30            # s; the error of a step needs the third power of its length


class Transient:
    def __init__(self, system, solver, emit, progress=None, given_start=False, smooth_start=True):
        self.system, self.emit, self.progress = system, emit, progress
        self.method = solver["method"]
        if self.method not in ("trapezoidal", "gear2"):
            raise CircuitError("METHOD", f"Circuits are solved with trapezoidal or gear2, not with {self.method}", "solver", "method", "solver")
        self.start, self.stop = float(solver.get("start_s", 0.0)), float(solver["stop_s"])
        span = run_length(self.start, self.stop)
        if span > LONGEST:
            raise CircuitError("RUN_TOO_LONG", f"A run of {span:.6g} s is beyond every use; at most {LONGEST:g} s are computed. Choose an earlier end.", "solver", "stop_s", "solver")
        self.fixed = solver.get("step_s")
        self.rtol, self.atol = float(solver.get("relative_tolerance", 1e-4)), float(solver.get("absolute_tolerance", 1e-6))
        longest = [p.shape_.longest_step() for p in system.source_parts]
        self.h_max = float(solver.get("max_step_s", min([span / 50, *(h for h in longest if h)])))
        if self.fixed:
            self.h_max = float(self.fixed)
        self.h_min = float(solver.get("min_step_s", max(1e-15 * span, 16 * np.spacing(max(abs(self.start), abs(self.stop))))))
        self.max_steps = int(solver.get("max_steps", STEP_LIMIT))
        enough_steps(span, self.h_max, self.max_steps, "step_s" if self.fixed else "max_step_s")
        for part in system.source_parts:
            if part.shape_.rhythm():
                period, first = part.shape_.rhythm()
                enough_steps(self.stop - max(self.start, first), period, self.max_steps, "stop_s", f"{part.path} with a period of")
        self.given_start, self.smooth_start = given_start, smooth_start
        self.steps = self.rejected = self.turns = self.restarts = 0
        self.cache, self.behind = {}, None
        n = system.size
        # Tolerances: volts for voltages, amperes a thousandth of that.
        self.floor = np.full(n, self.atol * 1e-3)
        self.floor[: system.voltages] = self.atol
        for k, (kind, _) in enumerate(system.unknowns):
            if kind in "xs":
                self.floor[k] = self.atol
        self.peak = np.zeros(n)

    # ---- one instant -----------------------------------------------------------------------------------------------------------

    def charge(self, z, q=None):
        return self.system.C @ z + (q if q is not None else 0.0)

    def solve(self, t, a0, past, z, used, after=False):
        """Q1' = a0 Q1 + past. Returns (z, used, Q1, LU)."""
        s = self.system
        s.time = t
        constant = s.driven(t, after) + past
        if s.linear:
            lu = self.cache.get((s.mode, a0))
            if lu is None:
                if len(self.cache) > 200:
                    self.cache.clear()
                lu = self.cache[s.mode, a0] = factor(s, (s.G + a0 * s.C)[: s.size, : s.size])
            x = lu.solve(-constant[: s.size])
            self.turns += 1
            z = np.append(x, 0.0)
            return z, None, s.C @ z, lu
        z, used, _, q, _, _, turns, lu = newton(s, z, s.G + a0 * s.C, constant, charge=a0, used=used, turns=40)
        self.turns += turns
        return z, used, self.charge(z, q), lu

    def _change(self, a, z1, z0, pins1, pins0):
        """a (new - old) for the unknowns and for the charges of the pins: the slope that belongs to a step of the solver."""
        return np.concatenate([a * (z1 - z0)[:-1], a * (pins1 - pins0)])

    def _slope_at(self, t, z, used, after):
        """Slope at an instant without a step before it."""
        s = self.system
        return s.slope(z, used, self.slope_of_charge(z, used, t, after)) if s.dynamic else np.zeros(s.size)

    def slope_of_charge(self, z, used, t, after):
        s = self.system
        s.time = t
        i = s.load(z, used)[0] if not s.linear else 0.0
        return -(s.G @ z + i + s.driven(t, after))

    def begin(self):
        s = self.system
        if not self.given_start:
            s.check_structure()
            z, used, self.how = operating_point(s, t=self.start, after=False, given=self._held(lambda p: p.resting()))
        else:
            z, used = self._given()
            self.how = "from given values"
        return z, used

    def _given(self):
        """Voltages of capacitors, currents of coils and other states hold as asked (0 where nothing is given); all else follows."""
        s = self.system
        s.check_structure(given_start=True)
        g, b = s.G.copy(), s.driven(self.start, False)
        # A capacitor becomes a source with a small resistance, so that rings of capacitors stay solvable.
        small = 1e-6
        for part in s.parts:
            index = s.index[part.path]
            for p, m, want in part.begin_voltages():
                p, m = index[p], index[m]
                for r, c, sign in ((p, p, 1), (m, m, 1), (p, m, -1), (m, p, -1)):
                    g[r, c] += sign / small
                b[p] -= want / small
                b[m] += want / small
        s.time = self.start
        try:
            z, used, *_ = newton(s, s.first_guess(), g, b, shunt=1e-12, given=self._held(lambda p: p.begin()))
        except NotFound as exc:
            raise CircuitError("NO_START", f"No start was found from the given values; the search moved most at {s.name(exc.worst)}", s.unknowns[exc.worst][1], "initial", "nodes") from None
        return z, used

    def _held(self, ask):
        """{row: value} of the states that have a value at the start: those of the parts and all states of signals."""
        s = self.system
        out = {s.index[p.path][k]: v for p in s.parts for k, v in ask(p).items()}
        if s.signals:
            out |= dict(zip(s.signals.x_rows.tolist(), s.signals.state.x.tolist(), strict=True))
        return out

    # ---- the run -----------------------------------------------------------------------------------------------------------------------

    def run(self):
        s = self.system
        t = self.start
        z, used = self.begin()
        self.z, self.t = z, t
        q = s.load(z, used)[1] if not s.linear else None
        charge, self.pins = self.charge(z, q), np.array(s.pins)
        self.slope = self._slope_at(t, z, used, False) if self.given_start else np.zeros(s.size + len(self.pins))
        self.emit(t, z[:-1], self.slope)
        self.held = z                    # the unknowns that `charge` belongs to: just after a jump z has already moved a little
        z, used, charge, _ = self._arrive(t, z, used, charge)
        self.z = z
        history = [(t, charge, self.held, self.pins)]
        fresh, h = True, self.h_max if self.fixed else min(self.h_max, 1e-3 * (self.stop - self.start))
        rate = np.zeros(s.size + 1)
        swing = None
        while t < self.stop:
            if self.steps >= self.max_steps:
                raise CircuitError("STEP_LIMIT", f"{self.max_steps} steps were used up at t = {t:.9g} s", "solver", "max_steps", "solver")
            if self.progress and self.steps % 128 == 0 and self.progress((t - self.start) / (self.stop - self.start)) is False:
                return "partial"
            corner = self._corner(t)
            end = min(t + h, corner)
            if corner - end < 0.05 * h:
                end = corner
            found, error, worst = None, 100.0, 0
            try:
                found = self._start_step(t, end, z, used, charge) if fresh and self.smooth_start else self._step(t, end, z, used, charge, rate, history, fresh)
                error = found[-1]
                if error <= 1 or self.fixed:
                    end, found, event = self._watch(t, end, z, used, charge, rate, history, fresh, found)       # may look at shorter steps, and these may fail as well
            except NotFound as exc:
                found, error, worst = None, 100.0, exc.worst
            if error > 1 and not (self.fixed and found):
                self.rejected += 1
                h = (end - t) * max(0.1, min(0.5, 0.9 * error ** (-1 / (2 if fresh else 3))))
                if h < self.h_min:
                    name = s.name(worst if found is None else 0)
                    raise CircuitError("STEP_TOO_SMALL", f"At t = {t:.9g} s even a step of {self.h_min:.3g} s is not accurate enough" + (f"; the search moved most at {name}" if found is None else "")
                                       + ". Usual reasons: a jump without any capacitance or resistance to slow it, or a wrong value.", "solver", "min_step_s", "solver")
                continue
            before, self.behind = rate, (t, z)
            points, (z, used, charge, rate) = found[0], found[1]
            self.slope, self.pins, self.held = points[-1][2], found[2][-1][3], z
            for at, zi, slope in points:
                self.emit(at, zi[:-1], slope)
                self.steps += 1
            history = [*history, *found[2]][-3:] if not fresh else [(t, *history[-1][1:]), *found[2]][-3:]
            np.maximum(self.peak, np.abs(z[:-1]), out=self.peak)
            was_fresh, fresh, taken = fresh, False, end - t
            t = self.t = end
            self.z = z
            if not self.fixed:
                grow = 0.9 * max(error, 1e-6) ** (-1 / (2 if was_fresh else 3))
                h = min(self.h_max, taken * min(grow, 2.0)) if grow > 1.25 or grow < 1 else min(self.h_max, taken)
            if t == corner or event:
                z, used, charge, jumped = self._arrive(t, z, used, charge)
                self.z = z
            else:
                self._pass(t, z)
                jumped = False
            if jumped and t < self.stop:
                # The jump itself: capacitor voltages and coil currents stay, everything else may change at once.
                fresh, history = True, [(t, charge, self.held, self.pins)]
                if not self.fixed:
                    h = min(h, 0.01 * (self._corner(t) - t))
                self.restarts += 1
                swing = None
            elif self.method == "trapezoidal" and self.smooth_start and not self.fixed:
                swing = self._ringing(before, rate, swing)
                if swing is not None and swing[1] >= 4:
                    fresh, history, swing = True, [(t, charge, self.held, self.pins)], None
                    self.restarts += 1
        return "complete"

    # What a model with signals or switches does in between (mixed.py):

    def _watch(self, t, end, z, used, charge, rate, history, fresh, found):
        """Shortens an accepted step to the first event inside it. Returns (end, step, whether an event is there)."""
        return end, found, False

    def _arrive(self, t, z, used, charge):
        """The instant of a corner or event. Returns (z, used, charge, whether anything jumped)."""
        self._after_jump(t, z, used, charge)
        return z, used, charge, True

    def _pass(self, t, z):
        """An instant without a corner."""

    def _corner(self, t):
        out = self.stop
        for part in self.system.source_parts:
            c = part.shape_.corner(t)
            if c is not None and t < c < out:
                out = c
        return out

    def _after_jump(self, t, z, used, charge):
        """Records the values just after a jump of a source where the sources did jump."""
        s = self.system
        if np.array_equal(s.driven(t, True), s.driven(t, False)):
            return
        h = max(1e-9 * (self._corner(t) - t), self.h_min)
        try:
            after, used = self._instant(t, h, z, used, charge)
        except NotFound:
            return
        self.emit(t, after[:-1], self._slope_at(t, after, used, True), True)

    def _instant(self, t, h, z, used, charge):
        s = self.system
        s.time = t
        constant = s.driven(t, True) - charge / h
        z, used, *_ = newton(s, z, s.G + s.C / h, constant, charge=1 / h, used=used, turns=60)
        return z, used

    def _error(self, dz, z):
        scale = self.floor + self.rtol * np.maximum(self.peak, np.abs(z[:-1]))
        return float(np.max(np.abs(dz) / scale, initial=0.0))

    def _start_step(self, t, end, z, used, charge):
        """Backward Euler: one whole step against two halves. The halves are kept."""
        h, mid = end - t, t + (end - t) / 2
        if not self.system.dynamic:
            z1, used1, q1, _ = self.solve(end, 0.0, np.zeros(len(z)), z, used)
            return [(end, z1, np.zeros(len(z) - 1))], (z1, used1, q1, np.zeros(len(z))), [(end, q1, z1, self.pins)], 0.0
        whole = self.solve(end, 1 / h, -charge / h, z, used)[0]
        a = 2 / h
        zm, um, qm, _ = self.solve(mid, a, -a * charge, z, used)
        pm = np.array(self.system.pins)
        z1, u1, q1, _ = self.solve(end, a, -a * qm, zm, um)
        p1 = np.array(self.system.pins)
        error = self._error(z1[:-1] - whole[:-1], z1)
        points = [(mid, zm, self._change(a, zm, self.held, pm, self.pins)), (end, z1, self._change(a, z1, zm, p1, pm))]
        return points, (z1, u1, q1, a * (q1 - qm)), [(mid, qm, zm, pm), (end, q1, z1, p1)], error

    def _step(self, t, end, z, used, charge, rate, history, fresh):
        s, h = self.system, end - t
        if not s.dynamic:
            z1, used1, q1, _ = self.solve(end, 0.0, np.zeros(len(z)), z, used)
            return [(end, z1, np.zeros(len(z) - 1))], (z1, used1, q1, np.zeros(len(z))), [(end, q1, z1, self.pins)], 0.0
        if self.method == "gear2" and len(history) > 1:
            older, k = history[-2][1], (end - t) / (t - history[-2][0])
            a0 = (1 + 2 * k) / (1 + k) / h
            past = -(1 + k) / h * charge + k * k / (1 + k) / h * older
            before = self._change(k * k / (1 + k) / h, history[-2][2], self.held, history[-2][3], self.pins)
        else:
            if fresh:
                rate = self.slope_of_charge(z, used, t, True) if self.method == "trapezoidal" else rate
            a0 = 2 / h
            past = -a0 * charge - rate
            before = -(self._slope_at(t, z, used, True) if fresh else self.slope)
        guess = z if s.linear or fresh or self.behind is None else z + (z - self.behind[1]) * (h / (t - self.behind[0]))
        z1, used1, q1, lu = self.solve(end, a0, past, guess, used)
        new_rate = a0 * q1 + past
        p1 = np.array(s.pins)
        slope = self._change(a0, z1, self.held, p1, self.pins) + before        # the same formula as for the charges
        error = 0.0
        if len(history) >= 3 and not self.fixed:
            # Third divided difference of Q: a sixth of its third derivative.
            (t0, qa, *_), (t1, qb, *_), (t2, qc, *_) = history[-3:]
            d1, d2, d3 = (qb - qa) / (t1 - t0), (qc - qb) / (t2 - t1), (q1 - qc) / (end - t2)
            e1, e2 = (d2 - d1) / (t2 - t0), (d3 - d2) / (end - t1)
            third = (e2 - e1) / (end - t0)
            if self.method == "gear2":
                back = t - history[-2][0]
                lost = third * h * h * (h + back) ** 2 / (2 * h + back)        # of Q1, from the remainder of the parabola
            else:
                lost = third * h**3 / 2
            error = self._error(lu.solve(a0 * lost[:-1]), z1)
        return [(end, z1, slope)], (z1, used1, q1, new_rate), [(end, q1, z1, p1)], error

    def _ringing(self, before, rate, swing):
        """Counts steps in which the change of a charge jumps up and down with the same size: the mark of the trapezoidal rule, not of the circuit."""
        jump = (rate - before)[:-1]
        size = np.abs(jump)
        k = int(np.argmax(size))
        if size[k] <= 1e-9 * max(np.abs(rate).max(), 1e-300) or swing is None:
            return jump, 0
        old = swing[0]
        turned = jump[k] * old[k] < 0 and size[k] > 0.7 * abs(old[k])
        return jump, swing[1] + 1 if turned else 0
