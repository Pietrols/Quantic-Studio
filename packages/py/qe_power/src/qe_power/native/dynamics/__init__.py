"""Transient stability with the classical machine model (WP-3.31).

Do the machines stay in step after a fault? Each machine is a constant voltage E' behind its transient reactance, turning
with the rotor:

    d(angle)/dt = w0 dw           2 H d(dw)/dt = Pm - Pe - D dw           (per unit of the machine)
    Pe_i = Re(E_i conj(sum of Y_ik E_k))

Loads are admittances, so the network between the machines reduces to one small matrix Y for each of the three states:
before, during and after the fault.

Method: Kundur, Power System Stability and Control (1994), chapter 13: equation 13.3 (page 830), example 13.1 (pages 844
to 848) and section 13.3.2 on the classical model.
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

from .setup import machines_at_start

PULL_OUT = math.pi  # two machines more than 180 degrees apart are out of step
POINTS = 400
ASSUMPTIONS = [
    "Classical model: constant voltage behind the transient reactance and constant turbine power. It covers the first swing, about one second, not the slow damping afterwards",
    "Voltage regulators and governors are left out. Fast regulators usually help the first swing",
    "Loads, motors and converters are constant impedances from the moment the fault starts",
    "External grids are infinite sources behind their short-circuit impedance. The fault is three-phase",
]


class _State:
    """The network reduced to the machine voltages: currents = y E, and terminal voltages = v E."""

    def __init__(self, snapshot, loads, machines, fault=None):
        size, y = len(snapshot.node_ids), build_ybus(snapshot).tolil()
        index = {name: k for k, name in enumerate(snapshot.node_ids)}
        for name, admittance in loads.items():
            y[index[name], index[name]] += admittance
        at = [index[m["node"]] for m in machines]
        for m, k in zip(machines, at, strict=True):
            y[k, k] += m["y"]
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
                drive[place[k], j] = own[j]
        self.v = np.zeros((size, len(machines)), dtype=complex)
        self.v[keep] = inner.solve(drive)
        self.y = np.diag(own) - own[:, None] * self.v[at]
        self.index = index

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


class _Swing:
    def __init__(self, machines, during, after, groups, w0):
        self.machines, self.during, self.after, self.groups, self.w0 = machines, during, after, groups, w0
        self.size = np.array([m["force"] for m in machines])
        self.start = np.array([m["angle"] for m in machines])
        self.pm = np.array([m["pm"] for m in machines])
        self.moving = np.array([j for j, m in enumerate(machines) if m["h"] is not None])
        self.h = np.array([machines[j]["h"] for j in self.moving])
        self.d = np.array([machines[j]["d"] for j in self.moving])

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

        state, times, states = np.r_[self.start[self.moving], np.zeros(len(self.moving))], [], []
        whole = [list(range(len(self.machines)))]
        for network, groups, begin, end in ((self.during, whole, 0.0, clearing), (self.after, self.groups, clearing, clearing + duration)):
            wanted = np.linspace(begin, end, max(2, int(points * (end - begin) / (clearing + duration)) + 2)) if points else None
            part = solve_ivp(self._slope(network), (begin, end), state, method="DOP853", rtol=1e-9, atol=1e-10, t_eval=wanted, events=lost(groups))
            times.append(part.t)
            states.append(part.y)
            if part.status == 1:
                return False, times, states
            state = part.y[:, -1]
        return True, times, states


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
    swing = _Swing(machines, during, after, groups, 2 * math.pi * frequency)
    messages = _split(groups, machines)
    clearing, duration = command["clearing_s"], command["duration_s"] - command["clearing_s"]
    stable, times, states = swing.run(clearing, duration, POINTS)
    critical = None
    if command["find_critical_time"]:
        critical = _critical(swing, command["duration_s"], progress)
    dead = without_supply(model, {"terminals": [{"terminal_id": t, "supplied": bool(np.isfinite(base.voltage[k]))} for t, k in snapshot.terminal_to_node.items()]})
    return _present(command, model, snapshot, later, base.voltage, machines, swing, stable, times, states, critical, messages, dead), notes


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


def _present(command, model, snapshot, later, before, machines, swing, stable, times, states, critical, messages, dead):
    moving, n = swing.moving, len(swing.moving)
    t = np.concatenate(times)
    joined = np.hstack(states)
    angles = swing._angles(joined)
    forces = swing.size[:, None] * np.exp(1j * angles)
    split = len(times[0])
    volts_during = np.abs(swing.during.v @ forces[:, :split])
    volts_after = np.abs(swing.after.v @ forces[:, split:])
    fixed = [j for j, m in enumerate(machines) if m["h"] is None]
    # With a grid the angles are drawn against it, otherwise against the centre of inertia.
    if fixed:
        zero = angles[fixed[0]]
        against = machines[fixed[0]]["id"]
    else:
        zero = (swing.h[:, None] * angles[moving]).sum(axis=0) / swing.h.sum()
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
        rows.append((name, [name, float(degrees[j, 0]), float(degrees[j].max()), float(degrees[j].min()), float(100 * np.abs(joined[n + list(moving).index(j)]).max()), machines[j]["force"]]))
    lowest = []
    for terminal, node in snapshot.terminal_to_node.items():
        if not np.isfinite(before[node]):
            continue
        behind = later.terminal_to_node.get(terminal)
        lowest.append((terminal, [terminal, float(abs(before[node])), float(volts_during[node].min()), float(volts_after[behind].min()) if behind is not None and volts_after.size else None, float(volts_after[behind, -1]) if behind is not None and volts_after.size else None]))
    return {
        "method": "classical_model", "limits_checked": True, "violations": violations, "messages": messages, "summary": summary,
        "tables": [
            table("Rotor angles", [column("Machine"), column("Before", "deg", 1), column("Largest", "deg", 1), column("Smallest", "deg", 1), column("Largest speed deviation", "%"), column("Voltage behind reactance", "pu", 4)], rows, f"Angles against {against}."),
            table("Voltages", [column("Terminal"), column("Before", "pu"), column("Lowest during the fault", "pu"), column("Lowest afterwards", "pu"), column("At the end", "pu")], lowest),
        ],
        "charts": [chart("Rotor angle", axis("Time", "s"), axis(f"Angle against {against}", "deg"), [(name, t, degrees[j]) for j, name in zip(moving, names, strict=True)]),
                   chart("Speed deviation", axis("Time", "s"), axis("Speed deviation", "%"), [(name, t, 100 * joined[n + k]) for k, name in enumerate(names)])],
        "working": ["2 H d(dw)/dt = Pm - Pe - D dw, d(angle)/dt = w0 dw", "Pe = Re(E conj(Y E)) with the network reduced to the machine voltages", "Out of step: two connected machines more than 180 degrees apart"],
        "assumptions": ASSUMPTIONS,
    }


__all__ = ["transient_stability_study"]
