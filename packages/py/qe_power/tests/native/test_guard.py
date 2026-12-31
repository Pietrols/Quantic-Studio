"""Every study runner answers damaged input with a reason, and the same network written in another way with the same result (WP-3.62)."""
import json
import math
import random
from copy import deepcopy
from pathlib import Path

import pytest
from numpy.linalg import LinAlgError
from qe_power.native.contingency import run_contingencies
from qe_power.native.fault import run_short_circuit
from qe_power.native.guard import above, below, guarded
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.study import run_plant_study

EXAMPLES = Path(__file__).resolve().parents[5] / "examples/power_v1"
KINDS = ("switches", "transformers_3w", "synchronous_machines", "static_generators", "shunts", "series_reactors", "scenarios")
FLOW = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "tolerance_mva": 0.001, "max_iterations_inner": 25, "max_iterations_outer": 20,
        "consider_q_limits": True, "automatic_tap_adjustment": "off", "automatic_shunt_adjustment": False, "load_voltage_dependency": True, "distributed_slack": "none", "nr_max_voltage_step_pu": None}
FAULT = {"schema_version": "1.0.0", "id": "sc", "method": "classical_no_load", "fault_type": "phase_to_earth", "case": "max", "terminal_ids": None, "voltage_pu": 1.0}
START = {"schema_version": "1.0.0", "study": "motor_starting", "id": "start", "motor_id": "M", "starter": "direct", "rated_speed_rpm": 1485, "locked_rotor_torque_percent": 90, "breakdown_torque_percent": 230,
         "inertia_kgm2": 400, "load_breakaway_percent": 10, "load_torque_percent": 80, "load_exponent": 2, "min_voltage_pu": None}
OUTAGES = {"schema_version": "1.0.0", "id": "n1", "load_flow": FLOW, "n_minus_1": ["lines", "transformers_2w"], "groups": [], "monitored_element_ids": None, "screening": "full_ac",
           "limits": {"loading_percent": 100, "v_min_pu": 0.95, "v_max_pu": 1.05}}


def plant():
    """Grid, transformer, two cables in parallel, a load and a motor."""
    def terminal(name, kv):
        return {"id": name, "name": name, "grid_id": "g", "nominal_kv": kv, "phase_technology": "ABC", "usage": "busbar"}
    cable = {"from": {"terminal": "M"}, "to": {"terminal": "F"}, "model": "direct", "length_km": 2, "r_ohm_per_km": 0.12, "x_ohm_per_km": 0.1, "b_us_per_km": 100, "r0_ohm_per_km": 0.7, "x0_ohm_per_km": 0.35, "b0_us_per_km": 100, "max_current_ka": 0.4}
    return {"schema_version": "1.1.0", "network_id": "t", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}], **{k: [] for k in KINDS},
            "terminals": [terminal("H", 66), terminal("M", 11), terminal("F", 11)],
            "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "H"}, "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 1500, "rx_max": 0.12, "x2x1_max": 1, "x0x1_max": 1.4, "r0x0_max": 0.25}],
            "transformers_2w": [{"id": "T", "name": "T", "hv": {"terminal": "H"}, "lv": {"terminal": "M"}, "model": "direct", "sn_mva": 20, "vn_hv_kv": 66, "vn_lv_kv": 11, "uk_percent": 10, "pcu_kw": 100.0,
                                 "uk0_percent": 10, "ur0_percent": 0.5, "vector_group": "YNd1", "neutral_hv": {"earthing": "solid"}}],
            "lines": [cable | {"id": n, "name": n} for n in ("C1", "C2")],
            "loads": [{"id": "L", "name": "L", "bus": {"terminal": "F"}, "model": "constant_power", "p_mw": 3, "q_mvar": 1}],
            "asynchronous_machines": [{"id": "M1", "name": "M1", "bus": {"terminal": "F"}, "vn_kv": 11, "sn_mva": 2.4, "rated_p_mw": 2, "pole_pairs": 2, "locked_rotor_current_ratio": 5.5, "locked_rotor_rx": 0.25, "p_mw": 1.6, "q_mvar": 0.8}]}


def commands():
    return [(run_load_flow, FLOW), (run_short_circuit, FAULT), (run_plant_study, START | {"motor_id": "M1"}), (run_contingencies, OUTAGES)]


def answered(run, network, command):
    result, notes = run(network, command)
    json.dumps(result, allow_nan=False)
    assert result is not None or notes
    return result, [d.code for d in notes]


def test_the_plant_itself_is_solved_by_every_runner():
    for run, command in commands():
        result, codes = answered(run, plant(), command)
        assert result is not None, codes


@pytest.mark.parametrize("damage", [{"lines": [None]}, {"terminals": None}, {"loads": 5}, {"asynchronous_machines": [{"name": "no id"}]}])
def test_a_network_that_breaks_its_contract_is_refused_before_names_are_looked_up(damage):
    for run, command in commands():
        result, codes = answered(run, plant() | damage, command)
        assert result is None and set(codes) == {"SCHEMA_INVALID"}


def test_a_network_without_a_list_is_refused():
    for run, command in commands():
        network = plant()
        del network["terminals"]
        assert answered(run, network, command) == (None, ["SCHEMA_INVALID"])


def test_numbers_outside_the_range_of_a_computer_are_refused():
    network = plant()
    network["lines"][0] |= {"length_km": 1e300, "x_ohm_per_km": 1e300}
    for run, command in commands():
        result, codes = answered(run, network, command)
        if run is run_contingencies:
            assert result["status"] == "base_case_failed" and result["contingencies"] == []
        else:
            assert result is None and codes[0] in {"NUMBER_RANGE", "SINGULAR_NETWORK", "STUDY_REFUSED"}
    result, codes = answered(run_plant_study, plant(), START | {"motor_id": "M1", "load_exponent": -1e300})
    assert result is None and codes


@pytest.mark.parametrize("problem,code", [(RuntimeError("Factor is exactly singular"), "SINGULAR_NETWORK"), (LinAlgError("Singular matrix"), "SINGULAR_NETWORK"),
                                          (LinAlgError("Array must not contain infs or NaNs"), "NUMBER_RANGE"), (OverflowError(34, "Numerical result out of range"), "NUMBER_RANGE"), (ZeroDivisionError("division by zero"), "NUMBER_RANGE")])
def test_what_the_mathematics_library_reports_becomes_a_reason(problem, code):
    def fails(network, command):
        raise problem
    result, notes = guarded(fails)({}, {"id": "x"})
    assert result is None and [d.code for d in notes] == [code] and str(problem.args[-1]) in notes[0].message


def test_a_result_that_no_file_can_hold_is_refused_with_its_place():
    result, notes = guarded(lambda network, command: ({"tables": [{"value": 1.0}, {"value": math.nan}]}, []))({}, {"id": "x"})
    assert result is None and "tables.1.value" in notes[0].message


def test_a_fault_of_the_program_is_not_hidden():
    def broken(network, command):
        raise KeyError("a mistake of ours")
    with pytest.raises(KeyError):
        guarded(broken)({}, {"id": "x"})


def test_equal_to_the_limit_is_allowed_whatever_the_rounding():
    for limit in (31.5, 100.0, 0.95, 1e-6):
        assert not above(math.nextafter(limit, math.inf), limit) and not below(math.nextafter(limit, 0), limit)
        assert above(limit * 1.000001, limit) and below(limit * 0.999999, limit)


WILD = (0, 1e-12, 1e12, 1e300, -1, None, "x", [], {}, True)


def _spots(node):
    for key, value in list(node.items() if isinstance(node, dict) else enumerate(node)):
        yield node, key
        if isinstance(value, (dict, list)):
            yield from _spots(value)


@pytest.mark.parametrize("seed", range(120))
def test_one_damaged_value_never_ends_without_a_reason(seed):
    rng = random.Random(seed)
    run, command = rng.choice(commands())
    network, command = plant(), deepcopy(command)
    node, key = rng.choice([s for s in _spots(rng.choice([network, network, command])) if s[1] != "schema_version"])
    node[key] = rng.choice(WILD)
    answered(run, network, command)


def _numbers(result, key):
    """{element: numbers} of one table of a load flow or fault result."""
    return {row.get("element_id") or row.get("terminal_id"): [v for v in _flat(row) if v is not None] for row in result[key]}


def _flat(node):
    if isinstance(node, (dict, list)):
        for value in node.values() if isinstance(node, dict) else node:
            yield from _flat(value)
    elif isinstance(node, (int, float)):
        yield float(node)


@pytest.mark.parametrize("change", ["order of the rows", "base power"])
def test_what_does_not_matter_changes_nothing(change):
    network = json.loads((EXAMPLES / "network.json").read_text())
    other = deepcopy(network)
    if change == "base power":
        other["base_mva"] = network["base_mva"] / 7
    else:
        for rows in other.values():
            if isinstance(rows, list):
                random.Random(3).shuffle(rows)
    tight = FLOW | {"tolerance_mva": 1e-7}
    one, two = run_load_flow(network, tight)[0], run_load_flow(other, tight)[0]
    for key in ("terminals", "branches"):
        a, b = _numbers(one, key), _numbers(two, key)
        assert a.keys() == b.keys() and a
        for name in a:
            assert b[name] == pytest.approx(a[name], rel=1e-6, abs=1e-6), name
    fault = json.loads((EXAMPLES / "iec60909.json").read_text())
    fault = fault.get("command", fault)
    one, two = run_short_circuit(network, fault)[0], run_short_circuit(other, fault)[0]
    a, b = ({f["terminal_id"]: f["ik_ka"] for f in r["faults"]} for r in (one, two))
    assert a and b == pytest.approx(a, rel=1e-8)
