"""One control loop in terminal and API: the same fingerprint, the same rows, the same readings, the same report (WP-6.09)."""
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_circuit.waveforms import WaveformReader
from qe_cli.main import main
from qe_core.simulation import fingerprint

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "tests" / "benchmarks")]
from private_examples import near, private  # noqa: E402
from private_fixtures import load_private_fixture  # noqa: E402

EXAMPLE, NAME = ROOT / "examples/control_servo", "servo-position-loop"


def test_terminal_and_api_give_the_same_record(tmp_path, capsys):
    shutil.copytree(EXAMPLE, tmp_path / "projects/servo")
    out = tmp_path / "out"
    assert main(["circuit", "check", str(EXAMPLE)]) == 0
    assert main(["circuit", "run", str(EXAMPLE), "--goal", "position=1", "--report-format", "pdf", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    client = TestClient(create_app(tmp_path / "projects"), base_url="http://127.0.0.1")
    base = "/api/v1/projects/servo"
    etag = client.get(base).json()["documents"]["circuits"]["etag"]
    run_id = client.post(f"{base}/circuits/runs", json={"circuit_id": NAME, "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{base}/runs/{run_id}/events").text
    address = f"{base}/circuits/{NAME}/runs/{run_id}"
    web, own = client.get(address).json(), json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert web["envelope"]["input_hash"] == own["envelope"]["input_hash"] == fingerprint(json.loads((ROOT / f"examples/circuit/{NAME}.json").read_text(encoding="utf-8")))
    assert web["result"]["working"] == own["result"]["working"]
    rows = client.get(f"{address}/rows", params={"count": 20000}).json()["rows"]
    assert np.array_equal(np.array(rows), WaveformReader(out / "waveforms").read())
    # The readings of the scope are those of the terminal and of both reports.
    step = client.get(f"{address}/readings", params={"signal": "position", "final": 1}).json()["signals"][0]["step"]
    assert f"overshoot {step['overshoot_percent']:.6g} %, peak after {step['peak_time_s']:.6g} s, rise time {step['rise_time_s']:.6g} s, settling time {step['settling_time_s']:.6g} s" in printed
    page = client.get(f"{address}/report", params={"goal": "position=1"})
    assert page.content[:4] == b"%PDF" == (out / "report.pdf").read_bytes()[:4] and page.headers["content-disposition"].endswith('.pdf"')
    text = client.get(f"{address}/report", params={"goal": "position=1", "format": "markdown"}).text
    origin = re.compile(r"Engine .*\n")
    assert origin.sub("", text) == origin.sub("", (out / "report.md").read_text(encoding="utf-8")) and f"| {step['overshoot_percent']:.6g} % |" in text
    for goal in ("position", "=1", "position=x", "position=inf"):
        assert client.get(f"{address}/report", params={"goal": goal}).json()["diagnostics"][0]["code"] == "GOAL", goal
    assert client.get(f"{address}/report", params={"goal": "nobody=1"}).status_code == 409


def test_an_older_run_is_exported_only_when_that_is_meant(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "servo")
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    base, found = "/api/v1/projects/servo", client.get("/api/v1/projects/servo").json()["documents"]["circuits"]
    run_id = client.post(f"{base}/circuits/runs", json={"circuit_id": NAME, "etag": found["etag"]}).json()["run_id"]
    client.get(f"{base}/runs/{run_id}/events")
    found["data"]["circuits"][0]["model"]["parameters"][2]["value"] = 5
    assert client.put(f"{base}/documents/circuits", json={"etag": found["etag"], "data": found["data"]}).status_code == 200
    address = f"{base}/circuits/{NAME}/runs/{run_id}/report"
    assert client.get(address).json()["diagnostics"][0]["code"] == "STALE_RESULT"
    assert "OLDER INPUTS" in client.get(address, params={"allow_stale": True, "format": "markdown"}).text


def test_the_terminal_refuses_and_leaves_an_earlier_record_alone(tmp_path, capsys):
    shutil.copytree(EXAMPLE, tmp_path / "p")
    out, file = tmp_path / "out", tmp_path / "p/circuits.json"
    assert main(["circuit", "run", str(tmp_path / "p"), "--out", str(out)]) == 0
    before = (out / "results.json").read_bytes()
    data = json.loads(file.read_text(encoding="utf-8"))
    for args, code in ((["--circuit", "nobody"], "UNKNOWN_CIRCUIT"), (["--goal", "position"], "INPUT_READ"), (["--goal", "nobody=1"], "REPORT_EXPORT"), (["--band", "3"], "INPUT_READ")):
        assert main(["circuit", "run", str(tmp_path / "p"), "--out", str(out), *args]) == 2
        assert code in capsys.readouterr().err
    model = data["circuits"][0]["model"]
    model["systems"][0]["lines"] = model["systems"][0]["lines"][1:]
    file.write_text(json.dumps(data), encoding="utf-8")
    assert main(["circuit", "check", str(tmp_path / "p")]) == 2 and main(["circuit", "run", str(tmp_path / "p"), "--out", str(out)]) == 2
    assert "UNCONNECTED_INPUT" in capsys.readouterr().err
    file.write_text("{", encoding="utf-8")
    assert main(["circuit", "check", str(tmp_path / "p")]) == 2
    assert (out / "results.json").read_bytes() == before and not (out / ".pending").exists()


def test_a_run_that_breaks_off_has_a_record_that_says_so(tmp_path):
    data = json.loads((EXAMPLE / "circuits.json").read_text(encoding="utf-8"))
    system = data["circuits"][0]["model"]["systems"][0]
    # The sum feeds back with the wrong sign and without a limit: x' = x^2.
    system["elements"] = [{"id": "x", "type": "integrator", "parameters": {"initial": 1}}, {"id": "square", "type": "product"}, {"id": "look", "type": "scope", "parameters": {"label": "x"}}]
    system["lines"] = [{"id": "l0", "from": {"element": "x", "port": "out"}, "to": [{"element": "square", "port": "in1"}, {"element": "square", "port": "in2"}, {"element": "look", "port": "in"}]}, {"id": "l1", "from": {"element": "square", "port": "out"}, "to": [{"element": "x", "port": "in"}]}]
    data["circuits"][0]["diagram"]["sheets"] = []
    (tmp_path / "circuits.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["circuit", "run", str(tmp_path), "--out", str(tmp_path / "out"), "--report-format", "pdf"]) == 1
    assert "ENDED BEFORE ITS STOP TIME" in (tmp_path / "out/report.md").read_text(encoding="utf-8")


@private
def test_the_printed_example_through_the_whole_slice(tmp_path):
    """Ogata, Modern Control Engineering, Example 5-2: pass or fail only (AGENTS.md rule 6)."""
    book = load_private_fixture("circuits-control.json")["ogata-5-2"]
    data = json.loads((EXAMPLE / "circuits.json").read_text(encoding="utf-8"))
    model = data["circuits"][0]["model"]
    for p in model["parameters"]:
        p["value"] = book[p["name"]]
    model["solver"] |= {"stop_s": 10, "max_step_s": 0.01}
    (tmp_path / "circuits.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["circuit", "run", str(tmp_path), "--goal", "position=1", "--out", str(tmp_path / "out")]) == 0
    text = (tmp_path / "out/report.md").read_text(encoding="utf-8")
    overshoot, peak = (float(re.search(rf"\| {name} \|.*\| ([\d.e-]+) [%s]+ \|", text)[1]) for name in ("Overshoot", "Peak after"))
    for name, found in (("overshoot", overshoot / 100), ("peak_time", peak)):
        near(name, found, book[name], book["half"][name])
