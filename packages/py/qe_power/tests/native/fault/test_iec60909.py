"""IEC 60909 against pandapower, hand arithmetic and, when available, private textbook examples."""
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.shortcircuit import validate_shortcircuit_command, validate_shortcircuit_result
from qe_power.adapters.pandapower.authored_faults import iec_plant
from qe_power.native.fault import run_short_circuit
from qe_power.native.fault.iec60909 import (
    fictitious_resistance,
    generator_factor,
    kappa_of,
    mu_of,
    q_of,
    thermal_m,
    transformer_factor,
    voltage_factor,
)

SQRT3 = math.sqrt(3)


def command(kind="three_phase", case="max", **more):
    return {"schema_version": "1.0.0", "id": "iec", "method": "iec60909", "fault_type": kind, "case": case, "terminal_ids": None,
            "lv_tolerance_percent": 10, "t_min_s": 0.1, "duration_s": 0.4} | more


def solve(network, **options):
    result, notes = run_short_circuit(network, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_shortcircuit_result(result) == []
    return result, {f["terminal_id"]: f for f in result["faults"]}


def bus_network(**lists):
    """One 11 kV terminal with whatever is connected to it."""
    kinds = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines",
             "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")
    base = {"schema_version": "1.1.0", "network_id": "b", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
            "terminals": [{"id": "B", "name": "B", "grid_id": "g", "nominal_kv": 11, "phase_technology": "ABC", "usage": "busbar"}]}
    return base | {k: [{"name": r["id"], "bus": {"terminal": "B"}} | r for r in lists.get(k, [])] for k in kinds}


GRID = {"id": "Q", "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 250, "rx_max": 0.1, "s_sc_min_mva": 200, "rx_min": 0.1, "x2x1_max": 1}
GENERATOR = {"id": "G", "control": "pq", "p_mw": 1, "q_mvar": 0, "sn_mva": 12, "vn_kv": 11, "xdss_pu": 0.12, "rdss_ohm": 0.06, "cos_phi": 0.8}
MOTOR = {"id": "M", "p_mw": 3, "q_mvar": 1, "vn_kv": 11, "rated_p_mw": 4, "rated_efficiency": 0.96, "cos_phi": 0.88, "pole_pairs": 2,
         "locked_rotor_current_ratio": 5.5, "locked_rotor_rx": 0.1}


@pytest.mark.parametrize("frequency", [50, 60])
@pytest.mark.parametrize("generator", [True, False])
@pytest.mark.parametrize("case", ["max", "min"])
def test_initial_peak_and_thermal_current_agree_with_pandapower(case, generator, frequency):
    model, reference = iec_plant(case, generator=generator, frequency=frequency)
    _, faults = solve(model, case=case)
    for k in range(4):
        fault = faults[f"n{k}"]
        assert fault["ik_ka"] == pytest.approx(reference.ikss_ka[k], rel=1e-9), k
        assert fault["iec"]["ip_ka"] == pytest.approx(reference.ip_ka[k], rel=1e-9), k
        if frequency == 50:  # pandapower computes m for 50 Hz only
            assert fault["iec"]["ith_ka"] == pytest.approx(reference.ith_ka[k], rel=1e-9), k


@pytest.mark.parametrize("fault,kind", [("2ph", "phase_to_phase"), ("1ph", "phase_to_earth")])
@pytest.mark.parametrize("case", ["max", "min"])
def test_unbalanced_initial_current_agrees_with_pandapower(case, fault, kind):
    model, reference = iec_plant(case, fault, generator=False)
    _, faults = solve(model, kind=kind, case=case)
    for k in range(4):
        assert faults[f"n{k}"]["ik_ka"] == pytest.approx(reference.ikss_ka[k], rel=1e-6), k


def test_generator_by_hand():
    """One machine on its own busbar: every current from its rating plate."""
    result, faults = solve(bus_network(synchronous_machines=[GENERATOR]))
    x = 0.12 * 121 / 12
    k_g = 1.1 / (1 + 0.12 * 0.6)
    initial = 1.1 * 11 / SQRT3 / (k_g * abs(complex(0.06, x)))
    kappa = 1.02 + 0.98 * math.exp(-3 * 0.07)  # 12 MVA above 1 kV: RGf = 0.07 Xd''
    ratio = initial / (12 / SQRT3 / 11)
    mu = 0.62 + 0.72 * math.exp(-0.32 * ratio)
    iec = faults["B"]["iec"]
    assert result["factors"] == [{"element_id": "G", "factor": "KG", "value": pytest.approx(k_g, rel=1e-12)}]
    assert faults["B"]["ik_ka"] == pytest.approx(initial, rel=1e-12)
    assert iec["ip_ka"] == pytest.approx(kappa * math.sqrt(2) * initial, rel=1e-12)
    # The drop over the reactance alone is a little below c Un, so Ib is not exactly mu Ik''.
    assert iec["ib_ka"] == pytest.approx(abs(1 - 1j * x / complex(0.06, x) * (1 - mu)) * initial, rel=1e-12)
    assert iec["ib_ka"] == pytest.approx(mu * initial, rel=1e-2)
    assert iec["near_generator"] and iec["ik_steady_ka"] is None and "lambda" in iec["unavailable"][0]["reason"]


def test_a_generator_that_runs_above_its_rated_voltage_gives_more_current():
    """KG has the highest lasting voltage in place of the rated one, so 5 percent more voltage is 5 percent less impedance."""
    _, plain = solve(bus_network(synchronous_machines=[GENERATOR]))
    _, higher = solve(bus_network(synchronous_machines=[GENERATOR | {"voltage_control_range_percent": 5}]))
    assert higher["B"]["ik_ka"] == pytest.approx(1.05 * plain["B"]["ik_ka"], rel=1e-12)


def test_motor_and_grid_by_hand():
    _, faults = solve(bus_network(external_grids=[GRID], asynchronous_machines=[MOTOR]))
    iec = faults["B"]["iec"]
    z_grid = 1.1 * 121 / 250 / abs(complex(0.1, 1)) * complex(0.1, 1)
    rated = 4 / 0.96 / 0.88 / SQRT3 / 11
    z_motor = 11 / SQRT3 / (5.5 * rated) / abs(complex(0.1, 1)) * complex(0.1, 1)
    source = 1.1 * 11 / SQRT3
    grid, motor = source / z_grid, source / z_motor
    assert faults["B"]["ik_ka"] == pytest.approx(abs(grid + motor), rel=1e-12)
    decay = (0.62 + 0.72 * math.exp(-0.32 * abs(motor) / rated)) * (0.57 + 0.12 * math.log(4 / 2))
    breaking = grid + motor - 1j * z_motor.imag * motor / source * (1 - decay) * motor
    assert iec["ib_ka"] == pytest.approx(abs(breaking), rel=1e-12)
    assert abs(grid) < iec["ib_ka"] < faults["B"]["ik_ka"]
    assert iec["near_generator"]  # the motor adds more than 5 percent
    assert iec["ik_steady_ka"] == pytest.approx(abs(grid), rel=1e-12)  # but only a generator needs lambda
    assert not iec["unavailable"]


def test_far_from_generators_nothing_decays():
    small = MOTOR | {"rated_p_mw": 0.1, "p_mw": 0.1, "q_mvar": 0}
    _, faults = solve(bus_network(external_grids=[GRID], asynchronous_machines=[small]))
    fault, iec = faults["B"], faults["B"]["iec"]
    assert not iec["near_generator"] and iec["ib_ka"] == fault["ik_ka"]
    assert iec["ik_steady_ka"] == pytest.approx(250 / SQRT3 / 11, rel=1e-12)  # motors do not feed it
    assert not iec["unavailable"]


def test_unbalanced_near_a_generator_says_what_it_cannot_give():
    _, faults = solve(bus_network(external_grids=[GRID], synchronous_machines=[GENERATOR | {"x2_pu": 0.12}]), kind="phase_to_phase")
    iec = faults["B"]["iec"]
    assert iec["ib_ka"] is None and iec["ik_steady_ka"] is None
    assert {u["field"] for u in iec["unavailable"]} == {"ib_ka", "ik_steady_ka"}
    assert iec["ip_ka"] > 0


def test_motor_without_pole_pairs_loses_only_the_breaking_current():
    motor = {k: v for k, v in MOTOR.items() if k != "pole_pairs"}
    _, faults = solve(bus_network(external_grids=[GRID], asynchronous_machines=[motor]))
    iec = faults["B"]["iec"]
    assert iec["ib_ka"] is None and iec["ip_ka"] > 0
    assert any("M needs rated_p_mw and pole_pairs" in u["reason"] for u in iec["unavailable"])


def test_a_machine_behind_a_phase_shifting_transformer_decays_the_same():
    """The winding shift turns its current; the breaking current must not notice."""
    answers = []
    for group in ("Dd0", "Dy11", "Yd1", "Dy5"):
        network = bus_network(external_grids=[GRID])
        network["terminals"].append(network["terminals"][0] | {"id": "S", "name": "S", "nominal_kv": 6.6})
        network["transformers_2w"] = [{"id": "T", "name": "T", "hv": {"terminal": "B"}, "lv": {"terminal": "S"}, "model": "direct", "sn_mva": 10,
                                       "vn_hv_kv": 11, "vn_lv_kv": 6.6, "uk_percent": 8, "pcu_kw": 60, "vector_group": group}]
        network["synchronous_machines"] = [GENERATOR | {"name": "G", "bus": {"terminal": "S"}, "vn_kv": 6.6, "sn_mva": 8}]
        answers.append([solve(network)[1][t]["iec"]["ib_ka"] for t in ("B", "S")])
    np.testing.assert_allclose(answers, [answers[0]] * 4, rtol=1e-10)


@pytest.mark.parametrize("change,word", [
    (lambda n: n["lines"][0].pop("end_temperature_celsius"), "end_temperature_celsius"),
    (lambda n: n["synchronous_machines"][0].pop("cos_phi"), "cos_phi"),
    (lambda n: n["transformers_2w"][0].update(power_station_unit=True), "names this unit transformer"),
])
def test_what_is_missing_stops_the_study(change, word):
    network, _ = iec_plant("min")
    change(network)
    result, notes = run_short_circuit(network, command(case="min"))
    assert result is None and any(word in d.message for d in notes)


def test_the_two_methods_take_different_settings():
    assert validate_shortcircuit_command(command()) == []
    assert validate_shortcircuit_command(command() | {"voltage_pu": 1.0})
    assert validate_shortcircuit_command({k: v for k, v in command().items() if k != "t_min_s"})
    assert validate_shortcircuit_command(command() | {"method": "classical_no_load"})


def test_factors_at_their_limits():
    assert [voltage_factor(*k) for k in ((0.4, "max", 6), (0.4, "max", 10), (0.4, "min", 10), (11, "max", 6), (11, "min", 6))] == [1.05, 1.1, 0.95, 1.1, 1.0]
    assert transformer_factor(1.1, 0.075) == pytest.approx(1, rel=1e-12)
    assert generator_factor(11, 11, 1.1, 0.2, 1) == pytest.approx(1.1)
    assert [fictitious_resistance(*k) for k in ((0.4, 1), (11, 99), (11, 100))] == [0.15, 0.07, 0.05]
    assert kappa_of(0) == pytest.approx(2) and kappa_of(10) == pytest.approx(1.02, abs=1e-3)
    assert mu_of(2, 0.1) == 1 and mu_of(9, 0.02) > mu_of(9, 0.05) > mu_of(9, 0.1) > mu_of(9, 0.25) > 0.56
    assert q_of(50, 0.02) == 1 and q_of(0.01, 0.25) == 0
    assert thermal_m(2, 50, 1) == 2 and thermal_m(1.02, 50, 1) < 0.01


@pytest.mark.parametrize("t_min,mu,q", [(0.02, 0.9109, 0.9468), (0.05, 0.8238, 0.7068), (0.1, 0.7654, 0.4868), (0.25, 0.7006, 0.1907)])
def test_decay_at_every_time_delay(t_min, mu, q):
    """Worked with a calculator from Das eqs. 8.22 and 8.36: five times rated current, and 0.5 MW per pole pair."""
    assert mu_of(5, t_min) == pytest.approx(mu, abs=5e-5)
    assert q_of(0.5, t_min) == pytest.approx(q, abs=5e-5)


@pytest.mark.skipif("QE_REFERENCES" not in os.environ, reason="needs the private library")
def test_private_worked_examples():
    """Values stay in the private repository; only pass or fail leaves it."""
    folder = Path(os.environ["QE_REFERENCES"]) / "fixtures/iec60909"
    if not folder.is_dir():
        pytest.skip("no private IEC 60909 fixtures yet")
    for path in sorted(folder.glob("*.json")):
        case = json.loads(path.read_text())
        result, _ = run_short_circuit(case["network"], case["command"])
        fault = result["faults"][0]
        for name, expected in case["expected"].items():
            value = fault["ik_ka"] if name == "ik_ka" else fault["iec"][name]
            assert math.isclose(value, expected, rel_tol=case["relative_tolerance"]), f"{path.stem} {name}"


def test_a_rating_equal_to_the_duty_is_sufficient_whatever_the_rounding():
    network = bus_network(external_grids=[GRID])
    network["terminals"].append(network["terminals"][0] | {"id": "C", "name": "C"})
    network["switches"] = [{"id": "S", "name": "S", "from": {"terminal": "B"}, "to": {"terminal": "C"}, "kind": "circuit_breaker", "closed": True, "rated_making_ka": 1.0}]
    duty = solve(network)[0]["equipment_checks"][0]["duty_ka"]
    for rating, sufficient in ((duty, True), (math.nextafter(duty, 0), True), (0.9999 * duty, False)):
        network["switches"][0]["rated_making_ka"] = rating
        assert solve(network)[0]["equipment_checks"][0]["sufficient"] is sufficient
