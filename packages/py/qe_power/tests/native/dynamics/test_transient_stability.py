"""Transient stability against the equal-area criterion and an independent simulation of the whole network (WP-3.31)."""
import copy
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.study import run_plant_study
from scipy.integrate import solve_ivp

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")
TERMINAL = {"grid_id": "g", "nominal_kv": 110, "phase_technology": "ABC", "usage": "busbar"}


def command(**changes):
    return {"schema_version": "1.0.0", "study": "transient_stability", "id": "ts", "fault_terminal_id": "G", "fault_r_ohm": 0, "clearing_s": 0.1, "opened_element_ids": [], "duration_s": 3, "find_critical_time": True,
            "machines": [{"machine_id": "sg", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0}]} | changes


def line(name, a, b, x):
    return {"id": name, "name": name, "from": {"terminal": a}, "to": {"terminal": b}, "model": "direct", "length_km": 1, "r_pu": 0, "x_pu": x}


def one_machine(p=80):
    """100 MVA machine, two parallel lines of 0.4 pu, stiff grid at 1 pu. Everything on 100 MVA."""
    return {"schema_version": "1.1.0", "network_id": "smib", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}], **{k: [] for k in KINDS},
            "terminals": [TERMINAL | {"id": t, "name": t} for t in ("G", "N")], "lines": [line("A", "G", "N", 0.4), line("B", "G", "N", 0.4)],
            "external_grids": [{"id": "grid", "name": "grid", "bus": {"terminal": "N"}, "control": "slack", "v_setpoint_pu": 1}],
            "synchronous_machines": [{"id": "sg", "name": "sg", "bus": {"terminal": "G"}, "control": "voltage", "p_mw": p, "v_setpoint_pu": 1.02, "sn_mva": 100, "vn_kv": 110}]}


def solve(model, **options):
    result, notes = run_plant_study(model, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {f["label"]: f["value"] for f in result["summary"]}


def equal_area(p, after_x):
    """(critical time, voltage behind reactance). A solid fault at the terminals stops all power, so the rotor gains speed evenly."""
    pm, x = p / 100, 0.2
    angle = math.asin(pm * x / 1.02)
    current = (1.02 * np.exp(1j * angle) - 1) / (1j * x)
    force = 1.02 * np.exp(1j * angle) + 0.3j * current
    top = abs(force) / (0.3 + after_x)
    start, last = np.angle(force), math.pi - math.asin(pm / top)
    # Pm (dc - d0) = integral from dc to dm of (Pmax sin(d) - Pm)
    cosine = pm / top * (last - start) + math.cos(last)
    return math.sqrt(4 * 4 * (math.acos(cosine) - start) / (2 * math.pi * 50 * pm)), abs(force)


@pytest.mark.parametrize("p", [50, 80, 100])
@pytest.mark.parametrize("opened,after_x", [([], 0.2), (["B"], 0.4)])
def test_critical_time_is_that_of_the_equal_area_criterion(p, opened, after_x):
    critical, force = equal_area(p, after_x)
    result, facts = solve(one_machine(p), opened_element_ids=opened)
    assert facts["Critical clearing time"] == pytest.approx(critical, abs=2e-4)
    assert result["tables"][0]["rows"][0]["cells"][-1] == pytest.approx(force, rel=1e-6)
    for clearing, outcome in ((critical - 1e-3, "stable"), (critical + 1e-3, "out of step")):
        checked, facts = solve(one_machine(p), opened_element_ids=opened, clearing_s=clearing, find_critical_time=False)
        assert facts["Outcome"] == outcome and bool(checked["violations"]) == (outcome != "stable")


def two_areas():
    """Two machines, two loads and a weak grid; the fault is in the middle of nowhere special."""
    model = one_machine()
    model["terminals"] += [TERMINAL | {"id": t, "name": t} for t in ("M", "H")]
    model["lines"] = [line("GM", "G", "M", 0.2), line("MH", "M", "H", 0.15), line("MN", "M", "N", 0.5), line("HN", "H", "N", 0.6)]
    model["external_grids"][0].update(s_sc_max_mva=800, rx_max=0.1)
    model["synchronous_machines"].append({"id": "sh", "name": "sh", "bus": {"terminal": "H"}, "control": "pq", "p_mw": 40, "q_mvar": 10, "sn_mva": 60, "vn_kv": 110})
    model["loads"] = [{"id": f"L{t}", "name": f"L{t}", "bus": {"terminal": t}, "model": "constant_power", "p_mw": p, "q_mvar": 0.3 * p} for t, p in (("M", 60), ("H", 30))]
    return model


def independent(model, clearing, until):
    """Every node kept, the network solved at every instant, admittances typed in from the data. Only the start comes from a load flow done here."""
    names, base = ["G", "N", "M", "H"], 100
    reactance = {("G", "M"): 0.2, ("M", "H"): 0.15, ("M", "N"): 0.5, ("H", "N"): 0.6}
    y = np.zeros((4, 4), dtype=complex)
    for (a, b), x in reactance.items():
        i, j = names.index(a), names.index(b)
        y[[i, j], [i, j]] += 1 / (1j * x)
        y[i, j] -= 1 / (1j * x)
        y[j, i] -= 1 / (1j * x)
    v, q = np.array([1.02, 1, 1, 1], dtype=complex), 0.0
    for _ in range(20000):  # Gauss-Seidel, grid terminal N at 1 pu
        q = (v[0] * np.conj(y[0] @ v)).imag
        for k, s in ((0, 0.8 + 1j * q), (2, -0.6 - 0.18j), (3, 0.4 + 0.1j - 0.3 - 0.09j)):
            v[k] += (np.conj(s / v[k]) - y[k] @ v) / y[k, k]
            if k == 0:
                v[0] *= 1.02 / abs(v[0])
    s = v * np.conj(y @ v)
    zg = base / 800 / math.hypot(1, 0.1) * complex(0.1, 1)
    sources = [(0, 0.3j, s[0], 4.0), (1, zg, s[1], None), (3, 0.25j / 0.6, 0.4 + 0.1j, 3 * 0.6)]
    force = np.array([v[k] + z * np.conj(p / v[k]) for k, z, p, _ in sources])
    full = y.copy()
    for k, p in ((2, 0.6 + 0.18j), (3, 0.3 + 0.09j)):
        full[k, k] += np.conj(p) / abs(v[k]) ** 2
    for k, z, _, _ in sources:
        full[k, k] += 1 / z

    def slope(faulted):
        matrix = full.copy()
        if faulted:
            matrix[2, 2] += 1e8

        def f(_, state):
            e = np.abs(force) * np.exp(1j * np.array([state[0], np.angle(force[1]), state[1]]))
            current = np.zeros(4, dtype=complex)
            for (k, z, _, _), value in zip(sources, e, strict=True):
                current[k] += value / z
            u = np.linalg.solve(matrix, current)
            pe = [(value * np.conj((value - u[k]) / z)).real for (k, z, _, _), value in zip(sources, e, strict=True)]
            return [314.1592653589793 * state[2], 314.1592653589793 * state[3], (0.8 - pe[0]) / 8, (0.4 - pe[2]) / 3.6]
        return f

    first = solve_ivp(slope(True), (0, clearing), [np.angle(force[0]), np.angle(force[2]), 0, 0], rtol=1e-10, atol=1e-11)
    second = solve_ivp(slope(False), (clearing, until), first.y[:, -1], rtol=1e-10, atol=1e-11, dense_output=True)
    return np.angle(force[1]), second.sol


def test_swings_agree_with_an_independent_simulation():
    machines = [{"machine_id": "sg", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0}, {"machine_id": "sh", "inertia_h_s": 3, "xd_transient_pu": 0.25, "damping_pu": 0}]
    result, facts = solve(two_areas(), fault_terminal_id="M", machines=machines, clearing_s=0.15, duration_s=2, find_critical_time=False)
    reference, swing = independent(two_areas(), 0.15, 2)
    assert facts["Outcome"] == "stable"
    for k, series in enumerate(result["charts"][0]["series"]):
        t, seen = np.array(series["x"]), np.array(series["y"])
        after = t > 0.16
        np.testing.assert_allclose(seen[after], np.degrees(swing(t[after])[k] - reference), atol=2e-3)


def test_nothing_moves_without_a_disturbance():
    """A fault through a very large resistance leaves the machine at rest, so start and equations fit together."""
    result, _ = solve(one_machine(), fault_r_ohm=1e9, find_critical_time=False)
    angle = np.array(result["charts"][0]["series"][0]["y"])
    assert np.ptp(angle) < 1e-4


def test_without_a_grid_the_angles_are_against_the_centre_of_inertia():
    model = two_areas()
    model["external_grids"] = []
    model["lines"] = model["lines"][:2]
    model["terminals"] = [t for t in model["terminals"] if t["id"] != "N"]
    model["synchronous_machines"][0].update(control="slack")
    machines = [{"machine_id": m, "inertia_h_s": h, "xd_transient_pu": 0.3, "damping_pu": 0} for m, h in (("sg", 4), ("sh", 3))]
    result, facts = solve(model, fault_terminal_id="M", machines=machines, clearing_s=0.05, find_critical_time=False)
    a, b = (np.array(s["y"]) for s in result["charts"][0]["series"])
    np.testing.assert_allclose(4 * a + 1.8 * b, 0, atol=1e-6)
    assert facts["Outcome"] == "stable" and "centre of inertia" in result["tables"][0]["note"]


@pytest.mark.parametrize("change,word", [({"machines": [{"machine_id": "sg", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0}]}, "sh is in service but has no inertia")])
def test_a_machine_without_data_is_named(change, word):
    result, notes = run_plant_study(two_areas(), command(fault_terminal_id="M", **change))
    assert result is None and word in notes[0].message


def test_opening_the_only_line_splits_the_network_and_says_so():
    model = one_machine()
    model["lines"] = model["lines"][:1]
    result, _ = solve(model, opened_element_ids=["A"], find_critical_time=False)
    assert "splits the network" in result["messages"][0]


def test_plant_without_machines_and_bad_names():
    result, notes = run_plant_study(PLANT, command(fault_terminal_id="mill", machines=[{"machine_id": "x", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0}]))
    assert result is None and notes[0].code == "UNKNOWN_ELEMENT"
    assert [d.code for d in validate_plant_command(command(clearing_s=5), copy.deepcopy(one_machine()))] == ["DURATION"]


def test_damping_against_the_two_equations_of_one_machine():
    result, _ = solve(one_machine(), clearing_s=0.15, duration_s=3, find_critical_time=False, machines=[{"machine_id": "sg", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 15}])
    angle = math.asin(0.8 * 0.2 / 1.02)
    force = 1.02 * np.exp(1j * angle) + 0.3j * (1.02 * np.exp(1j * angle) - 1) / 0.2j

    def swing(t, s):
        electrical = 0 if t < 0.15 else abs(force) / 0.5 * math.sin(s[0])
        return [100 * math.pi * s[1], (0.8 - electrical - 15 * s[1]) / 8]

    first = solve_ivp(swing, (0, 0.15 - 1e-12), [np.angle(force), 0], rtol=1e-10, atol=1e-12)
    second = solve_ivp(swing, (0.15, 3), first.y[:, -1], rtol=1e-10, atol=1e-12, dense_output=True)
    series = result["charts"][0]["series"][0]
    t, seen = np.array(series["x"]), np.array(series["y"])
    np.testing.assert_allclose(seen[t > 0.16], np.degrees(second.sol(t[t > 0.16])[0]), atol=1e-3)


def test_reference_machines_on_one_bus_share_what_the_schedule_leaves():
    """Scheduled 20 + 20 MW, needed about 50 MW: with the rest shared by rating nothing moves without a disturbance."""
    model = two_areas()
    model["external_grids"] = []
    model["lines"] = model["lines"][:2]
    model["terminals"] = [t for t in model["terminals"] if t["id"] != "N"]
    model["synchronous_machines"][0].update(control="slack", p_mw=20)
    model["synchronous_machines"].append(model["synchronous_machines"][0] | {"id": "s2", "name": "s2", "sn_mva": 50})
    machines = [{"machine_id": m, "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0} for m in ("sg", "sh", "s2")]
    result, _ = solve(model, fault_terminal_id="M", fault_r_ohm=1e9, machines=machines, find_critical_time=False)
    assert max(np.ptp(s["y"]) for s in result["charts"][0]["series"]) < 1e-3


class Broken:
    """The real integrator, but one of its calls gives up half way, or returns numbers that are not finite."""

    def __init__(self, call, how):
        self.call, self.how, self.count = call, how, 0

    def __call__(self, slope, span, state, **options):
        self.count += 1
        if self.count != self.call:
            return solve_ivp(slope, span, state, **options)
        middle = (span[0] + span[1]) / 2
        part = solve_ivp(slope, (span[0], middle), state, method="DOP853")
        if self.how == "gives up":
            part.status, part.success, part.message = -1, False, "Required step size is less than spacing between numbers."
        elif self.how == "not finite":
            part = solve_ivp(slope, span, state, method="DOP853")
            part.y[0, -1] = np.nan
        return part  # "stops early": reports success, although the end was not reached


@pytest.mark.parametrize("how", ["gives up", "not finite", "stops early"])
@pytest.mark.parametrize("call,phase", [(1, "during the fault"), (2, "after clearing")])
@pytest.mark.parametrize("detailed", [False, True])
def test_a_failed_simulation_is_never_a_stable_one(monkeypatch, how, call, phase, detailed):
    from qe_power.native import dynamics

    network, order = one_machine(), command(find_critical_time=False)
    if detailed:
        folder = Path("examples/power_station_v1")
        network = json.loads((folder / "network.json").read_text())
        order = json.loads((folder / "stability-with-controls.json").read_text()) | {"find_critical_time": False}
    monkeypatch.setattr(dynamics, "solve_ivp", Broken(call, how))
    result, notes = run_plant_study(network, order)
    assert result is None and len(notes) == 1
    assert f"failed {phase}" in notes[0].message and "nothing is known about stability" in notes[0].message


@pytest.mark.parametrize("call", [3, 4, 7, 8])
def test_a_failed_simulation_gives_no_critical_time(monkeypatch, call):
    """Calls 1 and 2 are the given fault; the search for the critical time starts with call 3."""
    from qe_power.native import dynamics

    monkeypatch.setattr(dynamics, "solve_ivp", Broken(call, "gives up"))
    result, notes = run_plant_study(one_machine(), command())
    assert result is None and "critical clearing time cannot be found" in notes[0].message


@pytest.mark.parametrize("call,phase", [(1, "during the fault"), (2, "after clearing")])
def test_first_step_failure_with_empty_scipy_lists_is_a_diagnostic(monkeypatch, call, phase):
    from qe_power.native import dynamics
    from scipy.integrate import OdeSolver

    class FailFirstStep(OdeSolver):
        def _step_impl(self):
            return False, "The first integration step failed"

        def _dense_output_impl(self):
            raise AssertionError("No step completed")

    count = 0

    def fail_once(slope, span, state, **options):
        nonlocal count
        count += 1
        if count != call:
            return solve_ivp(slope, span, state, **options)
        # Exercise the actual SciPy return type when its first step fails.
        part = solve_ivp(slope, span, state, method=FailFirstStep, t_eval=options["t_eval"])
        assert not part.success and not len(part.t) and not len(part.y)
        return part

    monkeypatch.setattr(dynamics, "solve_ivp", fail_once)
    result, notes = run_plant_study(one_machine(), command(find_critical_time=False))
    assert result is None and len(notes) == 1
    assert f"failed {phase}" in notes[0].message
    assert "first integration step failed" in notes[0].message
