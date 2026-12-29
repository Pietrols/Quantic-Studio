"""Exact tap positions, three-winding taps and shunt banks (WP-3.12).

Independent model: a changer on the HV winding is the same as another rated HV voltage, and a bank with n steps on is
the same as one shunt of n times the size. Both are entered as plain data, without any controller or tap.
"""
import copy

import numpy as np
import pytest
from qe_core.power import validate_network_v1
from qe_power.native.core import prepare
from qe_power.native.loadflow.controls.continuous import _sensitivities
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options
from test_outer_loop import feeder, solve, transformer

EXACT = Options(1e-9, 30, automatic_tap_adjustment="continuous")
STEPPED = Options(1e-9, 30, automatic_tap_adjustment="stepped")
SHUNTS = Options(1e-9, 30, automatic_shunt_adjustment=True)
PLAIN = Options(1e-9, 30)


def regulator(levels=(33, 11), **options):
    """The feeder with regulators that have no steps."""
    model = feeder(levels, **options)
    for t in model["transformers_2w"]:
        t["tap_controller"] = {"enabled": True, "controlled_terminal": t["tap_controller"]["controlled_terminal"], "v_setpoint_pu": 1.0, "mode": "continuous"}
    return model


def as_rated_voltage(model, positions):
    """The same network with every HV tap written as a rated voltage."""
    model = copy.deepcopy(model)
    for t in model["transformers_2w"]:
        t["vn_hv_kv"] *= 1 + positions[t["id"]] * t["tap_step_percent"] / 100
        for field in [f for f in t if f.startswith("tap_")]:
            del t[field]
    return model


@pytest.mark.parametrize("mode", [EXACT, STEPPED])
@pytest.mark.parametrize("levels", [(33, 11), (132, 33, 11)])
def test_regulator_holds_its_setpoint_exactly(levels, mode):
    model = regulator(levels)
    _, result = solve(model, mode)
    positions = result.state["tap_positions"]
    assert result.valid
    np.testing.assert_allclose(np.abs(result.voltage), 1, atol=1e-7, rtol=0)
    assert all(p != round(p) for p in positions.values())
    _, plain = solve(as_rated_voltage(model, positions), PLAIN)
    np.testing.assert_allclose(result.voltage, plain.voltage, atol=1e-9, rtol=0)


def test_exact_position_converges_quadratically():
    _, result = solve(regulator((132, 33, 11)), EXACT)
    actions = [e["control_actions"] for e in result.trace if "control_actions" in e]
    assert len(actions) <= 4  # stepping needs one round per step and never lands on the setpoint


def test_exact_taps_settle_at_the_default_solver_tolerance():
    """With 0.001 MVA the voltages carry noise far above 1e-7 pu; the controls must not chase it."""
    _, fine = solve(regulator((132, 33, 11)), EXACT)
    _, coarse = solve(regulator((132, 33, 11)), Options(1e-3, 25, automatic_tap_adjustment="continuous"))
    assert coarse.valid
    np.testing.assert_allclose(np.abs(coarse.voltage), 1, atol=1e-5, rtol=0)
    assert coarse.state["tap_positions"] == pytest.approx(fine.state["tap_positions"], abs=2e-3)


def test_real_changer_takes_the_nearest_whole_step():
    _, exact = solve(regulator(), EXACT)
    _, result = solve(feeder(), EXACT)
    assert result.valid
    assert result.state["tap_positions"]["t0"] == round(exact.state["tap_positions"]["t0"])
    assert isinstance(result.state["tap_positions"]["t0"], int)


def test_rounding_out_of_the_band_is_said():
    model = feeder()
    model["transformers_2w"][0]["tap_step_percent"] = 5
    model["transformers_2w"][0]["tap_controller"]["deadband_pu"] = 0.002
    _, result = solve(model, EXACT)
    assert result.valid and any("t0 rounded to step" in text and "outside 0.999 to 1.001" in text for text in result.diagnostics)


def test_limits_hold_and_the_others_still_reach_their_setpoint():
    model = regulator((132, 33, 11))
    model["transformers_2w"][0]["tap_min"] = -1
    _, result = solve(model, EXACT)
    assert result.valid and result.state["tap_positions"]["t0"] == -1
    assert abs(result.voltage[1]) < 1 and abs(result.voltage[2]) == pytest.approx(1, abs=1e-7)
    assert any("t0 is at tap limit -1" in text for text in result.diagnostics)


def test_parallel_transformers_share_alike():
    model = regulator()
    model["transformers_2w"].append({**model["transformers_2w"][0], "id": "t0b", "name": "t0b"})
    _, result = solve(model, EXACT)
    a, b = result.state["tap_positions"].values()
    assert result.valid and a == pytest.approx(b, abs=1e-9) and abs(result.voltage[1]) == pytest.approx(1, abs=1e-7)
    assert result.flows["t0"]["to_mvar"] == pytest.approx(result.flows["t0b"]["to_mvar"], abs=1e-6)


def test_voltage_held_by_something_else_is_named():
    model = regulator()
    model["synchronous_machines"] = [{"id": "sg", "name": "sg", "bus": {"terminal": "n1"}, "control": "voltage", "p_mw": 5, "v_setpoint_pu": 1.02}]
    _, result = solve(model, EXACT)
    assert not result.valid and "t0 cannot change the voltage of n1" in result.diagnostics[0]


@pytest.mark.parametrize("options", [PLAIN, Options(1e-9, 30, distributed_slack="by_load")])
def test_sensitivity_is_the_slope_between_two_solutions(options):
    """Move one tap a little, solve twice as plain data, and compare the difference quotient."""
    model = regulator((132, 33, 11))
    snapshot, base = solve(model, options)
    slopes = _sensitivities(snapshot, options, base.voltage, snapshot.taps)
    h = 1e-3
    for k in range(2):
        plus, minus = ({"t0": 0, "t1": 0} | {f"t{k}": s * h} for s in (1, -1))
        ends = [np.abs(solve(as_rated_voltage(model, p), options)[1].voltage)[1:] for p in (plus, minus)]
        np.testing.assert_allclose(slopes[:, k], (ends[0] - ends[1]) / (2 * h), rtol=1e-4, atol=1e-8)


@pytest.mark.parametrize("method", [lambda s, o: solve_fd(s, o, "BX", 0.4, 0.3), lambda s, o: solve_gs(s, o, 1.47)])
def test_other_solvers_find_the_same_exact_positions(method):
    snapshot, expected = solve(regulator((132, 33, 11)), EXACT)
    result = method(snapshot, Options(1e-9, 5000, automatic_tap_adjustment="continuous"))
    assert result.valid
    assert result.state["tap_positions"] == pytest.approx(expected.state["tap_positions"], abs=1e-5)


# Three windings

def three_winding(side, controlled, step=1.25, mode="stepped"):
    model = feeder((132, 33, 11), (0, 0))
    model["loads"] = [{**model["loads"][0], "id": f"load{k}", "name": f"load{k}", "bus": {"terminal": f"n{k}"}, "p_mw": p, "q_mvar": q}
                      for k, p, q in ((1, 30, 18), (2, 8, 5))]
    model["transformers_2w"] = []
    model["transformers_3w"] = [{
        "id": "t3", "name": "t3", "hv": {"terminal": "n0"}, "lv": {"terminal": "n1"}, "tv": {"terminal": "n2"}, "model": "direct",
        "sn_hv_mva": 50, "sn_lv_mva": 50, "sn_tv_mva": 15, "vn_hv_kv": 132, "vn_lv_kv": 33, "vn_tv_kv": 11,
        "r_hl_pu": 0.004, "x_hl_pu": 0.12, "r_ht_pu": 0.005, "x_ht_pu": 0.1, "r_lt_pu": 0.005, "x_lt_pu": 0.07, "vector_group": "YNyn0d5",
        "tap_side": side, "tap_neutral": 0, "tap_min": -16, "tap_max": 16, "tap_step_percent": step,
        "tap_controller": {"enabled": True, "controlled_terminal": controlled, "v_setpoint_pu": 1.0, "deadband_pu": 0.02, "mode": mode}}]
    return model


@pytest.mark.parametrize("side,controlled,direction", [("hv", "n1", -1), ("hv", "n2", -1), ("lv", "n1", 1), ("tv", "n2", 1)])
@pytest.mark.parametrize("step", [1.25, -1.25])
@pytest.mark.parametrize("options", [EXACT, STEPPED])
def test_three_winding_changer_on_any_winding(side, controlled, direction, step, options):
    """A lower HV winding voltage raises the others; a higher LV or TV winding voltage raises its own side."""
    model = three_winding(side, controlled, step, "continuous" if options is EXACT else "stepped")
    _, free = solve(model, PLAIN)
    _, result = solve(model, options)
    k, position = int(controlled[1]), result.state["tap_positions"]["t3"]
    assert abs(free.voltage[k]) < 0.99
    assert result.valid and position * direction * np.sign(step) > 0
    assert abs(result.voltage[k]) == pytest.approx(1, abs=1e-7 if options is EXACT else 0.01)
    plain = copy.deepcopy(model)
    row = plain["transformers_3w"][0]
    row[f"vn_{side}_kv"] *= 1 + position * step / 100
    for field in [f for f in row if f.startswith("tap_")]:
        del row[field]
    _, expected = solve(plain, PLAIN)
    np.testing.assert_allclose(result.voltage, expected.voltage, atol=1e-9, rtol=0)


@pytest.mark.parametrize("options", [EXACT, STEPPED])
def test_the_answer_does_not_depend_on_the_present_position(options):
    """From another starting position the exact answer is the same, and stepping stops at the edge it meets first."""
    mode = "continuous" if options is EXACT else "stepped"
    model = three_winding("hv", "n1", mode=mode)
    _, first = solve(model, options)
    model["transformers_3w"][0]["tap_position"] = first.state["tap_positions"]["t3"] if options is STEPPED else -9
    _, second = solve(model, options)
    assert second.state["tap_positions"]["t3"] == pytest.approx(first.state["tap_positions"]["t3"], abs=1e-6)
    np.testing.assert_allclose(second.voltage, first.voltage, atol=1e-8, rtol=0)


def test_three_winding_changer_cannot_influence_its_own_supply():
    _, result = solve(three_winding("tv", "n0", mode="continuous"), EXACT)
    assert result.valid  # the source holds 1 pu, which is the setpoint
    model = three_winding("tv", "n0", mode="continuous")
    model["external_grids"][0]["v_setpoint_pu"] = 1.03
    _, result = solve(model, EXACT)
    assert not result.valid and "t3 cannot change the voltage of n0" in result.diagnostics[0]


# Shunt banks

def with_bank(q=-0.8, steps=6, on=0, low=0.985, high=1.0):
    model = feeder()
    model["transformers_2w"][0].pop("tap_controller")
    model["shunts"] = [{"id": "bank", "name": "bank", "bus": {"terminal": "n1"}, "p_mw": 0, "q_mvar": q, "steps_max": steps, "steps_on": on,
                        "shunt_controller": {"enabled": True, "controlled_terminal": "n1", "lower_pu": low, "upper_pu": high}}]
    model["schema_version"] = "1.1.0"
    return model


def one_shunt(model, q):
    model = copy.deepcopy(model)
    model["shunts"] = [{"id": "bank", "name": "bank", "bus": {"terminal": "n1"}, "p_mw": 0, "q_mvar": q}]
    return model


def test_capacitor_steps_are_switched_on_one_by_one():
    model = with_bank()
    _, result = solve(model, SHUNTS)
    steps = result.state["shunt_steps"]["bank"]
    actions = [text for e in result.trace for text in e.get("control_actions", [])]
    assert result.valid and steps > 1 and actions == [f"bank steps {k} to {k + 1}" for k in range(steps)]
    assert 0.985 <= abs(result.voltage[1]) <= 1.0
    _, plain = solve(one_shunt(model, -0.8 * steps), PLAIN)
    np.testing.assert_allclose(result.voltage, plain.voltage, atol=1e-9, rtol=0)
    _, before = solve(one_shunt(model, -0.8 * (steps - 1)), PLAIN)
    assert abs(before.voltage[1]) < 0.985


def test_reactor_steps_are_switched_off_when_the_voltage_is_low():
    _, result = solve(with_bank(q=0.5, on=6, low=0.94, high=0.96), SHUNTS)
    assert result.valid and result.state["shunt_steps"]["bank"] < 6 and abs(result.voltage[1]) >= 0.94


def test_bank_without_steps_left_is_reported():
    _, result = solve(with_bank(steps=2), SHUNTS)
    assert result.valid and result.state["shunt_steps"]["bank"] == 2
    assert any("bank has 2 of 2 steps on and can do no more" in text for text in result.diagnostics)


def test_steps_that_jump_over_the_band_are_hunting():
    _, result = solve(with_bank(q=-3, low=0.985, high=0.986), SHUNTS)
    assert not result.valid and "hunting" in result.diagnostics[0]


def test_bank_stays_put_when_the_command_says_so():
    _, result = solve(with_bank(on=2), PLAIN)
    assert result.state["shunt_steps"]["bank"] == 2


def test_transformer_settles_first_and_the_bank_does_the_rest():
    model = with_bank(low=0.99, high=1.01)
    model["transformers_2w"][0] = transformer(0, 33, 11) | {"tap_min": -1}
    _, result = solve(model, Options(1e-9, 30, automatic_tap_adjustment="stepped", automatic_shunt_adjustment=True))
    actions = [text for e in result.trace for text in e.get("control_actions", [])]
    assert result.valid and actions[0] == "t0 tap 0 to -1" and all(a.startswith("bank") for a in actions[1:]) and len(actions) > 1
    assert 0.99 <= abs(result.voltage[1]) <= 1.01


def test_steps_without_a_number_mean_the_whole_bank():
    model = with_bank()
    for field in ("steps_on", "shunt_controller"):
        del model["shunts"][0][field]
    np.testing.assert_allclose(prepare(model).value.shunts[0][1], 0.048j, rtol=1e-12)


@pytest.mark.parametrize("change,code", [({"steps_on": 7}, "SHUNT_STEPS"), ({"shunt_controller": {"enabled": True, "controlled_terminal": "x", "lower_pu": 1, "upper_pu": 1.1}}, "UNKNOWN_TERMINAL"),
                                         ({"shunt_controller": {"enabled": True, "controlled_terminal": "n1", "lower_pu": 1, "upper_pu": 1}}, "VOLTAGE_LIMITS")])
def test_contradicting_bank_data_is_named(change, code):
    model = with_bank()
    model["shunts"][0].update(change)
    assert [d.code for d in validate_network_v1(model)] == [code]
