"""ANSI duties against hand calculations (WP-3.27)."""
import json
import math
from pathlib import Path

import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.ansi import (
    interrupting_factor,
    low_voltage_factor,
    motor_class,
    peak_factor,
)
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")


def command(**changes):
    return {"schema_version": "1.0.0", "study": "ansi_duty", "id": "duty", "voltage_pu": 1.0, "case": "max", "terminal_ids": None, "breaker_cycles": 5, "motor_classes": [], "breakers": []} | changes


def bus(kv=13.8, **rows):
    """One bus with a 500 MVA grid of R/X = 0.05."""
    network = {"schema_version": "1.1.0", "network_id": "b", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 60}],
               "terminals": [{"id": "B", "name": "B", "grid_id": "g", "nominal_kv": kv, "phase_technology": "ABC", "usage": "busbar"}], **{k: [] for k in KINDS},
               "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "B"}, "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 500, "rx_max": 0.05}]}
    return network | {k: [{"name": r["id"], "bus": {"terminal": "B"}} | r for r in v] for k, v in rows.items()}


MOTOR = {"id": "M", "p_mw": 2, "q_mvar": 1, "sn_mva": 2.5, "vn_kv": 13.8, "rated_p_mw": 2.2, "pole_pairs": 2, "locked_rotor_current_ratio": 6, "locked_rotor_rx": 0.04}
GENERATOR = {"id": "G", "control": "pq", "p_mw": 10, "q_mvar": 0, "sn_mva": 20, "vn_kv": 13.8, "xdss_pu": 0.15, "rdss_ohm": 0.02}


def solve(network, **options):
    result, notes = run_plant_study(network, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {t["title"]: {r["cells"][0]: r["cells"] for r in t["rows"]} for t in result["tables"]}


def test_factors_by_calculator():
    # X/R = 20, five-cycle breaker: C = 3, S = 1.1. exp(-1.88496) = 0.15183, root of 1.30367 = 1.14178.
    assert interrupting_factor(20, 5) == pytest.approx(1.14178 / 1.1, rel=1e-5)
    assert interrupting_factor(5, 5) == 1.0  # the rating structure covers low ratios
    # X/R = 10: phi = 1.47113, exp(-0.304193) = 0.737718, sin(phi) = 0.995037.
    assert peak_factor(10) == pytest.approx(math.sqrt(2) * (1 + 0.995037 * 0.737718), rel=1e-6)
    assert peak_factor(math.inf) == pytest.approx(2 * math.sqrt(2)) and peak_factor(1e-9) == pytest.approx(math.sqrt(2), rel=1e-6)
    # X/R = 10 against the test ratio 4.9: exp(-0.314159) = 0.73040 and exp(-0.641141) = 0.52669.
    assert low_voltage_factor(10, "molded_above_20ka") == pytest.approx(1.73040 / 1.52669, rel=1e-5)
    assert low_voltage_factor(3, "power") == 1.0


@pytest.mark.parametrize("mw,pairs,size", [(0.03, 2, "small"), (0.1, 2, "medium"), (0.745, 2, "medium"), (0.75, 2, "large"), (0.186, 1, "medium"), (0.187, 1, "large"), (0.75, 4, "large")])
def test_motor_classes_change_at_50_250_and_1000_horsepower(mw, pairs, size):
    assert motor_class({"rated_p_mw": mw, "pole_pairs": pairs}) == size


def test_grid_and_motor_by_hand():
    """A 2950 hp motor counts fully in the first cycle and with 1.5 times its reactance when the breaker opens."""
    _, tables = solve(bus(asynchronous_machines=[MOTOR]))
    grid = 13.8 ** 2 / 500 / math.hypot(1, 0.05) * complex(0.05, 1)
    motor = 13.8 ** 2 / 2.5 / 6 / math.hypot(1, 0.04) * complex(0.04, 1)
    row, source = tables["Fault duties"]["B"], 13.8 / math.sqrt(3)
    first, later = source / grid + source / motor, source / grid + source / (1.5 * motor)

    def ratio(factor):
        r, x = (1 / (1 / a + 1 / (factor * b)) for a, b in ((grid.real, motor.real), (grid.imag, motor.imag)))
        return x / r

    assert row[2] == pytest.approx(abs(first), rel=1e-9) and row[6] == pytest.approx(abs(later), rel=1e-9)
    assert row[3] == pytest.approx(ratio(1), rel=1e-9) and row[7] == pytest.approx(ratio(1.5), rel=1e-9)
    assert row[5] == pytest.approx(peak_factor(ratio(1)) * abs(first), rel=1e-9)
    assert row[9] == pytest.approx(math.sqrt(1 + 2 * math.exp(-12 * math.pi / ratio(1.5))) / 1.1 * abs(later), rel=1e-9)
    assert tables["Currents after 30 cycles"]["B"][1] == pytest.approx(source / abs(grid), rel=1e-9)


def test_small_motors_leave_the_interrupting_network_and_a_group_can_be_classed_by_hand():
    group = bus(asynchronous_machines=[MOTOR])
    _, tables = solve(group, motor_classes=[{"motor_id": "M", "size": "small"}])
    row, source = tables["Fault duties"]["B"], 13.8 / math.sqrt(3)
    grid = 13.8 ** 2 / 500 / math.hypot(1, 0.05) * complex(0.05, 1)
    motor = 13.8 ** 2 / 2.5 / 6 / math.hypot(1, 0.04) * complex(0.04, 1)
    assert row[2] == pytest.approx(abs(source / grid + source / 1.67 / motor), rel=1e-9)
    assert row[6] == pytest.approx(source / abs(grid), rel=1e-9)


def test_generator_and_synchronous_motor():
    _, generator = solve(bus(synchronous_machines=[GENERATOR]))
    _, motor = solve(bus(synchronous_machines=[GENERATOR | {"p_mw": -10}]))
    assert generator["Impedance factors"]["G"][1:] == [1, 1, 1] and motor["Impedance factors"]["G"][1:] == [1, 1.5, None]
    assert generator["Currents after 30 cycles"]["B"][1] > motor["Currents after 30 cycles"]["B"][1]


def test_separate_networks_do_not_mix_resistance_and_reactance():
    """Two unequal parallel paths: the complex impedance has another X/R than the two separate networks."""
    lines = [{"id": f"L{k}", "from": {"terminal": "B"}, "to": {"terminal": "C"}, "model": "direct", "length_km": 1, "r_ohm_per_km": r, "x_ohm_per_km": x} for k, (r, x) in enumerate(((0.4, 0.1), (0.05, 0.8)))]
    network = bus(lines=lines)
    for line in network["lines"]:
        del line["bus"]
    network["terminals"].append(network["terminals"][0] | {"id": "C", "name": "C"})
    _, tables = solve(network)
    grid = 13.8 ** 2 / 500 / math.hypot(1, 0.05) * complex(0.05, 1)
    r, x = grid.real + 1 / (1 / 0.4 + 1 / 0.05), grid.imag + 1 / (1 / 0.1 + 1 / 0.8)
    assert tables["Fault duties"]["C"][3] == pytest.approx(x / r, rel=1e-9)


def breaker(**changes):
    return {"name": "CB1", "terminal_id": "main-A", "interrupting_ka": 25, "close_latch_peak_ka": 63, "low_voltage_kind": None} | changes


def test_ratings_are_compared_and_the_small_one_is_named():
    low = breaker(name="LV", terminal_id="lv-mcc", interrupting_ka=30, close_latch_peak_ka=None, low_voltage_kind="power")
    result, tables = solve(PLANT, breakers=[breaker(), breaker(name="CB2", interrupting_ka=10), low])
    assert [v["kind"] for v in result["violations"]] == ["CB2: interrupting", "LV: interrupting"]
    duty = tables["Fault duties"]["lv-mcc"]
    assert duty[6] is None and duty[9] is None  # no interrupting network for low voltage
    assert result["violations"][1]["value"] == pytest.approx(low_voltage_factor(duty[3], "power") * duty[2])


@pytest.mark.parametrize("change,word", [({"low_voltage_kind": "power"}, "none above"), ({"terminal_id": "lv-mcc"}, "low-voltage kind")])
def test_breaker_kind_must_fit_the_voltage(change, word):
    result, notes = run_plant_study(PLANT, command(breakers=[breaker(**change)]))
    assert result is None and word in notes[0].message


def test_a_motor_without_size_is_named():
    result, notes = run_plant_study(bus(asynchronous_machines=[{k: v for k, v in MOTOR.items() if k != "pole_pairs"}]), command())
    assert result is None and "pole_pairs" in notes[0].message
    assert [d.code for d in validate_plant_command(command(motor_classes=[{"motor_id": "x", "size": "small"}]), PLANT)] == ["UNKNOWN_ELEMENT"]


def test_a_converter_feeds_the_first_two_networks_and_not_the_last():
    converter = {"id": "PV", "control": "pq", "p_mw": 5, "q_mvar": 0, "sn_mva": 6, "max_fault_current_pu": 1.2}
    with_it, without = (solve(bus(**rows))[1] for rows in ({"static_generators": [converter]}, {}))
    more = 1.2 * 6 / (math.sqrt(3) * 13.8)
    duty = [t["Fault duties"]["B"] for t in (with_it, without)]
    assert duty[1][2] < duty[0][2] <= duty[1][2] + more + 1e-9 and duty[0][6] > duty[1][6]
    late = [t["Currents after 30 cycles"]["B"][1] for t in (with_it, without)]
    assert late[0] == pytest.approx(late[1], rel=1e-12)
