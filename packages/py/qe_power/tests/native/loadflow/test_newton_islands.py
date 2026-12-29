"""Vector-group starting angles and island-by-island AC solution, for every method."""
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options

METHODS = {
    "NR": lambda s: solve_nr(s, Options(1e-9, 30)),
    "XB": lambda s: solve_fd(s, Options(1e-9, 200), "XB", 0.4, 0.3),
    "BX": lambda s: solve_fd(s, Options(1e-9, 200), "BX", 0.4, 0.3),
    "GS": lambda s: solve_gs(s, Options(1e-9, 2000), 1.47),
}


@pytest.fixture(params=METHODS)
def solve(request):
    return lambda model: METHODS[request.param](prepare(model).value)


def radial():
    return json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())


def with_transformer(shift, slack_angle=0):
    """Replace the second line by an authored 1.6 MVA, 11/0.4 kV unit."""
    model = radial()
    line = model["lines"].pop(1)
    model["terminals"][2]["nominal_kv"] = 0.4
    model["external_grids"][0]["va_setpoint_degree"] = slack_angle
    model["transformers_2w"] = [{
        "id": "t", "name": "t", "hv": line["from"], "lv": line["to"], "model": "direct", "sn_mva": 1.6,
        "vn_hv_kv": 11, "vn_lv_kv": 0.4, "r_pu": 0.01, "x_pu": 0.06, "phase_shift_degree": shift}]
    return model


@pytest.mark.parametrize("shift,slack_angle", [(30, 0), (150, 0), (-30, 0), (180, 0), (330, 0), (150, 120)])
def test_vector_group_only_rotates_the_secondary(solve, shift, slack_angle):
    """In a radial network a phase shift rotates the LV side and changes nothing else."""
    plain, turned = solve(with_transformer(0)), solve(with_transformer(shift, slack_angle))
    assert plain.valid and turned.valid, turned.diagnostics
    rotation = np.exp(1j * np.deg2rad([slack_angle, slack_angle, slack_angle - shift]))
    np.testing.assert_allclose(turned.voltage, plain.voltage * rotation, atol=1e-9, rtol=0)
    assert turned.flows["t"]["loss_mw"] == pytest.approx(plain.flows["t"]["loss_mw"], abs=1e-9)


def test_dead_feeder_does_not_stop_the_live_network(solve):
    model = radial()
    model["loads"].append({**deepcopy(model["loads"][0]), "id": "load2", "bus": {"terminal": "t2"}})
    model["lines"][1]["out_of_service"] = True
    result = solve(model)
    model["terminals"][2]["out_of_service"] = True
    live = solve(model)
    assert (result.status, result.valid, live.status) == ("partial", True, "converged")
    np.testing.assert_allclose(result.voltage[:2], live.voltage, atol=1e-12, rtol=0)
    assert np.isnan(result.voltage[2])
    assert result.diagnostics == ["unsupplied: t3"]
    assert result.flows["l1"] == live.flows["l1"]


def split_network():
    """t1-t2 and t3-t4, each with its own source, joined by coupler c between t2 and t3."""
    model = radial()
    model["terminals"].append({**model["terminals"][2], "id": "t4"})
    model["lines"][1].update({"from": {"terminal": "t3"}, "to": {"terminal": "t4"}})
    model["loads"][0]["bus"]["terminal"] = "t2"
    model["loads"].append({**deepcopy(model["loads"][0]), "id": "load2", "bus": {"terminal": "t4"}, "p_mw": 2})
    model["external_grids"].append({**deepcopy(model["external_grids"][0]), "id": "s2",
                                    "bus": {"terminal": "t3"}, "v_setpoint_pu": 1.02})
    model["switches"] = [{"id": "c", "name": "c", "kind": "coupler", "closed": False,
                          "from": {"terminal": "t2"}, "to": {"terminal": "t3"}}]
    return model


def test_open_coupler_equals_two_separate_solves(solve):
    model = split_network()
    whole = solve(model)
    assert whole.status == "converged"
    for keep in (("t1", "t2"), ("t3", "t4")):
        alone = deepcopy(model)
        for row in alone["terminals"]:
            row["out_of_service"] = row["id"] not in keep
        indices = [("t1", "t2", "t3", "t4").index(t) for t in keep]
        np.testing.assert_allclose(whole.voltage[indices], solve(alone).voltage, atol=1e-12, rtol=0)
    assert {entry["reference"] for entry in whole.trace} == {"t1", "t3"}


def test_one_failed_island_makes_the_whole_result_invalid():
    model = split_network()
    model["loads"][1]["p_mw"] = 1e5
    result = solve_nr(prepare(model).value, Options(1e-9, 30))
    assert not result.valid and result.status in {"not_converged", "numerical_failure"}
    assert result.flows["l1"] is not None and result.flows["l2"] is None
    assert any(text.startswith("island t3:") for text in result.diagnostics)


def test_two_references_in_one_island_are_not_solved(solve):
    model = split_network()
    model["switches"][0]["closed"] = True
    result = solve(model)
    assert (result.status, result.valid, result.voltage) == ("invalid_topology", False, None)


def test_no_source_anywhere_is_invalid(solve):
    model = radial()
    model["external_grids"][0]["out_of_service"] = True
    result = solve(model)
    assert (result.status, result.valid, result.voltage) == ("invalid_topology", False, None)
