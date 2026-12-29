"""The qe power command on the authored plant example."""
import json
from pathlib import Path

import pytest
from qe_cli.main import main

PLANT = Path("examples/power_v1")


def run(tmp_path, study, *extra, network=PLANT / "network.json"):
    return main(["power", study, str(network), "--study-command", str(PLANT / f"{study}.json"), "--out", str(tmp_path), *extra])


@pytest.mark.parametrize("study,title", [("loadflow", "# Load flow report"), ("contingency", "# Contingency report"), ("shortcircuit", "# Short-circuit report")])
def test_study_writes_results_and_pdf(tmp_path, study, title):
    assert run(tmp_path, study, "--report-format", "pdf") == 0
    assert (tmp_path / "report.md").read_text().startswith(title)
    assert (tmp_path / "report.pdf").read_bytes().startswith(b"%PDF")
    assert json.loads((tmp_path / "results.json").read_text())["provenance"]["engine"] == "qe_power.native"
    assert run(tmp_path, study) == 0 and not (tmp_path / "report.pdf").exists()


def test_scenario_changes_the_study(tmp_path):
    assert run(tmp_path, "loadflow", "--scenario", "T1-out") == 0
    result = json.loads((tmp_path / "results.json").read_text())
    assert "T1" not in {b["element_id"] for b in result["branches"]}


def test_failed_and_invalid_studies_have_different_exit_codes(tmp_path, capsys):
    network = json.loads((PLANT / "network.json").read_text())
    network["loads"][0]["p_mw"] = 900
    path = tmp_path / "network.json"
    path.write_text(json.dumps(network))
    assert run(tmp_path / "a", "loadflow", network=path) == 1
    assert "No solution is reported" in (tmp_path / "a/report.md").read_text()
    network["loads"][0]["bus"]["terminal"] = "nowhere"
    path.write_text(json.dumps(network))
    assert run(tmp_path / "b", "loadflow", network=path) == 2
    assert "concentrator" in capsys.readouterr().err and not (tmp_path / "b").exists()
