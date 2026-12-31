import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from qe_core.power import apply_scenario, validate_network_v1
from qe_core.validation import contract_root


def load(name):
    return json.loads((Path(__file__).parent / name).read_text())


@pytest.mark.parametrize("name", ["radial.json", "ring.json"])
def test_original_examples(name):
    schema = json.loads((contract_root() / "power/network-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    assert validate_network_v1(load(name)) == []


@pytest.mark.parametrize("change,code,ident", [
    (lambda d: d["lines"][0].update(model="type", type_id="missing"), "UNKNOWN_TYPE", "l1"),
    (lambda d: d["lines"][0].update(to={"terminal": "missing"}), "UNKNOWN_TERMINAL", "l1"),
    (lambda d: d["lines"][1].update(id="l1"), "DUPLICATE_ID", "l1"),
    (lambda d: d["scenarios"][0]["overrides"][0]["fields"].update(closed=True), "SCENARIO_FIELD", "s1"),
])
def test_named_diagnostics(change, code, ident):
    doc = load("radial.json")
    change(doc)
    assert any(e.code == code and e.element_ref["element_id"] == ident for e in validate_network_v1(doc))


def test_scenario_immutable_and_default():
    doc = load("radial.json")
    original = copy.deepcopy(doc)
    changed, errors = apply_scenario(doc, "s1")
    assert errors == []
    assert changed["loads"][0]["p_mw"] == 2
    assert changed["base_mva"] == 100
    assert doc == original
    assert apply_scenario(doc, "missing")[1][0].code == "UNKNOWN_SCENARIO"


def test_every_missing_field_is_named():
    import json
    from pathlib import Path

    from qe_core.power import validate_network_v1

    network = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    network["loads"] = [{"id": "new", "name": "new", "bus": {"terminal": "t1"}}]
    fields = {error.element_ref["field"] for error in validate_network_v1(network)}
    assert fields == {"loads.p_mw", "loads.q_mvar", "loads.model"}


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 10 ** 400])
def test_numbers_that_no_calculation_can_hold_are_named(value):
    doc = json.loads(Path("examples/power_v1/network.json").read_text())
    doc["loads"][0]["p_mw"] = value
    assert "NONFINITE" in {e.code for e in validate_network_v1(doc)}
