"""The level transmitter example: its study times worked by hand, and the same numbers through the API, the command line, a replay and the report (WP-5.14)."""
import json
import math
import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_cli.main import main as qe
from qe_core.results import ResultStore
from qe_plc.run import check_document, run_study

EXAMPLE = Path(__file__).resolve().parents[3] / "examples/automation/plc_level"
BASE = "/api/v1/projects/plant"


def look(change=lambda document: None, remarks=([], [])):
    document = json.loads((EXAMPLE / "automation.json").read_text(encoding="utf-8"))
    change(document)
    assert check_document(document) == []
    for study, expected in zip(document["studies"], remarks):
        result, trace, found = run_study(document["model"], study)
        assert result["status"] == "complete" and [d.code for d in found] == expected
        yield result, {s["name"]: s["changes"] for s in trace["signals"]}


def test_the_broken_wire_and_the_connection_that_stops():
    (wire, one), (silent, two) = look()
    # 2.0 m is raw 4000 + 16000 * 2 / 4; then 3.2 m, 2.5 m, no current, 2.5 m, 3.2 m.
    assert one["LT101 raw"] == [[0, 12000.0], [1000, 16800.0], [4000, 14000.0], [5000, 0.0], [6500, 14000.0], [8000, 16800.0]]
    # The filter needs 500 ln(1.2 / 0.2) = 896 ms from 2.0 to 3.0 m and 500 ln(0.7 / 0.2) = 626 ms from 2.5 to 3.0 m. The next scan reads it, and its outputs count one scan later.
    first, second = (1000 + 500 * math.log(1.2 / 0.2), 8000 + 500 * math.log(0.7 / 0.2))
    assert (math.ceil(first / 100), math.ceil(second / 100)) == (19, 87)
    assert one["PumpRun"] == [[0, False], [2000, True], [5100, False], [8800, True]]
    assert one["LT101_Good"] == [[0, True], [5000, False], [6500, True]] and one["LT101 quality"] == [[0, "GOOD"], [5000, "UNDER"], [6500, "GOOD"]]
    assert one["SensorFault"] == [[0, False], [5100, True], [7100, False]]  # the button is pressed at 7000 ms
    row = wire["channels"][0]
    assert (row["bad_ms"], row["first_bad_ms"], row["reasons"]) == (1500, 5000, {"UNDER": 1500})

    # 3.5 m stands still from 2000 ms on and is stale at 5000 ms. The pump runs meanwhile although the sump holds 0.5 m.
    assert two["PumpRun"] == [[0, False], [100, True], [5100, False]] and two["LT101_Level"] == [[0, 3.5], [7000, 0.5]]
    assert two["LT101 quality"] == [[0, "GOOD"], [5000, "STALE"], [7000, "GOOD"]] and silent["channels"][0]["reasons"] == {"STALE": 2000}
    assert two["LI101 raw"] == [[0, 4000.0], [100, 18000.0], [7100, 6000.0]]  # the panel meter shows the last good value for two more seconds


def test_without_the_limit_nobody_would_see_the_broken_wire():
    def change(document):
        del document["model"]["controllers"][0]["io_modules"][0]["channels"][0]["limits"]
    (wire, one), _ = look(change, (["CHANNEL_OUTSIDE"], []))  # only the panel meter, below its 4 mA, would give a hint
    assert one["LT101_Good"] == [[0, True]] and one["SensorFault"] == [[0, False]] and wire["channels"][0]["bad_ms"] == 0
    assert min(value for _, value in one["LT101_Level"]) < 0  # on its way to -1 m, a level that does not exist


def test_command_line_api_replay_and_report_agree(tmp_path):
    root, folder, out = tmp_path / "root", tmp_path / "copy", tmp_path / "out"
    root.mkdir()
    shutil.copytree(EXAMPLE, folder)
    client = TestClient(create_app(root), base_url="http://127.0.0.1")
    client.post("/api/v1/projects", json={"name": "plant", "frequency_hz": 50})
    data = json.loads((EXAMPLE / "automation.json").read_text(encoding="utf-8"))
    etag = client.put(f"{BASE}/documents/automation", json={"etag": "", "data": data}).json()["etag"]
    run_id = client.post(f"{BASE}/automation/runs", json={"study_id": "wire-break", "etag": etag}).json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{run_id}/events").text
    assert qe(["automation", "run", str(folder), "--study", "wire-break", "--out", str(out), "--report-format", "markdown"]) == 0
    here, there = ResultStore(root / "plant").get("automation.wire-break", run_id, None), json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert here["result"] == there["result"] and here["envelope"]["input_hash"] == there["envelope"]["input_hash"] and len(there["result"]["channels"]) == 2
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "## Channels" in report and "| LT101 | GOOD | 1500 | 5000 | UNDER 1500 | 9900 | LT101_Good |" in report
    assert "raw 4000 to 20000 is 0 to 4 m; bad below 3000 or above 21000, then the last good value; filter 500 ms; stale after 3000 ms" in report
    again = client.post(f"{BASE}/automation/studies/wire-break/runs/{run_id}/replay").json()["run_id"]
    assert '"finished"' in client.get(f"{BASE}/runs/{again}/events").text and client.get(f"{BASE}/automation/replay/{again}").json()["result"]["same"]
