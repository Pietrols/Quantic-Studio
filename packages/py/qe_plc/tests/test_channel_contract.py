"""CC-25 in the engine: a project may hold channel parts, and nothing runs without them by mistake."""
import json
from pathlib import Path

from qe_core.automation import validate_project
from qe_plc import run as R

EXAMPLE = Path(__file__).parents[4] / "examples/automation/plc_basics/automation.json"
def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def refused(document):
    return [(d.code, d.element_ref["element_type"], d.element_ref["element_id"]) for d in R.check_model(document["model"])]


def test_a_channel_part_is_not_ignored_in_silence():
    document = example()
    model = document["model"]
    model["schema_version"] = "1.1.0"
    model["controllers"][0]["resources"][0]["tags"].append({"id": "level", "name": "Level", "type": "REAL"})
    model["controllers"][0]["io_modules"].append({"id": "card", "name": "Card", "channels": [
        {"id": "card-0", "name": "AI0", "direction": "input", "signal": "analog", "tag_id": "level", "filter_ms": 100}]})
    assert [d for d in validate_project(model) if d.severity == "error"] == []
    assert ("CHANNEL_PART", "channels", "card-0") in refused(document)
