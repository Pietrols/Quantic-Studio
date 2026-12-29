import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from qe_api.app import create_app


def test_event_preview_is_bounded_hashed_and_read_only(tmp_path):
    folder = tmp_path / "starter"
    shutil.copytree(Path("apps/web/e2e/plc/fixture"), folder)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    request = {"project_path": "starter", "study_id": "starter-scan"}
    url = "/api/studies/run"
    original = client.post(url, json=request).json()
    assert not original["preview"]
    rows = original["input_events"]
    for row in rows:
        row["values"]["permissive"] = False
    request["event_preview"] = rows
    response = client.post(url, json=request)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["preview"] and "Unsaved input-event preview" in changed["report_markdown"]
    assert any(s["outputs"]["Coil"] for s in original["result"]["scans"])
    assert not any(s["outputs"]["Coil"] for s in changed["result"]["scans"])
    old, new = [r["result"]["execution"]["input_files"] for r in (original, changed)]
    assert old[0] == new[0] and old[1] != new[1] and old[2] != new[2]
    rows[0]["time_ms"] = 1
    assert client.post(url, json=request).status_code == 422
    rows[0]["time_ms"] = 0
    rows[0]["values"]["start"] = "false"
    assert client.post(url, json=request).status_code == 422
    assert before == {p.name: p.read_bytes() for p in folder.iterdir()}
