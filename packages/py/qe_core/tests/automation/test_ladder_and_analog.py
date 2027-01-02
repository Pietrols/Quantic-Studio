"""CC-25: ladder programs and analog channels. The two examples are those of the proposal."""
import copy

import pytest
from qe_core.automation import fingerprint, to_plc_model, validate_project
from qe_core.automation import project as module
from qe_core.automation.ladder import depth, elements


def found(doc):
    return [(d.code, d.element_ref["element_type"], d.element_ref["element_id"], d.element_ref["field"]) for d in validate_project(doc)]


def contact(identifier, operand="Start", kind="open"):
    return {"id": identifier, "contact": kind, "operand": operand}


def ladder():
    return {"language": "ld", "rungs": [
        {"id": "r-1", "comment": "Start, and hold until stop",
         "condition": {"series": [{"parallel": [contact("e1"), contact("e2", "Coil")]}, contact("e3", "Stop", "closed"), contact("e4", "OverloadOk")]},
         "outputs": [{"id": "e5", "coil": "normal", "operand": "Coil"}]},
        {"id": "r-2",
         "condition": {"series": [contact("e6", "Coil"), {"id": "e7", "block": "FbTimer", "power_in": "IN", "power_out": "Q", "arguments": {"PT": "T#200ms"}}]},
         "outputs": [{"id": "e8", "coil": "set", "operand": "Fault"}, {"id": "e9", "calculate": "Total", "value": "Total + 1"}]},
        {"id": "r-3", "condition": {"id": "e10", "compare": ">=", "left": "Height", "right": "4.5"}, "outputs": [{"id": "e11", "coil": "reset", "operand": "Coil"}]},
        {"id": "r-4", "condition": {"series": []}, "outputs": [{"id": "e12", "coil": "negated", "operand": "Lamp"}]}]}


ANALOG = {"scaling": {"raw_low": 0, "raw_high": 27648, "low": 0.0, "high": 5.0, "unit": "m"},
          "limits": {"under": -500, "over": 28000, "answer": "last"}, "filter_ms": 500, "deadband": 0.01, "stale_after_ms": 2000,
          "quality_tag_id": "tag-ok"}


@pytest.fixture
def new(project):
    """The project of CC-22 with a ladder program beside it and a complete analog input."""
    project["schema_version"] = "1.1.0"
    project["program_units"].append({"id": "p-ladder", "name": "Ladder", "kind": "program", "variables": [], "body": ladder()})
    resource, channels = project["controllers"][0]["resources"][0], project["controllers"][0]["io_modules"][0]["channels"]
    resource["tags"].append({"id": "tag-ok", "name": "LevelGood", "type": "BOOL"})
    resource["tags"].append({"id": "tag-out", "name": "Speed", "type": "REAL", "unit": "Hz"})
    channels[1].update(copy.deepcopy(ANALOG))
    channels.append({"id": "ch4", "name": "AO0", "direction": "output", "signal": "analog", "tag_id": "tag-out",
                     "scaling": {"raw_low": 27648, "raw_high": 0, "low": 0, "high": 50, "unit": "Hz"}})
    return project


def rung(doc, number=0):
    return doc["program_units"][1]["body"]["rungs"][number]


def analog(doc):
    return doc["controllers"][0]["io_modules"][0]["channels"][1]


def tags(doc):
    return doc["controllers"][0]["resources"][0]["tags"]


def test_the_examples_are_valid_and_unchanged(new):
    before = copy.deepcopy(new)
    assert validate_project(new) == [] and new == before


def test_elements_come_in_the_order_of_execution(new):
    assert [[e["id"] for e in elements(row)] for row in ladder()["rungs"]] == [["e1", "e2", "e3", "e4", "e5"], ["e6", "e7", "e8", "e9"], ["e10", "e11"], ["e12"]]
    assert [depth(row["condition"]) for row in ladder()["rungs"]] == [2, 1, 0, 1]


def test_a_new_part_needs_the_new_version(new, project):
    new["schema_version"] = "1.0.0"
    assert found(new) == [("SCHEMA_VERSION", "program_units", "p-ladder", "body")]
    new["program_units"].pop()
    assert found(new) == [("SCHEMA_VERSION", "channels", "ch2", "scaling")]
    for part in ANALOG:
        del analog(new)[part]
    assert found(new) == [("SCHEMA_VERSION", "channels", "ch4", "scaling")]


def test_an_old_project_is_as_before(project):
    """Valid, and with the identity that the version before this change gave it (commit 28e72ce)."""
    assert validate_project(project) == [] and fingerprint(project) == "814fdc2b551ef96c76e722c59732412be01b71ae7da1ea12be35cdc487f945f9"


def test_neither_part_goes_back_to_the_old_model(new):
    result = to_plc_model(new)
    assert [(d.code, d.element_ref["element_id"]) for d in result.diagnostics] == [("NOT_REPRESENTABLE", "p-ladder")]
    new["program_units"].pop()
    result = to_plc_model(new)
    assert result.value is None and [(d.code, d.element_ref["element_id"], d.element_ref["field"]) for d in result.diagnostics] == [("NOT_REPRESENTABLE", "ch2", "scaling")]


def test_a_reader_of_the_old_version_refuses_the_new_one(new, monkeypatch):
    monkeypatch.setitem(module.VERSIONS, "project", ("1.0.0",))
    assert found(new) == [("SCHEMA_VERSION", "project", "pump", "schema_version")]


def deep(levels):
    node = contact("deep")
    for _ in range(levels):
        node = {"series": [node]}
    return node


CASES = [
    # the form of a rung
    (lambda p: rung(p).update(outputs=[]), ("SCHEMA_INVALID", "rungs", "r-1", "outputs")),
    (lambda p: rung(p).pop("condition"), ("SCHEMA_INVALID", "rungs", "r-1", "condition")),
    (lambda p: rung(p)["condition"]["series"][1].update(contact="maybe"), ("SCHEMA_INVALID", "elements", "e3", "contact")),
    (lambda p: rung(p)["condition"]["series"][0]["parallel"][1].update(operand=""), ("SCHEMA_INVALID", "elements", "e2", "operand")),
    (lambda p: rung(p)["condition"]["series"][0]["parallel"].pop(), ("SCHEMA_INVALID", "rungs", "r-1", "condition.series.0.parallel")),
    (lambda p: rung(p)["outputs"][0].update(coil="toggle"), ("SCHEMA_INVALID", "elements", "e5", "coil")),
    (lambda p: rung(p, 1)["condition"]["series"][1]["arguments"].update({"1x": "TRUE"}), ("SCHEMA_INVALID", "elements", "e7", "arguments")),
    (lambda p: rung(p, 2)["condition"].update(compare="=="), ("SCHEMA_INVALID", "elements", "e10", "compare")),
    (lambda p: p["program_units"][1]["body"].update(text="x := 1;"), ("SCHEMA_INVALID", "program_units", "p-ladder", "body")),
    (lambda p: p["program_units"][1]["body"].update(language="fbd"), ("SCHEMA_INVALID", "program_units", "p-ladder", "body.language")),
    # identities, in every depth
    (lambda p: rung(p)["condition"]["series"][0]["parallel"][1].update(id="e1"), ("DUPLICATE_ID", "elements", "e1", "id")),
    (lambda p: rung(p, 1)["outputs"][0].update(id="tag-run"), ("DUPLICATE_ID", "elements", "tag-run", "id")),
    (lambda p: rung(p, 1).update(id="r-1"), ("DUPLICATE_ID", "rungs", "r-1", "id")),
    # sizes: 200 elements and 16 groups are allowed
    (lambda p: rung(p, 3).update(condition={"series": [contact(f"x{i}") for i in range(200)]}), ("RUNG_LIMIT", "rungs", "r-4", "condition")),
    (lambda p: rung(p, 3).update(condition={"series": [{"series": []} for _ in range(200)]}), ("RUNG_LIMIT", "rungs", "r-4", "condition")),
    (lambda p: rung(p, 3).update(condition=deep(17)), ("RUNG_LIMIT", "rungs", "r-4", "condition")),
    (lambda p: p["program_units"][1]["body"].update(rungs=[{**rung(p, 3), "id": f"n{i}"} for i in range(2001)]),
     ("SCHEMA_INVALID", "program_units", "p-ladder", "body.rungs")),
    # the channel
    (lambda p: analog(p)["scaling"].update(raw_low=27648), ("CHANNEL_RANGE", "channels", "ch2", "scaling.raw_high")),
    (lambda p: analog(p)["scaling"].update(high=0), ("CHANNEL_RANGE", "channels", "ch2", "scaling.high")),
    (lambda p: analog(p)["scaling"].update(high=1e60), ("CHANNEL_RANGE", "channels", "ch2", "scaling.high")),
    (lambda p: analog(p)["scaling"].pop("raw_low"), ("SCHEMA_INVALID", "channels", "ch2", "scaling.raw_low")),
    (lambda p: analog(p)["scaling"].update(unit="furlongish"), ("UNKNOWN_UNIT", "channels", "ch2", "scaling.unit")),
    (lambda p: analog(p)["scaling"].update(unit="mm"), ("CHANNEL_UNIT", "channels", "ch2", "scaling.unit")),
    (lambda p: analog(p)["scaling"].pop("unit"), ("CHANNEL_UNIT", "channels", "ch2", "scaling.unit")),
    (lambda p: tags(p)[2].update(type="INT"), ("CHANNEL_TYPE", "channels", "ch2", "scaling")),
    (lambda p: tags(p)[2].update(type="INT"), ("CHANNEL_TYPE", "channels", "ch2", "filter_ms")),
    (lambda p: tags(p)[2].update(type="WORD"), ("CHANNEL_TYPE", "channels", "ch2", "deadband")),
    (lambda p: analog(p).update(limits={"answer": "last"}), ("CHANNEL_RANGE", "channels", "ch2", "limits")),
    (lambda p: analog(p)["limits"].update(over=-500), ("CHANNEL_RANGE", "channels", "ch2", "limits.over")),
    (lambda p: analog(p)["limits"].update(answer="value"), ("CHANNEL_RANGE", "channels", "ch2", "limits.value")),
    (lambda p: analog(p)["limits"].update(value=1), ("CHANNEL_RANGE", "channels", "ch2", "limits.value")),
    (lambda p: analog(p)["limits"].update(answer="value", value=1e60), ("CHANNEL_RANGE", "channels", "ch2", "limits.value")),
    (lambda p: analog(p)["limits"].update(answer="low") or analog(p).pop("scaling"), ("CHANNEL_RANGE", "channels", "ch2", "limits.answer")),
    (lambda p: analog(p).update(filter_ms=0), ("SCHEMA_INVALID", "channels", "ch2", "filter_ms")),
    (lambda p: analog(p).update(deadband=0), ("SCHEMA_INVALID", "channels", "ch2", "deadband")),
    (lambda p: analog(p).update(stale_after_ms=1.5), ("SCHEMA_INVALID", "channels", "ch2", "stale_after_ms")),
    (lambda p: analog(p).update(quality_tag_id="gone"), ("MISSING_LINK", "channels", "ch2", "quality_tag_id")),
    (lambda p: analog(p).update(quality_tag_id="tag-out"), ("CHANNEL_TYPE", "channels", "ch2", "quality_tag_id")),
    (lambda p: analog(p).update(quality_tag_id="tag-start"), ("DUPLICATE_LINK", "channels", "ch2", "quality_tag_id")),
    (lambda p: analog(p).update(direction="output"), ("CHANNEL_PART", "channels", "ch2", "filter_ms")),
    (lambda p: p["controllers"][0]["io_modules"][0]["channels"][0].update(filter_ms=5), ("CHANNEL_PART", "channels", "ch1", "filter_ms")),
]


@pytest.mark.parametrize("change,expected", CASES, ids=[f"{i}-{c[1][0]}-{c[1][3]}" for i, c in enumerate(CASES)])
def test_refusals_name_the_element_and_the_field(new, change, expected):
    change(new)
    assert expected in found(new)


def test_the_largest_rung_is_allowed(new):
    rung(new, 3)["condition"] = {"series": [contact(f"x{i}") for i in range(199)]}
    rung(new, 2)["condition"] = deep(16)
    assert validate_project(new) == []


def test_two_channels_cannot_share_a_quality_tag(new):
    channel = {**copy.deepcopy(analog(new)), "id": "ch9", "tag_id": None}
    new["controllers"][0]["io_modules"][0]["channels"].append(channel)
    assert found(new) == [("DUPLICATE_LINK", "channels", "ch9", "quality_tag_id")]


def test_a_ladder_program_in_a_task_is_refused_by_its_profile(new):
    """A profile whose statements rungs are not compiled to does not run them."""
    instance = new["controllers"][0]["resources"][0]["program_instances"][0]
    instance.update(unit_id="p-ladder", connections=[])
    assert found(new) == [("PROFILE_LANGUAGE", "program_instances", "i1", "unit_id")]
    new["controllers"][0]["profile"]["profile_id"] = "quantic-st-1.0"
    assert "PROFILE_LANGUAGE" not in {code for code, *_ in found(new)}


def test_every_single_change_gives_an_answer(new):
    """No change of one node makes the validator raise."""
    def walk(node, path=()):
        for key in list(node) if isinstance(node, dict) else range(len(node)):
            yield (*path, key)
            if isinstance(node[key], (dict, list)):
                yield from walk(node[key], (*path, key))
    paths = [p for p in walk(new) if p[:2] == ("program_units", 1) or "io_modules" in p]
    assert len(paths) > 90
    for path in paths:
        for value in (None, "zz", -1, [], {}, True, 1e400):
            doc = copy.deepcopy(new)
            node = doc
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = value
            for item in validate_project(doc):
                assert item.code and item.element_ref["field"]
