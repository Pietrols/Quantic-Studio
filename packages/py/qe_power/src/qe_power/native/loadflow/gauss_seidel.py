"""Sequential Gauss-Seidel candidate for the native constant-power network."""
import math

import numpy as np

from qe_power.native.core import build_ybus
from qe_power.native.topology import find_islands

from .flows import branch_flows
from .mismatch import mismatch
from .newton import Result


def solve_gs(snapshot, options, acceleration):
    """Use explicit relaxation and stop on power residual, with no false convergence.

    Derivation from S_i = V_i conj(sum(Y_ij V_j)): solve for V_i using the
    latest voltages. At a PV node use the current calculated Q and enforce the
    voltage magnitude after relaxation. See PLAN.md WP-3.11 and the learning note.
    """
    if (not math.isfinite(acceleration) or not 0 < acceleration < 2
            or not math.isfinite(options.tolerance_mva) or options.tolerance_mva <= 0
            or options.max_iterations_inner < 1 or options.consider_q_limits):
        return Result("invalid_options",False,None,0,[],["Invalid GS options or unsupported Q limits"],{})
    if any(island.status != "supplied" for island in find_islands(snapshot)):
        return Result("invalid_topology",False,None,0,[],["Exactly one declared slack per island required"],{})
    Y = build_ybus(snapshot).tocsr()
    diagonal = Y.diagonal()
    non_slack = np.array([i for i,k in enumerate(snapshot.kinds) if k!="slack"],dtype=int)
    pq = np.array([i for i,k in enumerate(snapshot.kinds) if k=="pq"],dtype=int)
    if any(abs(diagonal[non_slack])==0):
        return Result("invalid_topology",False,None,0,[],["Zero diagonal on non-reference node"],{})
    voltage = snapshot.vm * np.exp(1j*snapshot.va)
    trace = []
    for iteration in range(options.max_iterations_inner+1):
        delta,_ = mismatch(Y,voltage,snapshot.p,snapshot.q,non_slack,pq)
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
            q = (voltage[i]*current.conjugate()).imag if snapshot.kinds[i]=="pv" else snapshot.q[i]
            offdiag = current - diagonal[i]*voltage[i]
            trial = (np.conj(complex(snapshot.p[i],q)/voltage[i])-offdiag)/diagonal[i]
            value = voltage[i]+acceleration*(trial-voltage[i])
            if not np.isfinite(value) or abs(value)==0:
                return Result("numerical_failure",False,None,iteration,trace,["Invalid voltage in GS sweep"],{})
            if snapshot.kinds[i]=="pv":
                value *= snapshot.vm[i]/abs(value)
            voltage[i] = value
    return Result("not_converged",False,None,options.max_iterations_inner,trace,["GS iteration budget exhausted"],{})
