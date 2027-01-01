"""Automation studies over HTTP with real worker processes: snapshot, stale edits, cancel, pages, export, replay (WP-5.03)."""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_api.v1 import automation as automation_api
from qe_core.automation import migrate_plc_model
from qe_plc.study import run_scan_study

ROOT = Path(__file__).resolve().parents[5]
LEGACY = json.loads((ROOT / "examples/plc/motor_starter/starter.json").read_text(encoding="utf-8"))
BASE = "/api/v1/projects/plant"


def event(time_ms, target, value, **more):
    return {"time_ms": time_ms, "target_id": target, "value": value, **more}


def document(text=None, **more):
    model = migrate_plc_model(LEGACY).value
    if text:
        model["program_units"][0]["body"]["text"] = text
    row = {"id": "start", "name": "Start and trip", "kind": "scan", "instance_id": "instance:MotorStarter", "duration_ms": 1000, "detail_from_ms": 0,
           "events": [event(0, "tag:Permissive", True), event(50, "tag:Start", True), event(200, "tag:Start", False), event(250, "process:motor-1", True, port="overload_event")]}
    return {"schema_version": "1.0.0", "model": model, "studies": [row | more]}


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    client.root = tmp_path
    assert client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50}).status_code == 201
    return client


def save(client, data):
    etag = client.get(BASE).json()["documents"]["automation"]["etag"]
    answer = client.put(f"{BASE}/documents/automation", json={"etag": etag, "data": data})
    assert answer.status_code == 200, answer.json()
    return answer.json()["etag"]


def follow(client, run_id):
    lines = [json.loads(x[6:]) for x in client.get(f"{BASE}/runs/{run_id}/events").text.splitlines() if x.startswith("data: ")]
    assert lines[-1]["type"] == "finished"
    return lines


def run(client, etag, study="start"):
    started = client.post(f"{BASE}/automation/runs", json={"study_id": study, "etag": etag})
    assert started.status_code == 202, started.json()
    return started.json()["run_id"], follow(client, started.json()["run_id"])


def codes(answer):
    return [d["code"] for d in answer.json()["diagnostics"]]


def test_a_new_project_has_an_empty_automation_document(client):
    found = client.get(BASE).json()["documents"]["automation"]
    assert found["etag"] == "" and found["data"]["studies"] == [] and found["data"]["model"]["controllers"] == []
    save(client, found["data"])
    profiles = client.get("/api/v1/automation/profiles").json()["profiles"]
    assert {p["profile_id"] for p in profiles} == {"quantic-st-0.1", "quantic-st-1.0"}


def test_a_run_is_stored_once_and_becomes_stale_with_its_inputs(client):
    data = document()
    etag = save(client, data)
    run_id, _ = run(client, etag)
    at = f"{BASE}/automation/studies/start/runs"
    found = client.get(f"{at}/{run_id}").json()
    envelope = found["envelope"]
    assert (envelope["lifecycle"], envelope["convergence"], envelope["limit_assessment"], envelope["valid_result"], envelope["model_revision"]) == ("completed", "converged", "not_evaluated", True, etag)
    assert found["freshness"] == "current" and found["result"]["status"] == "complete"
    changes = {s["name"]: s["changes"] for s in found["result"]["signals"]}
    assert changes["Coil"] == [[0, False], [200, True], [500, False]] and changes["process:motor-1.overload_tripped"] == [[0, False], [400, True]]
    stored = json.loads((client.root / "plant/results/automation.start" / f"{run_id}.trace.json").read_text(encoding="utf-8"))
    assert stored["input"] == {"model": data["model"], "study": data["studies"][0]}
    # A new name of the study does not change what was calculated; another time of an event does.
    data["studies"][0]["name"] = "Other name"
    save(client, data)
    assert client.get(at).json()["runs"][0]["freshness"] == "current"
    data["studies"][0]["events"][1]["time_ms"] = 150
    save(client, data)
    assert [(r["envelope"]["run_id"], r["freshness"]) for r in client.get(at).json()["runs"]] == [(run_id, "stale")]
    assert codes(client.get(f"{at}/{run_id}/export?format=csv")) == ["STALE_RESULT"]
    assert client.get(f"{at}/{run_id}/export?format=csv&allow_stale=true").status_code == 200
    # A program that no longer builds has no present calculation at all.
    data["model"]["program_units"][0]["body"]["text"] = "Coil := ;"
    save(client, data)
    assert client.get(f"{at}/{run_id}").json()["freshness"] == "stale"


def test_runs_of_a_deleted_study_stay_readable(client):
    run_id, _ = run(client, save(client, document()))
    save(client, {**document(), "studies": []})
    at = f"{BASE}/automation/studies/start/runs"
    assert [r["freshness"] for r in client.get(at).json()["runs"]] == ["stale"]
    found = client.get(f"{at}/{run_id}").json()
    assert found["freshness"] == "stale" and found["result"]["status"] == "complete"
    assert len(client.get(f"{at}/{run_id}/scans").json()["scans"]) == 10
    assert codes(client.get(f"{at}/{run_id}/export?format=csv")) == ["STALE_RESULT"]
    assert client.get(f"{at}/{run_id}/export?format=json&allow_stale=true").status_code == 200
    again = client.post(f"{at}/{run_id}/replay").json()["run_id"]
    follow(client, again)
    assert client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
    assert codes(client.get(f"{BASE}/automation/studies/never/runs")) == ["UNKNOWN_STUDY"]
    assert codes(client.get(f"{BASE}/automation/studies/never/runs/{run_id}")) == ["UNKNOWN_RUN"]


def two_programs(**more):
    """The motor starter, and after it in the same task a program that counts the starts from the shared tag of the coil."""
    data = document()
    model, resource = data["model"], data["model"]["controllers"][0]["resources"][0]
    model["controllers"][0]["profile"] = {"profile_id": "quantic-st-1.0", "version": "1.0.0"}
    model["program_units"].append({"id": "starts", "name": "Starts", "kind": "program", "body": {"language": "st", "text": "E(CLK := On_);\nIF E.Q THEN N := N + 1; END_IF;"},
                                   "variables": [{"id": "s-on", "name": "On_", "section": "input", "type": "BOOL"}, {"id": "s-n", "name": "N", "section": "output", "type": "INT"}, {"id": "s-e", "name": "E", "section": "internal", "type": "R_TRIG"}]})
    resource["program_instances"].append({"id": "i-starts", "name": "Starts_1", "unit_id": "starts", "task_id": resource["tasks"][0]["id"], "connections": [{"variable_id": "s-on", "tag_id": "tag:Coil"}]})
    row = {k: v for k, v in data["studies"][0].items() if k != "instance_id"} | {"kind": "controller", "task_id": resource["tasks"][0]["id"]} | more
    return data | {"studies": [row]}


def test_a_task_runs_as_a_study_with_exports_and_replay(client):
    run_id, lines = run(client, save(client, two_programs()))
    assert lines[-1]["envelope"]["valid_result"] and lines[-1]["envelope"]["convergence"] == "converged"
    at = f"{BASE}/automation/studies/start/runs/{run_id}"
    found = client.get(at).json()
    changes = {s["name"]: s["changes"] for s in found["result"]["signals"]}
    # The second program sees the coil in the scan in which the first one switches it.
    assert found["freshness"] == "current" and changes["Coil"] == [[0, False], [200, True], [500, False]] and changes["Starts_1.N"] == [[0, 0], [200, 1]]
    page = client.get(at + "/scans?first=1&count=1").json()["scans"][0]
    assert [p["instance"] for p in page["programs"]] == ["instance:MotorStarter", "i-starts"] and page["processes"]["process:motor-1"]["after"]["contactor_closed"]
    text = client.get(at + "/export?format=markdown").text
    for part in ("all programs together", "## Programs in their order", "| 2 | Starts_1 | Starts |", "| 200 | Starts_1.N | output | 1 |", "| 1 | 2 | Starts_1: CONDITION | E.Q | true |"):
        assert part in text, part
    assert client.get(at + "/export?format=pdf").content[:5] == b"%PDF-" and "200,Starts_1.N,output,INT,1" in client.get(at + "/export?format=csv").text
    again = client.post(at + "/replay").json()["run_id"]
    follow(client, again)
    assert client.get(f"{BASE}/automation/replay/{again}").json()["result"] == {"same": True, "differences": [], "run_id": run_id, "same_input": True}


def test_a_fault_in_a_task_names_the_program_and_is_no_valid_result(client):
    data = two_programs()
    data["model"]["program_units"][1]["body"]["text"] = "IF On_ THEN N := 1 / N; END_IF;"
    run_id, lines = run(client, save(client, data))
    envelope = lines[-1]["envelope"]
    assert (envelope["convergence"], envelope["valid_result"]) == ("not_converged", False) and envelope["diagnostics"][-1]["element_ref"]["element_id"] == "starts"
    at = f"{BASE}/automation/studies/start/runs/{run_id}"
    result = client.get(at).json()["result"]
    assert result["stopped"]["program"] == "i-starts" and {s["name"]: s["last"] for s in result["signals"]}["Coil"] is False
    text = client.get(at + "/export?format=markdown").text
    assert "Stopped by Starts_1. Before it ran:" in text and "does not count either" in text


def test_unknown_command_and_old_revision_are_refused_before_an_engine_starts(client, monkeypatch):
    etag = save(client, document())
    monkeypatch.setattr(client.app.state.v1_jobs.runner, "command", ["/no/engine/may/start"])
    at = f"{BASE}/automation/runs"
    assert codes(client.put(f"{BASE}/documents/automation", json={"etag": etag, "data": document(kind="steady")})) == ["UNKNOWN_COMMAND"]
    second = save(client, document(duration_ms=2000))
    old = client.post(at, json={"study_id": "start", "etag": etag})
    assert old.status_code == 409 and codes(old) == ["STALE_REVISION"]
    assert client.post(at, json={"study_id": "none", "etag": second}).status_code == 404
    # Somebody edits the file by hand.
    file = client.root / "plant/automation.json"
    file.write_text(json.dumps(document(kind="steady")), encoding="utf-8")
    now = client.get(BASE).json()["documents"]["automation"]["etag"]
    wrong = client.post(at, json={"study_id": "start", "etag": now})
    assert wrong.status_code == 422 and codes(wrong) == ["UNKNOWN_COMMAND"]
    assert not client.app.state.v1_jobs.jobs and not (client.root / "plant/results").exists()


def test_a_program_that_does_not_build_can_be_saved_but_not_run(client):
    etag = save(client, document("Coil := Start;\nFault := Nothing;"))
    answer = client.post(f"{BASE}/automation/runs", json={"study_id": "start", "etag": etag})
    assert answer.status_code == 422 and answer.json()["diagnostics"][0]["element_ref"]["field"].startswith("body:2:")
    checked = client.post(f"{BASE}/automation/check", json={"data": document("Coil := Start;\nFault := Nothing;")}).json()["diagnostics"]
    assert checked == answer.json()["diagnostics"]
    assert client.post(f"{BASE}/automation/check", json={"data": document()}).json() == {"diagnostics": []}
    assert codes(client.post(f"{BASE}/validate/automation", json={"data": 5})) == ["SCHEMA_INVALID"]


LOOP = "Total := 0;\nFOR I := 1 TO 30000 DO Total := Total + I; END_FOR;"


def slow(name="start"):
    """A loop of 30000 turns in each of 100000 scans: hours of work."""
    model = document()["model"]
    unit = model["program_units"][0]
    unit["body"]["text"], unit["variables"] = LOOP, [{"id": "vt", "name": "Total", "section": "output", "type": "DINT"}, {"id": "vi", "name": "I", "section": "internal", "type": "DINT"}]
    model["processes"], model["controllers"][0]["profile"] = [], {"profile_id": "quantic-st-1.0", "version": "1.0.0"}
    model["controllers"][0]["resources"][0]["program_instances"][0]["connections"] = []
    return {"schema_version": "1.0.0", "model": model, "studies": [document()["studies"][0] | {"id": name, "duration_ms": 10_000_000, "events": []}]}


def test_a_cancelled_run_never_looks_successful(client):
    started = client.post(f"{BASE}/automation/runs", json={"study_id": "start", "etag": save(client, slow())})
    assert started.status_code == 202, started.json()
    run_id = started.json()["run_id"]
    job = client.app.state.v1_jobs.get("plant", run_id)
    deadline = time.monotonic() + 30
    while not any(e.get("state") == "running" for e in job.events) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert client.post(f"{BASE}/runs/{run_id}/cancel").status_code == 202
    envelope = follow(client, run_id)[-1]["envelope"]
    assert (envelope["lifecycle"], envelope["convergence"], envelope["valid_result"], envelope["trace_ref"]) == ("cancelled", "not_evaluated", False, None)
    at = f"{BASE}/automation/studies/start/runs/{run_id}"
    assert client.get(at).json()["result"] is None
    for more in ("/scans", "/export?format=markdown"):
        assert codes(client.get(at + more)) == ["NO_RESULT"]
    assert codes(client.post(at + "/replay")) == ["NO_RESULT"]


def test_a_cancelled_run_of_all_tasks_leaves_nothing_and_the_next_one_is_not_disturbed(client):
    data = json.loads((ROOT / "examples/automation/plc_limits/automation.json").read_text(encoding="utf-8"))
    long = {**data["studies"][0], "id": "long", "duration_ms": 4_500_000, "events": []}
    data["studies"].append(long)
    etag = save(client, data)
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "long", "etag": etag}).json()["run_id"]
    job, deadline = client.app.state.v1_jobs.get("plant", run_id), time.monotonic() + 30
    while not any(e.get("state") == "running" for e in job.events) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert client.post(f"{BASE}/runs/{run_id}/cancel").status_code == 202
    envelope = follow(client, run_id)[-1]["envelope"]
    assert (envelope["lifecycle"], envelope["valid_result"], envelope["limit_assessment"], envelope["trace_ref"]) == ("cancelled", False, "not_evaluated", None)
    seen = {}
    for study in ("no-queue", "queue"):
        run_id = client.post(f"{BASE}/automation/runs", json={"study_id": study, "etag": etag}).json()["run_id"]
        envelope = seen[study] = follow(client, run_id)[-1]["envelope"]
        text = client.get(f"{BASE}/automation/studies/{study}/runs/{run_id}/export?format=markdown").text
        assert "## Limits" in text and "**A limit was violated.**" in text
    assert "stopped by a watchdog" in text and [d["code"] for d in envelope["diagnostics"]][-1] == "WATCHDOG"
    assert [(e["valid_result"], e["convergence"], e["limit_assessment"]) for e in seen.values()] == [(True, "converged", "violated"), (False, "not_converged", "violated")]


def test_a_program_fault_is_no_valid_result_but_keeps_its_evidence(client):
    data = slow()
    data["model"]["program_units"][0]["body"]["text"] = "I := I + 1;\nTotal := 100 / (5 - I);"
    run_id, lines = run(client, save(client, data))
    envelope = lines[-1]["envelope"]
    assert (envelope["lifecycle"], envelope["convergence"], envelope["valid_result"]) == ("completed", "not_converged", False)
    assert [(d["code"], d["element_ref"]["field"].split(":")[1]) for d in envelope["diagnostics"]] == [("DIVIDE_BY_ZERO", "2")]
    at = f"{BASE}/automation/studies/start/runs/{run_id}"
    result = client.get(at).json()["result"]
    assert (result["status"], result["scans"], result["scans_asked"], result["stopped"]["scan"]) == ("stopped", 4, 100_000, 4)
    text = client.get(at + "/export?format=markdown").text
    assert "stopped by a fault" in text and "## The scan that stopped" in text and "DIVIDE_BY_ZERO" in text


def test_scans_come_in_pages_with_a_limit(client):
    run_id, _ = run(client, save(client, document(duration_ms=60_000, detail_from_ms=10_000)))
    at = f"{BASE}/automation/studies/start/runs/{run_id}/scans"
    page = client.get(at + "?count=1000").json()
    assert (page["kept_from"], page["kept"], len(page["scans"]), page["next"]) == (100, 500, 200, 300)
    page = client.get(at + "?first=590&count=50").json()
    assert [s["scan"] for s in page["scans"]] == list(range(590, 600)) and page["next"] is None
    assert client.get(at + "?first=5000").json()["scans"] == [] and codes(client.get(at + "?first=-1")) == ["PAGE_RANGE"]


def test_exports(client):
    run_id, _ = run(client, save(client, document()))
    at = f"{BASE}/automation/studies/start/runs/{run_id}/export?format="
    text = client.get(at + "markdown").text
    for part in ("# PLC study: Start and trip", "## Changes in time", "| 200 | Coil | output | true |", "## Working", "## What this study leaves out", run_id):
        assert part in text
    table = client.get(at + "csv").text.splitlines()
    assert table[0] == "time_ms,signal,role,type,value" and "200,Coil,output,BOOL,true" in table
    assert client.get(at + "pdf").content[:5] == b"%PDF-"
    assert set(client.get(at + "json").json()) == {"envelope", "result", "trace"}


def test_replay_uses_the_stored_inputs_and_finds_a_changed_value(client):
    run_id, _ = run(client, save(client, document()))
    save(client, document("Coil := FALSE;"))  # the project moves on
    at = f"{BASE}/automation/studies/start/runs/{run_id}/replay"

    def again():
        started = client.post(at)
        assert started.status_code == 202, started.json()
        lines = follow(client, started.json()["run_id"])
        return lines[-1]["envelope"], client.get(f"{BASE}/automation/replay/{started.json()['run_id']}").json()["result"]
    envelope, result = again()
    assert result == {"same": True, "differences": [], "run_id": run_id, "same_input": True} and envelope["limit_assessment"] == "passed"
    file = client.root / "plant/results/automation.start" / f"{run_id}.trace.json"
    trace = json.loads(file.read_text(encoding="utf-8"))
    trace["scans"][2]["outputs"]["Coil"] = "changed by hand"
    file.write_text(json.dumps(trace), encoding="utf-8")
    automation_api._read.cache_clear()
    envelope, result = again()
    assert not result["same"] and envelope["limit_assessment"] == "violated"
    assert result["differences"] == [{"where": "scans[2].outputs.Coil", "stored": "changed by hand", "now": True}]


def test_a_model_of_the_first_workspace_is_imported_without_saving(client):
    answer = client.post(f"{BASE}/automation/import", json={"data": LEGACY})
    assert answer.status_code == 200 and answer.json()["model"]["program_units"][0]["name"] == "MotorStarter"
    assert client.get(BASE).json()["documents"]["automation"]["etag"] == ""
    assert client.post(f"{BASE}/automation/import", json={"data": {"schema_version": "9"}}).status_code == 422


def test_an_old_study_comes_with_its_events_and_gives_the_old_result(client):
    request, events = (json.loads((ROOT / "examples/plc/motor_starter" / n).read_text(encoding="utf-8")) for n in ("scan.json", "starter-events.json"))
    answer = client.post(f"{BASE}/automation/import", json={"data": LEGACY, "request": request, "events": events}).json()
    row = answer["studies"][0]
    assert (row["id"], row["duration_ms"], len(row["events"])) == ("starter-scan", 400, 8)
    run_id, _ = run(client, save(client, {"schema_version": "1.0.0", "model": answer["model"], "studies": [row]}), "starter-scan")
    scans = client.get(f"{BASE}/automation/studies/starter-scan/runs/{run_id}/scans").json()["scans"]
    old, _ = run_scan_study(LEGACY, request, events, input_files=[], timestamp="2026-12-31T00:00:00Z")
    assert [(s["inputs"], s["outputs"], s["blocks"], s["processes"]["process:motor-1"]) for s in scans] == [(s["inputs"], s["outputs"], s["blocks"], s["process"]) for s in old["scans"]]
    # Old IDs may hold signs that the new ones do not.
    for old_name, new in (("_startup", "startup"), ("\u00fcbung 1", "bung-1"), ("___", "study"), ("x" * 150, "x" * 100)):
        request["execution"]["study_id"] = old_name
        answer = client.post(f"{BASE}/automation/import", json={"data": LEGACY, "request": request, "events": events})
        assert answer.status_code == 200, answer.json()
        assert (answer.json()["studies"][0]["id"], answer.json()["studies"][0]["name"]) == (new, old_name)
        assert not client.post(f"{BASE}/automation/check", json={"data": {"schema_version": "1.0.0", **{k: answer.json()[k] for k in ("model", "studies")}}}).json()["diagnostics"]
    events["samples"][0]["values"]["start"]["value"] = 5
    assert client.post(f"{BASE}/automation/import", json={"data": LEGACY, "request": request, "events": events}).status_code == 422


def test_a_debug_session_walks_a_draft_and_leaves_the_project_alone(client, tmp_path):
    before = client.get(BASE).json()
    data = two_programs()

    def ask(status=200, **more):
        answer = client.post(f"{BASE}/automation/debug", json={"data": data, "study_id": data["studies"][0]["id"], "command": "start", **more})
        assert answer.status_code == status, answer.text
        return answer.json()

    now = ask()
    assert (now["status"], now["scan"], now["place"]) == ("boundary", 0, None)
    now = ask(command="into", state=now["state"])
    assert now["status"] == "statement" and now["place"]["span"][0] == 1 and now["program"]["number"] == 1
    assert ask(command="continue", state=now["state"])["status"] == "finished"
    refused = ask(422, command="into", state="x")["diagnostics"][0]
    assert (refused["code"], refused["element_ref"]["field"]) == ("DEBUG_POSITION", "state")
    ask(404, study_id="gone")
    ask(422, breakpoints="x")
    ask(422, data={"studies": 3})
    ask(422, data=None)
    assert client.get(BASE).json() == before


def test_the_library_gives_whole_units_that_a_project_can_take(client):
    (library,) = client.get("/api/v1/automation/library").json()["libraries"]
    assert (library["library_id"], library["version"], [b["name"] for b in library["blocks"]]) == ("quantic-control", "1.0.0", ["PID", "RATIO"])
    pid = next(u for u in library["program_units"] if u["name"] == "PID")
    assert pid["kind"] == "function_block" and pid["body"]["text"].startswith("// PID controller") and library["data_types"][0]["values"] == ["Backward", "Tustin", "Forward"]


def test_the_profiles_tell_an_editor_what_it_can_offer(client):
    offers = {p["profile_id"]: p["symbols"] for p in client.get("/api/v1/automation/profiles").json()["profiles"]}
    assert offers["quantic-st-1.0"]["blocks"]["CTU"]["inputs"] == {"CU": "BOOL", "R": "BOOL", "PV": "INT"}
