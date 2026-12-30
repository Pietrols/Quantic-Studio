"""Tap, remote voltage and slack-sharing controls on authored networks (WP-3.12)."""
import json
from pathlib import Path

import numpy as np
import pytest
from qe_power.native.core import build_ybus, move_tap, prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options

STEPPED = Options(1e-9, 30, automatic_tap_adjustment="stepped")


def feeder(levels=(33, 11), load=(8, 4)):
    """A slack source at n0 and one 10 MVA transformer between each pair of levels."""
    model = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    terminal = model["terminals"][0]
    model.update(lines=[], scenarios=[])
    model["terminals"] = [{**terminal, "id": f"n{k}", "name": f"n{k}", "nominal_kv": kv} for k, kv in enumerate(levels)]
    model["external_grids"][0]["bus"] = {"terminal": "n0"}
    model["loads"][0].update(bus={"terminal": f"n{len(levels) - 1}"}, p_mw=load[0], q_mvar=load[1])
    model["transformers_2w"] = [transformer(k, levels[k], levels[k + 1]) for k in range(len(levels) - 1)]
    return model


def transformer(k, hv, lv, **controller):
    return {"id": f"t{k}", "name": f"t{k}", "hv": {"terminal": f"n{k}"}, "lv": {"terminal": f"n{k + 1}"}, "model": "direct",
            "sn_mva": 10, "vn_hv_kv": hv, "vn_lv_kv": lv, "uk_percent": 10, "pcu_kw": 60, "tap_side": "hv", "tap_neutral": 0,
            "tap_min": -8, "tap_max": 8, "tap_step_percent": 1.25,
            "tap_controller": {"enabled": True, "controlled_terminal": f"n{k + 1}", "v_setpoint_pu": 1.0, "deadband_pu": 0.02,
                               "mode": "stepped"} | controller}


def solve(model, options=STEPPED):
    outcome = prepare(model)
    assert outcome.ok, outcome.diagnostics
    return outcome.value, solve_nr(outcome.value, options)


def test_transformer_moves_one_step_per_outer_iteration_until_inside_its_band():
    model = feeder()
    snapshot, result = solve(model)
    assert result.valid
    position = result.state["tap_positions"]["t0"]
    assert 0.99 <= abs(result.voltage[1]) <= 1.01
    # One step less would still be outside: the controller stopped at the first position that fits.
    previous = solve_nr(move_tap(snapshot, snapshot.taps[0], position + 1), Options(1e-9, 30))
    assert abs(previous.voltage[1]) < 0.99
    moves = [entry["control_actions"] for entry in result.trace if "control_actions" in entry]
    assert position == -3
    assert moves == [["t0 tap 0 to -1"], ["t0 tap -1 to -2"], ["t0 tap -2 to -3"]]


@pytest.mark.parametrize("side,step,direction", [("hv", 1.25, -1), ("hv", -1.25, 1), ("lv", 1.25, 1), ("lv", -1.25, -1)])
def test_step_direction_follows_winding_and_sign(side, step, direction):
    """The controller stops at the first position inside its band, on the correct side of neutral."""
    model = feeder()
    model["transformers_2w"][0].update(tap_side=side, tap_step_percent=step)
    snapshot, result = solve(model)
    position = result.state["tap_positions"]["t0"]
    assert result.valid and position * direction > 0 and abs(result.voltage[1]) >= 0.99
    before = solve_nr(move_tap(snapshot, snapshot.taps[0], position - direction), Options(1e-9, 30))
    assert abs(before.voltage[1]) < 0.99


def test_control_of_the_hv_side_moves_the_other_way():
    """A generator transformer: the machine holds its LV terminals, the taps hold the HV node."""
    model = feeder((33, 33, 11), (0, 0))
    model["transformers_2w"].pop(0)
    model["lines"] = [{"id": "l", "name": "l", "from": {"terminal": "n0"}, "to": {"terminal": "n1"}, "model": "direct",
                       "length_km": 30, "r_ohm_per_km": 0.2, "x_ohm_per_km": 0.4}]
    model["loads"][0].update(bus={"terminal": "n1"}, p_mw=8, q_mvar=2)
    model["transformers_2w"][0]["tap_controller"]["controlled_terminal"] = "n1"
    model["synchronous_machines"] = [{"id": "sg", "name": "sg", "bus": {"terminal": "n2"}, "control": "voltage", "p_mw": 5, "v_setpoint_pu": 1.0}]
    _, free = solve(model, Options(1e-9, 30))
    _, result = solve(model)
    assert abs(free.voltage[1]) < 0.99 <= abs(result.voltage[1]) <= 1.01
    assert result.state["tap_positions"]["t1"] > 0


def test_two_transformers_in_series_settle_without_hunting():
    model = feeder((132, 33, 11))
    _, result = solve(model)
    assert result.valid
    assert all(0.99 <= abs(v) <= 1.01 for v in result.voltage[1:])


def test_band_narrower_than_a_step_is_reported_as_hunting():
    model = feeder()
    model["transformers_2w"][0]["tap_step_percent"] = 2.5
    model["transformers_2w"][0]["tap_controller"]["deadband_pu"] = 0.001
    _, result = solve(model)
    assert (result.status, result.valid, result.voltage) == ("not_converged", False, None)
    assert "hunting" in result.diagnostics[0] and "t0" in result.diagnostics[0]


def test_tap_limit_is_reported_and_the_solution_kept():
    model = feeder()
    model["transformers_2w"][0]["tap_min"] = -1
    _, result = solve(model)
    assert result.valid and result.state["tap_positions"]["t0"] == -1
    assert any("t0 is at tap limit -1" in text and "n1" in text for text in result.diagnostics)


@pytest.mark.parametrize("method", [lambda s: solve_fd(s, STEPPED_LONG, "BX", 0.4, 0.3), lambda s: solve_gs(s, STEPPED_LONG, 1.47)])
def test_other_methods_reach_the_same_positions(method):
    snapshot, expected = solve(feeder((132, 33, 11)))
    result = method(snapshot)
    assert result.valid and result.state["tap_positions"] == expected.state["tap_positions"]
    np.testing.assert_allclose(result.voltage, expected.voltage, atol=1e-9, rtol=0)


STEPPED_LONG = Options(1e-9, 5000, automatic_tap_adjustment="stepped")


def three_node():
    """Lossless triangle-free line n0 - n1 - n2 with 1 pu of reactance per section on 100 MVA."""
    model = feeder((11, 11, 11), (30, 0))
    model["transformers_2w"] = []
    model["lines"] = [{"id": f"l{k}", "name": f"l{k}", "from": {"terminal": f"n{k}"}, "to": {"terminal": f"n{k + 1}"},
                       "model": "direct", "length_km": 1, "r_pu": 0, "x_pu": 0.1} for k in range(2)]
    model["external_grids"][0]["p_mw"] = 20
    model["synchronous_machines"] = [{"id": "sg", "name": "sg", "bus": {"terminal": "n1"}, "control": "voltage", "p_mw": 5, "v_setpoint_pu": 1.0}]
    return model


def test_slack_shared_by_generation_matches_the_hand_calculation():
    """Lossless: 30 MW demand, 25 MW scheduled. The missing 5 MW splits 20:5, so 24 and 6 MW."""
    _, result = solve(three_node(), Options(1e-9, 30, distributed_slack="by_generation"))
    assert result.valid
    assert result.trace[-1]["shared_imbalance_mw"] == pytest.approx(5, abs=1e-8)
    assert result.flows["l0"]["from_mw"] == pytest.approx(24, abs=1e-8)
    assert result.flows["l1"]["from_mw"] - result.flows["l0"]["from_mw"] == pytest.approx(6, abs=1e-8)


def test_remote_regulation_holds_the_other_terminal():
    """The machine at n1 holds n2. Fixing n1 at the voltage found must reproduce the state."""
    model = three_node()
    model["loads"][0].update(q_mvar=15)
    model["synchronous_machines"][0].update(controlled_terminal="n2", v_setpoint_pu=1.01)
    _, remote = solve(model, Options(1e-9, 30))
    assert remote.valid and abs(remote.voltage[2]) == pytest.approx(1.01, abs=1e-12)
    del model["synchronous_machines"][0]["controlled_terminal"]
    model["synchronous_machines"][0]["v_setpoint_pu"] = abs(remote.voltage[1])
    _, local = solve(model, Options(1e-9, 30))
    np.testing.assert_allclose(remote.voltage, local.voltage, atol=1e-10, rtol=0)


def test_remote_machine_at_its_limit_lets_the_target_go():
    model = three_node()
    model["loads"][0].update(q_mvar=15)
    model["synchronous_machines"][0].update(controlled_terminal="n2", v_setpoint_pu=1.01, q_min_mvar=-5, q_max_mvar=5)
    snapshot, result = solve(model, Options(1e-9, 30, consider_q_limits=True))
    assert result.valid and result.state["at_reactive_limit"] == {"n1": "max"}
    injected = (result.voltage * np.conj(build_ybus(snapshot) @ result.voltage)).imag * 100
    assert injected[1] == pytest.approx(5, abs=1e-7) and abs(result.voltage[2]) < 1.01


@pytest.mark.parametrize("method", [lambda s, o: solve_fd(s, o, "XB", 0.4, 0.3), lambda s, o: solve_gs(s, o, 1.4)])
def test_methods_without_the_extra_equations_say_so(method):
    snapshot = prepare(three_node()).value
    result = method(snapshot, Options(1e-9, 30, distributed_slack="by_load"))
    assert result.status == "invalid_options" and "Newton-Raphson" in result.diagnostics[0]


def test_slack_machine_yields_to_the_external_grid():
    model = three_node()
    model["synchronous_machines"][0]["control"] = "slack"
    _, result = solve(model, Options(1e-9, 30))
    assert result.status == "converged"
    assert result.flows["l1"]["from_mw"] - result.flows["l0"]["from_mw"] == pytest.approx(5, abs=1e-8)
    assert any("n0 is the reference" in text for text in result.diagnostics)


def test_largest_machine_becomes_reference_only_when_asked():
    model = three_node()
    model["external_grids"] = []
    model["synchronous_machines"].append({**model["synchronous_machines"][0], "id": "big", "bus": {"terminal": "n0"}, "p_mw": 25})
    _, refused = solve(model, Options(1e-9, 30))
    assert refused.status == "invalid_topology"
    _, result = solve(model, Options(1e-9, 30, automatic_reference=True))
    assert result.valid and any("n0 was chosen as reference" in text for text in result.diagnostics)


def test_limited_machine_returns_to_voltage_control():
    """sg exports to a machine that absorbs. sg passes Qmax first and is held there.

    Holding the absorber at its own Qmin then relieves sg, whose voltage rises
    above its setpoint, so it must be released. The end state is checked against
    the same network with sg unlimited and the absorber entered as fixed power.
    """
    model = three_node()
    model["loads"][0].update(p_mw=5)
    model["synchronous_machines"][0].update(v_setpoint_pu=1.05, q_min_mvar=-200, q_max_mvar=115)
    absorber = {"id": "sc", "name": "sc", "bus": {"terminal": "n2"}, "control": "voltage", "p_mw": 0, "v_setpoint_pu": 0.95,
                "q_min_mvar": -55, "q_max_mvar": 200}
    model["synchronous_machines"].append(absorber)
    _, result = solve(model, Options(1e-9, 30, consider_q_limits=True))
    actions = [text for entry in result.trace for text in entry.get("control_actions", [])]
    assert actions == ["n1 held at its Qmax limit", "n2 held at its Qmin limit", "n1 returned to voltage control"]
    assert result.valid and result.state["at_reactive_limit"] == {"n2": "min"}
    absorber.update(control="pq", q_mvar=-55)
    _, expected = solve(model, Options(1e-9, 30))
    np.testing.assert_allclose(result.voltage, expected.voltage, atol=1e-10, rtol=0)
