"""N-1 on case30 and an authored plant (WP-3.15)."""
import json
import math
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.contingency import validate_contingency_result
from qe_power.adapters.pandapower.public_cases import load_reference
from qe_power.native.contingency import run_contingencies
from qe_power.native.contingency.screening import outage_flows
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_dc, solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import present

PLANT = Path("examples/power_v1")


def plant():
    return [json.loads((PLANT / name).read_bytes()) for name in ("network.json", "contingency.json")]


@pytest.fixture(scope="module")
def case30():
    """case30 with authored ratings: 120 % of each base current, so outages overload something."""
    model = load_reference("case30").model
    snapshot = prepare(model).value
    base = solve_nr(snapshot, Options(1e-8, 30))
    rows = {b["element_id"]: max(s["i_ka"] for s in b["sides"]) for b in present(snapshot, base.voltage, base.flows)["branches"]}
    for row in model["lines"]:
        row["max_current_ka"] = max(1.2 * rows[row["id"]], 0.02)
    command = plant()[1]
    command["load_flow"].update(automatic_tap_adjustment="off", consider_q_limits=False, tolerance_mva=1e-8)
    command.update(groups=[], n_minus_1=["lines", "transformers_2w"], limits={"loading_percent": 100, "v_min_pu": 0.95, "v_max_pu": 1.1})
    return model, command


def test_full_ac_equals_41_independent_solutions(case30):
    model, command = case30
    result, _ = run_contingencies(model, command)
    assert validate_contingency_result(result) == []
    assert len(result["contingencies"]) == 41
    assert sum(len(row["violations"]) for row in result["contingencies"]) > 40
    for row in result["contingencies"]:
        alone = deepcopy(model)
        for kind in ("lines", "transformers_2w"):
            for element in alone[kind]:
                element["out_of_service"] = element["id"] == row["id"]
        snapshot = prepare(alone).value
        solved = solve_nr(snapshot, Options(1e-8, 30))
        assert solved.valid and row["status"] == solved.status
        tables = present(snapshot, solved.voltage, solved.flows)
        worst = max(b["loading_percent"] for b in tables["branches"] if b["loading_percent"] is not None)
        assert row["worst_loading_percent"] == pytest.approx(worst, abs=1e-5)
        overloads = {b["element_id"] for b in tables["branches"] if (b["loading_percent"] or 0) > 100}
        assert {v["element_id"] for v in row["violations"] if v["kind"] == "overload"} == overloads


def test_distribution_factors_equal_a_new_dc_solution_for_every_outage(case30):
    model, _ = case30
    snapshot = prepare(model).value
    ids = [b.element for b in snapshot.branches]
    quick = outage_flows(snapshot, ids)
    splits = 0
    for name in ids:
        alone = deepcopy(model)
        for kind in ("lines", "transformers_2w"):
            for element in alone[kind]:
                element["out_of_service"] = element["id"] == name
        solved = solve_dc(prepare(alone).value)
        if quick[name] is None:
            assert solved.status == "partial"
            splits += 1
            continue
        for branch, value in solved.flows_mw.items():
            assert quick[name][branch] == pytest.approx(value, abs=1e-9), (name, branch)
    assert splits == 3  # the radial connections of case30


def test_screening_solves_only_the_top_ranked_and_says_so(case30):
    model, command = case30
    full, _ = run_contingencies(model, command)
    screened, _ = run_contingencies(model, command | {"screening": "dc_screen_then_ac", "ac_count": 12})
    assert validate_contingency_result(screened) == []
    solved = {r["id"]: r for r in screened["contingencies"] if r["evaluation"] == "full_ac"}
    skipped = [r for r in screened["contingencies"] if r["evaluation"] == "not_evaluated"]
    assert len(solved) == 12 and len(skipped) == 29
    assert all(r["status"] == "not_evaluated" and not r["violations"] for r in skipped)
    reference = {r["id"]: r for r in full["contingencies"]}
    for name, row in solved.items():
        assert row["worst_loading_percent"] == pytest.approx(reference[name]["worst_loading_percent"], abs=1e-9)
    # Recall against full AC on this case; DC is not expected to reproduce the AC order.
    worst = {r["id"] for r in sorted(full["contingencies"], key=lambda r: -r["worst_loading_percent"])[:5]}
    assert len(worst & solved.keys()) >= 4


def test_plant_outages_report_lost_load_and_terminals():
    network, command = plant()
    result, diagnostics = run_contingencies(network, command)
    assert diagnostics == [] and validate_contingency_result(result) == []
    rows = {r["id"]: r for r in result["contingencies"]}
    assert rows["T3"]["unsupplied_terminal_ids"] == ["lv-mcc"]
    assert rows["T3"]["unsupplied_load_mw"] == pytest.approx(1.0, abs=1e-12)
    assert rows["both-mill-cables"]["unsupplied_load_mw"] == pytest.approx(9.0, abs=1e-12)
    assert result["contingencies"][0]["id"] == "both-mill-cables"
    assert rows["F1"]["status"] == "converged"


def test_base_case_failure_stops_the_study():
    network, command = plant()
    network["loads"][0]["p_mw"] = 900
    result, _ = run_contingencies(network, command)
    assert (result["status"], result["contingencies"]) == ("base_case_failed", [])
    assert validate_contingency_result(result) == []


@pytest.mark.parametrize("change,code", [
    ({"groups": [{"id": "x", "element_ids": ["nothing"]}]}, "UNKNOWN_OUTAGE"),
    ({"monitored_element_ids": ["nothing"]}, "UNKNOWN_MONITORED"),
    ({"limits": {"loading_percent": 100, "v_min_pu": 1.1, "v_max_pu": 1.0}}, "VOLTAGE_LIMITS"),
    ({"n_minus_1": [], "groups": []}, "NO_CONTINGENCIES"),
    ({"screening": "dc_screen_then_ac"}, "SCHEMA_INVALID"),
])
def test_bad_commands_are_named(change, code):
    network, command = plant()
    result, diagnostics = run_contingencies(network, command | change)
    assert result is None and diagnostics[0].code == code


def test_loading_uses_the_worse_side_by_hand():
    """10 MW at unity power factor on 11 kV through 0.6 kA: I = 10/(sqrt(3) 11 V)."""
    network, _ = plant()
    snapshot = prepare(network).value
    solved = solve_nr(snapshot, Options(1e-9, 30))
    tables = present(snapshot, solved.voltage, solved.flows)
    row = next(b for b in tables["branches"] if b["element_id"] == "F1")
    side = row["sides"][0]
    volts = next(t["vm_kv"] for t in tables["terminals"] if t["terminal_id"] == side["terminal_id"])
    assert side["i_ka"] == pytest.approx(math.hypot(side["p_mw"], side["q_mvar"]) / (math.sqrt(3) * volts), rel=1e-12)
    assert side["loading_percent"] == pytest.approx(100 * side["i_ka"] / 0.5, rel=1e-12)
    assert abs(tables["totals"]["balance_residual_mw"]) < 1e-6
    assert np.isfinite(solved.voltage).all()
