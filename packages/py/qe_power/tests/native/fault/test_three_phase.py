"""Balanced faults against hand arithmetic, pandapower and Kirchhoff's current law."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_power.adapters.pandapower.authored_faults import plant_with_generator, ring_with_two_grids
from qe_power.native.fault import run_short_circuit

EXAMPLE = Path(__file__).parents[6] / "examples/power_v1/network.json"


def study(network, terminals=None, *, case="max", voltage_pu=1.0, scenario_id=None):
    return run_short_circuit(network, {"schema_version": "1.0.0", "id": "sc", "method": "classical_no_load", "fault_type": "three_phase",
                                       "case": case, "voltage_pu": voltage_pu, "terminal_ids": terminals}, scenario_id)


def by_terminal(answer):
    result, notes = answer
    assert result is not None, [d.message for d in notes]
    return {f["terminal_id"]: f for f in result["faults"]}


def phasor(row):
    return row["currents"]["i_a"]["magnitude"] * np.exp(1j * np.radians(row["currents"]["i_a"]["degree"]))


def zk(fault):
    return complex(fault["z1"]["r_ohm"], fault["z1"]["x_ohm"])


def left(fault, terminal):
    return next(v["va_pu"] for v in fault["remaining_voltages"] if v["terminal_id"] == terminal)


@pytest.fixture
def plant():
    network = json.loads(EXAMPLE.read_text())
    network["external_grids"][0] |= {"s_sc_max_mva": 1000, "rx_max": 0.1, "s_sc_min_mva": 600, "rx_min": 0.1}
    network["asynchronous_machines"][0]["out_of_service"] = True
    return network


def test_radial_feeder_equals_ohms_law_by_hand(plant):
    """Grid, one 20 MVA transformer and one cable, all in ohms on the 11 kV side."""
    plant["transformers_2w"][1]["out_of_service"] = True
    for line in plant["lines"]:
        line["out_of_service"] = line["id"] != "F1"
    grid = 11 ** 2 / 1000 / math.sqrt(1.01) * complex(0.1, 1)
    r = 0.1 / 20 * 11 ** 2 / 20  # 100 kW copper loss on 20 MVA
    transformer = complex(r, math.sqrt((0.1 * 11 ** 2 / 20) ** 2 - r ** 2))
    cable = 0.8 * complex(0.08, 0.1)
    faults = by_terminal(study(plant))
    assert faults["main-A"]["ik_ka"] == pytest.approx(11 / math.sqrt(3) / abs(grid + transformer), rel=1e-12)
    mill = faults["mill"]
    total = grid + transformer + cable
    assert mill["ik_ka"] == pytest.approx(11 / math.sqrt(3) / abs(total), rel=1e-12)
    assert zk(mill) == pytest.approx(total, rel=1e-12)
    # Voltage divider: what is left on the board feeding the faulted cable.
    assert left(mill, "main-A") == pytest.approx(abs(cable / total), rel=1e-10)
    assert left(mill, "mill") == pytest.approx(0, abs=1e-12)


def test_fault_at_the_grid_terminal_gives_its_declared_level(plant):
    for case, level in (("max", 1000), ("min", 600)):
        for voltage in (1.0, 1.1):
            fault = by_terminal(study(plant, ["grid-66"], case=case, voltage_pu=voltage))["grid-66"]
            assert fault["sk_mva"] == pytest.approx(level, rel=1e-12)


def test_meshed_ring_agrees_with_pandapower_short_circuit():
    model, ik, r, x = ring_with_two_grids()
    faults = by_terminal(study(model, voltage_pu=1.1))
    np.testing.assert_allclose([faults[f"n{k}"]["ik_ka"] for k in range(4)], ik, rtol=1e-9)
    np.testing.assert_allclose([zk(faults[f"n{k}"]).real for k in range(4)], r, rtol=1e-9)
    np.testing.assert_allclose([zk(faults[f"n{k}"]).imag for k in range(4)], x, rtol=1e-9)


def test_shifted_and_tapped_transformers_agree_with_a_dense_inverse():
    model, z = plant_with_generator()
    faults = by_terminal(study(model))
    for k in range(4):
        assert complex(*faults[f"n{k}"]["working"]["z1_pu"]) == pytest.approx(z[k, k], rel=1e-9)


@pytest.mark.parametrize("make", [lambda: ring_with_two_grids()[0], lambda: plant_with_generator()[0]])
def test_contributions_into_the_fault_add_up_to_the_fault_current(make):
    for fault in by_terminal(study(make())).values():
        parts = [phasor(c) for c in fault["contributions"]]
        assert len(parts) >= 1
        assert abs(sum(parts)) == pytest.approx(fault["ik_ka"], rel=1e-9)


def test_a_motor_adds_its_locked_rotor_current(plant):
    before = by_terminal(study(plant, ["pumps"]))["pumps"]
    motor = plant["asynchronous_machines"][0]
    motor["out_of_service"] = False
    del motor["locked_rotor_current_ratio"]
    result, notes = study(plant, ["pumps"])
    assert result is None and any(d.element_ref["element_id"] == "pump-motors" and "locked_rotor" in d.message for d in notes)
    motor |= {"sn_mva": 5, "vn_kv": 11, "locked_rotor_current_ratio": 6, "locked_rotor_rx": 0.1}
    after = by_terminal(study(plant, ["pumps"]))["pumps"]
    share = next(c for c in after["contributions"] if c["element_id"] == "pump-motors")
    assert share["currents"]["i_a"]["magnitude"] == pytest.approx(6 * 5 / math.sqrt(3) / 11, rel=1e-12)
    assert after["ik_ka"] > before["ik_ka"]


def test_missing_grid_level_is_an_error_not_an_infinite_grid(plant):
    del plant["external_grids"][0]["s_sc_max_mva"]
    result, notes = study(plant)
    assert result is None
    error = next(d for d in notes if d.severity == "error")
    assert error.element_ref["element_id"] == "utility" and "s_sc_max_mva" in error.message


def test_generator_without_subtransient_reactance_is_an_error():
    model, _ = plant_with_generator()
    del model["synchronous_machines"][0]["xdss_pu"]
    result, notes = study(model)
    assert result is None and any("xdss_pu" in d.message for d in notes)


def test_part_without_a_source_gives_no_number(plant):
    for line in plant["lines"]:
        line["out_of_service"] = line["id"] in ("F1", "F2")
    outcome = study(plant, ["mill", "main-A"])
    faults = by_terminal(outcome)
    assert faults["mill"]["status"] == "no_source" and faults["mill"]["ik_ka"] is None
    assert faults["main-A"]["ik_ka"] > 0
    assert any(d.code == "NO_FAULT_SOURCE" and d.element_ref["element_id"] == "mill" for d in outcome[1])


def test_scenario_and_unknown_terminal(plant):
    """T1 out and the coupler closed: the board hangs on the grid and T2 alone."""
    reduced = by_terminal(study(plant, ["main-A"], scenario_id="T1-out"))["main-A"]["ik_ka"]
    r = 0.1 / 20 * 11 ** 2 / 20
    z = 11 ** 2 / 1000 / math.sqrt(1.01) * complex(0.1, 1) + complex(r, math.sqrt((0.1 * 11 ** 2 / 20) ** 2 - r ** 2))
    assert reduced == pytest.approx(11 / math.sqrt(3) / abs(z), rel=1e-12)
    result, notes = study(plant, ["nowhere"])
    assert result is None and "nowhere" in notes[0].message


def test_closed_coupler_makes_one_busbar(plant):
    apart = by_terminal(study(plant, ["main-A", "main-B"]))
    plant["switches"][0]["closed"] = True
    joined = by_terminal(study(plant, ["main-A", "main-B"]))
    assert joined["main-A"]["ik_ka"] == joined["main-B"]["ik_ka"] > apart["main-A"]["ik_ka"]
