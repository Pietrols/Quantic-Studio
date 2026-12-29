"""Intentional program faults reach the user as named diagnostics, through API and CLI."""
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_cli.main import run_study
from qe_report import VoltageLimits

ROOT = Path(__file__).resolve().parents[3]
GOOD = "Coil := (Start OR Coil) AND NOT Stop AND Permissive AND OverloadOk;\n"


def project(tmp_path, body):
    folder = tmp_path / "starter"
    shutil.copytree(ROOT / "apps/web/e2e/plc/fixture", folder)
    model = json.loads((folder / "starter.json").read_bytes())
    model["program"]["body"] = body
    (folder / "starter.json").write_text(json.dumps(model))
    return folder


@pytest.mark.parametrize("body,position", [
    (GOOD + "Fault := ;\n", "2"),
    (GOOD + "Fault := Missing;\n", "2"),
    (GOOD + "FbTimer(IN := Coil, PT := T#-200ms);\nFault := FbTimer.Q;\n", "2"),
])
def test_program_faults_are_named_with_their_line(tmp_path, body, position):
    folder = project(tmp_path, body)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    response = client.post("/api/studies/run", json={"project_path": "starter", "study_id": "starter-scan"}).json()
    diagnostics = response.get("diagnostics") or response["result"]["execution"]["diagnostics"]
    assert diagnostics and any(position in d["element_ref"]["field"] + d["message"] for d in diagnostics), diagnostics
    if "result" in response:
        assert response["result"]["execution"]["status"] in {"failed", "partial"}
    assert run_study(folder, "starter-scan", "pandapower", VoltageLimits()) != 0
    assert before == {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def test_interlock_beats_the_start_command_at_every_scan(tmp_path):
    folder = project(tmp_path, GOOD)
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    request = {"project_path": "starter", "study_id": "starter-scan"}
    rows = client.post("/api/studies/run", json=request).json()["input_events"]
    for row in rows:
        row["values"].update(start=True, permissive=True, stop=True)
    result = client.post("/api/studies/run", json=request | {"event_preview": rows}).json()["result"]
    assert result["scans"] and not any(scan["outputs"]["Coil"] for scan in result["scans"])
