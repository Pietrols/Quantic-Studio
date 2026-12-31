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


def test_the_example_with_four_tasks_counts_all_pulses_until_the_slow_task_is_more_urgent():
    document = json.loads((PROJECT.parents[1] / "plc_tasks/automation.json").read_text(encoding="utf-8"))
    assert check_document(document) == []
    study = document["studies"][0]
    pulses = [e["time_ms"] for e in study["events"] if e["target_id"] == "t-pulse" and e["value"]]

    def look():
        result, trace, found = run_study(document["model"], study)
        return result, {s["name"]: s["changes"] for s in trace["signals"]}, [d.code for d in found]

    result, signals, found = look()
    assert result["status"] == "complete" and found == ["CHANGED_WHILE_INTERRUPTED"]
    # The fast task runs from 0, 10, 20 ... ms for 1 ms, so a pulse at 105 ms is read at 110 ms and counts at 111 ms.
    assert signals["PulseCount"] == [[0, 0], *([-(-t // 10) * 10 + 1, k] for k, t in enumerate(pulses, 1))] and len(pulses) == 16
    assert signals["CordLatched"] == [[0, False], [733.2, True]] and signals["BeltRun"] == [[0, False], [3, True], [753, False]]
    task = {t["name"]: t for t in result["tasks"]}
    # The run of 700 ms by hand: 40 ms and 24 statements of 0.02 ms, five runs of 1 ms of the fast task, one of 2 ms of the main task, one of 0.2 ms of the event task.
    assert (task["Slow"]["worst_response_ms"], task["Slow"]["worst_at_ms"]) == (47.68, 700)
    assert (task["Fast"]["runs"], task["Fast"]["skipped"], task["Cord"]["runs"]) == (100, 0, 1)

    next(t for t in document["model"]["controllers"][0]["resources"][0]["tasks"] if t["name"] == "Slow")["priority"] = 1
    result, signals, found = look()
    assert signals["PulseCount"][-1][1] == 9 and "RELEASE_SKIPPED" in found and found.count("EVENT_TOO_SHORT") == 7
