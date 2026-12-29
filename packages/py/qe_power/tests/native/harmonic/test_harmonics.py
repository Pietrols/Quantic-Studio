"""Harmonics against hand calculations with series and parallel impedances (WP-3.24)."""
import math

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.study import run_plant_study

TERMINAL = {"grid_id": "g", "phase_technology": "ABC", "usage": "busbar"}
KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")


def network(levels=(11,), **rows):
    """An external grid of 250 MVA, R/X = 0.1, at the first terminal."""
    base = {"schema_version": "1.1.0", "network_id": "h", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
            "terminals": [TERMINAL | {"id": f"n{k}", "name": f"n{k}", "nominal_kv": kv} for k, kv in enumerate(levels)], **{k: [] for k in KINDS},
            "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "n0"}, "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 250, "rx_max": 0.1, "s_sc_min_mva": 200, "rx_min": 0.1}]}
    return base | {k: [{"name": r["id"]} | r for r in v] for k, v in rows.items()}


def load(name, terminal, p=2.0, q=0.0):
    return {"id": name, "bus": {"terminal": terminal}, "model": "constant_power", "p_mw": p, "q_mvar": q}


def command(spectra=(), scan=(), **changes):
    return {"schema_version": "1.0.0", "study": "harmonic", "id": "h", "grid_level": "max", "load_model": "parallel", "scan_terminal_ids": list(scan), "scan_from": 1,
            "scan_to": 25, "scan_step": 0.05, "thd_limit_percent": None,
            "sources": [{"load_id": name, "spectrum": [{"order": h, "percent": c, "angle_degree": a} for h, c, a in rows]} for name, rows in spectra]} | changes


def solve(model, cmd):
    result, notes = run_plant_study(model, cmd)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {t["title"]: {tuple(r["cells"][:2]) if t["title"] == "Branch currents" else r["cells"][0]: r["cells"] for r in t["rows"]} for t in result["tables"]}


GRID = 121 / 250 / math.hypot(1, 0.1) * np.array([0.1, 1])  # R and X in ohm


def grid(h):
    return complex(GRID[0], h * GRID[1])


def test_distortion_on_one_busbar_by_hand():
    """Grid, a capacitor and a damping load in parallel; 20 % fifth and 14 % seventh of a 2 MW rectifier."""
    model = network(loads=[load("rect", "n0"), load("other", "n0", 5, 2)], shunts=[{"id": "C", "bus": {"terminal": "n0"}, "p_mw": 0, "q_mvar": -3}])
    result, tables = solve(model, command([("rect", [(5, 20, 0), (7, 14, 0)])], thd_limit_percent=1))
    fundamental, shares = 2 / math.sqrt(3) / 11, []
    for h, percent in ((5, 20), (7, 14)):
        y = 1 / grid(h) + 1j * h * 3 / 121 + 5 / 121 + 1 / (1j * h * 121 / 2)
        shares.append(100 * percent / 100 * fundamental / abs(y) / (11 / math.sqrt(3)))
    row = tables["Voltage distortion"]["n0"]
    assert row[4:] == pytest.approx(shares, rel=1e-9) and row[2] == pytest.approx(math.hypot(*shares), rel=1e-9)
    bank = tables["Shunt banks"]["C"]
    amperes = [s / 100 * 11 / math.sqrt(3) * h * 3 / 121 * 1000 for s, h in zip(shares, (5, 7), strict=True)]
    assert bank[2] == pytest.approx(math.hypot(*amperes), rel=1e-9)
    assert bank[4] == pytest.approx(100 * math.hypot(1, bank[2] / bank[1]), rel=1e-9)
    assert result["violations"][0]["element_id"] == "n0" and result["limits_checked"]


def test_resonance_order_is_the_root_of_fault_level_over_capacitor():
    """h = sqrt(Sk / Qc) for a grid and a capacitor, with very little resistance."""
    model = network(shunts=[{"id": "C", "bus": {"terminal": "n0"}, "p_mw": 0, "q_mvar": -5}])
    model["external_grids"][0].update(rx_max=1e-4)
    result, tables = solve(model, command(scan=["n0"], scan_step=0.01))
    _, order, peak = tables["Parallel resonances"]["n0"]
    assert order == pytest.approx(math.sqrt(250 / 5), abs=1e-4)
    # At the top, |Z| = X L / (R C) in its usual form: (L / C) / R, here in ohm at the fundamental.
    x = 121 / 250
    assert peak == pytest.approx(x * (121 / 5) / (x * 1e-4), rel=2e-2)
    chart = result["charts"][0]["series"][0]
    k = int(np.argmin(np.abs(np.array(chart["x"]) - 3)))
    h = chart["x"][k]
    assert chart["y"][k] == pytest.approx(abs(1 / (1 / complex(1e-4, h) / (121 / 250 / math.hypot(1, 1e-4)) + 1j * h * 5 / 121)), rel=1e-9)


def two_converters(groups):
    """The same rectifier behind two transformers with different vector groups."""
    transformers = [{"id": f"T{k}", "hv": {"terminal": "n0"}, "lv": {"terminal": f"n{k}"}, "model": "direct", "sn_mva": 4, "vn_hv_kv": 11, "vn_lv_kv": 0.69,
                     "uk_percent": 6, "pcu_kw": 0, "vector_group": g} for k, g in enumerate(groups, 1)]
    return network((11, 0.69, 0.69), transformers_2w=transformers, loads=[load("a", "n1"), load("b", "n2")])


SIX_PULSE = [(5, 20, 180), (7, 14, 0), (11, 9, 180), (13, 7, 0)]


def test_twelve_pulse_arrangement_cancels_the_fifth_and_seventh():
    """30 degrees between the transformers: orders 5 and 7 cancel in the grid, 11 and 13 add up."""
    spectra = [("a", SIX_PULSE), ("b", SIX_PULSE)]
    _, alike = solve(two_converters(("Dd0", "Dd0")), command(spectra))
    _, shifted = solve(two_converters(("Dd0", "Dy11")), command(spectra))
    a, b = (t["Voltage distortion"]["n0"][4:] for t in (alike, shifted))
    assert b[0] < 1e-9 * a[0] and b[1] < 1e-9 * a[1]
    assert b[2:] == pytest.approx(a[2:], rel=1e-9)
    # On its own transformer each converter still draws its fifth.
    assert shifted["Branch currents"]["T1", "lv"][5] == pytest.approx(alike["Branch currents"]["T1", "lv"][5], rel=1e-9)


@pytest.mark.parametrize("group", ["Dd0", "Dy1", "Yd5", "Dy11"])
def test_harmonic_current_passes_a_transformer_by_its_ratio(group):
    _, tables = solve(two_converters((group, "Dd0")), command([("a", SIX_PULSE)]))
    lv, hv = (np.array(tables["Branch currents"]["T1", s][5:]) for s in ("lv", "hv"))
    np.testing.assert_allclose(hv, lv * 0.69 / 11, rtol=1e-9)
    drawn = tables["Branch currents"]["T1", "lv"][2]
    np.testing.assert_allclose(lv, drawn * np.array([0.2, 0.14, 0.09, 0.07]), rtol=1e-9)


def test_cable_charging_and_reactance_grow_with_order():
    line = {"id": "C1", "from": {"terminal": "n0"}, "to": {"terminal": "n1"}, "model": "direct", "length_km": 10, "r_ohm_per_km": 0.2, "x_ohm_per_km": 0.1, "b_us_per_km": 100}
    result, _ = solve(network((11, 11), lines=[line]), command(scan=["n1"], scan_from=2, scan_to=12, scan_step=1))
    chart = result["charts"][0]["series"][0]
    for h, size in zip(chart["x"], chart["y"], strict=True):
        half = 1j * h * 10 * 100e-6 / 2
        near = 1 / (1 / grid(h) + half)
        assert size == pytest.approx(abs(1 / (half + 1 / (near + complex(2, h)))), rel=1e-9)


def test_minimum_level_uses_the_weaker_grid_and_says_that_motors_are_out():
    model = network()
    result, notes = run_plant_study(model, command(scan=["n0"], grid_level="min", scan_from=1, scan_to=3, scan_step=1))
    assert result["charts"][0]["series"][0]["y"][0] == pytest.approx(121 / 200, rel=1e-9)
    assert notes[-1].code == "MOTORS_LEFT_OUT"


def test_a_study_with_nothing_to_do_is_refused():
    result, notes = run_plant_study(network(), command())
    assert result is None and [d.code for d in notes] == ["NOTHING_TO_STUDY"]


def test_triplen_orders_and_bad_names_are_refused():
    model = network(loads=[load("rect", "n0")])
    assert [d.code for d in validate_plant_command(command([("rect", [(9, 5, 0)])]), model)] == ["TRIPLEN_ORDER"]
    assert [d.code for d in validate_plant_command(command([("x", [(5, 5, 0)])], scan=["y"]), model)] == ["UNKNOWN_ELEMENT", "UNKNOWN_TERMINAL"]
