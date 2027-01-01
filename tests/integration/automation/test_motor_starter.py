"""Milestone M5.1: one motor starter in ladder and in Structured Text, proven against sequences that were worked out by hand (WP-5.10)."""
import copy
import json
import random
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_cli.main import main as qe
from qe_plc.ir import Machine
from qe_plc.run import check_document, run_study
from qe_plc.st import build_project
from qe_report.plc.commissioning import compare

FOLDER = Path(__file__).resolve().parents[3] / "examples/automation/plc_motor"
NAMES = ("Overload", "Contactor", "Coil", "Running", "Fault")


def example():
    return json.loads((FOLDER / "automation.json").read_text(encoding="utf-8"))


def signals(trace):
    return {s["name"]: s["changes"] for s in trace["signals"]}


@pytest.mark.parametrize("name,end", [("commissioning", 5000), ("power-failures", 6000)])
def test_both_programs_meet_the_sequence_that_was_written_first(name, end):
    document = example()
    assert check_document(document) == []
    result, trace, found = run_study(document["model"], next(s for s in document["studies"] if s["id"] == name))
    expected = (FOLDER / f"{name}.expected.csv").read_text(encoding="utf-8")
    assert found == [] and result["status"] == "complete" and result["reached_ms"] == end and compare(trace, expected, end) == []
    seen = signals(trace)
    assert all(seen[f"{n}_Ladder"] == seen[f"{n}_Text"] for n in NAMES)
    # One wrong value anywhere in the sequence is found.
    lines = expected.splitlines()
    for row in range(3, len(lines)):
        for old, new in (("TRUE", "FALSE"), ("FALSE", "TRUE")):
            if old in lines[row]:
                assert compare(trace, "\n".join([*lines[:row], lines[row].replace(old, new, 1), *lines[row + 1:]]), end), lines[row]


def test_the_sequences_find_the_mistakes_for_which_they_were_written():
    """The coil is wrong at these times when a start needs no new press, and when a trip is forgotten without power."""
    def coil(change):
        document = example()
        change(document["model"]["program_units"][0])
        found = {}
        for study in document["studies"]:
            _, trace, _ = run_study(document["model"], study)
            lines = compare(trace, (FOLDER / f"{study['id']}.expected.csv").read_text(encoding="utf-8"), study["duration_ms"])
            found[study["id"]] = next((line for line in lines if line.startswith("Coil_Ladder")), None)
            assert not any("Text" in line for line in lines)
        return list(found.values())
    wrong = "Coil_Ladder at {} ms: expected FALSE, found TRUE".format
    assert coil(lambda unit: unit["body"]["rungs"][3]["condition"]["series"][0]["parallel"][0]["series"].pop()) == [wrong(1800), wrong(2950)]
    assert coil(lambda unit: next(v for v in unit["variables"] if v["name"] == "Tripped").pop("retain")) == [None, wrong(4750)]


def test_random_presses_give_equal_signals_and_never_a_motor_that_should_stand():
    document, rng = example(), random.Random(510)
    model, study, running = document["model"], document["studies"][0], 0
    for _ in range(20):
        study["duration_ms"], events = 30_000, []
        for target, port, share in (("tag-startbutton", None, 0.3), ("tag-stopbutton-ok", None, 0.85), ("tag-resetbutton", None, 0.3), ("starter", "overload_event", 0.04), ("starter", "overload_reset", 0.3)):
            for at in range(0, 30_000, 150):
                value = rng.random() < share
                events += [{"time_ms": at, "target_id": target, "value": value}] if port is None else [{"time_ms": at, "target_id": f"{target}-{x}", "port": port, "value": value} for x in ("ladder", "text")]
        study["events"] = sorted(events, key=lambda e: e["time_ms"])
        _, trace, _ = run_study(model, study)
        seen = signals(trace)
        assert all(seen[f"{n}_Ladder"] == seen[f"{n}_Text"] for n in NAMES)
        for scan in trace["scans"]:
            part = scan["programs"][0]
            before, after = part["inputs"], part["outputs"]
            assert not after["Coil"] or before["StopOk"] and before["OverloadOk"] and not after["Fault"]
            running += after["Coil"]
    assert running > 300


@pytest.mark.parametrize("instance", ["run-ladder", "run-text"])
def test_a_contactor_that_does_not_answer_trips_and_a_new_press_is_needed(instance):
    # The process of the example always answers, so here the inputs are given scan by scan: 100 ms, no feedback at all.
    machine = Machine(build_project(example()["model"], instance).value, 100)

    def scan(start=False, reset=False, feedback=False):
        return tuple(int(v) for v in machine.scan({"Start": start, "StopOk": True, "Reset": reset, "OverloadOk": True, "Feedback": feedback})["outputs"].values())
    # Coil, Running, Fault. Start in the second scan. The timer starts in the third (200 ms) and has run 300 ms in the sixth (500 ms).
    assert [scan(), scan(start=True), scan(start=True), scan(), scan(), scan()] == [(0, 0, 0), (1, 0, 0), (1, 0, 0), (1, 0, 0), (1, 0, 0), (0, 0, 1)]
    assert [scan(start=True), scan(start=True, reset=True), scan(start=True), scan(), scan(start=True), scan(feedback=True), scan(feedback=True)] == [
        (0, 0, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 0)]


def test_a_start_button_that_is_stuck_when_the_power_comes_does_not_start_the_motor():
    model = example()["model"]
    model["controllers"][0]["resources"][0]["tags"][0]["initial"] = True
    study = {**example()["studies"][0], "events": []}
    _, trace, _ = run_study(model, study)
    assert signals(trace)["Coil_Ladder"] == signals(trace)["Coil_Text"] == [[0, False]]


def test_the_trace_is_the_same_everywhere_and_the_command_line_judges_it(tmp_path, capsys):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    client, base = TestClient(create_app(root), base_url="http://127.0.0.1"), "/api/v1/projects/plant"
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data = example()
    etag = client.put(f"{base}/documents/automation", json={"etag": "", "data": data}).json()["etag"]
    run_id = client.post(f"{base}/automation/runs", json={"study_id": "commissioning", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{base}/runs/{run_id}/events").text
    answer = client.get(f"{base}/automation/studies/commissioning/runs/{run_id}/export?format=trace")
    assert answer.headers["content-type"].startswith("text/csv") and 'filename="plant-commissioning-' in answer.headers["content-disposition"] and answer.headers["content-disposition"].endswith('.trace.csv"')
    shutil.copytree(FOLDER, folder)
    shutil.copy(root / "plant/automation.json", folder)

    def run(*more):
        code = qe(["automation", "run", str(folder), "--study", "commissioning", "--out", str(out), *more])
        printed = capsys.readouterr()
        return code, printed.out + printed.err
    good = folder / "commissioning.expected.csv"
    assert run("--expect", str(good)) == (0, f"commissioning: 50 of 50 scans. Wrote {out / 'results.json'} and {out / 'report.md'}\nExpected sequence: every value agrees\n")
    table = (out / "commissioning.csv").read_text(encoding="utf-8")
    assert table == answer.text and run("--expect", str(out / "commissioning.csv"))[0] == 0  # a run agrees with its own trace
    bad = folder / "wrong.csv"
    bad.write_text(good.read_text(encoding="utf-8").replace("2700,FALSE", "2700,TRUE"), encoding="utf-8")
    code, text = run("--expect", str(bad))
    assert code == 3 and "1 difference\n  Coil_Ladder at 2700 ms: expected TRUE, found FALSE" in text
    bad.write_text("time_ms,Coil_Ladder\n0\n", encoding="utf-8")
    assert run("--expect", str(bad)) == (2, "ERROR EXPECTED_TABLE: Line 2 has 1 cells, the first line has 2\n")
    assert run("--expect", str(folder / "nobody.csv"))[0] == 2
    bad.write_bytes(b"\xff\xfe\x00")
    assert run("--expect", str(bad))[0] == 2
    broken = copy.deepcopy(data)
    broken["model"]["program_units"][1]["body"]["text"] += "Answer(IN := 1 / (Answer.ET - Answer.ET) > 0);"
    (folder / "automation.json").write_text(json.dumps(broken), encoding="utf-8")
    assert run("--expect", str(good))[0] in (1, 2)  # a program that stops or does not build is never a passed sequence
