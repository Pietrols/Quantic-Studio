"""Outer control loop shared by every AC method (PLAN.md WP-3.10 and WP-3.12).

solve the network with the present control state
repeat up to max_iterations_outer:
    1. a machine outside its reactive limit  -> hold Q at the limit (largest violation only)
    2. a limited machine that could regulate again -> return it to voltage control
    3. each transformer outside its band -> one tap step toward the band
    nothing to do -> converged
    control state seen before -> stop: the controls are hunting
    solve again from the last voltages
"""
from dataclasses import replace

import numpy as np

from qe_power.native.core import move_tap

from ..islands import Result
from ..loads import Demand
from .taps import tap_moves

RELEASE_PU = 1e-6  # numerical margin so rounding does not toggle a limited machine


def with_controls(snapshot, options, v0, solve):
    limited, seen, trace, notes, total = {}, set(), [], [], 0
    original = snapshot
    for outer in range(options.max_iterations_outer + 1):
        result = solve(snapshot, v0)
        total += result.iterations
        trace += [{**entry, "outer": outer} for entry in result.trace] if outer or trace else result.trace
        if not result.valid:
            return replace(result, iterations=total, trace=trace, diagnostics=notes + result.diagnostics,
                           state=_state(snapshot, limited))
        actions, notes = [], []
        if options.consider_q_limits:
            changed = _reactive_limits(original, snapshot, options, result.voltage, limited)
            if changed:
                snapshot, limited, text = changed
                actions.append(text)
        if not actions and options.automatic_tap_adjustment == "stepped":
            moves, notes = tap_moves(snapshot, np.abs(result.voltage))
            for control, position in moves:
                snapshot = move_tap(snapshot, control, position)
                actions.append(f"{control.id} tap {control.position} to {position}")
        if not actions:
            return replace(result, iterations=total, trace=trace, diagnostics=notes, state=_state(snapshot, limited))
        trace = [*trace[:-1], {**trace[-1], "control_actions": actions}]
        key = (tuple(sorted((g, side) for g, (side, _) in limited.items())), tuple(t.position for t in snapshot.taps))
        if key in seen:
            return _stopped(snapshot, limited, total, trace, "Controls are hunting between the same states: " + "; ".join(actions))
        seen.add(key)
        v0 = result.voltage
    return _stopped(snapshot, limited, total, trace, "Outer iteration budget exhausted while controls were still moving: " + "; ".join(actions))


def _stopped(snapshot, limited, total, trace, text):
    return Result("not_converged", False, None, total, trace, [text], {}, _state(snapshot, limited))


def _state(snapshot, limited):
    return {"tap_positions": {t.id: t.position for t in snapshot.taps},
            "at_reactive_limit": {snapshot.node_ids[g]: side for g, (side, _) in limited.items()}}


def machine_q(snapshot, voltage, y, voltage_dependent=True):
    """Reactive output of the regulating machines at each node, per unit."""
    injected = (voltage * np.conj(y @ voltage)).imag
    return injected - Demand(snapshot, voltage_dependent).specified(np.abs(voltage))[1]


def _reactive_limits(original, snapshot, options, voltage, limited):
    """Change at most one node: clamp the largest violation, else release one machine."""
    from qe_power.native.core import build_ybus

    output = machine_q(snapshot, voltage, build_ybus(snapshot), options.load_voltage_dependency)
    regulating = [i for i, kind in enumerate(snapshot.kinds) if kind == "pv"]
    tolerance = options.tolerance_mva / snapshot.base_mva
    excess = {}
    for g in regulating:
        over, under = output[g] - snapshot.q_high[g], snapshot.q_low[g] - output[g]
        if max(over, under) > tolerance:
            excess[g] = (over, "max") if over >= under else (under, "min")
    if excess:
        g = max(excess, key=lambda i: excess[i][0])
        side = excess[g][1]
        limit = float((snapshot.q_high if side == "max" else snapshot.q_low)[g])
        q = snapshot.q.copy()
        q[g] += limit
        changed = _set_kind(snapshot, g, "pq", q, tuple(r for r in snapshot.remote if r[0] != g))
        return changed, {**limited, g: (side, limit)}, f"{snapshot.node_ids[g]} held at its Q{side} limit"
    magnitudes = np.abs(voltage)
    for g, (side, limit) in limited.items():
        target = dict(original.remote).get(g, g)
        error = magnitudes[target] - original.vm[target]
        if error > RELEASE_PU if side == "max" else error < -RELEASE_PU:
            q = snapshot.q.copy()
            q[g] -= limit
            remote = tuple(r for r in original.remote if r[0] == g) + snapshot.remote
            changed = _set_kind(snapshot, g, "pv", q, remote)
            return changed, {k: v for k, v in limited.items() if k != g}, f"{snapshot.node_ids[g]} returned to voltage control"
    return None


def _set_kind(snapshot, node, kind, q, remote):
    kinds = list(snapshot.kinds)
    kinds[node] = kind
    return replace(snapshot, kinds=tuple(kinds), q=q, remote=remote)
