"""The level control example: what its two controllers must reach, worked out from the tank, and the same result through API, command line and replay (WP-5.41)."""
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_cli.main import main as qe
from qe_core.results import ResultStore
from qe_plc.run import check_document, run_study

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/automation/plc_control"
BASE = "/api/v1/projects/plant"


def look(identifier, *changes):
    document = json.loads((EXAMPLE / "automation.json").read_text(encoding="utf-8"))
    for unit, old, new in changes:
        body = next(u for u in document["model"]["program_units"] if u["id"] == unit)["body"]
        assert old in body["text"]
        body["text"] = body["text"].replace(old, new)
    assert check_document(document) == []
    result, trace, found = run_study(document["model"], next(s for s in document["studies"] if s["id"] == identifier))
    assert result["status"] == "complete" and found == []
    return {s["name"]: s["changes"] for s in trace["signals"]}


def at(changes, time):
    return next(value for t, value in reversed(changes) if t <= time)


def test_the_integral_finds_the_valve_position_that_the_tank_needs():
    seen = look("pressure")
    # The consumers take 4 l/s and the open valve gives 10 l/s times the pressure of 0.7.
    for valve, level in (("Valve_One", "Level_One"), ("Valve_Cascade", "Level_Cascade")):
        assert at(seen[valve], 9000) == pytest.approx(40, abs=1e-4) and at(seen[valve], 200000) == pytest.approx(4 / 7 * 100, abs=0.05) and at(seen[level], 200000) == pytest.approx(1, abs=5e-4)
    one, two = (1 - min(v for t, v in seen[name] if t > 1000) for name in ("Level_One", "Level_Cascade"))
    assert one > 0.02 and two < one / 8  # the inner loop sees the flow fall and does not wait for the level
    assert seen["DoseSP"][-1][1] == pytest.approx(0.02 * seen["Flow_Cascade"][-2][1], rel=1e-3)


def test_at_the_end_of_the_valve_the_integral_waits():
    with_it, without = look("setpoint"), look("setpoint", ("one-loop", "Ti := T#40s,", "Ti := T#40s, Tt := T#24h,"))
    top = [max(v for _, v in seen["Level_One"]) for seen in (with_it, without)]
    assert top[0] < 2.1 and top[1] > 2.5
    # For more than a minute the level can only rise with (10 - 4) l/s into 500 l for each metre.
    assert at(with_it["Level_One"], 260000) - at(with_it["Level_One"], 220000) == pytest.approx(40 * 6 / 500, abs=1e-3)


def test_the_outer_controller_has_to_know_that_the_inner_one_is_at_its_end():
    high = ("cascade", "High := 10.0", "High := 30.0")
    blind = ("cascade", "  Track := FlowPID.AtLow OR FlowPID.AtHigh, TrackOut := Flow,\n", "")
    told, not_told = (max(v for _, v in look("setpoint", *changes)["Level_Cascade"]) for changes in ((high,), (high, blind)))
    assert told < 2.1 and not_told > 2.25


def test_by_hand_and_without_a_measurement():
    seen = look("modes")
    for valve in ("Valve_One", "Valve_Cascade"):
        assert [v for t, v in seen[valve] if 120200 <= t <= 140000] == [60]
        assert abs(at(seen[valve], 140200) - 60) < 1  # no jump when automatic takes over
    held = [(t, v) for t, v in seen["Valve_One"] if 200200 < t <= 230000]
    assert held == [] and abs(at(seen["Valve_One"], 230200) - at(seen["Valve_One"], 229000)) < 0.5


def test_command_line_api_and_replay_agree(tmp_path):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    shutil.copytree(EXAMPLE, folder)
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    etag = client.put(f"{BASE}/documents/automation", json={"etag": "", "data": json.loads((EXAMPLE / "automation.json").read_text(encoding="utf-8"))}).json()["etag"]
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "pressure", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
    assert qe(["automation", "run", str(folder), "--study", "pressure", "--out", str(out)]) == 0
    here, there = ResultStore(root / "plant").get("automation.pressure", run_id, None), json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert here["result"] == there["result"] and here["envelope"]["input_hash"] == there["envelope"]["input_hash"]
    again = client.post(f"{BASE}/automation/studies/pressure/runs/{run_id}/replay").json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{again}/events").text and client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
