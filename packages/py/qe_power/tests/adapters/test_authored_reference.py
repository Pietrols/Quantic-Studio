"""Nameplate, three-winding, load model and Q-limit cases against pandapower."""
import numpy as np
import pytest
from qe_power.adapters.pandapower import authored_cases as cases
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options

METHODS = {
    "NR": lambda s, o: solve_nr(s, o),
    "XB": lambda s, o: solve_fd(s, o, "XB", 0.4, 0.3),
    "GS": lambda s, o: solve_gs(s, o, 1.47),
}


def compare(model, expected, method="NR", **options):
    outcome = prepare(model)
    assert outcome.ok, outcome.diagnostics
    settings = {"tolerance_mva": 1e-9, "max_iterations_inner": 30 if method == "NR" else 5000} | options
    result = METHODS[method](outcome.value, Options(**settings))
    assert result.valid, (result.status, result.diagnostics)
    np.testing.assert_allclose(result.voltage[:len(expected)], expected, atol=1e-8, rtol=0)
    return outcome.value, result


@pytest.mark.parametrize("tap_side", ["hv", "lv"])
@pytest.mark.parametrize("position", [-6, 0, 5])
def test_nameplate_transformer_with_taps_on_either_winding(tap_side, position):
    compare(*cases.nameplate_transformer(tap_side, position))


@pytest.mark.parametrize("group,shift", [("Yyn0", 0), ("Dyn1", 30), ("Dyn11", 330), ("Yd5", 150)])
def test_vector_group_sets_the_phase_shift(group, shift):
    compare(*cases.nameplate_transformer("hv", 0, group, shift))


@pytest.mark.parametrize("tap_side,position", [("hv", 0), ("hv", 4), ("lv", -3), ("tv", 2)])
def test_three_winding_transformer(tap_side, position):
    snapshot, _ = compare(*cases.three_winding(position, tap_side))
    assert snapshot.node_ids[-1] == "t#star"


@pytest.mark.parametrize("method", METHODS)
def test_voltage_dependent_loads(method):
    compare(*cases.voltage_dependent_loads(), method)


@pytest.mark.parametrize("name,factor", [("case14", 0.5), ("case30", 0.6), ("case57", 0.8), ("case118", 0.9)])
def test_reactive_limits_reach_the_reference_solution(name, factor):
    model, expected = cases.limited_machines(name, factor)
    _, result = compare(model, expected, consider_q_limits=True, max_iterations_outer=80)
    assert result.state["at_reactive_limit"], "The case must make some machine reach its limit"


@pytest.mark.parametrize("method", ["XB", "GS"])
def test_other_methods_share_the_same_limit_loop(method):
    compare(*cases.limited_machines("case14", 0.5), method, consider_q_limits=True)
