import json

import pytest
from jsonschema import Draft202012Validator
from qe_core.studies import canonical_input_hash, transition_allowed, validate_study
from qe_core.studies.contracts import PATHS
from qe_core.validation import contract_root


@pytest.mark.parametrize("path", PATHS.values())
def test_schema(path):
    Draft202012Validator.check_schema(json.loads((contract_root() / (path + ".schema.json")).read_text()))


def test_case_reference():
    case = {"schema_version": "1.0.0", "id": "c", "name": "Test", "grid_ids": ["g"], "scenario_id": "s", "command_ids": []}
    errors = validate_study(case, "case", {"grids": [{"id": "g"}], "scenarios": []})
    assert errors[0].element_ref["field"] == "scenario_id"


def test_hash_and_transitions():
    assert canonical_input_hash({"a": 2, "b": 1}) == canonical_input_hash({"b": 1, "a": 2})
    assert transition_allowed("queued", "running")
    assert not transition_allowed("cancelled", "completed")
    with pytest.raises(ValueError):
        canonical_input_hash({"a": float("nan")})


COMMAND = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": True, "automatic_tap_adjustment": "off", "automatic_shunt_adjustment": False,
           "load_voltage_dependency": True, "distributed_slack": "none"}
PROPERTIES = json.loads((contract_root() / "studies/load-flow-command.schema.json").read_text())["properties"]


def _choices(spec):
    if "enum" in spec:
        return spec["enum"]
    if "anyOf" in spec:
        return [None, 0.5]
    return {"boolean": [True, False], "integer": [1, 30], "number": [0.5]}[spec["type"]]


@pytest.mark.parametrize("name", [k for k in PROPERTIES if k not in ("schema_version", "id")])
def test_every_load_flow_option_takes_its_values_and_nothing_else(name):
    for value in _choices(PROPERTIES[name]):
        command = json.loads(json.dumps(COMMAND | {name: value}))
        assert validate_study(command, "command") == [] and command[name] == value
    wrong = validate_study(COMMAND | {name: "something else"}, "command")
    assert wrong and wrong[0].element_ref["field"].split(".")[0] == name


def test_defaults_are_those_of_the_plan():
    """PLAN.md WP-3.5, step 3."""
    assert {k: v["default"] for k, v in PROPERTIES.items() if "default" in v} == {
        "tolerance_mva": 0.001, "max_iterations_inner": 25, "max_iterations_outer": 20, "gs_acceleration": 1.47, "fd_angle_cap_rad": 0.4, "fd_voltage_cap_pu": 0.3, "nr_max_voltage_step_pu": None}
