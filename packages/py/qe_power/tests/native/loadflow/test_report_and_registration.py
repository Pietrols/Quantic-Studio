"""Contract commands end to end, sign convention and limit checks (WP-3.18)."""
import json
from pathlib import Path

import pytest
from qe_power.adapters.pandapower.public_cases import load_reference
from qe_power.native.loadflow.register import run_load_flow

COMMAND = json.loads(Path("examples/power_v1/loadflow.json").read_text())
PLAIN = COMMAND | {"automatic_tap_adjustment": "off", "consider_q_limits": False}


@pytest.mark.parametrize("method", ["ac_newton_raphson", "ac_gauss_seidel", "ac_fast_decoupled_xb", "ac_fast_decoupled_bx", "dc"])
def test_every_method_runs_from_its_contract_command(method):
    reference = load_reference("case14", dc=method == "dc")
    result, diagnostics = run_load_flow(reference.model, PLAIN | {"method": method})
    assert diagnostics == [] and result["status"] == "converged" and result["valid"]
    assert json.loads(json.dumps(result, allow_nan=False))["method"] == method
    angles = [t["va_degree"] for t in result["terminals"]]
    assert angles == pytest.approx(list(reference.va_degree), abs=1e-2)
    if method == "dc":
        assert all(t["vm_pu"] is None for t in result["terminals"]) and result["totals"] is None
    else:
        assert [t["vm_pu"] for t in result["terminals"]] == pytest.approx(list(reference.vm_pu), abs=1e-4)
        assert abs(result["totals"]["balance_residual_mw"]) < 0.02


@pytest.mark.parametrize("change,field", [
    ({"method": "ac_newton_raphson_current"}, "method"), ({"initialization": "from_previous"}, "initialization"),
    ({"automatic_shunt_adjustment": True}, "automatic_shunt_adjustment"), ({"automatic_tap_adjustment": "continuous"}, "options"),
])
def test_unsupported_options_are_refused_by_name(change, field):
    result, diagnostics = run_load_flow(load_reference("case9").model, PLAIN | change)
    assert result is None
    assert (diagnostics[0].code, diagnostics[0].element_ref["field"]) == ("UNSUPPORTED_OPTION", field)


def test_tightened_limits_list_exactly_the_expected_terminals():
    reference = load_reference("case14")
    limits = {"loading_percent": 100.0, "v_min_pu": 1.02, "v_max_pu": 1.06}
    result, _ = run_load_flow(reference.model, PLAIN | {"tolerance_mva": 1e-8}, limits=limits)
    found = {(v["kind"], v["element_id"]) for v in result["violations"]}
    expected = {("undervoltage", f"n{i}") for i, v in enumerate(reference.vm_pu) if v < 1.02}
    expected |= {("overvoltage", f"n{i}") for i, v in enumerate(reference.vm_pu) if v > 1.06}
    assert expected and {f for f in found if f[0] != "overload"} == expected


def test_terminal_limits_come_before_the_study_band():
    model = load_reference("case9").model
    model["terminals"][4].update(v_min_pu=0.5, v_max_pu=0.6)
    result, _ = run_load_flow(model, PLAIN, limits={"loading_percent": 1e6, "v_min_pu": 0.5, "v_max_pu": 1.5})
    assert [(v["kind"], v["element_id"], v["limit"]) for v in result["violations"]] == [("overvoltage", "n4", 0.6)]


def test_sign_convention_on_three_nodes():
    """n0 grid, n1 machine giving 5 MW, n2 load of 30 MW, lossless lines."""
    model = load_reference("case9").model
    model.update(terminals=model["terminals"][:3], transformers_2w=[], shunts=[])
    model["lines"] = [{**model["lines"][0], "id": f"l{k}", "from": {"terminal": f"n{k}"}, "to": {"terminal": f"n{k + 1}"}, "r_pu": 0, "x_pu": 0.1, "b_pu": 0} for k in range(2)]
    for terminal in model["terminals"]:
        terminal["nominal_kv"] = 110
    model["external_grids"][0]["bus"] = {"terminal": "n0"}
    model["synchronous_machines"] = [{**model["synchronous_machines"][0], "bus": {"terminal": "n1"}, "p_mw": 5}]
    model["loads"] = [{**model["loads"][0], "bus": {"terminal": "n2"}, "p_mw": 30, "q_mvar": 0}]
    result, _ = run_load_flow(model, PLAIN | {"tolerance_mva": 1e-9})
    rows = {b["element_id"]: [s["p_mw"] for s in b["sides"]] for b in result["branches"]}
    assert rows["l0"] == pytest.approx([25, -25], abs=1e-7)
    assert rows["l1"] == pytest.approx([30, -30], abs=1e-7)
    assert {s["node_id"]: s["p_mw"] for s in result["sources"]} == pytest.approx({"n0": 25, "n1": 5}, abs=1e-7)
    assert (result["totals"]["load_mw"], result["totals"]["losses_mw"]) == pytest.approx((30, 0), abs=1e-7)
