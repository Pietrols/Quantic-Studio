"""Continuation power flow against the closed two-bus solution and against ordinary load flows (WP-3.33)."""
import copy
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_study_result
from qe_power.adapters.pandapower.public_cases import load_reference
from qe_power.native.core import prepare
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.study import run_plant_study
from scipy.optimize import brentq

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())


def command(**changes):
    return {"schema_version": "1.0.0", "study": "voltage_stability", "id": "pv", "load_ids": None, "generation": "slack", "consider_q_limits": False, "terminal_ids": None, "margin_percent": None} | changes


def two_bus(p=100.0, q=0.0, x=0.2):
    """1 pu source, a pure reactance and one load."""
    kinds = ("switches", "transformers_2w", "transformers_3w", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")
    terminal = {"grid_id": "g", "nominal_kv": 110, "phase_technology": "ABC", "usage": "busbar"}
    return {"schema_version": "1.1.0", "network_id": "two", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}], **{k: [] for k in kinds},
            "terminals": [terminal | {"id": t, "name": t} for t in "AB"], "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "A"}, "control": "slack", "v_setpoint_pu": 1}],
            "lines": [{"id": "L", "name": "L", "from": {"terminal": "A"}, "to": {"terminal": "B"}, "model": "direct", "length_km": 1, "r_pu": 0, "x_pu": x}],
            "loads": [{"id": "D", "name": "D", "bus": {"terminal": "B"}, "model": "constant_power", "p_mw": p, "q_mvar": q}]}


def solve(network, **options):
    result, notes = run_plant_study(network, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {f["label"]: f["value"] for f in result["summary"]}


@pytest.mark.parametrize("degrees", [0, 20, 36, -15])
def test_two_bus_nose_is_the_closed_solution(degrees):
    """P max = E^2 cos(phi) / (2 X (1 + sin(phi))) and V = E / sqrt(2 (1 + sin(phi))), phi positive for an inductive load."""
    phi = math.radians(degrees)
    result, facts = solve(two_bus(100, 100 * math.tan(phi)))
    largest = 100 * math.cos(phi) / (2 * 0.2 * (1 + math.sin(phi)))
    assert facts["Largest load"] == pytest.approx(largest, rel=1e-7)
    assert facts["Its voltage at the largest load"] == pytest.approx(1 / math.sqrt(2 * (1 + math.sin(phi))), rel=1e-4)
    # Every drawn point, upper and lower branch, solves V^4 + (2 Q X - 1) V^2 + X^2 S^2 = 0.
    series = result["charts"][0]["series"]
    curve = next(s for s in series if s["name"] == "B")
    assert max(curve["y"]) > facts["Its voltage at the largest load"] > min(curve["y"])
    for mw, v in zip(curve["x"], curve["y"], strict=True):
        p, q = mw / 100, mw / 100 * math.tan(phi)
        assert v ** 4 + (2 * q * 0.2 - 1) * v ** 2 + 0.04 * (p * p + q * q) == pytest.approx(0, abs=1e-8)


def grown(model, growth):
    model = copy.deepcopy(model)
    for load in model["loads"]:
        load["p_mw"] *= 1 + growth
        load["q_mvar"] *= 1 + growth
    return model


def carries(model, growth, limits):
    """Can an ordinary load flow, helped by the solution at a little less load, still solve this growth?"""
    start = None
    for part in np.append(np.linspace(0, growth, 40)[:-1], growth):
        result = solve_nr(prepare(grown(model, part)).value, Options(1e-6, 60, consider_q_limits=limits, max_iterations_outer=100), start)
        if not result.valid:
            return False
        start = result.voltage
    return True


@pytest.mark.parametrize("case", ["case9", "case14", "case30"])
def test_ordinary_load_flows_solve_just_below_the_nose_and_fail_just_above(case):
    model = load_reference(case).model
    _, facts = solve(model)
    top = facts["Largest load growth"] / 100
    assert carries(model, 0.999 * top, False) and not carries(model, 1.001 * top, False)


def test_reactive_limits_lower_the_largest_load_and_agree_with_the_outer_loop():
    model = load_reference("case14").model
    for machine, high in zip(model["synchronous_machines"], (60, 45, 30, 25), strict=True):  # authored limits
        machine.update(q_min_mvar=-10, q_max_mvar=high)
    free = solve(model)[1]["Largest load growth"]
    result, facts = solve(model, consider_q_limits=True)
    top = facts["Largest load growth"] / 100
    assert 0 < 100 * top < free
    assert carries(model, 0.995 * top, True) and not carries(model, 1.005 * top, True)
    events = [r["cells"] for r in result["tables"][1]["rows"]]
    assert events and all(a[0] <= b[0] + 1e-9 for a, b in zip(events, events[1:], strict=False) if b[0] <= 100 * top)


def supported(limit):
    """A generator holds the load terminal behind 0.5 pu of reactance until its reactive power runs out."""
    model = two_bus(100, 0, 0.5)
    model["synchronous_machines"] = [{"id": "G", "name": "G", "bus": {"terminal": "B"}, "control": "voltage", "p_mw": 0, "v_setpoint_pu": 1, "q_min_mvar": -limit, "q_max_mvar": limit}]
    return solve(model, consider_q_limits=True)[1]


def test_after_the_limit_the_network_may_still_carry_more():
    """With Q = 0.5 pu fixed: u^2 - 1.5 u + 0.25 P^2 + 0.0625 = 0 for u = V^2. P is largest at u = 0.75, where P^2 = 2."""
    facts = supported(50)
    assert facts["Largest load"] == pytest.approx(100 * math.sqrt(2), rel=1e-7)
    assert facts["Its voltage at the largest load"] == pytest.approx(math.sqrt(0.75), rel=1e-4)


def test_a_machine_at_its_limit_can_be_the_limit():
    """With 1.5 pu the load terminal is already past the nose of the unsupported network when the machine runs out.

    Both ends at 1 pu: P = sin(d) / X and Q = (1 - cos(d)) / X, so Q = 1.5 at cos(d) = 0.25.
    """
    facts = supported(150)
    assert facts["Largest load"] == pytest.approx(100 * math.sqrt(1 - 0.25 ** 2) / 0.5, rel=1e-6)
    assert facts["What sets the limit"] == "B reaches its reactive limit"
    assert facts["Its voltage at the largest load"] == pytest.approx(1, abs=1e-6)  # normal voltage at the edge of collapse


def test_sharing_the_growth_and_choosing_the_loads():
    model = load_reference("case9").model
    slack, shared = (solve(model, generation=g)[1]["Largest load"] for g in ("slack", "proportional"))
    assert slack != pytest.approx(shared, rel=1e-3)
    one = model["loads"][0]["id"]
    _, facts = solve(model, load_ids=[one])
    assert facts["Load now"] == pytest.approx(model["loads"][0]["p_mw"])


def test_margin_is_checked_and_a_dead_load_is_named():
    result, facts = solve(PLANT, margin_percent=10000)
    assert facts["Largest load growth"] > 0 and result["violations"][0]["kind"] == "load margin"
    network = copy.deepcopy(PLANT)
    next(t for t in network["transformers_2w"] if t["id"] == "T3")["out_of_service"] = True
    result, _ = solve(network)
    assert result["violations"][0]["kind"] == "no_supply" and result["limits_checked"]


def test_nothing_to_grow_is_refused():
    network = two_bus(0, 5)
    result, notes = run_plant_study(network, command())
    assert result is None and "nothing to grow" in notes[0].message


def test_the_limit_comes_when_machine_and_growing_reactive_load_meet():
    """Both ends at 1 pu, X = 0.5: P = sin(d) / X and the machine gives 0.4 P + (1 - cos(d)) / X. It has 1 pu."""
    model = two_bus(100, 40, 0.5)
    model["synchronous_machines"] = [{"id": "G", "name": "G", "bus": {"terminal": "B"}, "control": "voltage", "p_mw": 0, "v_setpoint_pu": 1, "q_min_mvar": -100, "q_max_mvar": 100}]
    result, _ = solve(model, consider_q_limits=True)
    d = brentq(lambda a: 0.4 * math.sin(a) / 0.5 + (1 - math.cos(a)) / 0.5 - 1, 0, 1.5)
    first = result["tables"][1]["rows"][0]["cells"]
    assert first[0] == pytest.approx(100 * (math.sin(d) / 0.5 - 1), abs=1e-4) and first[1:] == ["B", "held at Qmax"]
