"""Vectorized sparse polar power mismatch and derivatives (PLAN WP-3.10)."""
import numpy as np
from scipy.sparse import bmat, diags


def mismatch(Y, V, p, q, p_nodes, q_nodes):
    calc = V * np.conj(Y @ V)
    return np.r_[p[p_nodes] - calc.real[p_nodes], q[q_nodes] - calc.imag[q_nodes]], calc


def jacobian(Y, V, p_nodes, q_nodes, angle_vars=None, magnitude_vars=None, slopes=None):
    """d(calculated - specified power) by angle and magnitude.

    By default the variables sit at the nodes of their own equations. Remote
    voltage control moves a magnitude variable to another node. slopes are the
    derivatives of the specified power for voltage-dependent loads.
    """
    angle_vars = p_nodes if angle_vars is None else angle_vars
    magnitude_vars = q_nodes if magnitude_vars is None else magnitude_vars
    current = Y @ V
    normalized = V / np.abs(V)
    dv = diags(V)
    di = diags(current)
    dn = diags(normalized)
    # S = diag(V) conj(Y V); differentiate using polar voltage coordinates.
    dvm = dv @ (Y @ dn).conjugate() + di.conjugate() @ dn
    dva = 1j * dv @ (di - Y @ dv).conjugate()
    if slopes is not None:
        dvm = dvm - diags(slopes[0] + 1j * slopes[1])
    dva, dvm = dva.tocsr(), dvm.tocsr()
    return bmat([
        [dva.real[p_nodes, :][:, angle_vars], dvm.real[p_nodes, :][:, magnitude_vars]],
        [dva.imag[q_nodes, :][:, angle_vars], dvm.imag[q_nodes, :][:, magnitude_vars]],
    ], format="csc")
