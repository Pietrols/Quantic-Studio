"""Vectorized sparse polar power mismatch and derivatives (PLAN WP-3.10)."""
import numpy as np
from scipy.sparse import bmat, diags


def mismatch(Y, V, p, q, pv_pq, pq):
    calc = V * np.conj(Y @ V)
    return np.r_[p[pv_pq] - calc.real[pv_pq], q[pq] - calc.imag[pq]], calc


def jacobian(Y, V, pv_pq, pq):
    current = Y @ V
    normalized = V / np.abs(V)
    dv = diags(V)
    di = diags(current)
    dn = diags(normalized)
    # S = diag(V) conj(Y V); differentiate using polar voltage coordinates.
    dvm = dv @ (Y @ dn).conjugate() + di.conjugate() @ dn
    dva = 1j * dv @ (di - Y @ dv).conjugate()
    return bmat([
        [dva.real[pv_pq, :][:, pv_pq], dvm.real[pv_pq, :][:, pq]],
        [dva.imag[pq, :][:, pv_pq], dvm.imag[pq, :][:, pq]],
    ], format="csc")
