"""The same study through the API and through the command line gives the same result and the same input hash (WP-5.03)."""
import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_cli.main import main as qe
from qe_core.automation import migrate_plc_model
from qe_core.results import ResultStore

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/automation/plc_basics/automation.json"
LEGACY = Path(__file__).resolve().parents[3] / "examples/plc/motor_starter/starter.json"
BASE = "/api/v1/projects/plant"


def event(time_ms, target, value, **more):
    return {"time_ms": time_ms, "target_id": target, "value": value, **more}


def test_command_line_and_api_give_the_same_result_and_hash(tmp_path, capsys):
    events = [event(0, "tag:Permissive", True), event(50, "tag:Start", True), event(200, "tag:Start", False), event(250, "process:motor-1", True, port="overload_event")]
    study = {"id": "start", "name": "Start and trip", "kind": "scan", "instance_id": "instance:MotorStarter", "duration_ms": 3000, "detail_from_ms": 0, "events": events}
    data = {"schema_version": "1.0.0", "model": migrate_plc_model(json.loads(LEGACY.read_text(encoding="utf-8"))).value, "studies": [study]}
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    folder.mkdir()
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    etag = client.put(f"{BASE}/documents/automation", json={"etag": "", "data": data}).json()["etag"]
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "start", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text

    shutil.copy(root / "plant/automation.json", folder)
    assert qe(["automation", "run", str(folder), "--study", "start", "--out", str(out), "--report-format", "pdf"]) == 0
    here = ResultStore(root / "plant").get("automation.start", run_id, None)
    there = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert here["result"]["scans"] == 30 and there["result"] == here["result"]
    assert there["envelope"]["input_hash"] == here["envelope"]["input_hash"]
    trace = json.loads((out / "trace.json").read_text(encoding="utf-8"))
    assert trace == {k: here["trace"][k] for k in ("signals", "scans")} and (out / "report.pdf").read_bytes()[:5] == b"%PDF-"

    assert qe(["automation", "check", str(folder)]) == 0 and "0 errors" in capsys.readouterr().out
    assert qe(["automation", "run", str(folder), "--out", str(out)]) == 2
    study["kind"] = "steady"
    (folder / "automation.json").write_text(json.dumps(data), encoding="utf-8")
    assert qe(["automation", "run", str(folder), "--study", "start", "--out", str(out)]) == 2 and "UNKNOWN_COMMAND" in capsys.readouterr().err


def test_a_task_gives_the_same_result_through_command_line_and_api(tmp_path):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    folder.mkdir()
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    etag = client.put(f"{BASE}/documents/automation", json={"etag": "", "data": data}).json()["etag"]
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "tank-horn", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
    shutil.copy(root / "plant/automation.json", folder)
    assert qe(["automation", "run", str(folder), "--study", "tank-horn", "--out", str(out), "--report-format", "pdf"]) == 0
    here = ResultStore(root / "plant").get("automation.tank-horn", run_id, None)
    there = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert there["result"] == here["result"] and here["result"]["kind"] == "controller" and here["result"]["scans"] == 72
    assert there["envelope"]["input_hash"] == here["envelope"]["input_hash"]
    assert json.loads((out / "trace.json").read_text(encoding="utf-8")) == {k: here["trace"][k] for k in ("signals", "scans")}
