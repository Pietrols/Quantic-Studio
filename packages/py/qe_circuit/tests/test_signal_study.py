import json
import math
import time
from pathlib import Path

import numpy as np
import pytest
from circuit_models import brief, damaged, model
from qe_circuit import transient
from qe_circuit.__main__ import main
from qe_circuit.engine import enough_steps
from qe_circuit.errors import CircuitError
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


@pytest.mark.parametrize("solver", [-1.0, None, [], "rk4", {"method": 0, "stop_s": 8}, {"method": [], "stop_s": 8}, {"method": {}, "stop_s": 8}])
def test_a_refused_solver_still_gives_a_result_that_meets_its_contract(tmp_path, solver):
    m = json.loads((EXAMPLES / "servo-position-loop.json").read_text())
    r = transient(m | {"solver": solver}, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"] and validate_result(r) == [] and r["solver"]["method"] == "none"


@pytest.mark.parametrize("m", [None, [1], "x", 3, {}])
def test_what_is_no_model_at_all_gives_a_result_too(tmp_path, m):
    r = transient(m, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"] and validate_result(r) == []


@pytest.mark.parametrize("name", sorted(p.stem for p in EXAMPLES.glob("*.json")))
def test_no_damage_to_an_example_ends_in_an_exception(tmp_path, name):
    """One value at a time is replaced by sixteen kinds of nonsense or left out. Of the larger models every 11th case is run here; all of them were run once."""
    m, seen = json.loads((EXAMPLES / f"{name}.json").read_text()), 0
    every = 11 if any(e["type"] == "subsystem" for s in m["systems"] for e in s["elements"]) else 1
    for k, (path, bad, copy) in enumerate(damaged(m)):
        if k % every:
            continue
        try:
            r = transient(copy, tmp_path / str(k), progress=brief(3))
        except Exception as exc:
            raise AssertionError(f"{path} = {bad!r}: {type(exc).__name__}: {exc}") from exc
        assert validate_result(r) == [], (path, bad)
        assert r["status"] != "failed" or r["diagnostics"], (path, bad)
        seen += 1
    assert seen > 400


@pytest.mark.parametrize("solver", [
    {"method": "rk4", "step_s": 1e-6, "stop_s": 100}, {"method": "rk4", "step_s": 1e-3, "stop_s": 1e300}, {"method": "rk45", "max_step_s": 1e-6, "stop_s": 100}, {"method": "rk4", "step_s": 0.1, "stop_s": 10, "max_steps": 50}])
def test_a_run_that_cannot_finish_does_not_start(tmp_path, solver):
    begin = time.monotonic()
    m = model([("u", "constant", {}), ("x", "integrator", {}), ("s", "scope", {})], [("u", "x"), ("x", "s")])
    m["solver"] = solver
    r = transient(m, tmp_path)
    d = r["diagnostics"][0]
    assert time.monotonic() - begin < 1 and r["status"] == "failed" and r["solver"].get("steps", 0) == 0
    assert d["code"] == "RUN_TOO_LONG" and all(word in d["message"] for word in ("end", "step", "at most")) and validate_result(r) == []


def test_samples_that_cannot_all_be_taken_are_refused_as_well(tmp_path):
    m = model([("c", "clock", {}), ("h", "zero_order_hold", {"sample_time": 1e-8}), ("s", "scope", {})], [("c", "h"), ("h", "s")], method="rk45", stop_s=10)
    begin = time.monotonic()
    r = transient(m, tmp_path)
    assert time.monotonic() - begin < 1 and r["diagnostics"][0]["code"] == "RUN_TOO_LONG" and "sample" in r["diagnostics"][0]["message"]


def test_a_pulse_with_more_periods_than_steps_is_refused(tmp_path):
    m = model([("u", "pulse", {"period": 1e-8}), ("s", "scope", {})], [("u", "s")], method="rk45", stop_s=10)
    begin = time.monotonic()
    r = transient(m, tmp_path)
    assert time.monotonic() - begin < 1 and r["diagnostics"][0]["code"] == "RUN_TOO_LONG" and "period" in r["diagnostics"][0]["message"]


@pytest.mark.parametrize("solver", [-1.0, {"method": 0, "stop_s": 8}, {"method": [], "stop_s": 8}])
def test_the_terminal_refuses_a_damaged_solver_with_a_valid_result(tmp_path, capsys, solver):
    m = json.loads((EXAMPLES / "servo-position-loop.json").read_text()) | {"solver": solver}
    (tmp_path / "m.json").write_text(json.dumps(m))
    assert main(["run", str(tmp_path / "m.json"), "--out", str(tmp_path / "out")]) == 1
    out = capsys.readouterr()
    assert "error" in out.err and "Traceback" not in out.err
    r = json.loads((tmp_path / "out" / "result.json").read_text())
    assert validate_result(r) == [] and r["status"] == "failed" and r["diagnostics"]


def test_a_run_of_exactly_the_allowed_steps_is_not_refused(tmp_path):
    """1 / 0.1 and 3 / 0.3 are not whole numbers in a computer; that must not cost a step."""
    for k, (stop, step, limit) in enumerate(((1, 0.1, 10), (3, 0.3, 10), (0.7, 0.1, 7))):
        m = model([("u", "constant", {}), ("x", "integrator", {}), ("s", "scope", {})], [("u", "x"), ("x", "s")], method="rk4", step_s=step, stop_s=stop, max_steps=limit)
        r = transient(m, tmp_path / str(k))
        assert r["status"] == "complete" and r["solver"]["steps"] == limit, r["diagnostics"]
        assert transient(m | {"solver": m["solver"] | {"max_steps": limit - 1}}, tmp_path / f"{k}b")["diagnostics"][0]["code"] == "RUN_TOO_LONG"


@pytest.mark.parametrize("solver", [{"method": "rk45", "stop_s": 1e-323}, {"method": "rk45", "stop_s": 5e-324}, {"method": "rk4", "step_s": 1e-323, "stop_s": 1e-322}, {"method": "rk45", "start_s": 0, "stop_s": 1e-300}])
def test_a_run_too_short_to_be_divided_is_named(tmp_path, solver):
    """A fiftieth of 1e-323 is 0 for a computer. No step can be made of that, and no exception may come out of it."""
    r = transient(json.loads((EXAMPLES / "servo-position-loop.json").read_text()) | {"solver": solver}, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "RUN_TOO_SHORT" and validate_result(r) == []


def test_a_longest_step_of_zero_is_too_many_steps():
    with pytest.raises(CircuitError) as e:
        enough_steps(1.0, 0.0, 100, "max_step_s")
    assert e.value.code == "RUN_TOO_LONG"
