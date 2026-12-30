"""Sequential Gauss-Seidel candidate for the native constant-power network."""
import math

import numpy as np

from qe_power.native.core import build_ybus

from .controls import with_controls
from .flows import branch_flows
from .islands import Result, solve_islands
from .loads import Demand
from .mismatch import mismatch


def solve_gs(snapshot, options, acceleration, start=None):
    """Use explicit relaxation and stop on power residual, with no false convergence.

    Derivation from S_i = V_i conj(sum(Y_ij V_j)): solve for V_i using the
    latest voltages. At a PV node use the current calculated Q and enforce the
    voltage magnitude after relaxation. See PLAN.md WP-3.11 and the learning note.
    """
    problem = options.problem() or unsupported(snapshot, options)
    if not math.isfinite(acceleration) or not 0 < acceleration < 2:
        problem = "Acceleration must lie between 0 and 2"
    if problem:
        return Result("invalid_options", False, None, 0, [], [problem], {})
    return solve_islands(
        snapshot, lambda island, v0: with_controls(island, options, v0, lambda s, v: _solve_island(s, options, acceleration, v)),
        options.automatic_reference, start)


def unsupported(snapshot, options):
    """Controls that need Newton's extra equations, for the methods without them."""
    if snapshot.remote:
        return "Remote voltage control needs the Newton-Raphson method"
    if options.distributed_slack != "none":
        return "Distributed slack needs the Newton-Raphson method"
    return None


def _solve_island(snapshot, options, acceleration, v0):
    demand = Demand(snapshot, options.load_voltage_dependency)
    Y = build_ybus(snapshot).tocsr()
    diagonal = Y.diagonal()
    non_slack = np.array([i for i,k in enumerate(snapshot.kinds) if k!="slack"],dtype=int)
    pq = np.array([i for i,k in enumerate(snapshot.kinds) if k=="pq"],dtype=int)
    if any(abs(diagonal[non_slack])==0):
        return Result("invalid_topology",False,None,0,[],["Zero diagonal on non-reference node"],{})
    voltage = v0.copy()
    regulated = np.array([kind != "pq" for kind in snapshot.kinds])
    voltage[regulated] *= snapshot.vm[regulated] / np.abs(voltage[regulated])
    trace = []
    for iteration in range(options.max_iterations_inner+1):
        # Voltage-dependent demand follows the voltages at the start of each sweep.
        p_spec, q_spec = demand.specified(np.abs(voltage))
        delta,_ = mismatch(Y,voltage,p_spec,q_spec,non_slack,pq)
        norm = float(np.max(np.abs(delta),initial=0))
        worst = int(np.argmax(np.abs(delta))) if len(delta) else None
        worst_node = snapshot.node_ids[non_slack[worst] if worst < len(non_slack) else pq[worst-len(non_slack)]] if worst is not None else None
        trace.append({"iteration":iteration,"max_mismatch_pu":norm,"worst_node":worst_node})
        if not np.isfinite(norm):
            return Result("numerical_failure",False,None,iteration,trace,["Nonfinite GS residual"],{})
        if norm*snapshot.base_mva<=options.tolerance_mva:
            return Result("converged",True,voltage,iteration,trace,[],branch_flows(snapshot,voltage))
        if iteration == options.max_iterations_inner:
            break
        for i in non_slack:
            if abs(voltage[i]) == 0:
                return Result("numerical_failure",False,None,iteration,trace,["Zero voltage in GS sweep"],{})
            lo,hi = Y.indptr[i:i+2]
            current = Y.data[lo:hi] @ voltage[Y.indices[lo:hi]]
            q = (voltage[i]*current.conjugate()).imag if snapshot.kinds[i]=="pv" else q_spec[i]
            offdiag = current - diagonal[i]*voltage[i]
            trial = (np.conj(complex(p_spec[i],q)/voltage[i])-offdiag)/diagonal[i]
            value = voltage[i]+acceleration*(trial-voltage[i])
            if not np.isfinite(value) or abs(value)==0:
                return Result("numerical_failure",False,None,iteration,trace,["Invalid voltage in GS sweep"],{})
            if snapshot.kinds[i]=="pv":
                value *= snapshot.vm[i]/abs(value)
            voltage[i] = value
    return Result("not_converged",False,None,options.max_iterations_inner,trace,["GS iteration budget exhausted"],{})
