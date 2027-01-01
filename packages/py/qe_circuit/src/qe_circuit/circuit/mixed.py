"""Runs of circuits with signals and ideal switches (WP-6.29, 6.30).

    step with the modes fixed -> did a mode end inside? -> find that instant and end the step there
    at the instant: charges and fluxes stay; samples, modes of signals and modes of switches change until all agree -> start anew
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from qe_circuit.engine import EVENT_LIMIT, enough_steps
from qe_circuit.errors import CircuitError

from .parts import Controlled
from .solve import Factor, NotFound, newton, operating_point, truly_singular
from .system import short
from .transient import Transient

TURNS = 300
PS = 1e-12          # the digital side counts in picoseconds


@dataclass(frozen=True)
class Change:
    """One switch at one instant, with its voltage and current just before and just after."""
    t: float
    path: str
    before: int
    after: int
    v0: float
    i0: float
    v1: float
    i1: float


class Mixed(Transient):
    def __init__(self, system, solver, emit, progress=None, given_start=False, may_begin_given=False):
        super().__init__(system, solver, emit, progress, given_start)
        self.signals, self.may_begin_given = system.signals, may_begin_given
        self.engine = e = self.signals.engine if self.signals else None
        self.changes, self.events, self.event_times = [], 0, []
        s = system
        self.p = np.array([s.index[p.path]["p"] for p in s.switching], dtype=int)
        self.n = np.array([s.index[p.path]["n"] for p in s.switching], dtype=int)
        self.i = np.array([s.index[p.path]["i"] for p in s.switching], dtype=int)
        self.gates = [s.index[p.path]["gate"] if "gate" in p.inputs else None for p in s.switching]
        self.on = [False] * len(self.gates)
        self.hits, self.wide = {}, None
        self.logic = system.logic
        self.took = [(p, s.index[p.path]["p"], s.index[p.path]["n"]) if p.modes else (p, s.index[p.path]["in"], s.size) for p in s.takers]
        self.volts = np.array([bool(getattr(p, "by_voltage", False)) for p in s.switching], dtype=bool)
        self.digital = 0
        self.wired = np.array([k for k in range(s.voltages) if s.unknowns[k][1] not in s.turning], dtype=int)         # voltages, without the speeds of shafts
        if e:
            if not self.fixed:
                self.h_max = min(self.h_max, e.longest_step)
            span = self.stop - self.start
            for period, _ in e.rates:
                enough_steps(span, float(period), self.max_steps, "stop_s", "one sample every")
            for b in e.blocks:
                if hasattr(b, "rhythm") and b.rhythm():
                    period, first = b.rhythm()
                    enough_steps(self.stop - max(self.start, first), period, self.max_steps, "stop_s", f"{b.path} with a period of")
            self.hits = {r: self._first(r) for r in e.rates}
            self.signals.state = e.initial(self.start)

    # ---- samples and corners -------------------------------------------------------------------------------------------------

    def _first(self, rate):
        from qe_circuit.engine import Run
        return Run._first(self, rate)

    _hit = staticmethod(lambda rate, count: float(rate[1] + count * rate[0]))

    def _due(self, t):
        out, near = frozenset(), 1e-12 * max(abs(t), self.stop - self.start)
        for r in self.hits:
            while self._hit(r, self.hits[r]) <= t + near:
                out |= self.engine.due[r]
                self.hits[r] += 1
        return out

    def _corner(self, t):
        out = super()._corner(t)
        if self.logic and (at := self.logic.next_time()) is not None and t < at * PS < out:
            out = at * PS
        if self.engine:
            for r, k in self.hits.items():
                at = self._hit(r, k)
                if at > t:
                    out = min(out, at)
            state = self.signals.state
            for b in self.engine.breaking:
                at = b.next_break(t, state.d[b.index])
                if at is not None and at > t:
                    out = min(out, at)
        return out

    # ---- agreement at one instant ------------------------------------------------------------------------------------------------

    def begin(self):
        self.unsettled = []             # names of the states of signals that have no rest and keep their initial value
        if self.given_start:
            z, used = self._given()
            self.how = "from given values"
            return z, used
        first = self.signals.state if self.signals else None, self.system.mode
        ways = (self._balance, self._at_initial) if self.signals and self.signals.n else (self._at_initial,)
        for way in ways:
            try:
                return self._rest(way)
            except CircuitError as exc:
                if way == self._at_initial and not (self.may_begin_given and exc.code == "NO_REST"):
                    raise
            # All starts again as if nothing had been tried.
            if self.signals:
                self.signals.state, self.signals.slopes = first[0], None
            if self.logic:
                self.logic.restart()
            self.on = [False] * len(self.gates)
            for part in self.system.switching:
                part.gate_on = False
            self.system.set_mode(first[1])
            self.unsettled = []
        z, used = self._given()         # a converter with its modulator never rests
        self.still = False
        self.how = "from given values, because the circuit has no point of rest"
        return z, used

    def _rest(self, way):
        s = self.system
        s.check_structure()
        z = used = None
        waiting = set()
        for turn in range(TURNS if way == self._at_initial else 40):
            z, used, self.how = way(z, used, waiting)
            if not self._agree(z, frozenset(), turn, ()):
                self._check_short(z)
                self.unsettled = [s.unknowns[k][1] for k in sorted(waiting)]
                self.still = not waiting
                return z, used
        raise CircuitError("NO_REST", "The circuit has no point of rest: its switches or controllers change for ever. Begin from given values instead (start 'given').", "solver", "start", "solver")

    def _at_initial(self, z, used, waiting):
        """Rest of the circuit while all states of signals keep their initial values."""
        waiting |= set(self.signals.x_rows.tolist()) if self.signals else set()
        return operating_point(self.system, t=self.start, after=False, z=z, used=used, given=self._held(lambda p: p.resting()))

    def _balance(self, z, used, waiting):
        """Rest of circuit and signals together: no state changes, so the input of an integrator is zero.

        Some states have no such place: a meter that adds up for ever, or an integrator in no loop. Nothing in the equations determines them,
        which shows as a direction in which all equations stay as they are. The state that moves most along it keeps its initial value
        (`waiting`), until the rest has one answer.
        """
        s = self.system
        if z is None:
            z, used, _ = operating_point(s, t=self.start, after=False, given=self._held(lambda p: p.resting()))
        s.time = self.start
        constant, parts = s.driven(self.start, False), self._resting_parts()
        initial = dict(zip(self.signals.x_rows.tolist(), self.signals.engine.initial(self.start).x.tolist(), strict=True))
        while True:
            given = parts | {k: initial[k] for k in waiting}
            self._find_waiting(z, used, given, waiting, initial)
            given |= {k: initial[k] for k in waiting}
            try:
                z, used, *_ = newton(s, z, s.G, constant, used=used, turns=60, given=given)
            except NotFound:
                raise CircuitError("NO_REST", "Circuit and controllers have no common point of rest", "solver", "start", "solver") from None
            before = len(waiting)
            self._find_waiting(z, used, given, waiting, initial)
            if len(waiting) == before:
                return z, used, "at the common rest of circuit and signals"

    def _resting_parts(self):
        s = self.system
        return {s.index[p.path][k]: v for p in s.parts for k, v in p.resting().items()}

    def _find_waiting(self, z, used, given, waiting, initial):
        s, n = self.system, self.system.size
        a = (s.G + s.load(z, used)[2])[:n, :n]
        rows = sorted(given)
        a[rows] = 0.0
        a[rows, rows] = 1.0

        def undetermined():
            try:
                return Factor(a).weak and truly_singular(a)
            except np.linalg.LinAlgError:
                return True
        while undetermined():
            scale = np.abs(a).max(axis=1, keepdims=True)
            along = np.abs(np.linalg.svd(a / np.where(scale > 0, scale, 1.0))[2][-1])
            free = [k for k in initial if k not in waiting]
            k = max(free, key=lambda k: along[k], default=None)
            if k is None or along[k] < 1e-6:
                raise s.explain_singular(a)           # the circuit itself is at fault
            waiting.add(k)
            a[k] = 0.0
            a[k, k] = 1.0

    def _tolerances(self, z):
        v = np.abs(z[: self.system.voltages]).max(initial=0.0)
        i = np.abs(z[self.i]).max(initial=0.0) if len(self.i) else 0.0
        return 1e-9 * max(v, self.peak[: self.system.voltages].max(initial=0.0), 1e-3), 1e-9 * max(i, self.peak[self.i].max(initial=0.0) if len(self.i) else 0.0, 1e-3)

    def _levels(self, z):
        """Lets the logic read its pins and puts its new levels on them. Returns whether the circuit has to follow."""
        logic, s = self.logic, self.system
        before = logic.moves
        if not logic.settled:
            logic.settle()
        read = []
        for part, p, n in self.took:
            part.volts = float(z[p] - z[n])
            read.append((part.node, part.reads(part.volts)))
        logic.read(read)
        changed = False
        for part in s.givers:
            # A pin must not drive what it reads from the circuit itself. A signal takes the level as all others see it, also one that came from a pin.
            level = "Z" if part.node is None else part.node.driven if part.modes else part.node.value
            if level != part.given:
                part.drive(level, s.time)
                changed = True
                if level in "XUW" and part.modes and not part.told and logic.started:
                    part.told = True
                    logic.report("UNKNOWN_AT_PIN", "An unknown level reaches the circuit; half of the supply is used for it", part.path, "d")
        if not changed and not logic.started:
            logic.awaken()
            changed = True
        self.digital += logic.moves - before
        return changed

    def _agree(self, z, due, turn, forced):
        """Brings signals, gates and switch modes in line with the unknowns z. Returns whether anything changed."""
        s, changed = self.system, False
        if self.logic:
            changed = self._levels(z)
        self.wide = None
        if self.signals:
            old = self.signals.state
            self.engine.reading = z[self.signals.y_rows].tolist()
            new, self.wide = self.engine.settle(replace(old, t=s.time, x=z[self.signals.x_rows].copy()), due)
            self.signals.state = new
            changed |= new.d is not old.d or not np.array_equal(new.x, z[self.signals.x_rows]) or (bool(due) and turn == 0)
            if new.d is not old.d or bool(due):
                self.signals.slopes = None
        for k, row in enumerate(self.gates):
            if row is not None and (z[row] > 0.5) != self.on[k]:
                self.on[k] = s.switching[k].gate_on = bool(z[row] > 0.5)
                changed = True
        if not s.switching:
            return changed
        v, i = (z[self.p] - z[self.n]).tolist(), z[self.i].tolist()
        v_tol, i_tol = self._tolerances(z)
        want = [p.timed_mode(s.time) if p.timed_mode else p.next_mode(m, on, vk, ik, 0.0 if k in forced else v_tol, 0.0 if k in forced else i_tol)
                for k, (p, m, on, vk, ik) in enumerate(zip(s.switching, s.mode, self.on, v, i, strict=True))]
        if want != list(s.mode):
            if turn > 6:            # all at once can go round in circles; one at a time, always the first in the list, does not
                k = next(k for k, (a, b) in enumerate(zip(want, s.mode, strict=True)) if a != b)
                want = [w if j == k else m for j, (w, m) in enumerate(zip(want, s.mode, strict=True))]
            s.set_mode(self._without_short(want, turn, z))
            changed = True
        return changed

    def _driven(self, source, z):
        """(voltage of a source, test whether a closed part carries the current that this voltage would drive through it)."""
        s = self.system
        p, n = source.source_of[0]
        emf = z[s.index[source.path][p]] - z[s.index[source.path][n]]

        def carries(part, mode, along):
            way = part.carries(mode)
            return not way or (along == (way > 0)) == (emf > 0)
        return emf, carries

    def _without_short(self, want, turn, z):
        """For a moment a diode may still conduct while a switch closes. With resistances the equations have an answer, and the diode ends in the next
        turn; without any they have none, so the diode that the source drives backwards blocks at once."""
        s = self.system
        want = list(want)

        def bare(part, mode, along):
            return part.drop(mode)[1] == 0
        for source in s.holders:
            _, carries = self._driven(source, z)
            while way := s.ring(want, source, bare):
                if real := s.ring(want, source, lambda *a, f=carries: bare(*a) and f(*a)):
                    self._shorted(source, real)
                for part, along in way:
                    if part.modes:
                        k = s.switching.index(part)
                        if not carries(part, want[k], along):
                            want[k] = 0
        return tuple(want)

    def _check_short(self, z):
        """Every source is looked at, and only ways that carry its current count: a harmless ring must not hide a short beside it."""
        for source in self.system.holders:
            emf, carries = self._driven(source, z)
            if abs(emf) > 1e3 * self._tolerances(z)[0] and (way := self.system.ring(self.system.mode, source, carries)):
                self._shorted(source, way)

    def _shorted(self, source, members):
        names = ", ".join(sorted({short(p.path) for p, _ in members if p.modes}))
        raise CircuitError("SHORTED_SOURCE", f"At t = {self.system.time:.9g} s {names} are closed together and short the source {short(source.path)}. Leave a pause between switching one off "
                           "and the other on, or put an inductance or resistance into the path.", source.path, "terminals")

    def _no_agreement(self, t):
        s = self.system
        names = ", ".join(short(p.path) for p in s.switching[:8]) or "the signal blocks"
        raise CircuitError("NO_SWITCH_STATE", f"At t = {t:.9g} s no state of the switches fits the circuit: {names}. Two of them may open and close each other without end.",
                           s.switching[0].path if s.switching else "signals", "gate")

    def _arrive(self, t, z, used, charge):
        s = self.system
        s.time = t
        due = self._due(t) if self.engine else frozenset()
        self.digital = 0
        if self.logic and self.logic.started:
            for part, p, n in self.took:
                part.volts = float(z[p] - z[n])
            seen = self.logic.moves
            self.logic.run(int(np.ceil(t / PS - 1e-3)))
            self.digital = self.logic.moves - seen
        before, v0, i0 = s.mode, z[self.p] - z[self.n], z[self.i]
        level = np.abs(z[self.wired]).max(initial=0.0) if t > self.start else 0.0
        forced, self.crossed = getattr(self, "crossed", ()), ()
        if self.signals:
            self.engine.reading = z[self.signals.y_rows].tolist()
            state = replace(self.signals.state, t=t, x=z[self.signals.x_rows].copy())
            y = self.signals.look(z)
            self.signals.state = self.engine.note(self.engine.keep(state, y), y)
        jumped = not np.array_equal(s.driven(t, True), s.driven(t, False)) or t == self.start
        h = max(1e-9 * max(self._corner(t) - t, 0.0), 1e-13 * (self.stop - self.start), self.h_min)
        for turn in range(TURNS):
            if turn or jumped:
                try:
                    z, used = self._still(t, h, z, used, charge)
                except NotFound as exc:
                    raise CircuitError("STEP_TOO_SMALL", f"At t = {t:.9g} s no solution was found just after a change; the search moved most at {s.name(exc.worst)}", s.unknowns[exc.worst][1], "terminals", "nodes") from None
            if not self._agree(z, due, turn, forced if turn == 0 else ()):
                break
            jumped = True
            if self.signals:
                charge = charge.copy()
                charge[self.signals.x_rows] = self.signals.state.x
        else:
            self._no_agreement(t)
        if s.switching:
            self._check_short(z)
        self._interrupted(t, z, i0, level)
        if self.signals:
            y = self.signals.look(z)
            self.signals.state = self.engine.store(self.signals.state, due, y)
            if due:
                self.signals.slopes = None
        v1, i1 = z[self.p] - z[self.n], z[self.i]
        for k, (a, b) in enumerate(zip(before, s.mode, strict=True)):
            if a != b and t > self.start:
                self.changes.append(Change(t, s.switching[k].path, a, b, float(v0[k]), float(i0[k]), float(v1[k]), float(i1[k])))
        if jumped or self.digital:
            self.emit(t, z[:-1], self._slope_at(t, z, used, True), True)
        self._mark(t, z)
        return z, used, charge, jumped

    def _still(self, t, h, z, used, charge):
        """The unknowns with the charges held: a step of almost no length."""
        s = self.system
        constant = s.driven(t, True) - charge / h
        z, used, *_ = newton(s, z, s.G + s.C / h, constant, charge=1 / h, used=used, turns=80)
        return z, used

    def _interrupted(self, t, z, i0, level):
        """A coil whose current finds only the leakage of open switches would make an endless voltage.

        The leakage alone says nothing: a part that blocks 2 kV leaks too, with and without a coil. So the voltage counts: it must be far
        above all that the circuit had before (`level`) and that its sources and capacitors can give together.
        """
        s = self.system
        flowed = max(np.abs(i0).max(initial=0.0), self.peak[self.i].max(initial=0.0) if len(self.i) else 0.0)
        leaks = [k for k, mode in enumerate(s.mode) if mode == 0 and abs(z[self.i[k]]) > 1e-3 * flowed and abs(z[self.i[k]]) > 1e-6]
        if not leaks:
            return
        holds = [(part, a, b) for part in s.parts for a, b in (*(part.source_of if not isinstance(part, Controlled) else ()), *((a, b) for a, b, *_ in part.begin_voltages()))]
        given = sum(abs(z[s.index[part.path][a]] - z[s.index[part.path][b]]) for part, a, b in holds if part.terminals[a] == "electrical")
        given += sum(abs(part.shape_.value(t, True)) for row, _, part in s.sources if row >= s.voltages)          # sources behind a resistance of their own
        for k in leaks:
            part = s.switching[k]
            if abs(z[self.p[k]] - z[self.n[k]]) > 1e3 * max(level, given):
                raise CircuitError("INTERRUPTED_CURRENT", f"At t = {t:.9g} s {short(part.path)} opens while a coil drives {abs(z[self.i[k]]):.3g} A through it, and the current has no other way. "
                                   "Add a diode or a capacitor that takes it over.", part.path, "gate" if "gate" in part.inputs else "type")

    # ---- events inside a step ----------------------------------------------------------------------------------------------------------

    def _edges(self, z, t):
        """Values that are positive as long as the present modes hold: ends of modes first, then gates."""
        s = self.system
        v, i = (z[self.p] - z[self.n]).tolist(), z[self.i].tolist()
        out = []
        for part, mode, vk, ik in zip(s.switching, s.mode, v, i, strict=True):
            e = part.edge(mode, vk, ik)
            out.append(1.0 if e is None else e)
        out += [1.0 if e is None else e for e in (p.edge(0, float(z[a] - z[b]), 0.0) for p, a, b in self.took if not p.modes)]
        out += [1.0 if row is None else (z[row] - 0.5 if on else 0.5 - z[row]) for row, on in zip(self.gates, self.on, strict=True)]
        return np.array(out)

    def _zeros(self, z, t):
        if not self.engine or not self.engine.crossing:
            return np.zeros(0)
        self.system.time = t
        x = z[self.signals.x_rows]
        return self.engine.zeros(self.signals.state, t, x, self.signals.look(z))

    def _mark(self, t, z):
        """Remembers the values at the start of the next step."""
        fresh = self._zeros(z, t)
        old = getattr(self, "zero", fresh)
        self.zero = np.where(fresh == 0, old, fresh) if old.shape == fresh.shape else fresh

    def _pass(self, t, z):
        if self.signals:
            e, y = self.engine, self.signals.look(z)
            state = replace(self.signals.state, t=t, x=z[self.signals.x_rows].copy())
            state = e.store(e.note(e.keep(state, y), y), frozenset(), y) if e.tracking or e.guarded else state
            self.signals.state = state
        self._mark(t, z)

    def _over(self, z, t, tolerance):
        """Indices of ended modes, and whether a block of the signal side changed its sign."""
        edges = self._edges(z, t)
        ended = np.flatnonzero(edges < -tolerance)
        zeros = self._zeros(z, t)
        return edges, ended, zeros, np.flatnonzero(np.sign(self.zero) * np.sign(zeros) < 0) if zeros.size else np.zeros(0, dtype=int)

    def _watch(self, t, end, z, used, charge, rate, history, fresh, found):
        s = self.system
        count = len(s.switching)
        others = len(self.took) - sum(1 for p, *_ in self.took if p.modes)
        if not count and not others and not (self.engine and self.engine.crossing):
            return end, found, False
        v_tol, i_tol = self._tolerances(z)
        tolerance = np.array([i_tol if m and not by else v_tol for m, by in zip(s.mode, self.volts, strict=True)] + [1e-12] * (count + others))
        start_edges = self._edges(z, t)

        def look(zz, at):
            return self._over(zz, at, tolerance)

        def first(low, now, at_low):
            """Straight lines between both ends of the bracket: the earliest instant at which one of the changed values passes zero."""
            edges, ended, zeros, moved = now
            pairs = [(low[0][k] + tolerance[k], edges[k] + tolerance[k]) for k in ended] + [(low[1][k] * np.sign(self.zero[k]), zeros[k] * np.sign(self.zero[k])) for k in moved]
            return min(a / (a - b) if a > 0 > b else 0.5 if a > b else 0.0 for a, b in pairs)
        z1 = found[1][0]
        now = look(z1, end)
        if not len(now[1]) and not len(now[3]):
            # A change and its return inside one step: looked for on the parabola through three points.
            if len(found[0]) == 2:
                middle, at = found[0][0][1], found[0][0][0]
            elif self.behind is not None:
                (tb, zb), mid = self.behind, t + (end - t) / 2
                la = (mid - t) * (mid - end) / ((tb - t) * (tb - end))
                lb = (mid - tb) * (mid - end) / ((t - tb) * (t - end))
                lc = (mid - tb) * (mid - t) / ((end - tb) * (end - t))
                middle, at = la * zb + lb * z + lc * z1, mid
            else:
                return end, found, False
            now = look(middle, at)
            if not len(now[1]) and not len(now[3]):
                return end, found, False
            shorter = self._again(t, at, z, used, charge, rate, history, fresh)
            now = look(shorter[1][0], at)
            if not len(now[1]) and not len(now[3]):
                return at, shorter, False        # only the parabola had it; the shorter step is as good
            end, found = at, shorter
        # Bracket: nothing has changed at `a`, something has at `end`.
        a, fine = t, max(16 * np.spacing(max(abs(t), abs(end))), 1e-12 * (self.stop - self.start))
        low, last, late, width = (start_edges, self.zero), None, True, end - a
        for turn in range(100):
            if end - a <= fine:
                break
            at = a + first(low, now, a) * (end - a)
            if turn % 3 == 2:                    # lines that lead nowhere: halves always do
                if end - a > width / 4:
                    at = a + (end - a) / 2
                width = end - a
            elif last is not None:
                # The estimates close in from one side. A small push past the answer moves the other end of the bracket as well.
                push = max(0.3 * fine, min(2 * abs(at - last), 0.1 * (end - a)))
                at += -push if late else push
            last = at
            at = min(max(at, a + fine / 4), end - fine / 4)
            probe = self._again(t, at, z, used, charge, rate, history, fresh)
            seen = look(probe[1][0], at)
            late = bool(len(seen[1]) or len(seen[3]))
            if late:
                end, found, now = at, probe, seen
            else:
                a, low = at, (seen[0], seen[2])
        self.crossed = {k for k in now[1] if k < count}
        self._count(end)
        return end, found, True

    def _again(self, t, end, z, used, charge, rate, history, fresh):
        return self._start_step(t, end, z, used, charge) if fresh and self.smooth_start else self._step(t, end, z, used, charge, rate, history, fresh)

    def _count(self, t):
        self.events += 1
        self.event_times.append(t)
        if len(self.event_times) > EVENT_LIMIT:
            window = t - self.event_times.pop(0)
            if window < 1e-9 * (self.stop - self.start):
                raise CircuitError("ENDLESS_SWITCHING", f"{EVENT_LIMIT} events within {window:.3g} s before t = {t:.9g} s. The model switches faster and faster; "
                                   "a hysteresis, a dead time or a rest state is missing.", "solver", "events", "solver")
