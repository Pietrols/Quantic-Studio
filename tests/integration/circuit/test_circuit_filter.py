"""The low pass with all instruments: closed formulas, and the same readings in terminal and service (WP-6.26)."""
import json
import math
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_circuit.project import check_document, run_circuit
from qe_cli.main import main

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/circuit_filter"
DOCUMENT = json.loads((EXAMPLE / "circuits.json").read_text(encoding="utf-8"))
MODEL = DOCUMENT["circuits"][0]["model"]
BASE = "/api/v1/projects/filter"


def values(result):
    return {(i["element"].partition("/")[2], r["of"], r["name"]): r["value"] for i in result["values"]["instruments"] for r in i["rows"]}


def test_the_drawing_has_no_message():
    assert check_document(DOCUMENT)[0][0]["diagnostics"] == []


def test_the_readings_are_those_of_the_formulas_with_every_load(tmp_path):
    """The load at the output: 1 Mohm and 14 pF twice, 10 Mohm and 100 pF once. At the input: the generator with 50 ohm, and 1 Mohm twice."""
    g, c = 2 / 1e6 + 1 / 1e7, 10e-9 + 2 * 14e-12 + 100e-12
    r = 10e3 + 0.037
    w = 2 * math.pi * 1000
    out = 1 / (g + 1j * w * c)
    into = 2 / 1e6 + 1j * w * 2 * 14e-12
    branch = 1 / (r + out)
    vin = 5 / math.sqrt(2) / (1 + 50 * (into + branch))
    current, vout = vin * branch, vin * branch * out
    found = values(run_circuit(MODEL, tmp_path))
    assert found["PM1", "voltage", "Effective"] == pytest.approx(abs(vin), rel=3e-4) and found["AM1", "", "Effective"] == pytest.approx(abs(current), rel=3e-4)
    assert found["VM1", "", "Effective"] == found["OSC1", "ch2", "Effective"] == pytest.approx(abs(vout), rel=3e-4)
    power = (vin * current.conjugate()).real
    assert found["PM1", "", "Active power"] == pytest.approx(power, rel=5e-4) and found["PM1", "", "Power factor"] == pytest.approx(power / abs(vin) / abs(current), rel=3e-4)
    sweep = values(run_circuit(MODEL, tmp_path, study="ac"))
    assert sweep["BP1", "", "Upper corner frequency"] == pytest.approx(1 / (2 * math.pi * c * 1 / (g + 1 / r)), rel=1e-4)
    assert sweep["BP1", "", "Greatest size"] == pytest.approx(-20 * math.log10(1 + r * g), abs=1e-3)


def test_terminal_and_service_give_the_same_readings_for_every_study(tmp_path, capsys):
    (tmp_path / "projects").mkdir()
    client = TestClient(create_app(tmp_path / "projects"), base_url="http://127.0.0.1")
    assert client.post("/api/v1/projects", json={"name": "filter", "frequency_hz": 50}).status_code == 201
    etag = client.get(BASE).json()["documents"]["circuits"]["etag"]
    etag = client.put(f"{BASE}/documents/circuits", json={"etag": etag, "data": DOCUMENT}).json()["etag"]
    name = MODEL["model_id"]
    for study in ("operating_point", "ac", "transient"):
        run = client.post(f"{BASE}/circuits/runs", json={"circuit_id": name, "etag": etag, "study": study}).json()["run_id"]
        place = f"{BASE}/circuits/{name}/runs"
        for _ in range(600):
            if client.get(f"{place}/{run}").status_code == 200:
                break
            time.sleep(0.05)
        stored = client.get(f"{place}/{run}").json()
        assert stored["envelope"]["command_id"] == study and stored["envelope"]["valid_result"] and stored["freshness"] == "current"
        assert (stored["waveforms"] is None) == (study != "transient")
        if study != "transient":
            assert client.get(f"{place}/{run}/view", params={"signal": "x"}).status_code == 409
        out = tmp_path / study
        assert main(["circuit", "run", str(EXAMPLE), "--study", study, "--out", str(out)]) == 0
        printed = capsys.readouterr().out
        assert json.loads((out / "results.json").read_text(encoding="utf-8"))["result"]["values"]["instruments"] == stored["result"]["values"]["instruments"]
        assert all(row["text"] in printed for i in stored["result"]["values"]["instruments"] for row in i["rows"])
        assert (out / "report.md").exists() == (study == "transient")
    assert len(client.get(f"{BASE}/circuits/{name}/runs").json()["runs"]) == 3
    assert client.post(f"{BASE}/circuits/runs", json={"circuit_id": name, "etag": etag, "study": "noise"}).status_code == 422


def test_a_study_that_does_not_suit_fails_by_name_and_leaves_no_old_report(tmp_path, capsys):
    data = json.loads(json.dumps(DOCUMENT))
    system = data["circuits"][0]["model"]["systems"][0]
    system["elements"] = [e for e in system["elements"] if e["id"] != "BP1"]
    for node in system["nodes"]:
        node["terminals"] = [t for t in node["terminals"] if t["element"] != "BP1"]
    data["circuits"][0]["diagram"]["sheets"] = []
    (tmp_path / "circuits.json").write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.md").write_text("old", encoding="utf-8")
    assert main(["circuit", "run", str(tmp_path), "--study", "ac", "--out", str(out)]) == 1
    printed = capsys.readouterr()
    assert "NO_INSTRUMENT" in printed.out + printed.err and not (out / "report.md").exists()
