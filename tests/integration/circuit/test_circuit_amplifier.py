"""The amplifier that is drawn in the browser, against a netlist typed by hand and against paper and pencil (WP-6.25)."""
import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_circuit.circuit.netlist import read
from qe_circuit.circuit.studies import ac, operating_point
from qe_circuit.project import check_document
from qe_cli.main import main

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/circuit_amplifier"
DOCUMENT = json.loads((EXAMPLE / "circuits.json").read_text(encoding="utf-8"))
MODEL = DOCUMENT["circuits"][0]["model"]
NETLIST = """The same stage as text
V2 supply 0 DC 12
V1 in 0 DC 0 AC 1 SIN(0 5m 1k)
R1 in a 600
C1 a base 10u
R2 supply base 47k
R3 base 0 10k
R4 supply out 4.7k
R5 emitter 0 1k
C2 emitter 0 100u
Q1 out base emitter QTEACH
.model QTEACH NPN (IS=1e-14 BF=200)
.tran 10u 10m
.end
"""


def points(result):
    return {p["label"]: p["value"] for p in result["values"]["points"]}


def test_the_drawing_is_sound_and_has_the_operating_point_of_the_netlist():
    assert check_document(DOCUMENT)[0][0]["diagnostics"] == []
    drawn, typed = points(operating_point(MODEL)), points(operating_point(read(NETLIST).model))
    for name in ("v(base)", "v(emitter)", "v(out)", "v(supply)", "i(V2)"):
        assert drawn[name] == pytest.approx(typed[name], rel=1e-9), name


def test_the_operating_point_agrees_with_paper_and_pencil():
    """Divider with its resistance, base current through (beta + 1) R5, and 0.66 V from base to emitter."""
    found = points(operating_point(MODEL))
    vth, rth, beta = 12 * 10e3 / 57e3, 47e3 * 10e3 / 57e3, 200
    vbe = found["v(base)"] - found["v(emitter)"]
    ib = (vth - vbe) / (rth + (beta + 1) * 1e3)
    assert found["v(emitter)"] == pytest.approx((beta + 1) * ib * 1e3, rel=1e-6) and found["v(out)"] == pytest.approx(12 - 4.7e3 * beta * ib, rel=1e-6)
    assert vbe == pytest.approx(0.025852 * math.log(beta * ib / 1e-14), rel=1e-3)          # the diode law at 27 degrees Celsius


def test_the_gain_agrees_with_the_small_signal_formula():
    model = json.loads(json.dumps(MODEL))
    next(e for e in model["systems"][0]["elements"] if e["id"] == "V1")["parameters"]["ac"] = 1
    curve = next(c for c in ac(model, [20e3])["values"]["curves"] if c["label"] == "v(out)")          # far above the corner of the capacitors
    gm = (12 - points(operating_point(MODEL))["v(out)"]) / 4.7e3 / 0.0258649
    into = 1 / (1 / 47e3 + 1 / 10e3 + gm / 200)
    assert math.hypot(curve["real"][0], curve["imaginary"][0]) == pytest.approx(gm * 4.7e3 * into / (into + 600), rel=2e-3)


def test_the_list_of_parts_is_the_same_in_terminal_and_api(tmp_path, capsys):
    assert main(["circuit", "bill", str(EXAMPLE)]) == 0
    printed = capsys.readouterr().out
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    answer = client.post("/api/v1/circuits/bill", params={"format": "csv"}, json={"model": MODEL})
    assert answer.text == printed and "1,R4,Resistor,4.7 k\u03a9" in printed and "GND" not in printed and len(printed.splitlines()) == 11
    rows = client.post("/api/v1/circuits/bill", json={"model": MODEL}).json()["parts"]
    assert sum(r["quantity"] for r in rows) == 10
    broken = json.loads(json.dumps(MODEL))
    del broken["systems"][0]["elements"][1]["parameters"]["resistance"]
    assert client.post("/api/v1/circuits/bill", json={"model": broken}).json()["diagnostics"][0]["element_ref"]["element_id"] == "main/R1"


def test_a_warning_does_not_stop_a_run_and_a_missing_ground_does(tmp_path, capsys):
    data = json.loads(json.dumps(DOCUMENT))
    model = data["circuits"][0]["model"]
    model["systems"][0]["elements"].append({"id": "R9", "type": "resistor", "parameters": {"resistance": 1000}})
    data["circuits"][0]["diagram"]["sheets"][0]["symbols"].append({"element": "R9", "x": 0, "y": 300})
    model["systems"][0]["nodes"][0]["terminals"].append({"element": "R9", "port": "p"})
    model["solver"]["stop_s"] = 1e-3
    (tmp_path / "circuits.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["circuit", "check", str(tmp_path)]) == 0 and "0 errors, 1 warnings" in capsys.readouterr().out
    assert main(["circuit", "run", str(tmp_path), "--out", str(tmp_path / "out")]) == 0
    capsys.readouterr()
    model["systems"][0]["elements"] = [e for e in model["systems"][0]["elements"] if e["type"] != "ground"]
    data["circuits"][0]["diagram"]["sheets"] = []
    for node in model["systems"][0]["nodes"]:
        node["terminals"] = [t for t in node["terminals"] if not t["element"].startswith("GND")]
    (tmp_path / "circuits.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["circuit", "check", str(tmp_path)]) == 2 and main(["circuit", "run", str(tmp_path)]) == 2
    assert "NO_GROUND" in capsys.readouterr().err
