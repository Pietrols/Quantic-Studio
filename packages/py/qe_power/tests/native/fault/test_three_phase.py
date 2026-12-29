"""Balanced faults against hand arithmetic, pandapower and Kirchhoff's current law."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_power.adapters.pandapower.authored_faults import plant_with_generator, ring_with_two_grids
from qe_power.native.fault import three_phase_faults

EXAMPLE = Path(__file__).parents[6] / "examples/power_v1/network.json"


def by_terminal(outcome):
    assert not [d for d in outcome.diagnostics if d.severity == "error"], outcome.diagnostics
    return {f["terminal_id"]: f for f in outcome.value["faults"]}


def phasor(row):
    return row["i_ka"] * np.exp(1j * np.radians(row["i_degree"]))


@pytest.fixture
def plant():
    network = json.loads(EXAMPLE.read_text())
    network["external_grids"][0] |= {"s_sc_max_mva": 1000, "rx_max": 0.1, "s_sc_min_mva": 600, "rx_min": 0.1}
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
    faults = by_terminal(three_phase_faults(plant))
    assert faults["main-A"]["ik_ka"] == pytest.approx(11 / math.sqrt(3) / abs(grid + transformer), rel=1e-12)
    mill = faults["mill"]
    total = grid + transformer + cable
    assert mill["ik_ka"] == pytest.approx(11 / math.sqrt(3) / abs(total), rel=1e-12)
    assert complex(mill["r_ohm"], mill["x_ohm"]) == pytest.approx(total, rel=1e-12)
    # Voltage divider: what is left on the board feeding the faulted cable.
    assert mill["remaining_voltage_pu"]["main-A"] == pytest.approx(abs(cable / total), rel=1e-10)
    assert mill["remaining_voltage_pu"]["mill"] == pytest.approx(0, abs=1e-12)


def test_fault_at_the_grid_terminal_gives_its_declared_level(plant):
    for case, level in (("max", 1000), ("min", 600)):
        for voltage in (1.0, 1.1):
            fault = by_terminal(three_phase_faults(plant, ["grid-66"], case=case, voltage_pu=voltage))["grid-66"]
            assert fault["sk_mva"] == pytest.approx(level, rel=1e-12)


def test_meshed_ring_agrees_with_pandapower_short_circuit():
    model, ik, r, x = ring_with_two_grids()
    faults = by_terminal(three_phase_faults(model, voltage_pu=1.1))
    np.testing.assert_allclose([faults[f"n{k}"]["ik_ka"] for k in range(4)], ik, rtol=1e-9)
    np.testing.assert_allclose([faults[f"n{k}"]["r_ohm"] for k in range(4)], r, rtol=1e-9)
    np.testing.assert_allclose([faults[f"n{k}"]["x_ohm"] for k in range(4)], x, rtol=1e-9)


def test_shifted_and_tapped_transformers_agree_with_a_dense_inverse():
    model, z = plant_with_generator()
    faults = by_terminal(three_phase_faults(model))
    for k in range(4):
        assert complex(*faults[f"n{k}"]["working"]["z_pu"]) == pytest.approx(z[k, k], rel=1e-9)


@pytest.mark.parametrize("make", [lambda: ring_with_two_grids()[0], lambda: plant_with_generator()[0]])
def test_contributions_into_the_fault_add_up_to_the_fault_current(make):
    for fault in by_terminal(three_phase_faults(make())).values():
        parts = [phasor(c) for group in fault["at_fault"].values() for c in group]
        assert len(parts) >= 1
        assert abs(sum(parts)) == pytest.approx(fault["ik_ka"], rel=1e-9)


def test_motors_are_named_because_their_current_is_missing(plant):
    outcome = three_phase_faults(plant, ["pumps"])
    named = [d for d in outcome.diagnostics if d.code == "SOURCE_NOT_MODELLED"]
    assert [d.element_ref["element_id"] for d in named] == ["pump-motors"]
    assert "higher" in named[0].message


def test_missing_grid_level_is_an_error_not_an_infinite_grid(plant):
    del plant["external_grids"][0]["s_sc_max_mva"]
    outcome = three_phase_faults(plant)
    assert outcome.value is None
    error = next(d for d in outcome.diagnostics if d.severity == "error")
    assert error.element_ref["element_id"] == "utility" and "s_sc_max_mva" in error.message


def test_generator_without_subtransient_reactance_is_an_error():
    model, _ = plant_with_generator()
    del model["synchronous_machines"][0]["xdss_pu"]
    outcome = three_phase_faults(model)
    assert outcome.value is None and any("xdss_pu" in d.message for d in outcome.diagnostics)


def test_part_without_a_source_gives_no_number(plant):
    for line in plant["lines"]:
        line["out_of_service"] = line["id"] in ("F1", "F2")
    outcome = three_phase_faults(plant, ["mill", "main-A"])
    faults = by_terminal(outcome)
    assert faults["mill"]["status"] == "no_source" and faults["mill"]["ik_ka"] is None
    assert faults["main-A"]["ik_ka"] > 0
    assert any(d.code == "NO_FAULT_SOURCE" and d.element_ref["element_id"] == "mill" for d in outcome.diagnostics)


def test_scenario_and_unknown_terminal(plant):
    """T1 out and the coupler closed: the board hangs on the grid and T2 alone."""
    reduced = by_terminal(three_phase_faults(plant, ["main-A"], scenario_id="T1-out"))["main-A"]["ik_ka"]
    r = 0.1 / 20 * 11 ** 2 / 20
    z = 11 ** 2 / 1000 / math.sqrt(1.01) * complex(0.1, 1) + complex(r, math.sqrt((0.1 * 11 ** 2 / 20) ** 2 - r ** 2))
    assert reduced == pytest.approx(11 / math.sqrt(3) / abs(z), rel=1e-12)
    outcome = three_phase_faults(plant, ["nowhere"])
    assert outcome.value is None and outcome.diagnostics[0].element_ref["element_id"] == "nowhere"


def test_closed_coupler_makes_one_busbar(plant):
    apart = by_terminal(three_phase_faults(plant, ["main-A", "main-B"]))
    plant["switches"][0]["closed"] = True
    joined = by_terminal(three_phase_faults(plant, ["main-A", "main-B"]))
    assert joined["main-A"]["ik_ka"] == joined["main-B"]["ik_ka"] > apart["main-A"]["ik_ka"]
