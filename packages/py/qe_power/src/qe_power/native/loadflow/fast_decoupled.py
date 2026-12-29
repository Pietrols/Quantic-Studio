"""Native fast-decoupled candidate with separately assembled XB/BX matrices."""
import math

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core import build_ybus
from qe_power.native.topology import find_islands

from .flows import branch_flows
from .mismatch import mismatch
from .newton import Result


def decoupled_matrices(snapshot, variant):
    """B' omits shunts, charging and tap magnitudes; B'' omits phase shifts.

    XB uses zero branch resistance in B'; BX uses zero resistance in B''.
    See WP-3.11 and the standard fast-decoupled formulations. This implementation
    assembles fresh stamps from explicit native parameters, not adapter internals.
    """
    if variant not in {"XB","BX"}:
        raise ValueError("Select XB or BX")
    size = len(snapshot.node_ids)
    matrices = []
    for prime in (True,False):
        rows,cols,data = [],[],[]
        for branch in snapshot.branches:
            z = branch.series_z_pu
            if z is None or z.imag == 0:
                raise ValueError(f"{branch.id}: nonzero direct reactance required")
            if (prime and variant=="XB") or (not prime and variant=="BX"):
                z = 1j*z.imag
            y = 1/z
            charge = 0 if prime else branch.charge_b_pu
            tap = np.exp(1j*branch.shift_rad) if prime else branch.tap_ratio
            diagonal = y+0.5j*charge
            stamp = (diagonal/abs(tap)**2, -y/np.conj(tap), -y/tap, diagonal)
            rows.extend((branch.i,branch.i,branch.j,branch.j))
            cols.extend((branch.i,branch.j,branch.i,branch.j))
            data.extend(-np.imag(stamp))
        if not prime:
            for i,y in snapshot.shunts:
                rows.append(i)
                cols.append(i)
                data.append(-y.imag)
        matrices.append(coo_matrix((data,(rows,cols)),shape=(size,size)).tocsc())
    return tuple(matrices)


def solve_fd(snapshot, options, variant, angle_cap_rad, voltage_cap_pu):
    """Factor B' and B'' once, alternating active and reactive half iterations."""
    if (not math.isfinite(options.tolerance_mva) or options.tolerance_mva<=0
            or options.max_iterations_inner<1 or options.consider_q_limits
            or not all(math.isfinite(v) and v>0 for v in (angle_cap_rad,voltage_cap_pu))):
        return Result("invalid_options",False,None,0,[],["Invalid FD options or unsupported Q limits"],{})
    if any(island.status!="supplied" for island in find_islands(snapshot)):
        return Result("invalid_topology",False,None,0,[],["Exactly one declared slack per island required"],{})
    non_slack=np.array([i for i,k in enumerate(snapshot.kinds) if k!="slack"],dtype=int)
    pq=np.array([i for i,k in enumerate(snapshot.kinds) if k=="pq"],dtype=int)
    try:
        bp,bpp=decoupled_matrices(snapshot,variant)
        pf=splu(bp[non_slack,:][:,non_slack].tocsc()) if len(non_slack) else None
        qf=splu(bpp[pq,:][:,pq].tocsc()) if len(pq) else None
    except (RuntimeError,ValueError) as exc:
        return Result("numerical_failure",False,None,0,[],[str(exc)],{})
    Y=build_ybus(snapshot)
    mag=snapshot.vm.copy()
    angle=snapshot.va.copy()
    trace=[]
    for iteration in range(options.max_iterations_inner+1):
        V=mag*np.exp(1j*angle)
        delta,_=mismatch(Y,V,snapshot.p,snapshot.q,non_slack,pq)
        norm=float(np.max(np.abs(delta),initial=0))
        trace.append({"iteration":iteration,"max_mismatch_pu":norm,"variant":variant})
        if not np.isfinite(norm):
            return Result("numerical_failure",False,None,iteration,trace,["Nonfinite FD residual"],{})
        if norm*snapshot.base_mva<=options.tolerance_mva:
            return Result("converged",True,V,iteration,trace,[],branch_flows(snapshot,V))
        if iteration==options.max_iterations_inner:
            break
        if pf is not None:
            increment=pf.solve(delta[:len(non_slack)]/mag[non_slack])
            angle[non_slack]+=np.clip(increment,-angle_cap_rad,angle_cap_rad)
        V=mag*np.exp(1j*angle)
        delta,_=mismatch(Y,V,snapshot.p,snapshot.q,non_slack,pq)
        if qf is not None:
            increment=qf.solve(delta[len(non_slack):]/mag[pq])
            mag[pq]+=np.clip(increment,-voltage_cap_pu,voltage_cap_pu)
        if not np.isfinite(angle).all() or not np.isfinite(mag).all() or (mag<=0).any():
            return Result("numerical_failure",False,None,iteration,trace,["Invalid FD voltage update"],{})
    return Result("not_converged",False,None,options.max_iterations_inner,trace,["FD iteration budget exhausted"],{})
