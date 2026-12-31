"""The report of a circuit run shows the numbers of the run, fits one page and hides nothing (WP-6.09)."""
import copy
import io
import re

import pytest
from pypdf import PdfReader
from qe_report import PDFRenderError, render_pdf
from qe_report.circuit import render_circuit_page, render_circuit_report, step_working

MODEL = {"model_id": "loop", "name": "A loop", "description": "What it does."}
RESULT = {"status": "complete", "reached_s": 4.0, "solver": {"method": "rk45", "steps": 138, "relative_tolerance": 1e-8, "step_s": None}, "diagnostics": [], "fidelity": ["Ideal switch"],
          "working": [{"title": "t = 4 s", "element": "main/gain", "equation": "y = K u", "substituted": "9 x 0.1", "result": "y = 0.9"}],
          "provenance": {"solver_name": "qe_circuit", "solver_version": "0.1.0", "input_hash_sha256": "ab" * 32, "timestamp": "2027-01-01T00:00:00+00:00"}}
ENVELOPE = {"run_id": "run-1", "valid_result": True}
STEP = {"final": 1.0, "first": 0.0, "peak": 1.29367, "overshoot_percent": 29.367, "peak_time_s": 1.00542, "rise_time_s": 0.420262, "settling_time_s": 3.23074, "start_s": 0.0, "ten_s": 0.142133, "ninety_s": 0.562395}
SUMMARY = {"minimum": 0.0, "maximum": 1.29344, "mean": 0.94625, "effective": 0.985302, "final": 0.992581}


def signal(label="position", unit="rad", **more):
    return {"label": label, "unit": unit, "goal": None, "summary": SUMMARY, "step": STEP, "rows": 3} | more


def record(signals=None, blocks=1, **more):
    signals = [signal()] if signals is None else signals
    return {"blocks": [{"id": f"gain{k}", "title": "Gain", "equation": "y = K u", "values": "gain = K", "fed_by": "error"} for k in range(blocks)], "signals": signals, "band": 0.02,
            "curves": [{"label": s["label"], "t": [0.0, 1.0, 4.0], "y": [0.0, 1.29, 0.99]} for s in signals], "parameters": [{"name": "K", "value": "9", "unit": "N*m/rad", "description": "gain | of the loop"}]} | more


def page(*args, **more):
    pdf = PdfReader(io.BytesIO(render_circuit_page(*args, **more)))
    assert len(pdf.pages) == 1
    return re.sub(r"\s+", " ", pdf.pages[0].extract_text())


def test_page_and_text_show_the_numbers_of_the_run():
    text, sheet = render_circuit_report(MODEL, RESULT, ENVELOPE, record()), page(MODEL, RESULT, ENVELOPE, record())
    for words in ("A loop", "29.367 %", "(1.29367 - 1) / (1 - 0)", "0.562395 s - 0.142133 s", "3.23074 s", "1.29344", "0.985302", "9 x 0.1", "y = 0.9", "relative tolerance 1e-08", "ab" * 32, "Ideal switch", "qe_circuit 0.1.0", "run-1", "9 N m/rad"):
        assert words in text and words in sheet, words
    assert render_pdf(text)[:4] == b"%PDF"           # the shared renderer reads the same text


def test_the_numbers_put_in_give_the_result():
    rows = {r[0]: r for r in step_working(signal(), 0.02)}
    a, b, c, d = map(float, re.findall(r"[\d.]+", rows["Overshoot"][2]))
    assert 100 * (a - b) / (c - d) == pytest.approx(STEP["overshoot_percent"], rel=1e-4)
    high, low = (float(v) for v in re.findall(r"([\d.]+) s", rows["Rise time"][2]))
    assert high - low == pytest.approx(STEP["rise_time_s"])


def test_a_step_down_and_one_without_a_peak_read_right():
    down = {**STEP, "first": 5.0, "final": 1.0, "peak": 0.5, "overshoot_percent": 12.5}
    rows = {r[0]: r for r in step_working(signal(step=down), 0.05)}
    assert rows["Overshoot"][2] == "(0.5 - 1) / (1 - 5)" and rows["Settling time"][2].startswith("outside 0.8 to 1.2") and "at 1.4 rad and 4.6 rad" in rows["Rise time"][2]
    slow = {**STEP, "peak": None, "overshoot_percent": 0.0, "peak_time_s": None, "settling_time_s": None, "rise_time_s": None}
    assert [r[0] for r in step_working(signal(step=slow), 0.02)] == ["Overshoot", "Settling time"] and step_working(signal(step=slow), 0.02)[1][3] == "not settled"
    assert step_working(signal(step=None), 0.02) == []


def test_an_old_or_broken_run_says_so_at_the_top():
    broken = copy.deepcopy(RESULT) | {"status": "failed", "diagnostics": [{"code": "STEP_TOO_SMALL", "severity": "error", "message": "No step meets the tolerance", "element_ref": None}]}
    args = MODEL, broken, ENVELOPE | {"valid_result": False}, record(), "stale"
    for text in (render_circuit_report(*args), page(*args)):
        assert 0 < text.index("ENDED BEFORE ITS STOP TIME") < text.index("OLDER INPUTS") < text.index("No step meets the tolerance") < text.index("Overshoot")
    assert "OLDER" not in page(MODEL, RESULT, ENVELOPE, record())


def test_a_large_circuit_keeps_one_page_and_counts_what_is_missing():
    many = record([signal(f"s{k}", ("V", "A", "rad", "1")[k % 4]) for k in range(12)], blocks=300)
    sheet, text = page(MODEL, RESULT, ENVELOPE, many), render_circuit_report(MODEL, RESULT, ENVELOPE, many)
    found = re.search(r"Not on this page: (.*?) The Markdown report has everything", sheet)[1]
    shown = len(set(re.findall(r"\bgain(\d+)\b", sheet)))
    assert f"{300 - shown} more rows of blocks" in found and "more signals in the picture" in found and shown >= 1
    assert all(f"| gain{k} |" in text for k in range(300)) and "ab" * 32 in sheet


def test_names_are_text_and_never_markup():
    bad = MODEL | {"name": "<b>x</b> & <img src=y>", "description": "a | b"}
    assert "<b>x</b> & <img src=y>" in page(bad, RESULT, ENVELOPE, record())
    assert r"gain \| of the loop" in render_circuit_report(bad, RESULT, ENVELOPE, record())
    with pytest.raises(PDFRenderError, match="U\\+4E00"):
        render_circuit_page(MODEL | {"name": "\u4e00"}, RESULT, ENVELOPE, record())


@pytest.mark.parametrize("y", [[0.0, 0.0, 0.0], [5.0, 5.0, 5.0], [-1e-300, 0.0, 1e-300], [1e300, -1e300, 0.0]])
def test_flat_and_extreme_curves_are_drawn(y):
    r = record()
    r["curves"][0]["y"] = y
    page(MODEL, RESULT, ENVELOPE, r)


def test_a_run_without_recorded_rows_still_has_a_report():
    page(MODEL, RESULT | {"working": []}, ENVELOPE, record(signals=[]))
    assert "## Blocks" in render_circuit_report(MODEL, RESULT, ENVELOPE, record(signals=[]))
