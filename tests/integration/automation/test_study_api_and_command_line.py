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


def test_all_tasks_of_a_cpu_through_the_api_and_the_command_line(tmp_path, capsys):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    folder.mkdir()
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data = json.loads((EXAMPLE.parents[1] / "plc_tasks/automation.json").read_text(encoding="utf-8"))
    resource, etag = data["model"]["controllers"][0]["resources"][0], ""

    def run(study="with-times"):
        nonlocal etag
        etag = client.put(f"{BASE}/documents/automation", json={"etag": etag, "data": data}).json()["etag"]
        run_id = client.post(f"{BASE}/automation/runs", json={"study_id": study, "etag": etag}).json()["run_id"]
        assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
        path = f"{BASE}/automation/studies/{study}/runs/{run_id}"
        report = client.get(f"{path}/export?format=markdown")
        assert report.status_code == 200, report.text
        return ResultStore(root / "plant").get(f"automation.{study}", run_id, None), report.text, path

    here, report, path = run()
    shutil.copy(root / "plant/automation.json", folder)
    assert qe(["automation", "run", str(folder), "--study", "with-times", "--out", str(out), "--report-format", "pdf"]) == 0
    assert "131 task runs" in capsys.readouterr().out and (out / "report.pdf").read_bytes()[:5] == b"%PDF-"
    there = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert there["result"] == here["result"] and here["result"]["kind"] == "resource" and here["result"]["scans"] == 131
    assert there["envelope"]["input_hash"] == here["envelope"]["input_hash"]
    assert json.loads((out / "trace.json").read_text(encoding="utf-8")) == {k: here["trace"][k] for k in ("signals", "scans")}
    again = client.post(f"{path}/replay").json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{again}/events").text
    assert client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
    # Limits change nothing in the run. The slow task keeps its period as deadline and the envelope says that all were kept, on both ways.
    data["studies"].append({**data["studies"][0], "id": "watched", "limits": [{"task_id": "task-slow", "budget_us": 40480}]})
    watched, text, _ = run("watched")
    shutil.copy(root / "plant/automation.json", folder)
    assert qe(["automation", "run", str(folder), "--study", "watched", "--out", str(out)]) == 0 and "limits kept" in capsys.readouterr().out
    there = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert there["envelope"]["limit_assessment"] == watched["envelope"]["limit_assessment"] == "passed" and there["result"] == watched["result"]
    assert {k: v for k, v in watched["result"].items() if k not in ("limits", "study_id")} == {k: v for k, v in here["result"].items() if k != "study_id"} and "All limits were kept" in text and "## Limits" not in report
    assert client.get(f"{path}/scans?first=6&count=1").json()["scans"][0]["task"] == "task-slow"
    assert "ms,signal" in (table := client.get(f"{path}/export?format=csv").text) or "733.2,CordLatched,output,BOOL,TRUE" in table
    for part in ("All tasks of CPU CPU on controller Belt scale PLC", "| Slow | every 100 ms | 10 | MassFlow\\_1 |", "| Cord | when PullCord becomes TRUE | 1 |", "= 54.5 %", "The first 100 of 131 runs", "assumptions of this study"):
        assert part.replace("\\_", "_") in report.replace("\\_", "_"), part
    refused = client.post(f"{BASE}/automation/debug", json={"data": data, "study_id": "with-times", "command": "start"})
    assert "walks through one task" in refused.text

    # A division by zero in the slow task stops the controller; the report names the task and no other time than its start.
    flow = next(u for u in data["model"]["program_units"] if u["name"] == "MassFlow")
    text, flow["body"]["text"] = flow["body"]["text"], flow["body"]["text"] + "Last := 100 / (Count - 3);\n"
    here, report, _ = run()
    assert here["result"]["status"] == "stopped" and here["result"]["stopped"]["task"] == "task-slow" and not here["envelope"]["valid_result"]
    assert "Task Slow, started at" in report and "stopped by a fault" in report

    # Two event tasks that start each other at one moment never end. The CPU stops there, and the report says so.
    flow["body"]["text"] = text
    ports = {n: {"id": f"v-{n}", "name": n[-1].upper(), "section": "output", "type": "BOOL"} for n in ("a-x", "a-y", "b-x", "b-y")}
    data["model"]["program_units"] += [{"id": f"flip-{k}", "name": f"Flip_{k}", "kind": "program", "variables": [ports[f"{k}-x"], ports[f"{k}-y"]], "body": {"language": "st", "text": body}}
                                       for k, body in (("a", "X := FALSE; Y := TRUE;"), ("b", "Y := FALSE; X := TRUE;"))]
    resource["tags"] += [{"id": f"t-{n}", "name": f"Loop_{n}", "type": "BOOL"} for n in "xy"]
    resource["tasks"] += [{"id": f"task-{k}", "name": f"Loop_{k}", "kind": "event", "trigger_tag_id": f"t-{n}", "priority": 3} for k, n in ("ax", "by")]
    resource["program_instances"] += [{"id": f"run-{k}", "name": f"Flip_{k}_1", "unit_id": f"flip-{k}", "task_id": f"task-{k}", "connections": [{"variable_id": f"v-{k}-{n}", "tag_id": f"t-{n}"} for n in "xy"]} for k in "ab"]
    data["studies"][1]["events"].append(event(990, "t-x", True))
    here, report, _ = run("without-times")
    assert here["result"]["stopped"]["code"] == "EVENT_LOOP" and here["result"]["reached_ms"] == 990 and not here["envelope"]["valid_result"]
    assert "stopped, the schedule could not go on" in report and "stopped the controller at 990 ms" in report


def test_restarts_and_kept_values_through_the_api_and_the_command_line(tmp_path, capsys):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    folder.mkdir()
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data, etag = json.loads((EXAMPLE.parents[1] / "plc_restart/automation.json").read_text(encoding="utf-8")), ""

    def run(study):
        nonlocal etag
        etag = client.put(f"{BASE}/documents/automation", json={"etag": etag, "data": data}).json()["etag"]
        run_id = client.post(f"{BASE}/automation/runs", json={"study_id": study, "etag": etag}).json()["run_id"]
        assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
        path = f"{BASE}/automation/studies/{study}/runs/{run_id}"
        again = client.post(f"{path}/replay").json()["run_id"]
        assert '"finished"' in client.get(f"{BASE}/runs/{again}/events").text and client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
        shutil.copy(root / "plant/automation.json", folder)
        assert qe(["automation", "run", str(folder), "--study", study, "--out", str(out)]) == 0
        here, there = ResultStore(root / "plant").get(f"automation.{study}", run_id, None), json.loads((out / "results.json").read_text(encoding="utf-8"))
        assert there["result"] == here["result"] and there["envelope"]["input_hash"] == here["envelope"]["input_hash"]
        return here["result"], client.get(f"{path}/export?format=markdown").text

    first, report = run("warm")
    assert "| 1050 | 1450 | warm | running | 0 | 4 | none |" in report and "PumpControl_1.Total" in report.replace("\\_", "_")
    # The kept values of this run are the start of another study in the same document.
    data["studies"].append({**{k: v for k, v in data["studies"][0].items() if k != "restarts"}, "id": "next", "events": [], "memory": first["memory"]})
    second, report = run("next")
    assert {s["name"]: s["last"] for s in second["signals"]}["PumpStarts"] == 2 and second["memory"]["source"].endswith("until 3000 ms")
    # A damaged document of kept values is refused when it is saved.
    data["studies"][-1]["memory"] = {**first["memory"], "memory_version": "9.0.0"}
    refused = client.put(f"{BASE}/documents/automation", json={"etag": etag, "data": data})
    assert refused.status_code == 422 and [d["code"] for d in refused.json()["diagnostics"]] == ["MEMORY_VERSION"]


def test_a_ladder_program_through_the_api_and_the_command_line(tmp_path, capsys):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    folder.mkdir()
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data = json.loads((EXAMPLE.parents[1] / "plc_ladder/automation.json").read_text(encoding="utf-8"))
    etag = client.put(f"{BASE}/documents/automation", json={"etag": "", "data": data}).json()["etag"]
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "sump-level", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
    path = f"{BASE}/automation/studies/sump-level/runs/{run_id}"
    shutil.copy(root / "plant/automation.json", folder)
    assert qe(["automation", "run", str(folder), "--study", "sump-level", "--out", str(out), "--report-format", "pdf"]) == 0
    here, there = ResultStore(root / "plant").get("automation.sump-level", run_id, None), json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert there["result"] == here["result"] and there["envelope"]["input_hash"] == here["envelope"]["input_hash"]
    again = client.post(f"{path}/replay").json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{again}/events").text and client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
    report = client.get(f"{path}/export?format=markdown").text
    assert "| Rung | Statement |" in report and "| 1 | power 1:1 | Level > 2.5 |" in report
    # A session shows power, and the same question gives the same answer whether its run was prepared before or not.
    next(t for t in data["model"]["controllers"][0]["resources"][0]["tags"] if t["id"] == "tag-handswitch")["initial"] = True
    ask = {"data": data, "study_id": "sump-level", "command": "start", "state": None, "breakpoints": [], "forces": [], "watch": []}
    first = client.post(f"{BASE}/automation/debug", json=ask).json()
    step = {**ask, "command": "scan", "state": first["state"]}
    one, two = client.post(f"{BASE}/automation/debug", json=step).json(), client.post(f"{BASE}/automation/debug", json=step).json()
    assert one == two and one["frames"][0]["power"] == [[1, 2], [3, 1], [3, 2]]  # by hand at 1.5 m: the pump starts and its edge counts
    data["model"]["program_units"][0]["body"]["rungs"][1]["condition"]["series"][1]["operand"] = "?"
    found = client.post(f"{BASE}/automation/check", json={"data": data}).json()["diagnostics"]
    assert [(d["code"], d["element_ref"]["element_id"]) for d in found] == [("INCOMPLETE", data["model"]["program_units"][0]["body"]["rungs"][1]["condition"]["series"][1]["id"])]
    (folder / "automation.json").write_text(json.dumps(data), encoding="utf-8")
    assert qe(["automation", "check", str(folder)]) != 0 and "rung 2, element 2" in capsys.readouterr().err
