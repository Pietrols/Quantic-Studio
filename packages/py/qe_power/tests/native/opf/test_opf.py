"""Optimal power flow against pandapower, against the incremental cost rule, and against load flows of the result (WP-3.32)."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_study_result
from qe_power.adapters.pandapower.optimal import reference_optimum
from qe_power.adapters.pandapower.public_cases import load_reference
from qe_power.native.core import build_ybus, prepare
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.opf.problem import Problem
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())


def source(name, *numbers):
    return dict(zip(("element_id", "p_min_mw", "p_max_mw", "q_min_mvar", "q_max_mvar", "cost_quadratic", "cost_linear"), (name, *numbers), strict=True))


def command(sources, **changes):
    return {"schema_version": "1.0.0", "study": "optimal_power_flow", "id": "opf", "objective": "cost", "sources": sources, "v_min_pu": 0.94, "v_max_pu": 1.06, "loading_percent": None} | changes


def solve(model, wanted):
    result, notes = run_plant_study(model, wanted)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {f["label"]: f["value"] for f in result["summary"]}, {t["title"]: [r["cells"] for r in t["rows"]] for t in result["tables"]}


def sources_of(model):
    """Authored limits and costs: every machine a little dearer than the one before."""
    names = [r["id"] for r in model["external_grids"]] + [r["id"] for r in model["synchronous_machines"]]
    total = sum(r["p_mw"] for r in model["loads"])
    return [source(n, 0, 0.6 * total, -0.4 * total, 0.5 * total, 0.01 + 0.004 * k, 20 + 2 * k) for k, n in enumerate(names)]


@pytest.mark.parametrize("name,low", [("case9", 0.94), ("case14", 0.94), ("case30", 0.94), ("case57", 0.6), ("case118", 0.94)])
def test_agrees_with_pandapower(name, low):
    model = load_reference(name).model
    sources = sources_of(model)
    expected = reference_optimum(name, [list(s.values())[1:] for s in sources], low, 1.06)
    _, facts, tables = solve(model, command(sources, v_min_pu=low))
    assert facts["Cost"] == pytest.approx(expected["cost"], rel=1e-7)
    np.testing.assert_allclose([r[2] for r in tables["Voltages"]], expected["vm"], atol=2e-5)
    np.testing.assert_allclose([r[2] for r in tables["Sources"]], expected["p"], atol=2e-3 * expected["p"].max())
    np.testing.assert_allclose([r[5] for r in tables["Voltages"]], expected["price"], rtol=2e-4)


def test_a_band_that_cannot_be_met_names_the_terminal():
    """In the data shipped with pandapower bus 31 of case57 runs at 0.72 pu (published: 0.936). No dispatch lifts it to 0.94, and pandapower finds no solution either."""
    model = load_reference("case57").model
    sources = sources_of(model)
    result, notes = run_plant_study(model, command(sources))
    assert load_reference("case57").vm_pu[30] < 0.73
    assert result is None and "lowest voltage at n30" in notes[0].message
    with pytest.raises(Exception, match="did not converge"):
        reference_optimum("case57", [list(s.values())[1:] for s in sources], 0.94, 1.06)


@pytest.mark.parametrize("name,line", [("case9", 3), ("case30", 5)])
def test_current_limit_agrees_with_pandapower(name, line):
    """The busiest free line may carry 70 % of what it would like to."""
    model = load_reference(name).model
    sources = sources_of(model)
    numbers = [list(s.values())[1:] for s in sources]
    free = reference_optimum(name, numbers, 0.94, 1.06)
    rated = 0.7 * float(free["line_ka"][line])
    expected = reference_optimum(name, numbers, 0.94, 1.06, {line: rated})
    next(r for r in model["lines"] if r["id"] == f"b{line}")["max_current_ka"] = rated
    _, facts, tables = solve(model, command(sources, loading_percent=100))
    assert facts["Cost"] == pytest.approx(expected["cost"], rel=1e-6) and expected["cost"] > free["cost"] * (1 + 1e-6)
    np.testing.assert_allclose([r[2] for r in tables["Voltages"]], expected["vm"], atol=1e-4)
    assert next(r for r in tables["Loading"] if r[0] == f"b{line}")[2] == pytest.approx(100, abs=1e-3)
    assert any(r[0] == f"b{line}" and r[1] == "current" for r in tables["Limits that hold the result"])


KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")


def single_node():
    """Two machines and a grid on one busbar: no network, so the answer can be written down."""
    terminal = {"id": "A", "name": "A", "grid_id": "g", "nominal_kv": 11, "phase_technology": "ABC", "usage": "busbar"}
    machine = {"bus": {"terminal": "A"}, "control": "pq", "p_mw": 10, "q_mvar": 0, "sn_mva": 100, "vn_kv": 11}
    return {"schema_version": "1.1.0", "network_id": "one", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}], **{k: [] for k in KINDS}, "terminals": [terminal],
            "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "A"}, "control": "slack", "v_setpoint_pu": 1}],
            "synchronous_machines": [machine | {"id": n, "name": n} for n in ("G1", "G2")],
            "loads": [{"id": "D", "name": "D", "bus": {"terminal": "A"}, "model": "constant_power", "p_mw": 150, "q_mvar": 30}]}


def test_free_machines_share_at_equal_incremental_cost():
    """0.1 P1 + 20 = 0.05 P2 + 24 and P1 + P2 = 150 give P1 = 230/3, P2 = 220/3 and 27.6667 per MWh."""
    sources = [source("Q", 0, 0, -50, 50, 0, 100), source("G1", 0, 100, -50, 50, 0.05, 20), source("G2", 0, 100, -50, 50, 0.025, 24)]
    _, facts, tables = solve(single_node(), command(sources))
    p = {r[0]: r[2] for r in tables["Sources"]}
    assert p["G1"] == pytest.approx(230 / 3, abs=1e-4) and p["G2"] == pytest.approx(220 / 3, abs=1e-4)
    assert tables["Voltages"][0][5] == pytest.approx(83 / 3, abs=1e-5)
    # Now: 10 MW each and 130 MW from the grid at 100.
    assert facts["Cost now"] == pytest.approx(13000 + 0.05 * 100 + 200 + 0.025 * 100 + 240)


def test_a_full_machine_leaves_the_rest_to_the_next_and_its_limit_has_a_price():
    """G1 stops at 50 MW, so G2 gives 100 MW at 0.05 x 100 + 24 = 29; one more MW from G1 would save 29 - 25 = 4."""
    sources = [source("Q", 0, 0, -50, 50, 0, 100), source("G1", 0, 50, -50, 50, 0.05, 20), source("G2", 0, 120, -50, 50, 0.025, 24)]
    _, _, tables = solve(single_node(), command(sources))
    assert tables["Voltages"][0][5] == pytest.approx(29, abs=1e-4)
    assert tables["Limits that hold the result"] == [["G1", "largest P", "1 MW", pytest.approx(4, abs=1e-4)]]


def generators_off(model, tables):
    """The model with the optimum written into its schedule and setpoints."""
    changed = copy.deepcopy(model)
    values = {r[0]: r for r in tables["Sources"]}
    for kind in ("external_grids", "synchronous_machines"):
        for row in changed[kind]:
            row["p_mw"], row["v_setpoint_pu"] = values[row["id"]][2], values[row["id"]][6]
    return changed


@pytest.mark.parametrize("objective", ["cost", "losses"])
def test_an_ordinary_load_flow_confirms_the_optimum_and_no_step_from_it_is_better(objective):
    model = load_reference("case14").model
    sources = sources_of(model)
    _, facts, tables = solve(model, command(sources, objective=objective))
    best = generators_off(model, tables)

    def worth(changed):
        snapshot = prepare(changed).value
        flow = solve_nr(snapshot, Options(1e-9, 50))
        assert flow.valid
        losses = sum(f["loss_mw"] for f in flow.flows.values())
        if objective == "losses":
            return losses, flow
        p = {r["id"]: r["p_mw"] for r in changed["synchronous_machines"]}
        p[changed["external_grids"][0]["id"]] = sum(r["p_mw"] for r in changed["loads"]) + losses - sum(p.values())
        return sum(s["cost_quadratic"] * p[s["element_id"]] ** 2 + s["cost_linear"] * p[s["element_id"]] for s in sources), flow

    compared, value_of = 0, {s["element_id"]: s for s in sources}

    def allowed(state):
        """Reactive power of every machine inside its limits, from the solved voltages."""
        snapshot = prepare(best).value
        made = state.voltage * np.conj(build_ybus(snapshot) @ state.voltage) * 100
        for kind in ("external_grids", "synchronous_machines"):
            for r in model[kind]:
                node = snapshot.terminal_to_node[r["bus"]["terminal"]]
                q = made[node].imag + sum(d["q_mvar"] for d in model["loads"] if d["bus"] == r["bus"])
                if not value_of[r["id"]]["q_min_mvar"] - 1e-3 <= q <= value_of[r["id"]]["q_max_mvar"] + 1e-3:
                    return False
                p = made[node].real + sum(d["p_mw"] for d in model["loads"] if d["bus"] == r["bus"])
                if p > value_of[r["id"]]["p_max_mw"] + 1e-3 or p < value_of[r["id"]]["p_min_mw"] - 1e-3:
                    return False
        vm = np.abs(state.voltage)
        return vm.max() <= 1.06 + 1e-7 and vm.min() >= 0.94 - 1e-7

    value, flow = worth(best)
    assert allowed(flow)
    assert value == pytest.approx(facts["Cost" if objective == "cost" else "Losses"], rel=1e-7)
    np.testing.assert_allclose(np.abs(flow.voltage), [r[2] for r in tables["Voltages"]], atol=1e-6)
    for k, row in enumerate(best["synchronous_machines"]):
        for step in (-2.0, 2.0):
            other = copy.deepcopy(best)
            moved = other["synchronous_machines"][k]
            limits = next(s for s in sources if s["element_id"] == row["id"])
            moved["p_mw"] += step
            if limits["p_min_mw"] <= moved["p_mw"] <= limits["p_max_mw"]:
                shifted, state = worth(other)
                if allowed(state):
                    compared += 1
                    assert shifted >= value - 1e-6 * abs(value)
    assert compared >= 2


def test_price_of_a_limit_is_the_saving_of_a_wider_one():
    model = load_reference("case9").model
    sources = sources_of(model)
    free = reference_optimum("case9", [list(s.values())[1:] for s in sources], 0.94, 1.06)
    model["lines"][3]["max_current_ka"] = 0.7 * float(free["line_ka"][3])
    _, facts, tables = solve(model, command(sources, loading_percent=100))
    _, wider, _ = solve(model, command(sources, loading_percent=100.5))
    _, narrower, _ = solve(model, command(sources, loading_percent=99.5))
    price = next(r[3] for r in tables["Limits that hold the result"] if r[1] == "current")
    assert price == pytest.approx(narrower["Cost"] - wider["Cost"], rel=1e-3)
    _, wider, _ = solve(model, command(sources, loading_percent=100, v_max_pu=1.0605))
    _, narrower, _ = solve(model, command(sources, loading_percent=100, v_max_pu=1.0595))
    price = sum(r[3] for r in tables["Limits that hold the result"] if r[1] == "highest voltage")
    assert 10 * (narrower["Cost"] - wider["Cost"]) == pytest.approx(price, rel=1e-2)


def test_plant_losses_fall_and_the_machine_that_is_not_listed_keeps_its_schedule():
    model = copy.deepcopy(PLANT)
    grid = model["external_grids"][0]["id"]
    _, facts, tables = solve(model, command([source(grid, -100, 100, -50, 50, 0, 1)], objective="losses", v_min_pu=0.9, v_max_pu=1.1))
    assert facts["Losses"] <= facts["Losses now"] + 1e-9
    assert [r[0] for r in tables["Sources"]] == [grid]


def test_impedance_loads_follow_the_voltage():
    model = single_node()
    model["loads"][0]["model"] = "constant_impedance"
    _, _, tables = solve(model, command([source("Q", 0, 300, -100, 100, 0, 10)], v_min_pu=0.95, v_max_pu=1.05))
    # Cheapest is the least consumption: lowest voltage, 150 x 0.95^2 less the 20 MW of the two machines.
    assert tables["Voltages"][0][2] == pytest.approx(0.95, abs=1e-6)
    assert tables["Sources"][0][2] == pytest.approx(150 * 0.95**2 - 20, abs=1e-3)
    assert tables["Sources"][0][3] == pytest.approx(30 * 0.95**2, abs=1e-3)


@pytest.mark.parametrize("sources,change,word", [
    ([source("G1", 0, 10, -5, 5, 0, 1)], {}, "balances the network"),
    ([source("Q", 0, 50, -50, 50, 0, 1)], {}, "can give 50 MW at most"),
    ([source("Q", 0, 500, -5, 5, 0, 1)], {}, "Hardest to meet|power balance"),
    ([source("Q", 0, 500, -50, 50, 0, 0)], {}, "costs nothing"),
])
def test_impossible_tasks_are_refused_with_the_reason(sources, change, word):
    result, notes = run_plant_study(single_node(), command(sources, **change))
    assert result is None
    assert any(part in notes[0].message for part in word.split("|")), notes[0].message


def test_derivatives_against_finite_differences():
    """First and second derivatives of every function of the problem, at a point that is no solution."""
    model = load_reference("case14").model
    model["lines"][0]["max_current_ka"] = 0.5
    snapshot = prepare(model).value
    n, m = 14, 2
    problem = Problem(snapshot, -(snapshot.p + 1j * snapshot.q), np.array([0, 3]), np.zeros(m), np.ones(m), -np.ones(m), np.ones(m), np.full(n, 0.9), np.full(n, 1.1),
                      {1: 1.02}, [0], np.array([2.0, 3.0]), np.array([1.0, 4.0]), 0.7, 1.0)
    rng = np.random.default_rng(1)
    x = np.r_[1 + 0.05 * rng.normal(size=n), 0.1 * rng.normal(size=n), rng.uniform(size=2 * m)]
    equal, unequal = rng.normal(size=len(problem.equalities(x)[0])), rng.uniform(size=len(problem.inequalities(x)[0]))

    def slope(at):
        return problem.objective(at)[1] + problem.equalities(at)[1].T @ equal + problem.inequalities(at)[1].T @ unequal

    step = 1e-5
    for k in range(len(x)):
        d = np.zeros(len(x))
        d[k] = step
        for function in (problem.equalities, problem.inequalities):
            np.testing.assert_allclose((function(x + d)[0] - function(x - d)[0]) / (2 * step), function(x)[1].toarray()[:, k], atol=1e-6)
        assert (problem.objective(x + d)[0] - problem.objective(x - d)[0]) / (2 * step) == pytest.approx(problem.objective(x)[1][k], abs=1e-6)
        np.testing.assert_allclose((slope(x + d) - slope(x - d)) / (2 * step), problem.hessian(equal, unequal).toarray()[:, k], atol=1e-5)


def test_a_machine_that_is_not_listed_keeps_power_and_voltage():
    model = load_reference("case14").model
    sources = [s for s in sources_of(model) if s["element_id"] != "sg2"]
    _, _, tables = solve(model, command(sources, v_max_pu=1.08))
    row, own = next(r for r in tables["Sources"] if r[0] == "sg2"), next(r for r in model["synchronous_machines"] if r["id"] == "sg2")
    assert row[2] == pytest.approx(own["p_mw"], abs=1e-6) and row[6] == pytest.approx(own["v_setpoint_pu"], abs=1e-9)
