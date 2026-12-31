"""Motor starting against the nameplate, a hand voltage divider and an independent time simulation (WP-3.22)."""
import math

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.motor.machine import motor_from
from qe_power.native.study import run_plant_study
from scipy.integrate import solve_ivp

DATA = {"id": "M", "vn_kv": 11, "sn_mva": 2.4, "rated_p_mw": 2, "pole_pairs": 2, "locked_rotor_current_ratio": 5.5, "locked_rotor_rx": 0.25}
W = 2 * math.pi * 50 / 2


def command(**changes):
    base = {"schema_version": "1.0.0", "study": "motor_starting", "id": "start", "motor_id": "M", "starter": "direct", "rated_speed_rpm": 1485,
            "locked_rotor_torque_percent": 90, "breakdown_torque_percent": 230, "inertia_kgm2": 400, "load_breakaway_percent": 10,
            "load_torque_percent": 80, "load_exponent": 2, "min_voltage_pu": None}
    return base | changes


def plant(x_ohm=0.0, load_mw=0.0):
    """Ideal 11 kV source, one feeder and the motor. The feeder sets the voltage drop."""
    kinds = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")
    terminal = {"grid_id": "g", "nominal_kv": 11, "phase_technology": "ABC", "usage": "busbar"}
    network = {"schema_version": "1.1.0", "network_id": "start", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
               "terminals": [terminal | {"id": t, "name": t} for t in ("S", "B")], **{k: [] for k in kinds},
               "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "S"}, "control": "slack", "v_setpoint_pu": 1}],
               "asynchronous_machines": [DATA | {"name": "M", "bus": {"terminal": "B"}, "p_mw": 1.6, "q_mvar": 0.8}]}
    network["series_reactors"] = [{"id": "X", "name": "X", "from": {"terminal": "S"}, "to": {"terminal": "B"}, "r_ohm": 0, "x_ohm": max(x_ohm, 1e-6)}]
    if load_mw:
        network["loads"] = [{"id": "L", "name": "L", "bus": {"terminal": "B"}, "model": "constant_impedance", "p_mw": load_mw, "q_mvar": 0}]
    return network


def start(network, **changes):
    result, notes = run_plant_study(network, command(**changes))
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {f["label"]: f["value"] for f in result["summary"]}


def test_the_model_meets_every_nameplate_value():
    motor = motor_from(DATA, command(), 50)
    slips = np.linspace(1e-4, 1, 200001)
    torque = motor.airgap_power(slips, 1)
    rated = (2 / 2.4) / 0.99
    assert abs(1 / motor.impedance(1)) == pytest.approx(5.5, rel=1e-12)
    assert motor.impedance(1).real / motor.impedance(1).imag == pytest.approx(0.25, rel=1e-12)
    assert torque[-1] / rated == pytest.approx(0.9, rel=1e-9)
    assert motor.airgap_power(0.01, 1) / rated == pytest.approx(1, rel=1e-9)
    assert torque.max() / rated == pytest.approx(2.3, rel=1e-5)
    assert np.all(np.diff(torque[slips < 0.01]) > 0)  # rated speed lies on the stable side


def simulated(motor, inertia, load, voltage=1.0, until=60):
    """The same motor written out again and integrated in time by scipy, on a stiff supply."""
    def torque(speed):
        s = max(1 - speed, 1e-9)
        r2, x = motor.r2[0] + (motor.r2[1] - motor.r2[0]) * s, motor.x[0] + (motor.x[1] - motor.x[0]) * s
        return voltage ** 2 * r2 / s / ((motor.r1 + r2 / s) ** 2 + x ** 2) * 2.4e6 / W
    solved = solve_ivp(lambda t, w: [(torque(w[0] / W) - load(w[0] / W)) / inertia], (0, until), [0], rtol=1e-9, atol=1e-6, dense_output=True, max_step=0.05)
    return solved


def test_run_up_time_agrees_with_a_time_simulation():
    result, facts = start(plant())
    motor = motor_from(DATA, command(), 50)
    rated = 2e6 / (0.99 * W)
    solved = simulated(motor, 400, lambda n: rated * (0.1 + 0.7 * (n / 0.99) ** 2))
    curve = result["charts"][0]["series"][0]
    assert facts["Outcome"] == "started"
    for wanted in (20, 50, 80, 95, 98):
        seen = np.interp(wanted, curve["y"], curve["x"])
        exact = np.interp(wanted / 100 * W, solved.y[0], solved.t)
        assert seen == pytest.approx(exact, rel=2e-3), wanted
    assert facts["Final speed"] == pytest.approx(solved.y[0][-1] * 30 / math.pi, rel=2e-3)


def test_voltage_dip_is_the_hand_divider():
    """At standstill: source 1 pu, feeder X, motor impedance, and nothing else."""
    result, facts = start(plant(x_ohm=1.5))
    z = 121 / 2.4 / 5.5 / math.hypot(1, 0.25) * complex(0.25, 1)
    current = 11 / math.sqrt(3) / abs(z + 1.5j)
    assert facts["Lowest voltage at the motor"] == pytest.approx(abs(z) / abs(z + 1.5j), rel=1e-6)
    assert facts["Current at standstill"] == pytest.approx(current, rel=1e-6)
    assert facts["Torque at standstill"] == pytest.approx(90 * (abs(z) / abs(z + 1.5j)) ** 2, rel=1e-6)
    direct = start(plant())[1]
    assert facts["Run-up time"] > direct["Run-up time"]


@pytest.mark.parametrize("starter,extra,share", [("star_delta", {}, 1 / 3), ("autotransformer", {"autotransformer_tap_percent": 65}, 0.65 ** 2)])
def test_reduced_voltage_starters_scale_line_current_and_torque_alike(starter, extra, share):
    direct = start(plant(), load_breakaway_percent=5, load_torque_percent=20)[1]
    result, facts = start(plant(), starter=starter, changeover_speed_percent=85, load_breakaway_percent=5, load_torque_percent=20, **extra)
    assert facts["Current at standstill"] == pytest.approx(share * direct["Current at standstill"], rel=1e-5)
    assert facts["Torque at standstill"] == pytest.approx(share * direct["Torque at standstill"], rel=1e-5)
    stages = result["tables"][1]["rows"]
    assert facts["Outcome"] == "started" and len(stages) == 2 and stages[0]["cells"][4] == pytest.approx(85)
    assert stages[1]["cells"][1] == stages[0]["cells"][2]  # the second stage begins when the first ends


def test_reactor_takes_its_share_of_the_voltage():
    _, facts = start(plant(), starter="series_reactor", reactor_ohm=3, changeover_speed_percent=80)
    z = 121 / 2.4 / 5.5 / math.hypot(1, 0.25) * complex(0.25, 1)
    assert facts["Current at standstill"] == pytest.approx(11 / math.sqrt(3) / abs(z + 3j), rel=1e-5)


def test_load_heavier_than_the_starting_torque_stays_put():
    result, facts = start(plant(), load_breakaway_percent=95)
    assert facts["Outcome"] == "does not start" and facts["Run-up time"] is None and facts["Final speed"] == 0
    assert result["violations"][0]["kind"] == "does not start"


def test_star_connection_that_cannot_reach_the_changeover_stalls():
    result, facts = start(plant(), starter="star_delta", changeover_speed_percent=90, load_torque_percent=95)
    assert facts["Outcome"] == "stalls" and "never reaches the changeover" in result["messages"][0]


def test_voltage_limit_names_the_terminals():
    result, _ = start(plant(x_ohm=1.5), min_voltage_pu=0.9)
    assert [v["element_id"] for v in result["violations"]] == ["B"]


def test_a_dead_part_of_the_network_is_named_and_fails_the_check():
    network = plant()
    network["terminals"].append(network["terminals"][0] | {"id": "D", "name": "D"})
    network["loads"] = [{"id": "L", "name": "L", "bus": {"terminal": "D"}, "model": "constant_power", "p_mw": 2, "q_mvar": 1}]
    result, facts = start(network)
    assert facts["Outcome"] == "started" and {"kind": "no_supply", "element_id": "L", "value": 2.0, "limit": 0.0, "unit": "MW"} in result["violations"]
    assert "Without supply" in result["messages"][0] and [r["cells"][0] for r in result["tables"][0]["rows"]] == ["S", "B"]
    network["asynchronous_machines"][0]["bus"] = {"terminal": "D"}
    assert "D has no supply" in run_plant_study(network, command())[1][0].message


def test_other_load_on_the_board_shares_the_dip():
    alone, shared = (start(plant(x_ohm=1.5, load_mw=mw))[1]["Lowest voltage at the motor"] for mw in (0, 3))
    assert shared < alone


@pytest.mark.parametrize("change,word", [({"rated_speed_rpm": 1000}, "does not fit"), ({"locked_rotor_torque_percent": 400}, "Check locked_rotor_rx"), ({"breakdown_torque_percent": 5000}, "Reachable")])
def test_contradicting_nameplate_is_explained(change, word):
    result, notes = run_plant_study(plant(), command(**change))
    assert result is None and word in notes[0].message


def test_each_starter_asks_for_its_own_data():
    assert validate_plant_command(command()) == []
    assert validate_plant_command(command(starter="star_delta"))
    assert validate_plant_command(command(starter="autotransformer", changeover_speed_percent=80))
    assert validate_plant_command(command(reactor_ohm=2))


def test_a_breakdown_torque_beside_a_jump_is_refused_by_name():
    """The search found a sign change where no motor exists, and the study then ended without a reason."""
    result, notes = run_plant_study(plant(), command(breakdown_torque_percent=2, load_exponent=0))
    assert result is None and [d.code for d in notes] == ["STUDY_REFUSED"] and "breakdown torque of 2 %" in notes[0].message
