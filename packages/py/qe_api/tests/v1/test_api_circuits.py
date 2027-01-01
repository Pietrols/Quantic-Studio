"""Circuits over HTTP with real worker processes: document, check, run, cancel, waveforms, replay (WP-6.04)."""
import csv
import io
import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_api.runner import WorkerError
from qe_api.v1 import circuits
from qe_circuit.base import REGISTRY
from qe_circuit.project import run_circuit
from qe_circuit.study import transient
from qe_circuit.waveforms import WaveformReader
from qe_core.simulation import validate_result

ROOT = Path(__file__).resolve().parents[5]
SERVO = json.loads((ROOT / "examples/circuit/servo-position-loop.json").read_text(encoding="utf-8"))
BASE = "/api/v1/projects/plant"


def drawing(model):
    return {"schema_version": "1.0.0", "model_id": model["model_id"], "sheets": [
        {"system": s["id"], "symbols": [{"element": e["id"], "x": 120 * k, "y": 0} for k, e in enumerate(s["elements"])]} for s in model["systems"]]}


def document(*models):
    return {"schema_version": "1.0.0", "circuits": [{"model": copy(m), "diagram": drawing(m)} for m in models]}


def copy(model, **solver):
    out = json.loads(json.dumps(model))
    out["solver"] |= solver
    return out


def slow():
    """Two million short steps: enough time to cancel."""
    out = copy(SERVO, stop_s=2.0, method="rk4", step_s=1e-6)
    for key in ("relative_tolerance", "absolute_tolerance", "max_step_s"):
        out["solver"].pop(key, None)
    return out


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    client.root = tmp_path
    assert client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50}).status_code == 201
    return client


def save(client, data, code=200):
    etag = client.get(BASE).json()["documents"]["circuits"]["etag"]
    answer = client.put(f"{BASE}/documents/circuits", json={"etag": etag, "data": data})
    assert answer.status_code == code, answer.json()
    return answer.json()["etag"] if code == 200 else answer


def follow(client, run_id):
    lines = [json.loads(x[6:]) for x in client.get(f"{BASE}/runs/{run_id}/events").text.splitlines() if x.startswith("data: ")]
    assert lines[-1]["type"] == "finished"
    return lines


def run(client, etag, name=SERVO["model_id"]):
    started = client.post(f"{BASE}/circuits/runs", json={"circuit_id": name, "etag": etag})
    assert started.status_code == 202, started.json()
    return started.json()["run_id"], follow(client, started.json()["run_id"])


def codes(answer):
    return [d["code"] for d in answer.json()["diagnostics"]]


def leftovers(client):
    return [p for p in client.root.rglob("*") if ".pending-" in p.name]


def test_a_new_project_has_no_circuits_and_a_saved_one_comes_back(client):
    assert client.get(BASE).json()["documents"]["circuits"] == {"etag": "", "data": {"schema_version": "1.0.0", "circuits": []}}
    save(client, document(SERVO))
    assert client.get(BASE).json()["documents"]["circuits"]["data"] == document(SERVO)
    # The old etag does not overwrite what somebody else saved.
    assert client.put(f"{BASE}/documents/circuits", json={"etag": "", "data": document()}).status_code == 409


def test_a_document_that_does_not_keep_its_form_is_not_saved(client):
    twice, foreign, other, spaces = document(SERVO, SERVO), document(SERVO), document(SERVO), document(SERVO)
    foreign["circuits"][0]["diagram"]["sheets"][0]["symbols"][0]["element"] = "nobody"
    other["circuits"][0]["diagram"]["model_id"] = "another"
    for part in spaces["circuits"][0].values():
        part["model_id"] = "with space"
    for data, code in ((twice, "DUPLICATE_ID"), (foreign, "MISSING_LINK"), (other, "MISSING_LINK"), (spaces, "ID_CHARACTERS"), ({}, "SCHEMA_INVALID"), ({"schema_version": "1.0.0", "circuits": [5]}, "SCHEMA_INVALID"),
                       ({"schema_version": "1.0.0", "circuits": [{"model": 5, "diagram": {}}]}, "SCHEMA_INVALID"), ({"schema_version": "1.0.0", "circuits": [{"model": SERVO, "diagram": []}]}, "SCHEMA_INVALID")):
        assert code in codes(save(client, data, 422)), code


def test_an_unfinished_drawing_can_be_saved_and_every_open_end_is_told(client):
    m = copy(SERVO)
    lines = m["systems"][0]["lines"]
    m["systems"][0]["lines"] = lines[:-2]
    m["systems"][0]["elements"].append({"id": "loose", "type": "gain", "parameters": {"gain": 2}})
    data = document(m)
    save(client, data)
    answer = client.post(f"{BASE}/circuits/check", json={"data": data}).json()
    found = answer["circuits"][0]["diagnostics"]
    assert answer["diagnostics"] == [] and {d["code"] for d in found} == {"UNCONNECTED_INPUT"} and len(found) >= 2
    assert {"element_type": "elements", "element_id": f"{m['root_system']}/loose", "field": "in"} in [d["element_ref"] for d in found]
    started = client.post(f"{BASE}/circuits/runs", json={"circuit_id": m["model_id"], "etag": client.get(BASE).json()["documents"]["circuits"]["etag"]})
    assert started.status_code == 422 and codes(started)[0] == "UNCONNECTED_INPUT" and not (client.root / "plant/results").exists()


def test_all_wrong_fields_are_told_together(client):
    m = copy(SERVO)
    for name, kind, fields in (("a", "gain", {"gain": "K_nowhere"}), ("b", "gain", {"wrong": 1}), ("c", "integrator", {"initial": [1, 2, "x"]})):
        m["systems"][0]["elements"].append({"id": name, "type": kind, "parameters": fields})
    found = client.post(f"{BASE}/circuits/check", json={"data": document(m)}).json()["circuits"][0]
    assert {d["element_ref"]["element_id"].rpartition("/")[2] for d in found["diagnostics"]} == {"a", "b", "c"}
    assert [p["id"] for p in found["ports"][m["root_system"]]["a"]] == ["in", "out"]


def test_the_catalogue_is_the_engine(client):
    rows = {r["type"]: r for r in client.get("/api/v1/circuits/elements").json()["elements"]}
    assert set(rows) == set(REGISTRY)
    for name, cls in REGISTRY.items():
        assert [f["name"] for f in rows[name]["fields"]] == list(cls.P), name
    gain = rows["gain"]
    assert gain["ports"] == [{"id": "in", "kind": "input"}, {"id": "out", "kind": "output"}] and gain["group"] and gain["title"]
    answer = client.post("/api/v1/circuits/ports", json={"model": SERVO, "elements": [{"id": "s", "type": "sum", "parameters": {"signs": "+-+"}}]})
    assert [p["kind"] for p in answer.json()["ports"][0]] == ["input"] * 3 + ["output"]
    assert client.post("/api/v1/circuits/ports", json={"model": SERVO, "elements": [{"id": "s", "type": "nothing"}]}).status_code == 422


def test_a_run_through_the_service_is_the_run_of_the_terminal(client, tmp_path):
    etag = save(client, document(SERVO))
    run_id, events = run(client, etag)
    got = client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}").json()
    direct = transient(SERVO, tmp_path / "direct")
    assert got["envelope"]["valid_result"] and got["envelope"]["convergence"] == "converged" and got["freshness"] == "current"
    assert got["envelope"]["input_hash"] == direct["provenance"]["input_hash_sha256"] == got["result"]["provenance"]["input_hash_sha256"]
    assert validate_result(got["result"]) == [] and got["result"]["working"] == direct["working"]
    here, there = (WaveformReader(p / "waveforms") for p in (client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}.waves", tmp_path / "direct"))
    assert np.array_equal(here.read(), there.read()) and not leftovers(client)
    assert got["waveforms"]["rows"] == here.header["rows"] and [s["label"] for s in got["waveforms"]["signals"]] == here.labels
    assert client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}/model").json()["model"] == SERVO
    assert [e["state"] for e in events if e["type"] == "state"] == ["queued", "running"]


def test_moving_a_symbol_or_a_new_name_keeps_the_result_current_and_a_new_value_does_not(client):
    data = document(SERVO)
    run_id, _ = run(client, save(client, data))
    address = f"{BASE}/circuits/{SERVO['model_id']}/runs"

    def fresh():
        return client.get(f"{address}/{run_id}").json()["freshness"], client.get(address).json()["runs"][0]["freshness"]
    data["circuits"][0]["diagram"]["sheets"][0]["symbols"][0]["x"] = 999
    data["circuits"][0]["model"]["name"] = "Another name"
    save(client, data)
    assert fresh() == ("current", "current")
    data["circuits"][0]["model"]["solver"]["stop_s"] *= 2
    save(client, data)
    assert fresh() == ("stale", "stale")
    save(client, document())                               # the circuit is gone, its run can still be read
    assert fresh() == ("stale", "stale")


def test_pages_views_and_csv_hold_the_values_of_the_file(client):
    run_id, _ = run(client, save(client, document(SERVO)))
    address = f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}"
    full = WaveformReader(client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}.waves/waveforms")
    raw, label = full.read(), full.labels[0]
    rows, first = [], 0
    while first is not None:
        page = client.get(f"{address}/rows", params={"first": first, "count": 7}).json()
        rows, first = rows + page["rows"], page["next"]
    assert np.array_equal(np.array(rows), raw) and page["total"] == len(raw)
    a, b = raw[len(raw) // 4, 0], raw[len(raw) // 2, 0]
    inside = np.flatnonzero((raw[:, 0] >= a) & (raw[:, 0] <= b))
    part = raw[inside[0] - 1:inside[-1] + 2]                # and one row on either side, so that the line reaches the edges
    seen = client.get(f"{address}/view", params={"signal": label, "points": 5, "start_s": a, "stop_s": b}).json()["signals"][0]
    assert len(seen["t"]) <= 12 and max(seen["y"]) == part[:, 1].max() and min(seen["y"]) == part[:, 1].min()
    # Readings come from the raw rows of the range alone, whatever the screen shows.
    middle, rows_ = (a + b) / 2, raw[inside]
    got = client.get(f"{address}/readings", params={"signal": [label, full.labels[1]], "start_s": a, "stop_s": b, "at": [middle, 99.0]}).json()["signals"]
    assert [g["label"] for g in got] == full.labels[:2] and got[0]["rows"] == len(rows_)
    assert got[0]["summary"]["maximum"] == rows_[:, 1].max() and got[0]["summary"]["mean"] == pytest.approx(np.trapezoid(rows_[:, 1], rows_[:, 0]) / (rows_[-1, 0] - rows_[0, 0]), rel=1e-12)
    assert got[0]["at"][0]["before"] == pytest.approx(np.interp(middle, raw[:, 0], raw[:, 1]), rel=1e-12) and got[0]["at"][1] == {"t": 99.0, "before": None, "after": None}
    for more in ({"band": 0}, {"band": 2}, {"at": "nan"}, {"start_s": "inf"}):
        assert client.get(f"{address}/readings", params={"signal": label} | more).status_code == 422, more
    assert client.get(f"{address}/view", params={"signal": label, "start_s": "nan"}).status_code == 422
    text = client.get(f"{address}/csv")
    table = list(csv.reader(io.StringIO(text.text)))
    assert table[0][0] == "t in s" and np.array_equal(np.array(table[1:], dtype=float), raw) and "attachment" in text.headers["content-disposition"]
    for more, code in (({"first": -1}, 422), ({"count": 0}, 422), ({"count": 10**6}, 422)):
        assert client.get(f"{address}/rows", params=more).status_code == code
    assert codes(client.get(f"{address}/view", params={"signal": "nobody"})) == ["WAVEFORM_FILE"] == codes(client.get(f"{address}/csv", params={"signal": "nobody"}))
    file = client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}.waves/waveforms.bin"
    whole = file.read_bytes()
    file.write_bytes(b"\x00" * 100 + whole[100:])
    assert codes(client.get(f"{address}/rows")) == ["WAVEFORM_FILE"]


@pytest.mark.parametrize("damage", ["gone", "folder", "short", "last byte", "header gone", "header cut"])
def test_lost_or_damaged_values_are_told_and_never_an_exception(client, damage):
    """Every address that reads the values answers with the run, before a download begins, and without a path of the server."""
    run_id, _ = run(client, save(client, document(SERVO)))
    address = f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}"
    seen = client.get(address).json()["waveforms"]
    label, last = seen["signals"][0]["label"], max(seen["rows"] - 10, 0)
    file = client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}.waves/waveforms.bin"
    head, whole = file.with_suffix(".json"), file.read_bytes()
    if damage.startswith("header"):
        text = head.read_text()
        head.unlink() if damage == "header gone" else head.write_text(text[: len(text) // 2])
    elif damage in ("gone", "folder"):
        file.unlink()
        if damage == "folder":
            file.mkdir()
    else:
        file.write_bytes(whole[:-8] if damage == "short" else whole[:-1] + bytes([whole[-1] ^ 1]))
    for end, params in (("rows", {"first": last, "count": 10}), ("view", {"signal": label}), ("csv", {})):
        r = client.get(f"{address}/{end}", params=params)
        assert r.status_code == 409 and codes(r) == ["WAVEFORM_FILE"], (end, r.text[:200])
        assert str(client.root) not in r.text and run_id in r.text


def test_a_cancelled_run_leaves_nothing_that_looks_like_a_result(client):
    etag = save(client, document(slow()))
    started = client.post(f"{BASE}/circuits/runs", json={"circuit_id": SERVO["model_id"], "etag": etag}).json()
    end = time.monotonic() + 30
    while not any(e["type"] == "progress" for e in client.app.state.v1_jobs.get("plant", started["run_id"]).events) and time.monotonic() < end:
        time.sleep(0.05)
    assert leftovers(client)
    assert client.post(f"{BASE}/runs/{started['run_id']}/cancel").status_code == 202
    envelope = follow(client, started["run_id"])[-1]["envelope"]
    assert envelope["lifecycle"] == "cancelled" and not envelope["valid_result"] and not leftovers(client) and not list(client.root.rglob("*.waves"))
    got = client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{started['run_id']}").json()
    assert got["result"] is None and got["waveforms"] is None
    assert codes(client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{started['run_id']}/rows")) == ["NO_WAVEFORMS"]
    every_address_answers(client, SERVO["model_id"], started["run_id"])


def every_address_answers(client, circuit, run_id):
    """A run without a result: each address that reads it says what is missing and names the run."""
    address = f"{BASE}/circuits/{circuit}/runs/{run_id}"
    for end, code in (("model", "NO_MODEL"), ("rows", "NO_WAVEFORMS"), ("view?signal=x", "NO_WAVEFORMS"), ("readings?signal=x", "NO_WAVEFORMS"), ("csv", "NO_WAVEFORMS")):
        r = client.get(f"{address}/{end}")
        assert r.status_code == 409 and codes(r) == [code] and run_id in r.text, end
    assert codes(client.post(f"{address}/replay")) == ["NO_WAVEFORMS"]


def test_a_run_whose_worker_died_answers_at_every_address(client, monkeypatch):
    etag = save(client, document(SERVO))

    def die(*_, **__):
        raise WorkerError("WORKER_FAILED", "The worker stopped", 500)
    monkeypatch.setattr(type(client.app.state.v1_jobs.runner), "run", die)
    started = client.post(f"{BASE}/circuits/runs", json={"circuit_id": SERVO["model_id"], "etag": etag}).json()
    assert follow(client, started["run_id"])[-1]["envelope"]["lifecycle"] == "failed"
    every_address_answers(client, SERVO["model_id"], started["run_id"])


def test_a_run_that_breaks_off_keeps_its_waveforms_but_is_not_valid(client):
    """x' = x^2 from 1 ends at t = 1. What happened before is evidence."""
    m = copy(SERVO, stop_s=2.0)
    m["systems"][0] |= {"elements": [{"id": "x", "type": "integrator", "parameters": {"initial": 1}}, {"id": "square", "type": "product"}], "lines": [
        {"id": "a", "from": {"element": "x", "port": "out"}, "to": [{"element": "square", "port": "in1"}, {"element": "square", "port": "in2"}]}, {"id": "b", "from": {"element": "square", "port": "out"}, "to": [{"element": "x", "port": "in"}]}]}
    m["record"] = [{"element": "x", "port": "out", "label": "x"}]
    run_id, events = run(client, save(client, document(m)))
    e, got = events[-1]["envelope"], client.get(f"{BASE}/circuits/{m['model_id']}/runs/{run_id}").json()
    assert e["lifecycle"] == "completed" and e["convergence"] == "not_converged" and not e["valid_result"] and e["diagnostics"]
    assert got["result"]["status"] == "failed" and got["waveforms"]["rows"] > 10 and got["waveforms"]["stop_s"] < 1.0001


def test_a_run_ends_by_itself_before_the_time_is_over(tmp_path):
    r = run_circuit(slow(), tmp_path / "a", seconds=1.0)
    assert r["status"] == "partial" and [d["code"] for d in r["diagnostics"]] == ["RUN_STOPPED", "TIME_LIMIT"] and validate_result(r) == []


def test_refusals_come_before_the_engine(client):
    etag = save(client, document(SERVO))
    assert codes(client.post(f"{BASE}/circuits/runs", json={"circuit_id": SERVO["model_id"], "etag": "old"})) == ["STALE_REVISION"]
    assert client.post(f"{BASE}/circuits/runs", json={"circuit_id": "nobody", "etag": etag}).status_code == 404
    for path in ("nobody/runs", f"{SERVO['model_id']}/runs/run-1", "..%2F..%2Fother/runs", f"{SERVO['model_id']}/runs/..%2Frun"):
        assert client.get(f"{BASE}/circuits/{path}").status_code == 404, path
    assert not client.app.state.v1_jobs.jobs


def test_a_stored_run_is_calculated_again_and_compared(client):
    run_id, _ = run(client, save(client, document(SERVO)))
    save(client, document())                               # the project moved on; the run holds its own model
    address = f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}/replay"

    def again():
        job = client.post(address).json()["run_id"]
        follow(client, job)
        return client.get(f"{BASE}/circuits/replay/{job}").json()["result"]
    assert again()["same"] and not leftovers(client)
    base = client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}.waves/waveforms"
    rows = WaveformReader(base).read().copy()
    header = json.loads(base.with_suffix(".json").read_text())
    rows[3, 1] += 1e-9
    data = rows.astype("<f8").tobytes()
    import zlib
    header["chunks"][0]["crc32"] = zlib.crc32(data[: header["chunks"][0]["rows"] * rows.shape[1] * 8])
    base.with_suffix(".bin").write_bytes(data)
    base.with_suffix(".json").write_text(json.dumps(header))
    found = again()
    assert not found["same"] and len(found["differences"]) == 1 and header["signals"][0]["label"] in found["differences"][0]["where"]


def test_what_a_dead_server_left_is_cleared_by_the_next_run(client):
    etag = save(client, document(SERVO))
    old = client.root / f"plant/results/circuit.{SERVO['model_id']}/.pending-run-20260101T000000Z-aaaaaaaa"
    old.mkdir(parents=True)
    (old / "waveforms.bin").write_bytes(b"half")
    run(client, etag)
    assert not old.exists()


def test_reports_of_a_long_run_stay_far_below_the_limit_of_the_worker(monkeypatch, capsys):
    """Five million steps report twenty thousand times. Only a new percentage is passed on, and none is left out or goes back."""
    from qe_api.v1 import circuits

    def long_run(*_, report, **__):
        for k in range(20_000):
            report(k / 19_999)
        report(0.5)
        return {"diagnostics": []}
    monkeypatch.setattr(circuits, "run_circuit", long_run)
    circuits.execute({"model": {}, "folder": ".", "seconds": 1})
    lines = capsys.readouterr().err.splitlines()
    assert [json.loads(line[len(circuits.PROGRESS):])["done"] for line in lines] == list(range(101))


@pytest.mark.parametrize("link", ["results", "case"])
def test_a_linked_result_folder_is_refused_before_anything_outside_is_touched(client, tmp_path_factory, link):
    """A link in the place of a result folder leads out of the project: nothing behind it is deleted, written or read."""
    etag = save(client, document(SERVO))
    run_id, _ = run(client, etag)
    results, outside = client.root / "plant/results", tmp_path_factory.mktemp("outside")
    name = f"circuit.{SERVO['model_id']}"
    place = results if link == "results" else results / name
    place.rename(outside / "moved")
    place.symlink_to(outside / "moved", target_is_directory=True)
    case = outside / "moved" / (name if link == "results" else "")
    precious = case / ".pending-old/precious.txt"
    precious.parent.mkdir()
    precious.write_text("mine")
    before = sorted(str(x) for x in outside.rglob("*"))
    r = client.post(f"{BASE}/circuits/runs", json={"circuit_id": SERVO["model_id"], "etag": etag})
    assert r.status_code == 422 and codes(r) == ["PROJECT_PATH"]
    assert client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}/rows").status_code in (404, 409, 422)
    assert client.post(f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}/replay").status_code in (404, 409, 422)
    assert precious.read_text() == "mine" and sorted(str(x) for x in outside.rglob("*")) == before


def test_two_starts_at_the_same_time_leave_each_other_alone(client, monkeypatch):
    """The folder of a run exists a moment before its job is known. A second start must not take it for one that was left behind."""
    etag, service = save(client, document(SERVO)), client.app.state.v1_jobs
    start, opened, begun = service.start, circuits.CircuitJob.open, []
    second, there = threading.Event(), []

    def slow(job):
        if job.id == begun[0]:
            second.wait(1.0)               # the first one waits here, so that the second can do what it likes
            there.append(job.pending.is_dir())
        start(job)

    def watched(job, *args):
        begun.append(job.id)
        opened(job, *args)
        if len(begun) == 2:
            second.set()
    monkeypatch.setattr(service, "start", slow)
    monkeypatch.setattr(circuits.CircuitJob, "open", watched)
    body, answers = {"circuit_id": SERVO["model_id"], "etag": etag}, []
    threads = [threading.Thread(target=lambda: answers.append(client.post(f"{BASE}/circuits/runs", json=body))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    runs = [r.json()["run_id"] for r in answers]
    assert len(set(runs)) == 2 and there == [True]
    for run_id in runs:
        assert follow(client, run_id)[-1]["envelope"]["lifecycle"] == "completed"
        assert client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs/{run_id}/rows").status_code == 200


DAMAGE = {"no json": "{\"envelope\": ", "a list": "[]", "empty": "{}", "no envelope": "{\"envelope\": null, \"result\": null}", "no hash": "{\"envelope\": {}, \"result\": null}",
          "no run id": "{\"envelope\": {\"input_hash\": \"x\"}, \"result\": null}", "strange result": "{\"envelope\": {\"input_hash\": \"x\", \"run_id\": \"y\"}, \"result\": {\"status\": 1}}", "no text": b"\xff\xfe\x00"}


@pytest.mark.parametrize("damage", [*DAMAGE, "trace"])
def test_a_damaged_result_file_is_told_at_every_address(client, damage):
    """The list of runs and every address of the run answer with a diagnostic that names it, and without a path of the server."""
    etag = save(client, document(SERVO))
    run_id, _ = run(client, etag)
    address = f"{BASE}/circuits/{SERVO['model_id']}/runs"
    file = client.root / f"plant/results/circuit.{SERVO['model_id']}/{run_id}{'.trace' if damage == 'trace' else ''}.json"
    file.chmod(0o644)
    text = "{" if damage == "trace" else DAMAGE[damage]
    file.write_bytes(text if isinstance(text, bytes) else text.encode())
    circuits._read.cache_clear()
    answers = [client.get(f"{address}/{run_id}{end}") for end in ("", "/model", "/rows", "/view?signal=x", "/readings?signal=x", "/csv")] + [client.post(f"{address}/{run_id}/replay")]
    if damage in ("trace", "strange result"):                      # the list shows the envelope only
        assert client.get(address).status_code == 200
    else:
        answers.append(client.get(address))
    for r in answers:
        assert r.status_code == 409 and codes(r) == ["RESULT_FILE"] and str(client.root) not in r.text and SERVO["model_id"] in r.text, r.text[:200]


@pytest.mark.parametrize("link", ["results", "case"])
def test_the_list_of_runs_refuses_a_linked_folder(client, tmp_path_factory, link):
    run(client, save(client, document(SERVO)))
    place, outside = client.root / "plant/results" / ("" if link == "results" else f"circuit.{SERVO['model_id']}"), tmp_path_factory.mktemp("outside")
    place.rename(outside / "moved")
    place.symlink_to(outside / "moved", target_is_directory=True)
    circuits._read.cache_clear()
    r = client.get(f"{BASE}/circuits/{SERVO['model_id']}/runs")
    assert r.status_code == 422 and codes(r) == ["PROJECT_PATH"]


@pytest.mark.parametrize("fault", ["results is a file", "case is a file", "not allowed", "disk full"])
def test_a_folder_that_cannot_be_made_is_told(client, monkeypatch, fault):
    """Neither a run nor a check of a run begins. The answer names the circuit, and no job and no folder stay behind."""
    etag = save(client, document(SERVO))
    run_id, _ = run(client, etag)
    base, results = f"{BASE}/circuits", client.root / "plant/results"
    jobs_before = set(client.app.state.v1_jobs.jobs)
    if fault == "results is a file":
        results.rename(client.root / "elsewhere")
        results.write_text("")
    elif fault == "case is a file":
        (results / f"circuit.{SERVO['model_id']}").rename(client.root / "elsewhere")
        (results / f"circuit.{SERVO['model_id']}").write_text("")
    else:
        make = Path.mkdir

        def refuse(path, *args, **kwargs):
            if circuits.PENDING in path.name:
                raise PermissionError(13, "Permission denied", str(path)) if fault == "not allowed" else OSError(28, "No space left on device", str(path))
            return make(path, *args, **kwargs)
        monkeypatch.setattr(Path, "mkdir", refuse)
        r = client.post(f"{base}/{SERVO['model_id']}/runs/{run_id}/replay")
        assert r.status_code == 409 and codes(r) == ["RESULT_FOLDER"]
    r = client.post(f"{base}/runs", json={"circuit_id": SERVO["model_id"], "etag": etag})
    assert r.status_code == 409 and codes(r) == ["RESULT_FOLDER"] and SERVO["model_id"] in r.text and str(client.root) not in r.text
    assert set(client.app.state.v1_jobs.jobs) == jobs_before and not list(client.root.rglob(f"{circuits.PENDING}*"))


def test_a_result_that_cannot_be_stored_names_the_reason_and_no_path(client, monkeypatch):
    from qe_core.results import ResultStore

    def full(self, *_):
        raise OSError(28, "No space left on device", str(self.project))
    etag = save(client, document(SERVO))
    monkeypatch.setattr(ResultStore, "save", full)
    started = client.post(f"{BASE}/circuits/runs", json={"circuit_id": SERVO["model_id"], "etag": etag}).json()
    envelope = follow(client, started["run_id"])[-1]["envelope"]
    (note,) = envelope["diagnostics"]
    assert envelope["lifecycle"] == "failed" and note["code"] == "RESULT_WRITE" and "No space left" in note["message"] and str(client.root) not in note["message"]
