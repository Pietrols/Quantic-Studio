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
