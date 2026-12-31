"""The example project of the PLC workspace checks and runs, and its two tank programs work together (WP-5.08)."""
import json
from pathlib import Path

from qe_plc.run import check_document, run_study

PROJECT = Path(__file__).resolve().parents[3] / "examples/automation/plc_basics/automation.json"


def test_the_example_project_runs_without_a_message():
    document = json.loads(PROJECT.read_text(encoding="utf-8"))
    assert check_document(document) == []
    changes = {}
    for study in document["studies"]:
        result, trace, found = run_study(document["model"], study)
        assert result["status"] == "complete" and not found
        changes[study["id"]] = {s["name"]: s["changes"] for s in trace["signals"]}
    together = changes["tank-horn"]
    # The horn starts in the scan in which the other program raises the alarm, and stops with the acknowledgement at 2700 ms.
    alarm = next(t for t, value in together["LevelLow"] if value)
    assert together["HornOn"] == [[0, False], [alarm, True], [2800, False]] and alarm == 2200
    # The tank program behaves as it does alone.
    assert together["PumpRun"] == changes["tank-level"]["Pump"] and together["LevelLow"] == changes["tank-level"]["LowAlarm"]
