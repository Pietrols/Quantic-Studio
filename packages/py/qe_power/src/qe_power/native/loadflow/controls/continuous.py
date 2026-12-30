"""Tap positions that hold a voltage exactly (PLAN.md WP-3.12, step 2).

The load flow equations F(x, t) = 0 tie the state x (angles, magnitudes) to the tap positions t. For a small move

    J dx + (dF/dt) dt = 0        so   dx/dt = -J^-1 dF/dt

The rows of dx/dt at the controlled nodes are the sensitivities S. The positions then follow from

    S dt = V_setpoint - V

That is Newton's method on the tap positions with the state eliminated. It converges as fast as a Jacobian with the taps
as extra unknowns, and it works after every solver, because it only needs a solved state.
"""
import numpy as np
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus, move_tap

from ..loads import Demand

SETPOINT_PU = 1e-7  # finest difference between a held voltage and its setpoint
PROBE = 1e-4  # part of a step for dF/dt; dF/dt only steers the iteration, it does not enter the answer


def _sensitivities(snapshot, options, voltage, controls):
    """dV/dt: change of each controlled magnitude, per unit, for one whole step of each transformer."""
    from ..newton import Unknowns

    unknown = Unknowns.of(snapshot, options)
    factor = splu(unknown.jacobian(build_ybus(snapshot), voltage, Demand(snapshot, options.load_voltage_dependency)))
    column = {node: len(unknown.angles) + k for k, node in enumerate(unknown.magnitudes)}
    result = np.zeros((len(controls), len(controls)))
    for k, control in enumerate(controls):
        powers = []
        for position in (control.position + PROBE, control.position - PROBE):
            moved = build_ybus(move_tap(snapshot, control, position))
            powers.append(voltage * np.conj(moved @ voltage))
        slope = (powers[0] - powers[1]) / (2 * PROBE)
        # J is the slope of the calculated power, so the state must undo what the tap adds.
        change = factor.solve(-np.r_[slope.real[unknown.p_nodes], slope.imag[unknown.q_nodes]])
        for row, other in enumerate(controls):
            if other.node in column:
                result[row, k] = change[column[other.node]]
    return result


def _clamp(control, position):
    low, high = control.changer.low, control.changer.high
    return min(max(position, -np.inf if low is None else low), np.inf if high is None else high)


def exact_moves(snapshot, options, voltage, controls):
    """(moves, notes, stuck). stuck names a transformer that cannot influence its voltage at all."""
    if not controls:
        return [], [], None
    error = np.array([c.setpoint - abs(voltage[c.node]) for c in controls])
    # A solved voltage is only as good as the power mismatch that was accepted. Steering finer would chase noise.
    tolerance = max(SETPOINT_PU, options.tolerance_mva / snapshot.base_mva)
    if np.max(np.abs(error)) <= tolerance:
        return [], [], None
    slopes = _sensitivities(snapshot, options, voltage, controls)
    for k, control in enumerate(controls):
        if abs(error[k]) > tolerance and np.max(np.abs(slopes[k])) < 1e-9:
            return [], [], f"{control.id} cannot change the voltage of {snapshot.node_ids[control.node]}, which something else holds"
    target = np.array([float(c.position) for c in controls])
    free = list(range(len(controls)))
    while free:
        # Transformers in parallel on one busbar leave their split open; least squares moves them alike.
        fixed_part = slopes @ (target - [c.position for c in controls])
        step = np.linalg.lstsq(slopes[np.ix_(free, free)], (error - fixed_part)[free], rcond=1e-9)[0]
        beyond = [k for k, s in zip(free, step, strict=True) if _clamp(controls[k], target[k] + s) != target[k] + s]
        if not beyond:
            target[free] += step
            break
        for k in beyond:
            target[k] = _clamp(controls[k], target[k] + step[free.index(k)])
        free = [k for k in free if k not in beyond]
    moves = [(c, float(t)) for c, t in zip(controls, target, strict=True) if abs(t - c.position) > 1e-9]
    notes = [] if moves else [
        f"{c.id} is at tap limit {c.position:g}; {snapshot.node_ids[c.node]} is {abs(voltage[c.node]):.4f} pu, setpoint {c.setpoint:g}"
        for c, e in zip(controls, error, strict=True) if abs(e) > tolerance]
    return moves, notes, None
