"""Dynamic motor starting (WP-3.22).

The electrical transient is far shorter than the run-up, so the network is in steady state at every speed:

    for each speed from standstill:
        solve the load flow with the motor as the impedance Z(slip) of its starter
        air-gap torque from the solved terminal voltage
    J dw/dt = T_motor(w) - T_load(w)      so      t = integral of J dw / (T_motor - T_load)
"""
import math
from dataclasses import replace

import numpy as np

from qe_power.native.core.equipment import resolve
from qe_power.native.guard import below
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.study import StudyError, axis, chart, column, fact, prepared, table

from .machine import motor_from

SPEEDS = 160  # load flows per starting stage
STEPS = 4000  # integration points per stage
ASSUMPTIONS = [
    "The network is in steady state at every speed; the electrical transient of the first cycles is not shown",
    "The motor follows its nameplate at standstill, at rated speed and at breakdown torque; between them its resistance and reactance change linearly with slip",
    "Magnetising current is neglected, so the current near rated speed is a little low",
    "Other loads and motors keep the behaviour of the load flow. Tap changers do not move during the start",
]


def _stages(command, zbase):
    """(name, multiplier of the motor impedance, added reactance, end speed), on the motor rating. A star connection has three times the impedance."""
    turn = command.get("changeover_speed_percent", 0) / 100
    first = {"star_delta": ("star", 3.0, 0.0), "autotransformer": ("autotransformer", (100 / command.get("autotransformer_tap_percent", 100)) ** 2, 0.0),
             "series_reactor": ("reactor", 1.0, command.get("reactor_ohm", 0) / zbase)}.get(command["starter"])
    full = ("full voltage", 1.0, 0.0, 1.0)
    return [(*first, turn), full] if first else [full]


class _Network:
    """The study network with the starting motor replaced by an impedance."""

    def __init__(self, model, command, grid_ids):
        row = next(m for m in model["asynchronous_machines"] if m["id"] == command["motor_id"])
        if row.get("out_of_service"):
            raise StudyError(f"{row['id']} is out of service in this scenario; put it in service to start it")
        quiet = model | {"asynchronous_machines": [m for m in model["asynchronous_machines"] if m is not row]}
        self.snapshot, self.notes = prepared(quiet, grid_ids)
        self.terminal = row["bus"]["terminal"]
        if self.terminal not in self.snapshot.terminal_to_node:
            raise StudyError(f"{row['id']}: its terminal is not in service in this study")
        self.node, self.voltage = self.snapshot.terminal_to_node[self.terminal], None
        self.options = Options(1e-6, 30)
        grid = next(t["grid_id"] for t in model["terminals"] if t["id"] == self.terminal)
        self.frequency = next(g["frequency_hz"] for g in model["grids"] if g["id"] == grid)
        self.data = resolve(model, "asynchronous_machines", row)

    def solve(self, admittance):
        shot = self.snapshot if admittance is None else replace(self.snapshot, shunts=(*self.snapshot.shunts, (self.node, admittance)))
        result = solve_nr(shot, self.options, self.voltage)
        if result.valid:
            self.voltage = result.voltage
        return result.voltage if result.valid else None


def motor_starting_study(model, command, grid_ids, progress):
    net = _Network(model, command, grid_ids)
    try:
        motor = motor_from(net.data, command, net.frequency)
    except StudyError:
        raise
    except ValueError as exc:
        raise StudyError(f"{command['motor_id']}: {exc}") from exc
    base, kv = net.snapshot.base_mva, float(net.snapshot.nominal_kv[net.node])
    to_system = base / motor.rated_mva * (motor.rated_kv / kv) ** 2  # motor per unit to network per unit
    zbase = kv ** 2 / base
    idle = net.solve(None)
    if idle is None:
        raise StudyError("The load flow before the start does not converge")
    if not np.isfinite(idle[net.node]):
        raise StudyError(f"{command['motor_id']}: {net.terminal} has no supply, so the motor cannot start")
    names = [t for t, k in net.snapshot.terminal_to_node.items() if np.isfinite(idle[k])]
    dead = [t for t in net.snapshot.terminal_to_node if t not in names]
    place = [net.snapshot.terminal_to_node[t] for t in names]
    lowest, stages = np.abs(idle[place]), _stages(command, zbase * to_system)
    inertia, w_sync = command["inertia_kgm2"], motor.synchronous
    unit_torque = motor.rated_mva * 1e6 / w_sync  # Nm for one per unit of air-gap power
    rated_torque, rated_speed = motor.rated_torque * unit_torque, (1 - motor.rated_slip)

    def load(speed):
        rise = (np.asarray(speed) / rated_speed) ** command["load_exponent"]
        return rated_torque / 100 * (command["load_breakaway_percent"] + (command["load_torque_percent"] - command["load_breakaway_percent"]) * rise)

    speed, clock, status, messages, history, first = 0.0, 0.0, "running up", [], [], None
    for number, (name, factor, extra, end) in enumerate(stages):
        last = min(end, 1 - motor.rated_slip / 50)
        grid = 1 - np.geomspace(1 - speed, 1 - last, SPEEDS)
        torque, current, volts = np.empty(SPEEDS), np.empty(SPEEDS), np.empty((SPEEDS, len(names)))
        for k, n in enumerate(grid):
            slip = 1 - n
            z = (motor.impedance(slip) * factor + 1j * extra) * to_system
            solved = net.solve(1 / z)
            if solved is None:
                raise StudyError(f"No load flow solution at {100 * n:.0f} % speed: the network cannot carry the starting current")
            v = abs(solved[net.node])
            amperes = v / abs(z)
            torque[k] = amperes ** 2 * (motor.r2_at(slip) / slip) * factor * to_system * base * 1e6 / w_sync
            current[k], volts[k] = amperes * base / math.sqrt(3) / kv, np.abs(solved[place])
            progress(number * SPEEDS + k + 1, len(stages) * SPEEDS, f"{name}, {100 * n:.0f} % speed")
        first = first or (torque[0], current[0], volts[0])
        # Both grids are denser towards synchronous speed, where torque changes fastest.
        fine = 1 - np.geomspace(1 - grid[0], 1 - grid[-1], STEPS)
        surplus = np.interp(fine, grid, torque) - load(fine)
        stop = int(np.argmax(surplus <= 0)) if np.any(surplus <= 0) else STEPS
        if stop == 0:
            status = "does not start" if speed == 0 else "stalls"
            history.append((name, clock, grid[:1], np.array([clock]), torque[:1], current[:1], volts[:1]))
            break
        if stop < STEPS:  # it settles where the curves meet; the last approach takes for ever, so stop at 99.9 % of it
            stop = max(2, int(np.searchsorted(fine[:stop], fine[0] + 0.999 * (fine[stop - 1] - fine[0]))))
        path = fine[:stop]
        pace = inertia * w_sync / surplus[:stop]
        times = clock + np.r_[0, np.cumsum((pace[1:] + pace[:-1]) / 2 * np.diff(path))]
        history.append((name, clock, path, times, np.interp(path, grid, torque), np.interp(path, grid, current),
                        np.column_stack([np.interp(path, grid, volts[:, j]) for j in range(len(names))])))
        lowest = np.minimum(lowest, history[-1][6].min(axis=0))
        speed, clock = float(path[-1]), float(times[-1])
        settled = stop < STEPS
        if settled and number + 1 < len(stages):
            status = "stalls"
            messages.append(f"The motor settles at {100 * speed:.1f} % speed on {name} and never reaches the changeover at {100 * end:g} %")
            break
        if number + 1 == len(stages):
            status = "started" if speed > 1 - max(3 * motor.rated_slip, 0.05) else "stalls"
    if status == "does not start":
        messages.append("The starting torque is below the breakaway torque of the load")
    elif status == "stalls" and not messages:
        messages.append(f"The motor hangs at {100 * speed:.1f} % speed, where its torque only just carries the load")
    lowest = np.minimum(lowest, first[2])
    if dead:
        messages.append(f"Without supply, before and during the start: {', '.join(dead)}")
    lost = without_supply(model, {"terminals": [{"terminal_id": t, "supplied": t in names} for t in net.snapshot.terminal_to_node]})
    return _present(lost, command, motor, net, names, idle, place, lowest, history, first, status, messages, clock, speed, rated_torque, load), net.notes


def _present(lost, command, motor, net, names, idle, place, lowest, history, first, status, messages, clock, speed, rated_torque, load):
    limit, before = command["min_voltage_pu"], np.abs(idle[place])
    violations = lost + [{"element_id": t, "kind": "voltage while starting", "value": float(v), "limit": limit, "unit": "pu"} for t, v in zip(names, lowest, strict=True) if limit is not None and below(v, limit)]
    if status != "started":
        violations.append({"element_id": motor.id, "kind": status, "value": 100 * speed, "limit": 100 * (1 - motor.rated_slip), "unit": "% speed"})
    own = names.index(net.terminal)
    rated_ka = motor.rated_mva / math.sqrt(3) / motor.rated_kv
    stage_rows = [(motor.id, [name, t0, float(times[-1]), 100 * float(path[0]), 100 * float(path[-1]), float(np.max(amperes)), float(np.min(torque - load(path)))]) for name, t0, path, times, torque, amperes, _ in history]
    trace = {"t": [], "n": [], "i": [], "u": []}
    for _, _, path, times, _, amperes, volts in history:
        some = np.unique(np.linspace(0, len(path) - 1, 200).astype(int))  # enough for a chart
        for key, values in (("t", times), ("n", 100 * path), ("i", amperes / rated_ka), ("u", volts[:, own])):
            trace[key].extend(values[some])
    slips = np.geomspace(1, motor.rated_slip / 5, 200)
    return {
        "method": "steady_state_run_up", "limits_checked": True, "violations": violations, "messages": messages,
        "summary": [fact("Outcome", status), fact("Run-up time", clock if status == "started" else None, "s", 2), fact("Final speed", speed * motor.synchronous * 30 / math.pi, "rpm", 1),
                    fact("Current at standstill", first[1], "kA"), fact("Torque at standstill", 100 * first[0] / rated_torque, "% of rated", 1),
                    fact("Lowest voltage at the motor", float(lowest[own]), "pu", 4), fact("Load torque at standstill", 100 * float(load(0.0)) / rated_torque, "% of rated", 1)],
        "tables": [
            table("Voltage while starting", [column("Terminal"), column("Before", "pu", 4), column("Lowest", "pu", 4), column("Drop", "%", 2)],
                  [(t, [t, float(a), float(b), 100 * float(a - b)]) for t, a, b in zip(names, before, lowest, strict=True)]),
            table("Stages", [column("Connection"), column("From", "s", 2), column("To", "s", 2), column("From speed", "%", 1), column("To speed", "%", 1), column("Largest current", "kA"), column("Smallest surplus torque", "Nm", 0)], stage_rows),
            table("Motor model", [column("Quantity"), column("At standstill", "pu", 4), column("At synchronous speed", "pu", 4)], [
                (motor.id, ["Stator resistance R1", motor.r1, motor.r1]), (motor.id, ["Rotor resistance R2", motor.r2[1], motor.r2[0]]), (motor.id, ["Leakage reactance X", motor.x[1], motor.x[0]])],
                "Per unit of the motor rating."),
        ],
        "charts": [
            chart("Speed", axis("Time", "s"), axis("Speed", "%"), [("speed", trace["t"], trace["n"])]),
            chart("Line current", axis("Time", "s"), axis("Current", "x rated"), [("current", trace["t"], trace["i"])]),
            chart("Voltage at the motor", axis("Time", "s"), axis("Voltage", "pu"), [("voltage", trace["t"], trace["u"])]),
            chart("Torque at full voltage", axis("Speed", "%"), axis("Torque", "% of rated"), [
                ("motor", 100 * (1 - slips), 100 * motor.airgap_power(slips, 1) / motor.rated_torque), ("load", 100 * (1 - slips), 100 * load(1 - slips) / rated_torque)]),
        ],
        "working": ["Z(s) = R1 + R2(s) / s + j X(s)", "T = I^2 R2(s) / (s w_sync)", "J dw/dt = T_motor - T_load"], "assumptions": ASSUMPTIONS,
    }
