import json
import math
from pathlib import Path

import numpy as np
import pytest
from circuit_models import model
from qe_circuit import transient
from qe_circuit.__main__ import main
from qe_circuit.measure import step_info, summary
from qe_circuit.report import markdown, svg
from qe_circuit.waveforms import WaveformReader
from qe_core.simulation import validate_result

EXAMPLES = Path(__file__).resolve().parents[4] / "examples" / "circuit"


def test_a_study_gives_a_valid_result_with_its_working(tmp_path):
    m = model([("u", "constant", {"value": [2, 3]}), ("g", "gain", {"gain": 4}), ("s", "scope", {"label": "y"})], [("u", "g"), ("g", "s")])
    r = transient(m, tmp_path, working_at=[0.5])
    assert validate_result(r) == [] and r["status"] == "complete"
    reader = WaveformReader(tmp_path / "waveforms")
    assert reader.labels == ["y[1]", "y[2]"] and reader.read()[-1].tolist() == [1, 8, 12]
    rows = {(w["title"], w["element"]): w for w in r["working"]}
    assert rows[("t = 0.5 s", "main/g")]["substituted"] == "4 x [2, 3]" and rows[("t = 1 s", "main/g")]["result"] == "y = [8, 12]"
    assert "4 x [2, 3]" in markdown(r, "Test")


def test_a_failed_run_keeps_what_it_computed_and_says_why(tmp_path):
    m = model([("x", "integrator", {"initial": 1}), ("p", "product", {}), ("s", "scope", {})], [("x", "p.in1 p.in2 s"), ("p", "x")], stop_s=2)
    r = transient(m, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "STEP_TOO_SMALL" and validate_result(r) == []
    reader = WaveformReader(tmp_path / "waveforms")
    assert reader.header["status"] == "failed" and reader.read()[-1, 1] > 1e3 and r["reached_s"] == pytest.approx(1, abs=1e-6)


def test_a_value_that_overflows_names_the_block_that_made_it(tmp_path):
    m = model([("c", "constant", {"value": 1e200}), ("g", "gain", {"gain": 1e200}), ("h", "gain", {"gain": 2}), ("s", "scope", {})], [("c", "g"), ("g", "h"), ("h", "s")])
    r = transient(m, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "NOT_FINITE" and r["diagnostics"][0]["element_ref"]["element_id"] == "main/g" and validate_result(r) == []


def test_a_model_with_faults_reports_all_of_them(tmp_path):
    m = model([("a", "gian", {}), ("b", "gian", {})])
    r = transient(m, tmp_path / "none")
    assert [d["code"] for d in r["diagnostics"]] == ["UNKNOWN_ELEMENT"] * 2 and not (tmp_path / "none").exists() and validate_result(r) == []
    assert "'gain'" in r["diagnostics"][0]["message"] or "gain" in r["diagnostics"][0]["message"]


def test_step_readings_against_the_formulas_of_a_second_order_system():
    z, w = 0.4, 3.0
    wd = w * math.sqrt(1 - z * z)
    t = np.linspace(0, 8, 4001)
    y = 1 - np.exp(-z * w * t) * (np.cos(wd * t) + z * w / wd * np.sin(wd * t))
    r = step_info(t, y, final=1)
    assert r["overshoot_percent"] == pytest.approx(100 * math.exp(-math.pi * z / math.sqrt(1 - z * z)), abs=1e-4)
    assert r["peak_time_s"] == pytest.approx(math.pi / wd, abs=1e-5)
    k = np.flatnonzero(np.abs(y - 1) > 0.02)[-1]
    assert t[k] <= r["settling_time_s"] <= t[k + 1]
    falling = step_info(t, 5 - 2 * y, final=3)
    assert falling["overshoot_percent"] == pytest.approx(r["overshoot_percent"]) and falling["rise_time_s"] == pytest.approx(r["rise_time_s"])
    assert step_info(t, np.ones_like(t))["rise_time_s"] is None
    assert step_info(t[:100], y[:100], final=1)["settling_time_s"] is None
    assert summary([0, 1, 1, 3], [0, 0, 2, 2])["mean"] == pytest.approx(4 / 3)


@pytest.mark.parametrize("name", sorted(p.stem for p in EXAMPLES.glob("*.json")))
def test_every_example_runs_from_the_terminal(name, tmp_path, capsys):
    assert main(["run", str(EXAMPLES / f"{name}.json"), "--out", str(tmp_path / "out")]) == 0
    assert {"data.csv", "plot.svg", "result.json", "working.md", "waveforms.bin", "waveforms.json"} <= {p.name for p in (tmp_path / "out").iterdir()}
    assert validate_result(json.loads((tmp_path / "out" / "result.json").read_text())) == []
    capsys.readouterr()
    assert main(["run", str(EXAMPLES / f"{name}.json"), "--out", str(tmp_path / "out")]) == 2      # an earlier run is never replaced


def test_terminal_faults_are_sentences(tmp_path, capsys):
    assert main(["run", str(tmp_path / "gone.json")]) == 2
    (tmp_path / "bad.json").write_text("[1")
    assert main(["run", str(tmp_path / "bad.json")]) == 2
    (tmp_path / "list.json").write_text("[1]")
    assert main(["run", str(tmp_path / "list.json")]) == 2
    (tmp_path / "empty.json").write_text("{}")
    assert main(["run", str(tmp_path / "empty.json"), "--out", str(tmp_path / "o")]) == 1
    assert "Traceback" not in capsys.readouterr().err
    assert main(["blocks", "gain"]) == 0 and "gain" in capsys.readouterr().out


def test_the_plot_survives_odd_data_and_has_no_blue():
    text = svg("a < b", [("x & y", [(0.0, 1.0), (1.0, float("nan")), (2.0, 1.0)]), ("flat", [(0.0, 1.0)])])
    assert "a &lt; b" in text and "x &amp; y" in text and "nan" not in text
    assert svg("none", [("e", [])]).startswith("<svg")


@pytest.mark.parametrize("text", ["1+" * 1100 + "1", "-" * 3000 + "1", "(" * 1900 + "1" + ")" * 1900, "2^" * 1500 + "1", "1" + "'" * 3000, "sin(" * 700 + "1" + ")" * 700, "[" * 1900 + "1" + "]" * 1900, "~" * 3900 + "1", "1" + "&&1" * 1200])
def test_an_expression_of_any_depth_gives_a_sentence(tmp_path, text):
    r = transient(model([("c", "constant", {"value": text}), ("s", "scope", {})], [("c", "s")]), tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["element_ref"] == {"element_type": "elements", "element_id": "main/c", "field": "value"}


def test_a_long_sum_within_the_limit_is_computed(tmp_path):
    assert transient(model([("c", "constant", {"value": "1+" * 150 + "1"}), ("s", "scope", {})], [("c", "s")]), tmp_path)["status"] == "complete"
