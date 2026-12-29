"""Unbalanced load flow against a model in phases a, b, c with wired windings, and by hand (WP-3.30)."""
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.study import run_plant_study

spec = importlib.util.spec_from_file_location("phase_model", Path("packages/py/qe_power/tests/native/fault/phase_model.py"))
phase_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phase_model)
PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")


def command(loads, **changes):
    return {"schema_version": "1.0.0", "study": "unbalanced_load_flow", "id": "u", "max_unbalance_percent": None,
            "phase_loads": [{"load_id": i, "connection": c, "share_a_percent": a, "share_b_percent": b, "share_c_percent": s} for i, c, (a, b, s) in loads]} | changes


def network(group="Dyn11", neutral=None):
    """20 kV grid, transformer to 0.4 kV, 150 m of cable and the loads at its end."""
    terminal = {"grid_id": "g", "phase_technology": "ABC", "usage": "busbar"}
    return {"schema_version": "1.1.0", "network_id": "u", "base_mva": 1, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}], **{k: [] for k in KINDS},
            "terminals": [terminal | {"id": t, "name": t, "nominal_kv": kv} for t, kv in (("S", 20), ("B", 0.4), ("C", 0.4))],
            "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "S"}, "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 200, "rx_max": 0.1, "x2x1_max": 1, "x0x1_max": 1, "r0x0_max": 0.1}],
            "transformers_2w": [{"id": "T", "name": "T", "hv": {"terminal": "S"}, "lv": {"terminal": "B"}, "model": "direct", "sn_mva": 0.63, "vn_hv_kv": 20, "vn_lv_kv": 0.4, "uk_percent": 6, "pcu_kw": 6.3,
                                 "uk0_percent": 6, "ur0_percent": 1, "vector_group": group, "neutral_lv": neutral or {"earthing": "solid"}}],
            "lines": [{"id": "K", "name": "K", "from": {"terminal": "B"}, "to": {"terminal": "C"}, "model": "direct", "length_km": 0.15, "r_ohm_per_km": 0.12, "x_ohm_per_km": 0.08, "r0_ohm_per_km": 0.48, "x0_ohm_per_km": 0.3, "b0_us_per_km": 0}]}


def load(name, p, q, kind="constant_power", at="C"):
    return {"id": name, "name": name, "bus": {"terminal": at}, "model": kind, "p_mw": p, "q_mvar": q}


def solve(model, cmd):
    result, notes = run_plant_study(model, cmd)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {r["cells"][0]: r["cells"][1:] for r in result["tables"][0]["rows"]}, {tuple(r["cells"][:2]): r["cells"][2:] for r in result["tables"][1]["rows"]}


def reference(loads, neutral_ohm):
    """The same network wired conductor by conductor, D+ / Y0 for Dyn11. Loads are admittances, renewed until their power fits."""
    voltages = {name: np.array(phase_model.POSITIVE) for name in "BC"}
    xgrid = 400 / 200 / math.hypot(1, 0.1)
    grid = xgrid * complex(0.1, 1)
    leg = complex(1, math.sqrt(35)) / 100 / 2  # uk 6 %, ur 1 %, half in each winding
    for _ in range(200):
        model = phase_model.PhaseModel()
        for name, kv in (("S", 20), ("B", 0.4), ("C", 0.4)):
            model.bus(name, kv)
        model.machine("S", grid, 1e-6j, grid, 1e-6)  # stiff in positive sequence only; smaller values would drown in rounding
        model.bank([("S", "D+", 20, leg, None), ("B", "Y0", 0.4, leg, neutral_ohm)], 0.63)
        model.line("B", "C", 0.15 * complex(0.48, 0.3), 0.15 * complex(0.12, 0.08))
        for row, connection, shares in loads:
            ends, v = model.three(row["bus"]["terminal"]), voltages[row["bus"]["terminal"]] * 400 / math.sqrt(3)
            exponent = {"constant_power": 0, "constant_current": 1, "constant_impedance": 2}[row["model"]]
            for p in range(3):
                s = shares[p] / 100 * complex(row["p_mw"], row["q_mvar"]) * 1e6
                far = (p + 1) % 3
                across = v[p] - (v[far] if connection == "delta" else 0)
                nominal = 400 if connection == "delta" else 400 / math.sqrt(3)
                y = np.conj(s * (abs(across) / nominal) ** exponent) / abs(across) ** 2
                model.entries.append((ends[p], ends[p], y))
                if connection == "delta":
                    model.entries += [(ends[far], ends[far], y), (ends[p], ends[far], -y), (ends[far], ends[p], -y)]
        size = len(model.index)
        Y, current = np.eye(size, dtype=complex) * 1e-11, np.zeros(size, dtype=complex)
        for i, j, value in model.entries:
            Y[i, j] += value
        for i, value in model.sources:
            current[i] += value
        answer = np.linalg.solve(Y, current)
        fresh = {name: answer[model.three(name)] / (400 / math.sqrt(3)) for name in "BC"}
        moved = max(np.abs(fresh[n] - voltages[n]).max() for n in "BC")
        voltages = fresh
        if moved < 1e-9:
            return {name: np.abs(v) for name, v in voltages.items()}
    raise AssertionError("the reference did not settle")


@pytest.mark.parametrize("kind", ["constant_power", "constant_current", "constant_impedance"])
@pytest.mark.parametrize("neutral", [None, 0.05])
def test_agrees_with_the_wired_phase_model(kind, neutral):
    model = network(neutral={"earthing": "impedance", "r_ohm": neutral, "x_ohm": 0} if neutral else None)
    rows = [(load("one", 0.05, 0.02, kind), "star", (100, 0, 0)), (load("two", 0.12, 0.05, kind), "star", (20, 30, 50)), (load("weld", 0.06, 0.05, kind, "B"), "delta", (100, 0, 0)), (load("rest", 0.1, 0.04, kind), "delta", (100 / 3,) * 3)]
    model["loads"] = [r for r, _, _ in rows]
    _, volts, _ = solve(model, command([(r["id"], c, s) for r, c, s in rows[:3]]))
    expected = reference(rows, neutral or 1e-8)
    for name in "BC":
        np.testing.assert_allclose(volts[name][:3], expected[name], rtol=2e-7)
    assert volts["C"][3] > 0.1


def test_balanced_loads_give_the_ordinary_load_flow():
    _, volts, currents = solve(PLANT, command([]))
    flow = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
            "automatic_shunt_adjustment": False, "load_voltage_dependency": True, "distributed_slack": "none", "tolerance_mva": 1e-7}
    result = run_load_flow(PLANT, flow)[0]
    for row in result["terminals"]:
        assert volts[row["terminal_id"]][:3] == pytest.approx([row["vm_pu"]] * 3, rel=1e-8)
        assert volts[row["terminal_id"]][3:] == pytest.approx([0, 0], abs=1e-6)
    for b in result["branches"]:
        for side in b["sides"]:
            row = currents[b["element_id"], side["side"]]
            assert row[:3] == pytest.approx([side["i_ka"] * 1000] * 3, rel=1e-6) and row[4] == pytest.approx(side["loading_percent"], rel=1e-6)


def test_a_single_phase_load_returns_through_the_neutral():
    model = network()
    model["loads"] = [load("one", 0.05, 0.0)]
    _, volts, currents = solve(model, command([("one", "star", (100, 0, 0))]))
    amperes = 50000 / (volts["C"][0] * 400 / math.sqrt(3))
    a, b, c, earth, _ = currents["K", "from"]
    assert (a, earth) == pytest.approx((amperes, amperes), rel=1e-6) and (b, c) == pytest.approx((0, 0), abs=1e-5)
    # A delta-star transformer turns one loaded phase into two loaded lines and no earth current.
    hv = sorted(currents["T", "hv"][:3])
    assert hv[0] == pytest.approx(0, abs=1e-5) and hv[1:] == pytest.approx([amperes * 0.4 / 20 / math.sqrt(3)] * 2, rel=1e-6)
    assert currents["T", "hv"][3] == pytest.approx(0, abs=1e-6)


def test_a_welder_between_two_phases_by_hand():
    """Constant impedance between a and b. Unbalance follows from Z1 + Z2 in series with it, seen from a stiff source."""
    model = network()
    model["loads"] = [load("weld", 0.1, 0.0, "constant_impedance")]
    result, volts, currents = solve(model, command([("weld", "delta", (100, 0, 0))], max_unbalance_percent=1))
    a, b, c, earth, _ = currents["K", "from"]
    assert a == pytest.approx(b, rel=1e-9) and c == pytest.approx(0, abs=1e-5) and earth == 0
    transformer = 0.4 ** 2 / 0.63 * complex(1, math.sqrt(35)) / 100
    z1 = transformer + 0.15 * complex(0.12, 0.08)
    grid = 400 / 200 / math.hypot(1, 0.1) * complex(0.1, 1) * (0.4 / 20) ** 2
    assert a == pytest.approx(400 / abs(0.4 ** 2 / 0.1 + 2 * z1 + grid), rel=1e-6)
    assert [v["element_id"] for v in result["violations"]] == [t for t, v in volts.items() if v[3] > 1]


def test_star_load_without_an_earthed_supply_is_refused():
    model = network("Dyn11", {"earthing": "isolated"})
    model["loads"] = [load("one", 0.05, 0)]
    result, notes = run_plant_study(model, command([("one", "star", (100, 0, 0))]))
    assert result is None and "no path for its neutral current" in notes[0].message
    model = network()
    model["loads"], model["lines"][0] = [load("one", 0.05, 0)], {k: v for k, v in model["lines"][0].items() if k != "x0_ohm_per_km"}
    result, notes = run_plant_study(model, command([("one", "star", (100, 0, 0))]))
    assert result is None and "K: Missing x0_ohm_per_km" in notes[0].message


def test_shares_must_add_up():
    model = network()
    model["loads"] = [load("one", 0.05, 0)]
    assert [d.code for d in validate_plant_command(command([("one", "star", (50, 0, 0))]), model)] == ["PHASE_SHARES"]


def test_too_much_single_phase_load_has_no_solution():
    model = network()
    model["loads"] = [load("one", 2.0, 0)]
    result, notes = run_plant_study(model, command([("one", "star", (100, 0, 0))]))
    assert result is None and notes


def test_a_capacitor_bank_works_in_positive_and_negative_sequence_by_hand():
    """The welder of above with 60 kvar at its terminal: the bank stands in parallel with both sequence impedances."""
    model = network()
    model["loads"] = [load("weld", 0.1, 0.0, "constant_impedance")]
    model["shunts"] = [{"id": "bank", "name": "bank", "bus": {"terminal": "C"}, "p_mw": 0, "q_mvar": -0.06}]
    _, volts, currents = solve(model, command([("weld", "delta", (100, 0, 0))]))
    z1 = 0.4 ** 2 / 0.63 * complex(1, math.sqrt(35)) / 100 + 0.15 * complex(0.12, 0.08)
    z2 = z1 + 400 / 200 / math.hypot(1, 0.1) * complex(0.1, 1) * (0.4 / 20) ** 2
    y = 1j * 0.06 / 0.4 ** 2
    inner = z1 / (1 + z1 * y) + z2 / (1 + z2 * y)  # both Thevenin impedances with the bank
    current = 0.4 / (1 + z1 * y) / (0.4 ** 2 / 0.1 + inner)  # kA, line voltage behind them
    # I2 = I / sqrt(3) in size, V2 = Z2 I2 and V1 = E1 - Z1 I1, against 0.4 / sqrt(3) kV.
    negative = abs(z2 / (1 + z2 * y)) * abs(current) / math.sqrt(3)
    direction = np.exp(1j * np.pi / 6)  # the voltage from a to b leads that of phase a by 30 degrees
    positive = abs(0.4 / math.sqrt(3) / (1 + z1 * y) - z1 / (1 + z1 * y) * current * direction * np.exp(-1j * np.pi / 6) / math.sqrt(3))
    assert volts["C"][3] == pytest.approx(100 * negative / positive, rel=1e-6)
    assert currents["T", "lv"][4] == pytest.approx(100 * max(currents["T", "lv"][:3]) / (630 / math.sqrt(3) / 0.4), rel=1e-9)
