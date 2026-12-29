"""Public AC cases solved from network v1 through prepare(), against pandapower."""
import numpy as np
import pytest
from qe_power.adapters.pandapower.public_cases import CASES, load_reference
from qe_power.native.core import build_ybus, prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options


@pytest.fixture(scope="module", params=CASES)
def case(request):
    reference = load_reference(request.param)
    outcome = prepare(reference.model)
    assert outcome.ok and outcome.diagnostics == [], outcome.diagnostics
    assert outcome.value.node_ids == tuple(t["id"] for t in reference.model["terminals"])
    return reference, outcome.value


def test_admittance(case):
    reference, snapshot = case
    np.testing.assert_allclose(build_ybus(snapshot).toarray(), reference.ybus, atol=1e-12, rtol=0)


@pytest.mark.parametrize("method", ["NR", "XB", "BX", "GS"])
def test_ac_reference(case, method):
    reference, snapshot = case
    options = Options(1e-8, 10000 if method == "GS" else 100)
    if method == "NR":
        result = solve_nr(snapshot, options)
    elif method == "GS":
        result = solve_gs(snapshot, options, 1.5)
    else:
        result = solve_fd(snapshot, options, method, 0.5, 0.25)
    assert result.valid and result.status == "converged", (result.diagnostics, result.trace[-1:])
    assert result.iterations == result.trace[-1]["iteration"]
    np.testing.assert_allclose(abs(result.voltage), reference.vm_pu, atol=1e-8, rtol=0)
    difference = np.angle(result.voltage * np.exp(-1j * np.deg2rad(reference.va_degree)), deg=True)
    np.testing.assert_allclose(difference, 0, atol=1e-6, rtol=0)
    assert result.flows.keys() == reference.flows.keys()
    for identifier, expected in reference.flows.items():
        for name, value in expected.items():
            assert result.flows[identifier][name] == pytest.approx(value, abs=1e-6, rel=0), (identifier, name)
