"""A complete year must fit the default time and size limits of the local API."""
import csv
import hashlib
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app

ROOT = Path(__file__).resolve().parents[3]


def stamp(time):
    return time.isoformat().replace("+00:00", "Z")


def test_full_year_runs_through_the_api_with_default_limits(tmp_path):
    folder = tmp_path / "year"
    shutil.copytree(ROOT / "examples/pv/fixed_tilt", folder)
    weather, request = (json.loads((folder / name).read_bytes()) for name in ("weather.json", "yield.json"))
    start, hour = datetime(2023, 1, 1, tzinfo=UTC), timedelta(hours=1)
    with (ROOT / "tests/fixtures/pv/synthetic_year_2023.csv").open(newline="") as stream:
        rows = list(csv.reader(line for line in stream if line[0].isdigit()))
    weather["time_axis"]["origin"] = request["execution"]["time_axis"]["origin"] = stamp(start)
    weather["samples"] = [{
        "time": stamp(start + k * hour), "end_time": stamp(start + (k + 1) * hour),
        "values": {name: {"value": int(value), "status": "valid", "diagnostics": []}
                   for name, value in zip(("ghi", "dni", "dhi", "temp"), row, strict=True)}}
        for k, row in enumerate(rows)]
    request["execution"]["stop_time_s"] = 3600 * len(rows)
    raw = json.dumps(weather, separators=(",", ":")).encode()
    request["weather"]["sha256"] = hashlib.sha256(raw).hexdigest()
    (folder / "weather.json").write_bytes(raw)
    (folder / "yield.json").write_text(json.dumps(request))
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    response = client.post("/api/studies/run", json={"project_path": "year", "study_id": "yield-study"})
    assert response.status_code == 200, response.json()
    body = response.json()
    result = body["result"]
    power = [row["values"]["site.ac_power_w"]["value"] for row in result["execution"]["series"]["samples"]]
    assert result["coverage"]["valid_intervals"] == 8760
    assert result["annual"]["ac_energy_wh"] == pytest.approx(sum(power), rel=1e-12)
    assert "Annual AC energy: " in body["report_markdown"] and "Not reported" not in body["report_markdown"]
