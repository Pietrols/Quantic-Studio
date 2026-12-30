"""Capacitor placement against a full enumeration, hand arithmetic and an independent load flow (WP-3.34)."""
import copy
import json
import math
import random
from itertools import product
from pathlib import Path

import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.planning import capacitors
from qe_power.native.planning.capacitors import present_value
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
EXAMPLE = json.loads(Path("examples/power_v1/capacitors.json").read_text())
FLOW = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": True, "automatic_tap_adjustment": "off",
        "automatic_shunt_adjustment": False, "load_voltage_dependency": True, "distributed_slack": "none", "tolerance_mva": 1e-6}


def solve(command, network=PLANT):
    result, notes = run_plant_study(network, command)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result


def rows(result, title):
    return [r["cells"] for t in result["tables"] if t["title"] == title for r in t["rows"]]


def facts(result):
    return {s["label"]: s["value"] for s in result["summary"]}


def feeder(count=5):
    """A radial 11 kV feeder with a load at every pole. Voltages fall towards the end."""
    at = [{"terminal": f"p{k}"} for k in range(count + 1)]
    lists = {k: [] for k in ("switches", "transformers_2w", "transformers_3w", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")}
    return lists | {
        "schema_version": "1.1.0", "network_id": "feeder", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
        "terminals": [{"id": f"p{k}", "name": f"p{k}", "grid_id": "g", "nominal_kv": 11, "phase_technology": "ABC", "usage": "busbar"} for k in range(count + 1)],
        "external_grids": [{"id": "Q", "name": "Q", "bus": at[0], "control": "slack", "v_setpoint_pu": 1.0}],
        "lines": [{"id": f"L{k}", "name": f"L{k}", "from": at[k], "to": at[k + 1], "model": "direct", "length_km": 2, "r_ohm_per_km": 0.3, "x_ohm_per_km": 0.35} for k in range(count)],
        "loads": [{"id": f"Z{k}", "name": f"Z{k}", "bus": at[k], "model": "constant_power", "p_mw": 0.4, "q_mvar": 0.3} for k in range(1, count + 1)]}


def command(places, **changes):
    base = {"schema_version": "1.0.0", "study": "capacitor_placement", "id": "c", "places": [{"terminal_id": t, "max_steps": n} for t, n in places], "step_mvar": 0.15,
            "levels": [{"load_percent": 100, "hours": 4000}, {"load_percent": 50, "hours": 4760}], "energy_cost_per_mwh": 90, "place_cost": 3000, "step_cost": 1500, "years": 10,
            "interest_percent": 7, "v_min_pu": 0.9, "v_max_pu": 1.05}
    return base | changes


def by_load_flow(network, order, steps):
    """(cost, voltage outside the band) from the public load flow with ordinary shunts in the network."""
    cost = sum(order["place_cost"] + n * order["step_cost"] for n in steps if n)
    outside = 0.0
    for level in order["levels"]:
        trial = copy.deepcopy(network)
        for load in trial["loads"]:
            load["p_mw"] *= level["load_percent"] / 100
            load["q_mvar"] *= level["load_percent"] / 100
        trial["shunts"] += [{"id": f"new-{p['terminal_id']}", "name": "new", "bus": {"terminal": p["terminal_id"]}, "p_mw": 0, "q_mvar": -n * order["step_mvar"]} for p, n in zip(order["places"], steps, strict=True) if n]
        result, _ = run_load_flow(trial, FLOW)
        assert result["valid"]
        lost = level["hours"] * sum(b["loss_mw"] for b in result["branches"]) * order["energy_cost_per_mwh"]
        cost += sum(lost / (1 + order["interest_percent"] / 100) ** k for k in range(1, order["years"] + 1))
        for terminal in result["terminals"]:
            outside += max(order["v_min_pu"] - terminal["vm_pu"], 0) + max(terminal["vm_pu"] - order["v_max_pu"], 0)
    return cost, outside


def test_present_value_by_hand():
    assert present_value(100, 3, 0) == 300
    assert present_value(100, 2, 10) == pytest.approx(100 / 1.1 + 100 / 1.21)


@pytest.mark.parametrize("low", [0.9, 0.975])
def test_the_answer_is_the_best_of_every_combination(low):
    """An outside loop over all combinations with ordinary load flows finds the same set at the same price."""
    order = command([("p2", 3), ("p5", 4)], v_min_pu=low)
    every = {steps: by_load_flow(feeder(), order, steps) for steps in product(range(4), range(5))}
    best = min(every, key=lambda s: (round(every[s][1], 9), every[s][0]))
    result = solve(order, feeder())
    money = {row[0]: row[1:] for row in rows(result, "Money over the planning period")}
    chosen = {row[0]: row[1] for row in rows(result, "Banks to install")}
    assert result["method"] == "exhaustive"
    assert tuple(chosen.get(t, 0) for t in ("p2", "p5")) == best and any(best)
    assert money["Together"] == [pytest.approx(every[0, 0][0], rel=1e-6), pytest.approx(every[best][0], rel=1e-6)]
    assert facts(result)["Gain over the period, present value"] == pytest.approx(every[0, 0][0] - every[best][0], rel=1e-4)
    if low == 0.975:  # the voltages ask for more than the money does
        cheapest = min(every, key=lambda s: every[s][0])
        assert best != cheapest and every[best][1] < every[cheapest][1]


def test_the_search_finds_the_best_set_on_random_feeders(monkeypatch):
    """With the enumeration switched off the search must still land on, or very near, the best combination."""
    dice, worst = random.Random(3), 0.0
    for _ in range(6):
        network = feeder(4)
        for load in network["loads"]:
            load["p_mw"], load["q_mvar"] = dice.uniform(0.1, 0.8), dice.uniform(0.1, 0.7)
        order = command([(f"p{k}", 2) for k in range(1, 5)], step_mvar=0.2, place_cost=dice.uniform(500, 6000), step_cost=dice.uniform(300, 3000))
        exact = solve(order, network)
        with monkeypatch.context() as patch:
            patch.setattr(capacitors, "ALL_TRIALS", 0)
            searched = solve(order, network)
        assert exact["method"] == "exhaustive" and searched["method"] == "local_search"
        assert "not all" in " ".join(searched["messages"])
        a, b = (rows(r, "Money over the planning period")[-1][2] for r in (exact, searched))
        assert b >= a * (1 - 1e-9)
        worst = max(worst, b / a - 1)
    assert worst < 0.01


def test_no_bank_when_none_pays():
    result = solve(command([("p5", 3)], place_cost=1e7), feeder())
    assert rows(result, "Banks to install") == [] and facts(result)["Paid back after, without interest"] is None
    assert any("pays for itself" in text for text in result["messages"])
    assert not result["violations"]


def test_a_band_that_no_bank_can_reach_is_a_violation_not_a_success():
    result = solve(command([("p1", 1)], v_min_pu=0.999), feeder())
    assert result["limits_checked"] and result["violations"]
    assert all(v["limit"] == 0.999 and v["value"] < 0.999 for v in result["violations"])
    assert any("outside the band" in text for text in result["messages"])


def test_light_load_limits_the_size():
    """At 5 % load a large bank lifts the voltage. The upper limit must stop it there, not only at full load."""
    order = command([("p5", 12)], step_mvar=0.3, levels=[{"load_percent": 100, "hours": 8000}, {"load_percent": 5, "hours": 700}], energy_cost_per_mwh=900, place_cost=0, step_cost=1, v_max_pu=1.01)
    free, limited = solve(order | {"v_max_pu": 1.2}, feeder()), solve(order, feeder())
    assert facts(limited)["New capacitors"] < facts(free)["New capacitors"]
    assert not limited["violations"] and max(row[8] for row in rows(limited, "Load levels")) <= 1.01


def test_the_resonance_hint_is_the_fault_level_over_the_bank():
    result = solve(EXAMPLE)
    from qe_power.native.protection.through import ThroughFault
    faults = ThroughFault(PLANT, {"case": "max", "voltage_pu": 1.0}, None)
    for name, _, size, _, order in rows(result, "Banks to install"):
        assert order == pytest.approx(math.sqrt(math.sqrt(3) * 11 * faults.at(name)[0] / size))
    assert rows(result, "Banks to install")


def test_a_place_without_supply_or_twice_in_the_list_is_refused():
    dead = copy.deepcopy(feeder())
    dead["terminals"][5]["out_of_service"] = True
    dead["lines"][4]["out_of_service"] = dead["loads"][4]["out_of_service"] = True
    result, notes = run_plant_study(dead, command([("p5", 1)]))
    assert result is None and "p5" in notes[0].message
    assert [d.code for d in validate_plant_command(command([("p1", 1), ("p1", 2)]), feeder())] == ["DUPLICATE_ID"]
    assert [d.code for d in validate_plant_command(command([("p1", 1)], levels=[{"load_percent": 100, "hours": 9000}]), feeder())] == ["HOURS"]
    assert [d.code for d in validate_plant_command(command([("nowhere", 1)]), feeder())] == ["UNKNOWN_TERMINAL"]
    assert [d.code for d in validate_plant_command(command([("p1", 1)], v_max_pu=0.8), feeder())] == ["VOLTAGE_LIMITS"]


def test_an_overloaded_feeder_is_refused_and_not_priced():
    heavy = feeder()
    for load in heavy["loads"]:
        load["p_mw"] = 9
    result, notes = run_plant_study(heavy, command([("p5", 1)]))
    assert result is None and "does not converge" in notes[0].message


def test_a_load_without_supply_is_an_exceeded_limit_and_not_a_pass():
    network, order = feeder(3), command([("p3", 2)])
    good = solve(order, network)
    assert good["violations"] == []
    network["terminals"].append(network["terminals"][-1] | {"id": "island", "name": "island"})
    network["loads"].append({"id": "lost", "name": "lost", "bus": {"terminal": "island"}, "model": "constant_power", "p_mw": 0.4, "q_mvar": 0.1})
    result = solve(order, network)
    assert result["limits_checked"] and result["violations"] == [{"kind": "no_supply", "element_id": "lost", "value": 0.4, "limit": 0.0, "unit": "MW"}]
    assert any("Without supply: lost" in m and "supplied part only" in m for m in result["messages"])
    assert facts(result) == pytest.approx(facts(good))  # the supplied part is as before
    # A place without supply cannot take a bank.
    refused, notes = run_plant_study(network, command([("p3", 2), ("island", 2)]))
    assert refused is None and "No supply at island" in notes[0].message
