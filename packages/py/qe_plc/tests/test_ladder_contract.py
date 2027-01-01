"""CC-25 in the engine: a project may hold rungs and channel parts, and nothing runs them by mistake."""
import copy
import json
from pathlib import Path

from qe_core.automation import validate_project
from qe_plc import run as R

EXAMPLE = Path(__file__).parents[4] / "examples/automation/plc_basics/automation.json"
RUNGS = {"language": "ld", "rungs": [{"id": "rung-1", "condition": {"id": "rung-1-a", "contact": "open", "operand": "A"},
                                      "outputs": [{"id": "rung-1-b", "coil": "normal", "operand": "B"}]}]}
LADDER = {"id": "ladder", "name": "Ladder", "kind": "program", "body": RUNGS, "variables": [
    {"id": "ladder-a", "name": "A", "section": "internal", "type": "BOOL"}, {"id": "ladder-b", "name": "B", "section": "internal", "type": "BOOL"}]}


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def refused(document):
    return [(d.code, d.element_ref["element_type"], d.element_ref["element_id"]) for d in R.check_model(document["model"])]


def test_a_stored_ladder_program_is_valid_and_is_not_run():
    document = example()
    document["model"]["schema_version"] = "1.1.0"
    document["model"]["program_units"].append(copy.deepcopy(LADDER))
    assert [d for d in validate_project(document["model"]) if d.severity == "error"] == []
    assert ("LANGUAGE", "program_units", "ladder") in refused(document)


def test_a_channel_part_is_not_ignored_in_silence():
    document = example()
    model = document["model"]
    model["schema_version"] = "1.1.0"
    model["controllers"][0]["resources"][0]["tags"].append({"id": "level", "name": "Level", "type": "REAL"})
    model["controllers"][0]["io_modules"].append({"id": "card", "name": "Card", "channels": [
        {"id": "card-0", "name": "AI0", "direction": "input", "signal": "analog", "tag_id": "level", "filter_ms": 100}]})
    assert [d for d in validate_project(model) if d.severity == "error"] == []
    assert ("CHANNEL_PART", "channels", "card-0") in refused(document)
