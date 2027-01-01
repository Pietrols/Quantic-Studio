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


def test_the_example_in_ladder_and_text_agrees_and_its_sump_keeps_its_times():
    document = json.loads((PROJECT.parents[1] / "plc_ladder/automation.json").read_text(encoding="utf-8"))
    assert check_document(document) == []
    both, sump = ({s["name"]: s["changes"] for s in run_study(document["model"], study)[1]["signals"]} for study in document["studies"])
    # Scans of 50 ms; an output counts from the end of its scan. Start is read at 300 and 2000 ms, Stop at 1500 ms. At 2000 ms the contactor stays open:
    # the timer has run 200 ms in the scan at 2200 ms, and the coil falls in the scan after.
    assert both["Coil_Ladder"] == both["Coil_Text"] == [[0, False], [350, True], [1550, False], [2050, True], [2300, False]]
    assert both["Fault_Ladder"] == both["Fault_Text"] == [[0, False], [2250, True], [3050, False]]
    assert sump["Pump"] == [[0, False], [1050, True], [8550, False], [10050, True]] and sump["Starts"] == [[0, 0], [1050, 1], [10050, 2]]
    # High from 2000 ms, two seconds later the flasher begins: 500 ms dark, then on. The pause is over in rung 2 and ends the light one scan later, after which
    # the light timer begins one more scan later: on for 550 ms, off for 550 ms. At 7000 ms the level falls.
    assert sump["Lamp"] == [[0, False], [4550, True], [5100, False], [5650, True], [6200, False], [6750, True], [7050, False]]


def test_the_example_with_limits_loses_pieces_or_stops_or_keeps_them_late():
    document = json.loads((PROJECT.parents[1] / "plc_limits/automation.json").read_text(encoding="utf-8"))
    assert check_document(document) == []
    short, long = document["studies"]

    def look(study):
        result, trace, found = run_study(document["model"], study)
        return result, {s["name"]: s["changes"] for s in trace["signals"]}, [d.code for d in found]

    # Pieces at 210, 218, 226 and 234 ms, 15 ms for each run. Without a queue the runs are 210 to 225 and 226 to 241.
    result, signals, found = look(short)
    assert signals["MetalCount"] == [[0, 0], [225, 1], [241, 2]] and result["limits"]["tasks"][1]["lost"] == 2 and result["limits"]["tasks"][0]["margin_ms"] == 0
    # With a queue the counting goes on from 210 to 270 ms. The main task started at 200 ms and its watchdog of 60 ms expires.
    result, signals, found = look(long)
    assert result["stopped"]["code"] == "WATCHDOG" and result["reached_ms"] == 260 and signals["MetalCount"][-1] == [255, 3] and found[-1] == "WATCHDOG"
    # More time for the watchdog: all pieces are counted, and the main task is late once: 210 to 270 ms are not its own, so it ends at 280 ms.
    document["model"]["controllers"][0]["resources"][0]["tasks"][0]["watchdog_ms"] = 100
    result, signals, found = look(long)
    main, metal = result["limits"]["tasks"]
    assert result["status"] == "complete" and signals["MetalCount"][-1] == [270, 4] and (metal["lost"], metal["most_queued"]) == (0, 2)
    assert (main["missed"], main["margin_ms"], main["longest_elapsed_ms"]) == (1, -30, 80) and "DEADLINE_MISSED" in found


def test_the_example_with_a_restart_keeps_its_totals_and_not_its_command():
    document = json.loads((PROJECT.parents[1] / "plc_restart/automation.json").read_text(encoding="utf-8"))
    assert check_document(document) == []

    def look(k):
        result, trace, found = run_study(document["model"], document["studies"][k])
        return result, {s["name"]: s["changes"] for s in trace["signals"]}, [d.code for d in found]

    # Closed from 200 to 1050 ms: the runs 300 to 1000 ms see it, 8 times 0.02. Closed again from 2050 ms: 2150 to 2950 ms, 9 times 0.02.
    result, signals, found = look(0)
    assert signals["PumpRunning"] == [[0, False], [200, True], [1050, False], [2050, True]] and found == [] and signals["PumpStarts"] == [[0, 0], [300, 1], [2150, 2]]
    assert [round(signals[n][-1][1], 6) for n in ("TotalWater", "WaterSinceStart")] == [0.34, 0.18] and round(next(v for t, v in reversed(signals["TotalWater"]) if t <= 1050), 6) == 0.16
    result, signals, found = look(1)
    assert [round(signals[n][-1][1], 6) for n in ("TotalWater", "WaterSinceStart")] == [0.18, 0.18] and signals["PumpStarts"][-1] == [2150, 1]
    # The command is kept too: the pump starts when the power is back.
    next(v for v in document["model"]["program_units"][0]["variables"] if v["name"] == "Run")["retain"] = True
    result, signals, found = look(0)
    assert signals["PumpRunning"][-1] == [1450, True] and result["restarts"][0]["motors"] == ["pump-motor"] and found == ["MOTOR_RESTARTS"]
