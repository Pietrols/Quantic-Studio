"""API v1 against real files, real worker processes and the native engine (WP-3.49)."""
import json
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_api.runner import Runner

PLANT = Path("examples/power_v1")
CASE = "/api/v1/projects/plant"


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "plant"
    folder.mkdir()
    shutil.copy(PLANT / "network.json", folder)
    return tmp_path


def client_for(root, **runner):
    return TestClient(create_app(root, runner=Runner(**runner)), base_url="http://127.0.0.1")


@pytest.fixture
def client(root):
    return client_for(root)


def documents(client):
    return client.get(CASE).json()["documents"]


def save(client, kind, data, etag=None):
    etag = documents(client)[kind]["etag"] if etag is None else etag
    return client.put(f"{CASE}/documents/{kind}", json={"etag": etag, "data": data})


def events(client, run_id):
    text = client.get(f"{CASE}/runs/{run_id}/events").text
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def run(client, command="load-flow", case="base-case"):
    started = client.post(f"{CASE}/runs", json={"case_id": case, "command_id": command})
    assert started.status_code == 202, started.json()
    run_id = started.json()["run_id"]
    return run_id, events(client, run_id)


def stored(client, run_id, case="base-case"):
    return client.get(f"{CASE}/cases/{case}/runs/{run_id}").json()


def with_contingency(client):
    studies = documents(client)["studies"]["data"]
    studies["commands"].append(json.loads((PLANT / "contingency.json").read_text()))
    assert save(client, "studies", studies).status_code == 200
    return studies


def test_open_run_and_read_a_load_flow(client, root):
    assert client.get("/api/v1/projects").json() == {"projects": ["plant"]}
    run_id, seen = run(client)
    assert [e["state"] for e in seen if e["type"] == "state"] == ["queued", "running"]
    envelope = seen[-1]["envelope"]
    assert (envelope["lifecycle"], envelope["convergence"], envelope["limit_assessment"], envelope["valid_result"]) == ("completed", "converged", "passed", True)
    saved = stored(client, run_id)
    assert saved["freshness"] == "current" and saved["envelope"] == envelope
    assert saved["trace"][-1]["max_mismatch_pu"] < 1e-5 and "trace" not in saved["result"]
    assert (root / "plant/results/base-case" / f"{run_id}.json").is_file()


def test_editing_the_network_makes_results_stale_and_undoing_makes_them_current(client):
    run_id, _ = run(client)
    network = documents(client)["network"]["data"]
    changed = json.loads(json.dumps(network))
    changed["loads"][0]["p_mw"] = 10
    assert save(client, "network", changed).status_code == 200
    assert stored(client, run_id)["freshness"] == "stale"
    assert client.get(f"{CASE}/cases/base-case/runs").json()["runs"][0]["freshness"] == "stale"
    report = f"{CASE}/cases/base-case/runs/{run_id}/report"
    assert client.get(report).status_code == 409
    exported = client.get(report, params={"allow_stale": True})
    assert "Result state at export: stale" in exported.text and run_id in exported.text
    assert save(client, "network", network).status_code == 200
    assert stored(client, run_id)["freshness"] == "current"


def test_diagram_and_new_commands_do_not_touch_freshness(client):
    run_id, _ = run(client)
    diagram = {"schema_version": "1.0.0", "diagrams": [{"id": "d", "name": "Main", "connections": [], "symbols": [
        {"id": "s", "element_id": "mill", "symbol": "terminals", "x": 1, "y": 2, "rotation": 0, "mirror": False, "side_anchors": {}}]}]}
    assert save(client, "diagrams", diagram).status_code == 200
    studies = with_contingency(client)
    studies["cases"][0]["command_ids"].append("n-1")
    assert save(client, "studies", studies).status_code == 200
    assert documents(client)["diagrams"]["data"] == diagram
    assert stored(client, run_id)["freshness"] == "current"


def test_save_conflict_keeps_the_version_on_disk(client):
    before = documents(client)["network"]
    changed = json.loads(json.dumps(before["data"]))
    changed["loads"][0]["p_mw"] = 10
    assert save(client, "network", changed, before["etag"]).status_code == 200
    late = save(client, "network", before["data"], before["etag"])
    assert late.status_code == 409 and late.json()["diagnostics"][0]["code"] == "EDIT_CONFLICT"
    assert documents(client)["network"]["data"] == changed


def test_invalid_documents_are_named_and_never_written(client):
    before = documents(client)
    broken = json.loads(json.dumps(before["network"]["data"]))
    broken["lines"][0]["from"]["terminal"] = "nowhere"
    answer = save(client, "network", broken)
    assert answer.status_code == 422
    assert answer.json()["diagnostics"][0]["element_ref"] == {"element_type": "lines", "element_id": "F1", "field": "from.terminal"}
    draft = client.post(f"{CASE}/validate/network", json={"data": broken}).json()
    assert draft["diagnostics"] == answer.json()["diagnostics"]
    studies = before["studies"]["data"]
    for change, code in (({"scenario_id": "none"}, "UNKNOWN_SCENARIO"), ({"command_ids": ["none"]}, "UNKNOWN_COMMAND"), ({"id": "../x"}, "ID_CHARACTERS")):
        bad = studies | {"cases": [studies["cases"][0] | change]}
        assert save(client, "studies", bad).json()["diagnostics"][0]["code"] == code
    assert documents(client) == before


def test_nonconvergent_run_names_its_worst_terminal_and_has_no_valid_result(client):
    network = documents(client)["network"]["data"]
    network["loads"][0]["p_mw"] = 900
    save(client, "network", network)
    run_id, seen = run(client)
    envelope = seen[-1]["envelope"]
    assert (envelope["lifecycle"], envelope["convergence"], envelope["valid_result"]) == ("completed", "not_converged", False)
    error = next(d for d in envelope["diagnostics"] if d["severity"] == "error")
    assert error["element_ref"]["element_type"] == "terminals"
    assert error["element_ref"]["element_id"] in {t["id"] for t in network["terminals"]}
    assert stored(client, run_id)["result"]["terminals"] == []


def test_unsupported_method_fails_by_name_without_another_engine(client):
    studies = documents(client)["studies"]["data"]
    studies["commands"][0]["method"] = "ac_newton_raphson_current"
    save(client, "studies", studies)
    envelope = run(client)[1][-1]["envelope"]
    assert envelope["lifecycle"] == "failed" and envelope["diagnostics"][0]["code"] == "UNSUPPORTED_OPTION"
    methods = {m["method"]: m["engine"] for m in client.get("/api/v1/capabilities").json()["load_flow_methods"]}
    assert methods["ac_newton_raphson"] == "qe_power.native" and methods["ac_newton_raphson_current"] is None


def test_contingency_streams_progress(client):
    with_contingency(client)
    run_id, seen = run(client, "n-1")
    progress = [(e["done"], e["total"]) for e in seen if e["type"] == "progress"]
    assert progress == [(k, 8) for k in range(1, 9)]
    assert seen[-1]["envelope"]["limit_assessment"] == "violated"  # two outages leave load without supply
    assert len(stored(client, run_id)["result"]["contingencies"]) == 8


SLOW = [sys.executable, "-c", "import sys,time\nprint('@progress {\"done\":1,\"total\":9,\"text\":\"slow\"}',file=sys.stderr,flush=True)\ntime.sleep(60)"]


def test_cancel_ends_the_process_and_frees_the_slot(root):
    runner = Runner(command=SLOW, max_workers=1)
    client = TestClient(create_app(root, runner=runner), base_url="http://127.0.0.1")
    first, second = (client.post(f"{CASE}/runs", json={"case_id": "base-case", "command_id": "load-flow"}).json()["run_id"] for _ in range(2))
    job = client.app.state.v1_jobs.get("plant", first)
    with job.changed:
        assert job.changed.wait_for(lambda: any(e["type"] == "progress" for e in job.events), timeout=10)
    started = time.monotonic()
    # The second run is still queued and must be cancellable too.
    for run_id in (second, first):
        assert client.post(f"{CASE}/runs/{run_id}/cancel").status_code == 202
        assert events(client, run_id)[-1]["envelope"]["lifecycle"] == "cancelled"
    assert time.monotonic() - started < 5
    assert runner.slots.acquire(blocking=False)
    assert stored(client, first)["result"] is None


@pytest.mark.parametrize("script,code", [("raise SystemExit(3)", "WORKER_FAILURE"), ("print('not json')", "WORKER_FAILURE")])
def test_worker_failure_is_a_failed_run(root, script, code):
    client = client_for(root, command=[sys.executable, "-c", script])
    run_id, seen = run(client)
    assert seen[-1]["envelope"]["lifecycle"] == "failed" and seen[-1]["envelope"]["diagnostics"][0]["code"] == code
    assert stored(client, run_id)["result"] is None
    assert client.get(f"{CASE}/cases/base-case/runs/{run_id}/report").status_code == 409


def test_run_uses_the_inputs_it_started_with(root):
    """The file changes while the worker is still busy; the result belongs to the old inputs and says so."""
    client = client_for(root, command=[sys.executable, "-c", "import time; time.sleep(1.5); import qe_api.worker as w; w.main()"])
    network = documents(client)["network"]["data"]
    run_id = client.post(f"{CASE}/runs", json={"case_id": "base-case", "command_id": "load-flow"}).json()["run_id"]
    network["loads"][0]["p_mw"] = 5
    assert save(client, "network", network).status_code == 200
    assert events(client, run_id)[-1]["envelope"]["valid_result"]
    late = stored(client, run_id)
    assert late["freshness"] == "stale" and late["result"]["totals"]["load_mw"] > 13


def test_update_model_previews_taps_into_the_active_scenario(client):
    studies = documents(client)["studies"]["data"]
    studies["commands"][0]["automatic_tap_adjustment"] = "stepped"
    studies["cases"][0]["scenario_id"] = "T1-out"
    save(client, "studies", studies)
    run_id, _ = run(client)
    before = documents(client)["network"]
    preview = client.post(f"{CASE}/cases/base-case/runs/{run_id}/update-model").json()
    assert preview["diff"] == [{"element_id": "T2", "field": "tap_position", "before": None, "after": -2}]
    assert documents(client)["network"] == before
    assert save(client, "network", preview["network"]).status_code == 200


def test_update_model_writes_bank_steps_and_names_what_it_cannot_store(root):
    shutil.copy(PLANT / "studies.json", root / "plant")
    client = client_for(root)
    network, studies = documents(client)["network"]["data"], documents(client)["studies"]["data"]
    regulator = next(t for t in network["transformers_2w"] if t["id"] == "T1")
    regulator["tap_controller"]["mode"] = "continuous"
    network["shunts"][0]["steps_on"] = 0
    network["shunts"][0]["shunt_controller"]["lower_pu"] = 0.998  # above what the transformers alone reach at the mill
    case = next(c for c in studies["cases"] if c["id"] == "normal")
    network["scenarios"].append({"id": "as-run", "name": "As run", "overrides": []})
    case["scenario_id"] = "as-run"
    command = next(c for c in studies["commands"] if c.get("method") == "ac_newton_raphson")
    command.update(automatic_tap_adjustment="stepped", automatic_shunt_adjustment=True)
    assert save(client, "network", network).status_code == 200 and save(client, "studies", studies).status_code == 200
    run_id = run(client, command["id"], "normal")[0]
    result = stored(client, run_id, "normal")["result"]
    preview = client.post(f"{CASE}/cases/normal/runs/{run_id}/update-model").json()
    steps = {d["element_id"]: d["after"] for d in preview["diff"] if d["field"] == "steps_on"}
    assert steps == {"pfc": result["controls"]["shunt_steps"]["pfc"]} and steps["pfc"] > 0
    assert preview["not_stored"] == ["T1"]
    assert save(client, "network", preview["network"]).status_code == 200


@pytest.mark.parametrize("file,judged,title", [("motor-starting", "passed", "Motor starting report"), ("harmonics", "violated", "Harmonic report"),
                                               ("protection", None, "Protection coordination report"), ("arc-flash", "violated", "Arc flash report"),
                                               ("ansi-duty", "passed", "ANSI fault duty report"), ("voltage-stability", "passed", "Voltage stability report"),
                                               ("unbalanced", "passed", "Unbalanced load flow report"), ("optimal-power-flow", "passed", "Optimal power flow report"),
                                               ("capacitors", "passed", "Capacitor placement report"), ("battery", None, "Battery sizing report")])
def test_plant_studies_run_and_report(root, file, judged, title):
    shutil.copy(PLANT / "studies.json", root / "plant")
    client = client_for(root)
    studies, command = documents(client)["studies"]["data"], json.loads((PLANT / f"{file}.json").read_text())
    studies["commands"].append(command)
    next(c for c in studies["cases"] if c["id"] == "normal")["command_ids"].append(command["id"])
    assert save(client, "studies", studies).status_code == 200
    run_id, seen = run(client, command["id"], "normal")
    envelope = seen[-1]["envelope"]
    assert envelope["valid_result"], envelope["diagnostics"]
    assert judged is None or envelope["limit_assessment"] == judged
    text = client.get(f"{CASE}/cases/normal/runs/{run_id}/report").text
    assert text.startswith(f"# {title}") and "## Assumptions" in text and "| nan" not in text and "| inf" not in text
    assert client.get(f"{CASE}/cases/normal/runs/{run_id}/report", params={"format": "pdf"}).content.startswith(b"%PDF")


@pytest.mark.parametrize("command", ["load-flow", "n-1", "start-pumps"])
def test_load_without_supply_never_passes(root, command):
    """Review of PR #89: with the 0.4 kV transformer out, 1 MW is dead. No study may call that converged with limits met."""
    shutil.copy(PLANT / "studies.json", root / "plant")
    client = client_for(root)
    documents_now = documents(client)
    network, studies = documents_now["network"]["data"], documents_now["studies"]["data"]
    next(t for t in network["transformers_2w"] if t["id"] == "T3")["out_of_service"] = True
    studies["commands"].append(json.loads((PLANT / "motor-starting.json").read_text()))
    next(c for c in studies["cases"] if c["id"] == "normal")["command_ids"].append("start-pumps")
    assert save(client, "network", network).status_code == 200 and save(client, "studies", studies).status_code == 200
    run_id, seen = run(client, command, "normal")
    envelope = seen[-1]["envelope"]
    assert envelope["valid_result"] and envelope["limit_assessment"] == "violated"
    assert envelope["convergence"] == ("completed" if command == "start-pumps" else "partial").replace("completed", "converged")
    text = client.get(f"{CASE}/cases/normal/runs/{run_id}/report").text
    assert "no_supply" in text and "| mcc |" in text


def test_a_dead_busbar_without_load_is_partial_but_exceeds_nothing(root):
    client = client_for(root)
    network = documents(client)["network"]["data"]
    network["terminals"].append(network["terminals"][0] | {"id": "spare", "name": "Spare"})
    assert save(client, "network", network).status_code == 200
    envelope = run(client)[1][-1]["envelope"]
    assert envelope["convergence"] == "partial" and envelope["limit_assessment"] != "violated"


def test_a_plant_command_with_a_wrong_name_is_not_saved(root):
    client = client_for(root)
    studies, command = documents(client)["studies"]["data"], json.loads((PLANT / "motor-starting.json").read_text())
    studies["commands"].append(command | {"motor_id": "ghost"})
    answer = save(client, "studies", studies)
    assert answer.status_code == 422 and "Unknown motor ghost" in answer.text


@pytest.mark.parametrize("command,judged,title", [("line-fault", "passed", "Transient stability report"), ("dispatch", "passed", "Optimal power flow report"), ("load-flow", None, "Load flow report")])
def test_power_station_example(root, command, judged, title):
    for file in ("network.json", "studies.json"):
        shutil.copy(Path("examples/power_station_v1") / file, root / "plant")
    client = client_for(root)
    run_id, seen = run(client, command, "normal")
    assert seen[-1]["envelope"]["valid_result"] and judged in (None, seen[-1]["envelope"]["limit_assessment"])
    assert client.get(f"{CASE}/cases/normal/runs/{run_id}/report").text.startswith(f"# {title}")


CASE_FILE = """function mpc = two
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [1 3 0 0 0 0 1 1 0 110 1 1.1 0.9; 2 1 50 20 0 0 1 1 0 110 1 1.1 0.9];
mpc.gen = [1 50 0 100 -100 1.02 100 1 200 0];
mpc.branch = [1 2 0.01 0.08 0.02 100 0 0 0 0 1 -360 360];
mpc.gencost = [2 0 0 2 10 0];
"""


def test_import_makes_a_project_that_runs_and_reports_what_changed(client, root):
    body = {"name": "two", "filename": "two.m", "text": CASE_FILE, "frequency_hz": 60}
    answer = client.post("/api/v1/imports", json=body)
    assert answer.status_code == 201, answer.text
    assert any("Generator costs" in d["message"] for d in answer.json()["report"])
    network = client.get("/api/v1/projects/two").json()["documents"]["network"]["data"]
    assert network["grids"][0]["frequency_hz"] == 60 and len(network["lines"]) == 1
    answer = client.post("/api/v1/projects/two/runs", json={"case_id": "base-case", "command_id": "load-flow"})
    assert answer.status_code == 202
    assert client.post("/api/v1/imports", json=body).status_code == 409
    bad = client.post("/api/v1/imports", json=body | {"name": "bad", "text": CASE_FILE.replace("0.01 0.08", "0.01 x")})
    assert bad.status_code == 422 and "line 6" in bad.text and not (root / "bad").exists()
    assert client.post("/api/v1/imports", json=body | {"name": "../out"}).status_code == 422
    assert client.post("/api/v1/imports", json=body | {"name": "big", "text": "%" * 2_000_001}).status_code == 413


def test_create_project_and_refuse_bad_names(client, root):
    assert client.post("/api/v1/projects", json={"name": "new-one", "frequency_hz": 50}).status_code == 201
    assert client.get("/api/v1/projects/new-one").json()["documents"]["network"]["data"]["terminals"] == []
    for name, status in (("new-one", 409), ("../out", 422), (".hidden", 422)):
        assert client.post("/api/v1/projects", json={"name": name, "frequency_hz": 50}).status_code == status
    (root / "link").symlink_to(root / "plant")
    assert client.get("/api/v1/projects/link").status_code == 404


def test_pdf_report(client):
    run_id, _ = run(client)
    answer = client.get(f"{CASE}/cases/base-case/runs/{run_id}/report", params={"format": "pdf"})
    assert answer.content.startswith(b"%PDF")


def test_short_circuit_run_report_and_missing_data(root):
    shutil.copy(PLANT / "studies.json", root / "plant")
    client = client_for(root)
    run_id, seen = run(client, "earth-fault", "normal")
    assert seen[-1]["envelope"]["valid_result"] and seen[-1]["envelope"]["limit_assessment"] == "not_evaluated"
    assert [e for e in seen if e["type"] == "progress"][-1]["total"] == 6
    faults = {f["terminal_id"]: f for f in stored(client, run_id, "normal")["result"]["faults"]}
    # Two 20 ohm resistors in parallel limit the 11 kV earth fault to just under 11 / sqrt(3) / 10 kA.
    assert 0.60 < faults["main-A"]["ik_earth_ka"] < 0.635
    text = client.get(f"{CASE}/cases/normal/runs/{run_id}/report").text
    assert "not an IEC 60909 study" in text and "| main-A | 11.00 |" in text
    assert client.post(f"{CASE}/cases/normal/runs/{run_id}/update-model").status_code == 409
    network = documents(client)["network"]["data"]
    del network["types"]["cable"][0]["x0_ohm_per_km"]
    assert save(client, "network", network).status_code == 200
    envelope = run(client, "earth-fault", "normal")[1][-1]["envelope"]
    assert envelope["lifecycle"] == "failed" and not envelope["valid_result"]
    assert any(d["element_ref"]["element_id"] == "F1" and "x0_ohm_per_km" in d["message"] for d in envelope["diagnostics"])


def test_shipped_types_come_with_their_source_and_in_the_frequency_of_the_project(client):
    fifty, sixty = (client.get(f"/api/v1/libraries?frequency_hz={f}").json() for f in (50, 60))
    assert {lib["library_id"] for lib in fifty} == {"standard-types", "us-mine-cables"}
    for a, b in zip(fifty, sixty, strict=True):
        assert a["source"] and a["license"]
        for x, y in zip(a["types"], b["types"], strict=True):
            if "x_ohm_per_km" in x["type"]:
                assert y["type"]["x_ohm_per_km"] == pytest.approx(1.2 * x["type"]["x_ohm_per_km"])
    assert client.get("/api/v1/libraries?frequency_hz=55").status_code in (400, 422)


@pytest.mark.parametrize("value", [[], {}, ["load_flow"], None, 5])
def test_a_command_with_an_id_or_study_of_the_wrong_type_is_refused_by_name(client, value):
    studies = documents(client)["studies"]["data"]
    for field in ("id", "study"):
        answer = save(client, "studies", studies | {"commands": [studies["commands"][0] | {field: value}]})
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"] if "detail" in answer.json() else answer.json()["diagnostics"]


def test_an_import_with_numbers_out_of_range_is_refused_by_name(client):
    text = "function mpc = c\nmpc.baseMVA = 100;\nmpc.bus = [1e400 3 0 0 0 0 1 1 0 110 1 1.1 0.9];\nmpc.gen = [1 0 0 1 -1 1 100 1 1 0];\nmpc.branch = [1 2 0 0.1 0 0 0 0 0 0 1];\n"
    answer = client.post("/api/v1/imports", json={"name": "bad", "filename": "c.m", "text": text, "frequency_hz": 50})
    assert answer.status_code == 422 and "whole number" in answer.text
