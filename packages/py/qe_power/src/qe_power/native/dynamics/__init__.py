"""Transient stability (WP-3.31).

Do the machines stay in step after a fault? In the classical model each machine is a constant voltage E' behind its transient
reactance, turning with the rotor:

    d(angle)/dt = w0 dw           2 H d(dw)/dt = Pm - Pe - D dw           (per unit of the machine)
    Pe_i = Re(E_i conj(sum of Y_ik E_k))

Loads are admittances, so the network between the machines reduces to one small matrix Y for each of the three states:
before, during and after the fault.

Method: Kundur, Power System Stability and Control (1994), chapter 13: equation 13.3 (page 830), example 13.1 (pages 844
to 848) and section 13.3.2 on the classical model. Machines with rotor circuits, regulators and governors are in rotor.py.
"""
import math

import numpy as np
from scipy.integrate import solve_ivp
from scipy.sparse import identity
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus, compile_model
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.study import (
    StudyError,
    axis,
    chart,
    column,
    fact,
    prepared,
    table,
)

from .rotor import AT, RotorError, Rotors
from .setup import machines_at_start

PULL_OUT = math.pi  # two machines more than 180 degrees apart are out of step
POINTS = 400
EFFORT = 150_000  # slopes per study; an ordinary study needs some thousands, and this many take about a minute
PACE = 2000  # after this many slopes it is judged whether the integrator can arrive
ASSUMPTIONS = [
    "Classical model: constant voltage behind the transient reactance and constant turbine power. It covers the first swing, about one second, not the slow damping afterwards",
    "Voltage regulators and governors are left out. Fast regulators usually help the first swing",
    "Loads, motors and converters are constant impedances from the moment the fault starts",
    "External grids are infinite sources behind their short-circuit impedance. The fault is three-phase",
]


DETAILED = [
    "Machines with rotor circuits: field, dampers and saturation as given. Stator transients and the voltage from speed changes are left out, as is usual",
    "Machines without rotor circuits keep a constant voltage behind the transient reactance and constant turbine power",
    "Loads, motors and converters are constant impedances from the moment the fault starts",
    "External grids are infinite sources behind their short-circuit impedance. The fault is three-phase",
    "No protection acts except the opening you entered: no loss-of-excitation, out-of-step or voltage relays",
]


class _State:
    """The network reduced to the machine voltages: currents = y E, and terminal voltages = v E.

    A machine with rotor circuits is a current source: its column holds the voltages for one unit of its current.
    """

    def __init__(self, snapshot, loads, machines, fault=None):
        size, y = len(snapshot.node_ids), build_ybus(snapshot).tolil()
        index = {name: k for k, name in enumerate(snapshot.node_ids)}
        for name, admittance in loads.items():
            y[index[name], index[name]] += admittance
        at = [index[m["node"]] for m in machines]
        for m, k in zip(machines, at, strict=True):
            y[k, k] += m["y"]  # 0 for a machine with rotor circuits
        keep = np.arange(size)
        if fault is not None:
            node, z = index[fault[0]], fault[1]
            if z == 0:
                keep = np.delete(keep, node)  # a solid fault holds this node at zero
            else:
                y[node, node] += 1 / z
        # A dead part without any load would be singular; this is far below every real admittance.
        inner = splu((y.tocsc()[keep, :][:, keep] + 1e-10 * identity(len(keep))).tocsc())
        place, own = {k: j for j, k in enumerate(keep)}, np.array([m["y"] for m in machines])
        drive = np.zeros((len(keep), len(machines)), dtype=complex)
        for j, k in enumerate(at):
            if k in place:
                drive[place[k], j] = own[j] if machines[j]["rotor"] is None else 1
        self.v = np.zeros((size, len(machines)), dtype=complex)
        self.v[keep] = inner.solve(drive)
        self.y = np.diag(own) - own[:, None] * self.v[at]
        self.at, self.index = at, index

    def power(self, force):
        return (force * np.conj(self.y @ force)).real


def _groups(snapshot, machines):
    """Machines that still belong together in this network."""
    from qe_power.native.topology import find_islands

    groups, index = [], {name: k for k, name in enumerate(snapshot.node_ids)}
    for island in find_islands(snapshot, True):
        inside = [j for j, m in enumerate(machines) if index[m["node"]] in set(island.nodes)]
        if inside:
            groups.append(inside)
    return groups


class _Stuck(Exception):
    """The integrator makes steps so small that it would never arrive."""


class _Swing:
    METHOD = {"method": "DOP853", "rtol": 1e-9, "atol": 1e-10}

    def __init__(self, machines, during, after, groups, w0):
        self.machines, self.during, self.after, self.groups, self.w0 = machines, during, after, groups, w0
        self.size = np.array([m["force"] for m in machines])
        self.start = np.array([m["angle"] for m in machines])
        self.pm = np.array([m["pm"] for m in machines])
        self.moving = np.array([j for j, m in enumerate(machines) if m["h"] is not None], dtype=int)
        self.h = np.array([machines[j]["h"] for j in self.moving])
        self.d = np.array([machines[j]["d"] for j in self.moving])
        self.effort = 0

    def begin(self):
        return np.r_[self.start[self.moving], np.zeros(len(self.moving))]

    def speeds(self, states):
        """{machine: speed deviation over time}."""
        n = len(self.moving)
        return {j: states[n + k] for k, j in enumerate(self.moving)}

    def _angles(self, state):
        full = np.repeat(self.start[:, None], state.shape[1], axis=1) if state.ndim == 2 else self.start.copy()
        full[self.moving] = state[:len(self.moving)]
        return full

    def _slope(self, network):
        def slope(_, state):
            n = len(self.moving)
            power = network.power(self.size * np.exp(1j * self._angles(state)))[self.moving]
            return np.r_[self.w0 * state[n:], (self.pm[self.moving] - power - self.d * state[n:]) / (2 * self.h)]
        return slope

    def counted(self, slope, phase, begin, end):
        """The slope, until the study has cost more than it may. Without this the time limit of the service ends it without a reason."""
        last = [begin, self.effort]

        def count(t, state):
            self.effort += 1
            if self.effort - last[1] == PACE:
                if "instead" in self.METHOD and PACE * (end - begin) > EFFORT * (t - last[0]):
                    raise _Stuck
                last[:] = t, self.effort
            if self.effort > EFFORT:
                raise StudyError(f"The simulation was stopped {phase}, at {t:.4f} s of {end:.4f} s, after {EFFORT:,} steps of calculation, so nothing is known about stability. "
                                 "A control that is much faster than the machine and has a high gain does this. Check its time constants, shorten the study, or switch the search for the critical time off")
            return slope(t, state)
        return count

    def spread(self, angles, groups):
        """Largest angle between two machines that are still connected."""
        return max((np.ptp(angles[g], axis=0) for g in groups if len(g) > 1), key=np.max, default=np.zeros(angles.shape[1:]))

    def run(self, clearing, duration, points=0):
        """(stable, times, states). Stops as soon as two machines are out of step."""
        def lost(groups):
            def event(_, state):
                return PULL_OUT - float(np.max(self.spread(self._angles(state), groups)))
            event.terminal = True
            return event

        state, times, states = self.begin(), [], []
        whole = [list(range(len(self.machines)))]
        for phase, network, groups, begin, end in (("during the fault", self.during, whole, 0.0, clearing), ("after clearing", self.after, self.groups, clearing, clearing + duration)):
            wanted = np.linspace(begin, end, max(2, int(points * (end - begin) / (clearing + duration)) + 2)) if points else None

            def integrate(phase=phase, network=network, groups=groups, begin=begin, end=end, state=state, wanted=wanted):
                method = {k: v for k, v in self.METHOD.items() if k != "instead"}
                return solve_ivp(self.counted(self._slope(network), phase, begin, end), (begin, end), state, **method, t_eval=wanted, events=lost(groups))

            try:
                part = integrate()
            except _Stuck:
                self.METHOD = self.METHOD["instead"]  # for the rest of this study, so the search does not meet it again each time
                part = integrate()
            # SciPy can return empty Python lists, not arrays, if the first step fails with t_eval.
            t, y = np.asarray(part.t), np.asarray(part.y)
            usable = t.ndim == 1 and t.size > 0 and y.shape == (len(state), t.size)
            finite = usable and bool(np.all(np.isfinite(t)) and np.all(np.isfinite(y)))
            reached_end = finite and abs(t[-1] - end) <= 1e-9 * max(1.0, end)
            if not part.success or part.status not in (0, 1) or not finite or (part.status == 0 and not reached_end):
                reached = f"{t[-1]:.4f} s" if t.ndim == 1 and t.size and np.isfinite(t[-1]) else f"{begin:.4f} s"
                reason = str(part.message) if part.status == -1 or not part.success else "No usable finite trajectory" if not finite else "The end of the simulation was not reached"
                raise StudyError(f"The simulation failed {phase}, at about {reached} of {end:.4f} s, so nothing is known about stability. " + reason)
            times.append(t)
            states.append(y)
            if part.status == 1:
                return False, times, states
            state = y[:, -1]
        return True, times, states


class _Motion(_Swing):
    """The same run with rotor circuits and controls in some of the machines."""

    # Regulators are a thousand times faster than rotors. When a regulator with a short time constant reaches its limit, LSODA can
    # keep the tiny step it chose there and never arrive. Radau does not. At these tolerances its angles agree with DOP853 at 1e-9 to
    # six digits, for about twice the work.
    METHOD = {"method": "LSODA", "rtol": 1e-7, "atol": 1e-8, "instead": {"method": "Radau", "rtol": 1e-6, "atol": 1e-7}}

    def __init__(self, machines, during, after, groups, w0, before, voltage):
        super().__init__([m | {"h": m["h"] if m["rotor"] is None else None} for m in machines], during, after, groups, w0)
        self.full = np.array([j for j, m in enumerate(machines) if m["rotor"] is not None])
        self.plain = np.array([j for j, m in enumerate(machines) if m["rotor"] is None], dtype=int)
        self.rotors, self.before = Rotors([machines[j]["rotor"] | {"id": machines[j]["id"], "h": machines[j]["h"], "d": machines[j]["d"]} for j in self.full], w0), before
        nodes = [before.index[machines[j]["node"]] for j in self.full]
        self.rest = self.rotors.start(voltage[nodes], np.array([machines[j]["s"] for j in self.full]))
        self.mask = self.rotors.used()
        self.own = np.array([machines[j]["y"] for j in self.moving])
        # What one slope needs of each network. A study takes a hundred thousand slopes, so this is cut out once.
        self.parts = {id(n): self._parts(n) for n in (during, after, before)}

    def _parts(self, network):
        """Voltages at the detailed machines per unit of their own currents and of the other sources, and at the moving simple machines."""
        at = [network.at[j] for j in self.full]
        return network.v[np.ix_(at, self.full)], network.v[np.ix_(at, self.plain)], network.v[[network.at[j] for j in self.moving]]

    def begin(self):
        return np.r_[self.start[self.moving], np.zeros(len(self.moving)), self.rest[self.mask]]

    def unpack(self, state):
        full = self.rest.copy()
        full[self.mask] = state[2 * len(self.moving):]
        return full

    def _angles(self, state):
        if state.ndim == 2:
            return np.stack([self._angles(column) for column in state.T], axis=1)
        angles = super()._angles(state)
        angles[self.full] = self.unpack(state)[AT["angle"]]
        return angles

    def speeds(self, states):
        turning = np.stack([self.unpack(column)[AT["speed"]] for column in states.T], axis=1)
        return super().speeds(states) | {j: turning[k] for k, j in enumerate(self.full)}

    def evaluate(self, network, state):
        """(slope, source vector, quantities of the detailed machines)."""
        n, rotor = len(self.moving), self.unpack(state)
        source = np.zeros(len(self.machines), dtype=complex)
        source[self.plain] = (self.size * np.exp(1j * super()._angles(state)))[self.plain]
        detailed, simple, mine = self.parts[id(network)]
        slope, current, seen = self.rotors.slopes(rotor, detailed, simple @ source[self.plain])
        source[self.full] = current
        if n:
            power = (source[self.moving] * np.conj(self.own * (source[self.moving] - mine @ source))).real
            swing = np.concatenate((self.w0 * state[n:2 * n], (self.pm[self.moving] - power - self.d * state[n:2 * n]) / (2 * self.h)))
        else:
            swing = np.zeros(0)
        return np.concatenate((swing, slope[self.mask])), source, seen

    def _slope(self, network):
        return lambda _, state: self.evaluate(network, state)[0]

    def modes(self):
        """Eigenvalues of the undisturbed plant, from central differences around the steady state."""
        state, slope = self.begin(), self._slope(self.before)
        step = 1e-6 * np.maximum(1, np.abs(state))
        a = np.array([(slope(0, state + e) - slope(0, state - e)) / (2 * h) for e, h in zip(np.diag(step), step, strict=True)]).T
        if not np.all(np.isfinite(a)):
            raise StudyError("The oscillations of the plant cannot be found, because a machine or control constant takes the numbers out of range")
        return np.linalg.eigvals(a)


def transient_stability_study(model, command, grid_ids, progress):
    snapshot, notes = prepared(model, grid_ids)
    base = solve_nr(snapshot, Options(1e-6 * snapshot.base_mva, 50))
    if not base.valid:
        raise StudyError("The load flow before the fault does not converge: " + "; ".join(base.diagnostics))
    place = snapshot.terminal_to_node.get(command["fault_terminal_id"])
    if place is None or not np.isfinite(base.voltage[place]):
        raise StudyError(f"{command['fault_terminal_id']} has no supply in this study, so a fault there changes nothing")
    machines, loads = machines_at_start(model, snapshot, base.voltage, command)
    if not any(m["h"] is not None for m in machines):
        raise StudyError("No synchronous machine is in service")
    if len(machines) < 2:
        raise StudyError("One machine alone cannot fall out of step. The study needs a second machine or a grid")
    opened = set(command["opened_element_ids"])
    changed = {kind: [r | {"out_of_service": True} if r["id"] in opened else r for r in model[kind]] for kind in ("lines", "transformers_2w", "transformers_3w", "series_reactors")}
    outcome = compile_model(model | changed, grid_ids)
    if outcome.value is None:
        raise StudyError(diagnostics=outcome.diagnostics)
    later = outcome.value
    z = command["fault_r_ohm"] * snapshot.base_mva / float(snapshot.nominal_kv[place]) ** 2
    frequency = _frequency(model, command["fault_terminal_id"])
    during = _State(snapshot, loads, machines, (snapshot.node_ids[place], z))
    kept = {name: y for name, y in loads.items() if name in later.node_ids}
    after = _State(later, kept, machines)
    groups = _groups(later, machines)
    messages, modes = _split(groups, machines), []
    if any(m["rotor"] for m in machines):
        try:
            swing = _Motion(machines, during, after, groups, 2 * math.pi * frequency, _State(snapshot, loads, machines), base.voltage)
        except RotorError as problem:
            raise StudyError(str(problem)) from None
        modes = _oscillations(swing)
    else:
        swing = _Swing(machines, during, after, groups, 2 * math.pi * frequency)
    clearing, duration = command["clearing_s"], command["duration_s"] - command["clearing_s"]
    stable, times, states = swing.run(clearing, duration, POINTS)
    critical = None
    if command["find_critical_time"]:
        try:
            critical = _critical(swing, command["duration_s"], progress)
        except StudyError as problem:
            raise StudyError(f"The critical clearing time cannot be found. {problem} Switch the search off to see the given fault alone") from None
    dead = without_supply(model, {"terminals": [{"terminal_id": t, "supplied": bool(np.isfinite(base.voltage[k]))} for t, k in snapshot.terminal_to_node.items()]})
    return _present(command, model, snapshot, later, base.voltage, machines, swing, stable, times, states, critical, messages, dead, modes), notes


def _frequency(model, terminal):
    grid = next(t["grid_id"] for t in model["terminals"] if t["id"] == terminal)
    return next(g["frequency_hz"] for g in model["grids"] if g["id"] == grid)


def _split(groups, machines):
    if len(groups) < 2:
        return []
    return ["Opening the elements splits the network. Machines are compared only inside each part: " + " | ".join(", ".join(machines[j]["id"] for j in g) for g in groups)]


def _critical(swing, longest, progress):
    """(longest stable fault, shortest unstable fault) by bisection; the second is None when even the longest is stable."""
    if swing.run(longest, longest)[0]:
        return longest, None
    low, high = 0.0, longest
    for k in range(40):
        middle = (low + high) / 2
        if swing.run(middle, longest)[0]:
            low = middle
        else:
            high = middle
        progress(k + 1, 40, f"critical time between {low:.4f} and {high:.4f} s")
        if high - low < 1e-4:
            break
    return low, high


def _oscillations(swing):
    """[(frequency in Hz or None, damping ratio, growth per second)] of the undisturbed plant, the least damped first."""
    values = swing.modes()
    found = [(abs(e.imag) / (2 * math.pi), -e.real / abs(e), e.real) for e in values if e.imag > 0.05 * 2 * math.pi]
    # A real root near zero is the free angle of a plant without a grid, not an instability.
    found += [(None, None, e.real) for e in values if abs(e.imag) <= 0.05 * 2 * math.pi and e.real > 0.02]
    return sorted(found, key=lambda m: -1 if m[1] is None else m[1])


def _present(command, model, snapshot, later, before, machines, swing, stable, times, states, critical, messages, dead, modes):
    moving = [j for j, m in enumerate(machines) if m["h"] is not None]
    detailed = isinstance(swing, _Motion)
    t = np.concatenate(times)
    joined = np.hstack(states)
    angles = swing._angles(joined)
    split = len(times[0])
    seen = None
    if detailed:
        steps = [swing.evaluate(swing.during if k < split else swing.after, column) for k, column in enumerate(joined.T)]
        forces, seen = np.array([s[1] for s in steps]).T, np.array([s[2] for s in steps])  # (time, quantity, machine)
    else:
        forces = swing.size[:, None] * np.exp(1j * angles)
    speeds = swing.speeds(joined)
    volts_during = np.abs(swing.during.v @ forces[:, :split])
    volts_after = np.abs(swing.after.v @ forces[:, split:])
    fixed = [j for j, m in enumerate(machines) if m["h"] is None]
    # With a grid the angles are drawn against it, otherwise against the centre of inertia.
    if fixed:
        zero = angles[fixed[0]]
        against = machines[fixed[0]]["id"]
    else:
        weight = np.array([machines[j]["h"] * (machines[j]["rotor"] or {"share": 1})["share"] for j in moving])
        zero = (weight[:, None] * angles[moving]).sum(axis=0) / weight.sum()
        against = "the centre of inertia"
    degrees = np.degrees(angles - zero)
    names = [machines[j]["id"] for j in moving]
    violations = list(dead)
    if not stable:
        violations.append({"element_id": command["fault_terminal_id"], "kind": "machines fall out of step after this fault", "value": command["clearing_s"], "limit": critical[0] if critical else command["clearing_s"], "unit": "s"})
    summary = [fact("Outcome", "stable" if stable else "out of step"), fact("Fault cleared after", command["clearing_s"], "s"), fact("Largest angle between machines", math.degrees(float(np.max(swing.spread(angles, swing.groups if stable else [list(range(len(machines)))])))), "deg", 1)]
    if critical:
        summary.append(fact("Critical clearing time", critical[0], "s", 4))
        if critical[1] is None:
            messages = [*messages, f"Even a fault of {critical[0]:g} s stays stable, so the critical time is longer than the simulated time"]
    if not stable:
        summary.append(fact("Out of step at", float(t[-1]), "s"))
    rows = []
    for j, name in zip(moving, names, strict=True):
        rows.append((name, [name, float(degrees[j, 0]), float(degrees[j].max()), float(degrees[j].min()), float(100 * np.abs(speeds[j]).max()), None if machines[j]["rotor"] else machines[j]["force"]]))
    tables, charts = [], []
    if detailed:
        full = [machines[j]["id"] for j in swing.full]
        for k, (title, unit) in enumerate((("Terminal voltage of the machines", "pu"), ("Field voltage", "pu"), ("Turbine power", "pu of the machine"), ("Air-gap torque", "pu of the machine"))):
            charts.append(chart(title, axis("Time", "s"), axis(title, unit), [(name, t, seen[:, k, i]) for i, name in enumerate(full)]))
        tables.append(table("Oscillations of the undisturbed plant", [column("Frequency", "Hz"), column("Damping ratio", "%", 1), column("Growth", "1/s")],
                            [(None, [f, None if d is None else 100 * d, g]) for f, d, g in modes[:12]], "The least damped first. A positive growth means that the plant cannot stand still even without a fault; below 3 to 5 % damping it swings for a long time."))
        for f, _, growth in modes:
            if growth > 1e-4:
                violations.append({"element_id": names[0], "kind": "grows without any fault" if f is None else f"an oscillation of {f:.2f} Hz grows without any fault", "value": growth, "limit": 0.0, "unit": "1/s"})
        swings = [m for m in modes if m[0]]
        if swings:
            summary.append(fact("Least damped oscillation", 100 * swings[0][1], f"% at {swings[0][0]:.2f} Hz", 1))
    lowest = []
    for terminal, node in snapshot.terminal_to_node.items():
        if not np.isfinite(before[node]):
            continue
        behind = later.terminal_to_node.get(terminal)
        lowest.append((terminal, [terminal, float(abs(before[node])), float(volts_during[node].min()), float(volts_after[behind].min()) if behind is not None and volts_after.size else None, float(volts_after[behind, -1]) if behind is not None and volts_after.size else None]))
    return {
        "method": "rotor_circuits" if detailed else "classical_model", "limits_checked": True, "violations": violations, "messages": messages, "summary": summary,
        "tables": [
            table("Rotor angles", [column("Machine"), column("Before", "deg", 1), column("Largest", "deg", 1), column("Smallest", "deg", 1), column("Largest speed deviation", "%"), column("Voltage behind reactance", "pu", 4)], rows, f"Angles against {against}."),
            table("Voltages", [column("Terminal"), column("Before", "pu"), column("Lowest during the fault", "pu"), column("Lowest afterwards", "pu"), column("At the end", "pu")], lowest),
            *tables,
        ],
        "charts": [chart("Rotor angle", axis("Time", "s"), axis(f"Angle against {against}", "deg"), [(name, t, degrees[j]) for j, name in zip(moving, names, strict=True)]),
                   chart("Speed deviation", axis("Time", "s"), axis("Speed deviation", "%"), [(name, t, 100 * speeds[j]) for j, name in zip(moving, names, strict=True)]), *charts],
        "working": [*(["d(flux)/dt = w0 (field voltage - R i) for the field and every damper; the stator sees them behind Xd'' and Xq''"] if detailed else []), "2 H d(dw)/dt = Pm - Pe - D dw, d(angle)/dt = w0 dw", "Pe = Re(E conj(Y E)) with the network reduced to the machine voltages", "Out of step: two connected machines more than 180 degrees apart"],
        "assumptions": DETAILED if detailed else ASSUMPTIONS,
    }


__all__ = ["transient_stability_study"]
