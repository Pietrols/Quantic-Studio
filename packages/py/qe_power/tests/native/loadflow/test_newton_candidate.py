import json
from pathlib import Path

import numpy as np
from qe_power.native.core import build_ybus, prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.mismatch import jacobian
from qe_power.native.loadflow.options import Options


def snapshot():
    model = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    return prepare(model).value


def test_equilibrium_and_nonconvergence():
    snap = snapshot()
    result = solve_nr(snap, Options(1e-9, 30))
    assert result.valid
    calc = result.voltage * np.conj(build_ybus(snap) @ result.voltage)
    np.testing.assert_allclose(calc[1:], (snap.p + 1j * snap.q)[1:], atol=1e-9, rtol=0)
    failed = solve_nr(snap, Options(1e-12, 1))
    assert not failed.valid and failed.status == "not_converged"


def test_analytic_jacobian_finite_difference():
    snap = snapshot()
    Y = build_ybus(snap)
    x = np.array([-.03, -.07, .98, .95])
    indices = np.array([1, 2])
    def voltage(a):
        return np.r_[1 + 0j, a[2:] * np.exp(1j * a[:2])]
    def power(a):
        V = voltage(a)
        S = V * np.conj(Y @ V)
        return np.r_[S.real[indices], S.imag[indices]]
    step = 1e-6
    eye = np.eye(4)
    numerical = np.column_stack([(power(x + step * e) - power(x - step * e)) / (2 * step) for e in eye])
    np.testing.assert_allclose(jacobian(Y, voltage(x), indices, indices).toarray(), numerical, rtol=1e-6, atol=1e-8)
