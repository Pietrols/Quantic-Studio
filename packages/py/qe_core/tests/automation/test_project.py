"""CC-22 project rules. Every refusal names the element and the field."""
import copy
import json
import math

import pytest
from qe_core.automation import (
    available_profiles,
    load_profile,
    validate_diagram,
    validate_profile,
    validate_project,
)
from qe_core.automation.types import RANGES, elementary_fault


def found(doc):
    return [(d.code, d.element_ref["element_id"], d.element_ref["field"]) for d in validate_project(doc)]


def test_a_complete_project_is_valid_and_unchanged(project):
    before = copy.deepcopy(project)
    assert validate_project(project) == []
    assert project == before
    assert validate_project(json.loads(json.dumps(project))) == []


def unit(p):
    return p["program_units"][0]


def res(p):
    return p["controllers"][0]["resources"][0]


BLOCK = {"id": "f1", "name": "Valve", "kind": "function_block", "body": {"language": "st", "text": ""}, "variables": []}
CASES = [
    # identity
    (lambda p: res(p)["tags"][1].update(id="tag-start"), ("DUPLICATE_ID", "tag-start", "id")),
    (lambda p: p["devices"][0].update(id="v-Run"), ("DUPLICATE_ID", "v-Run", "id")),
    # version and shape
    (lambda p: p.update(schema_version="2.0.0"), ("SCHEMA_VERSION", "pump", "schema_version")),
    (lambda p: p.pop("devices"), ("SCHEMA_INVALID", "pump", "devices")),
    (lambda p: res(p)["tasks"][0].update(period_ms=0), ("SCHEMA_INVALID", "k1", "$")),
    (lambda p: unit(p)["variables"][0].update(name="1x"), ("SCHEMA_INVALID", "v-Start", "name")),
    (lambda p: unit(p)["variables"][0].update(name="x\n"), ("SCHEMA_INVALID", "v-Start", "name")),
    # names
    (lambda p: unit(p)["variables"][0].update(name="RUN"), ("DUPLICATE_NAME", "v-Run", "name")),
    (lambda p: unit(p)["variables"][0].update(name="While"), ("RESERVED_NAME", "v-Start", "name")),
    (lambda p: unit(p).update(name="ton"), ("RESERVED_NAME", "p-main", "name")),
    (lambda p: p["data_types"][0].update(name="MAIN"), ("DUPLICATE_NAME", "p-main", "name")),
    # links
    (lambda p: res(p)["program_instances"][0].update(unit_id="gone"), ("MISSING_LINK", "i1", "unit_id")),
    (lambda p: res(p)["program_instances"][0].update(task_id="gone"), ("MISSING_LINK", "i1", "task_id")),
    (lambda p: res(p)["program_instances"][0]["connections"][0].update(tag_id="gone"), ("MISSING_LINK", "i1", "connections.0.tag_id")),
    (lambda p: res(p)["program_instances"][0]["connections"][0].update(variable_id="v-Delay"), ("MISSING_LINK", "i1", "connections.0.variable_id")),
    (lambda p: res(p)["program_instances"][0]["connections"][0].update(tag_id="tag-level"), ("CONNECTION_TYPE", "i1", "connections.0")),
    (lambda p: res(p)["program_instances"][0]["connections"][1].update(variable_id="v-Start"), ("DUPLICATE_LINK", "i1", "connections.1.variable_id")),
    (lambda p: res(p)["tasks"][1].update(trigger_tag_id="tag-level"), ("MISSING_LINK", "k2", "trigger_tag_id")),
    (lambda p: p["controllers"][0]["io_modules"][0]["channels"][0].update(tag_id="gone"), ("MISSING_LINK", "ch1", "tag_id")),
    (lambda p: p["controllers"][0]["io_modules"][0]["channels"][0].update(tag_id="tag-level"), ("CHANNEL_TYPE", "ch1", "tag_id")),
    (lambda p: p["controllers"][0]["io_modules"][0]["channels"][2].update(tag_id="tag-start"), ("DUPLICATE_LINK", "ch3", "tag_id")),
    (lambda p: p["devices"][0].update(tag_ids=["gone"]), ("MISSING_LINK", "d1", "tag_ids.0")),
    (lambda p: p["controllers"][0]["profile"].update(version="9.0.0"), ("UNKNOWN_PROFILE", "c1", "profile")),
    # types and values
    (lambda p: unit(p)["variables"][0].update(type="BOOLEAN"), ("UNKNOWN_TYPE", "v-Start", "type")),
    (lambda p: unit(p)["variables"][3].update(section="input"), ("BLOCK_SECTION", "v-Delay", "section")),
    (lambda p: unit(p)["variables"][3].update(initial=1), ("INITIAL_VALUE", "v-Delay", "initial")),
    (lambda p: unit(p)["variables"][4].update(initial={"High": 1}), ("INITIAL_VALUE", "v-Set", "initial")),
    (lambda p: unit(p)["variables"][5].update(initial=2**64 - 1), ("INITIAL_VALUE", "v-Big", "initial")),
    (lambda p: unit(p)["variables"][5].update(initial="18446744073709551616"), ("INITIAL_VALUE", "v-Big", "initial")),
    (lambda p: unit(p)["variables"][6].update(initial="longer"), ("INITIAL_VALUE", "v-Text", "initial")),
    (lambda p: p["data_types"][0].update(initial="On"), ("INITIAL_VALUE", "t-mode", "initial")),
    (lambda p: p["data_types"][1]["fields"][1].update(initial=[1, 2]), ("INITIAL_VALUE", "t-limits", "initial")),
    (lambda p: p["data_types"][1]["fields"][0].update(type="Limits"), ("TYPE_STRUCTURE", "t-limits", "type")),
    (lambda p: p["data_types"][1]["fields"][0].pop("unit") and p["data_types"][1]["fields"][0].update(type="TON"), ("BLOCK_IN_TYPE", "t-limits", "type")),
    (lambda p: p["data_types"][1]["fields"][1]["type"]["array"][0].update(low=9), ("ARRAY_BOUNDS", "t-limits", "type")),
    (lambda p: unit(p)["variables"][3].update(type={"array": [{"low": 0, "high": 99999}], "of": "INT"}), ("TYPE_STRUCTURE", "v-Delay", "type")),
    # units
    (lambda p: res(p)["tags"][2].update(unit="furlongish"), ("UNKNOWN_UNIT", "tag-level", "unit")),
    (lambda p: res(p)["tags"][0].update(unit="m"), ("UNIT_ON_TYPE", "tag-start", "unit")),
    (lambda p: res(p)["tags"][2].update(unit="m*9**9**9"), ("SCHEMA_INVALID", "tag-level", "unit")),
    # sections
    (lambda p: unit(p).update(return_type="INT"), ("RETURN_TYPE", "p-main", "return_type")),
    (lambda p: unit(p)["variables"][3].update(section="external", type="INT"), ("MISSING_LINK", "i1", "unit_id")),
    (lambda p: unit(p)["variables"][5].update(section="input", constant=True), ("CONSTANT", "v-Big", "constant")),
    (lambda p: unit(p)["variables"][5].update(section="temporary", retain=True), ("RETAIN", "v-Big", "retain")),
    (lambda p: p["program_units"].append({**BLOCK, "kind": "function"}), ("RETURN_TYPE", "f1", "return_type")),
    (lambda p: p["program_units"].append({**BLOCK, "variables": [{"id": "v9", "name": "Me", "section": "internal", "type": "Valve"}]}),
     ("TYPE_STRUCTURE", "f1", "type")),
    (lambda p: p["program_units"].append({**BLOCK, "kind": "function", "return_type": "INT", "variables": [
        {"id": "v9", "name": "Kept", "section": "internal", "type": "INT"}]}), ("VARIABLE_SECTION", "v9", "section")),
]


@pytest.mark.parametrize("change,expected", CASES, ids=[f"{i}-{c[1][0]}" for i, c in enumerate(CASES)])
def test_refusals_name_the_element_and_the_field(project, change, expected):
    change(project)
    assert expected in found(project)


@pytest.mark.parametrize("bad", [math.inf, math.nan, 1e39])
def test_values_outside_real_are_refused(project, bad):
    res(project)["tags"][2]["initial"] = bad
    assert {c for c, *_ in found(project)} <= {"NONFINITE", "INITIAL_VALUE"} and found(project)


@pytest.mark.parametrize("junk", [None, [], "x", 3, {}, {"schema_version": "1.0.0"}, {"schema_version": []}, {"schema_version": "1.0.0", "controllers": 3}])
def test_junk_gives_diagnostics_and_no_exception(junk):
    assert validate_project(junk) and validate_diagram(junk) and validate_profile(junk)


def test_every_single_removal_or_type_change_gives_an_answer(project):
    """No change of one node makes the validator raise."""
    def walk(node, path=()):
        for key in list(node) if isinstance(node, dict) else range(len(node)):
            yield (*path, key)
            if isinstance(node[key], (dict, list)):
                yield from walk(node[key], (*path, key))
    paths = list(walk(project))
    assert len(paths) > 150
    for path in paths:
        for new in (None, "zz", -1, [], {}, True):
            doc = copy.deepcopy(project)
            node = doc
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = new
            for item in validate_project(doc):
                assert item.code and item.element_ref["field"]


def test_a_deep_document_is_refused(project):
    deep = value = []
    for _ in range(5000):
        value.append([])
        value = value[0]
    unit(project)["variables"][4]["initial"] = deep
    assert found(project)[0][0] == "NESTING"


def test_two_writers_of_one_tag_are_a_warning(project):
    second = copy.deepcopy(res(project)["program_instances"][0])
    second.update(id="i2", name="Main_2")
    res(project)["program_instances"].append(second)
    assert [(d.code, d.severity) for d in validate_project(project)] == [("SEVERAL_WRITERS", "warning")]


def test_the_profile_limits_types_through_blocks_and_structures(project):
    project["controllers"][0]["profile"] = {"profile_id": "quantic-st-0.1", "version": "0.1.0"}
    messages = [d.message for d in validate_project(project) if d.code == "PROFILE_TYPE"]
    for word in ("ULINT", "STRING", "structure", "array", "alias"):
        assert any(word in m for m in messages), word


def test_ranges_are_two_complement():
    assert RANGES["SINT"] == (-128, 127) and RANGES["INT"] == (-32768, 32767)
    assert RANGES["DINT"] == (-2147483648, 2147483647) and RANGES["LINT"] == (-9223372036854775808, 9223372036854775807)
    assert RANGES["USINT"] == (0, 255) and RANGES["LWORD"][1] == 18446744073709551615
    for name, (low, high) in RANGES.items():
        text = name in ("LINT", "ULINT", "LWORD")
        for value, good in ((low, True), (high, True), (low - 1, False), (high + 1, False)):
            assert (elementary_fault(str(value) if text else value, name) is None) is good, (name, value)
        assert elementary_fault(True, name) and elementary_fault(1.0, name)


def test_every_shipped_profile_is_valid():
    assert ("quantic-st-0.1", "0.1.0") in available_profiles()
    for key in available_profiles():
        assert validate_profile(load_profile(*key)) == []


@pytest.fixture
def diagram():
    return {"schema_version": "1.0.0", "project_id": "pump", "diagrams": [{
        "id": "g1", "name": "System", "kind": "system",
        "symbols": [{"id": "s1", "element_id": "c1", "symbol": "plc", "x": 0, "y": 0}, {"id": "s2", "element_id": "d1", "symbol": "button", "x": 9.5, "y": 0, "rotation": 90}],
        "connections": [{"id": "w1", "from": {"symbol_id": "s1", "port": "DI0"}, "to": {"symbol_id": "s2", "port": "1"}, "points": []}]}]}


def test_diagram_links(project, diagram):
    assert validate_diagram(diagram, project) == []
    diagram["diagrams"][0]["symbols"][1]["element_id"] = "gone"
    diagram["diagrams"][0]["connections"][0]["to"]["symbol_id"] = "s9"
    diagram["diagrams"][0]["kind"] = "program_unit"
    got = {(d.code, d.element_ref["element_id"], d.element_ref["field"]) for d in validate_diagram(diagram, project)}
    assert got == {("MISSING_LINK", "s2", "element_id"), ("MISSING_LINK", "w1", "to.symbol_id"), ("MISSING_LINK", "g1", "unit_id")}


def test_moving_a_symbol_does_not_touch_the_project(project, diagram):
    before = json.dumps(project)
    diagram["diagrams"][0]["symbols"][0]["x"] = 400
    assert validate_diagram(diagram, project) == [] and json.dumps(project) == before
