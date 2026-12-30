"""The PLC scan report against the handwritten motor-starter table (WP-2.6).

The story is the one worked by hand in packages/py/qe_plc/tests/test_scan_study.py: Start is refused in
scan 1, accepted in scan 3, the overload trips the relay in scan 6 and Start is accepted again in scan 9.
"""
from __future__ import annotations

import copy
import hashlib
import json
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from qe_plc import run_scan_study
from qe_report.pdf import render_pdf
from qe_report.registry import render_study_report

FIXTURE = Path(__file__).resolve().parents[5] / "tests/fixtures/plc/motor_starter"


def study(body=None):
    raw = {role: (FIXTURE / f"{name}.json").read_bytes()
           for role, name in (("model", "model"), ("request", "scan"), ("data", "events"))}
    files = [{"path": f"plc/{role}.json", "role": role, "sha256": hashlib.sha256(data).hexdigest()}
             for role, data in raw.items()]
    model, request, events = (json.loads(data) for data in raw.values())
    if body is not None:
        model["program"]["body"] = body(model["program"]["body"])
    result, _ = run_scan_study(model, request, events, input_files=files, timestamp="2026-12-30T00:00:00Z")
    return {"project_name": "Authored starter", "model": model, "request": request, "result": result}


def report(inputs):
    return render_study_report("plc.scan", **inputs)


def table(text, heading):
    """Rows of the table under a heading, without its header; an escaped pipe stays inside its cell."""
    lines = text.split(f"## {heading}\n")[1].split("\n## ")[0].splitlines()
    rows = [line for line in lines if line.startswith("|")][2:]
    return [[cell.strip().replace("\0", "|") for cell in row.replace("\\|", "\0").strip("|").split("|")] for row in rows]


def test_timeline_shows_every_scan_with_units_and_the_worked_states():
    text = report(study())
    assert "Status: **complete**" in text and "Requested time: 1.2 s; reached: 1.2 s" in text
    assert "Scan period: 100 ms; completed scans: 12" in text and "| Scan | Start (ms) | Commit (ms) |" in text
    rows = table(text, "Scan timeline")
    assert [row[:3] for row in rows] == [[str(k), str(100 * k), str(100 * (k + 1))] for k in range(12)]
    coil = [json.loads(row[4])["Coil"] for row in rows]
    assert [k for k, on in enumerate(coil) if on] == [3, 4, 5, 6, 9]
    assert json.loads(rows[6][6]) == {"contactor_closed": False, "motor_running": False, "overload_tripped": True}
    assert json.loads(rows[9][5])["Starts"] == {"CV": 2, "Q": True}


def test_working_shows_each_statement_of_the_scans_that_changed_something():
    rows = table(report(study()), "Working")
    # By hand: the state changes when scan 3 starts, 6 trips, 7 drops the coil, 8 resets the relay,
    # 9 restarts, 10 stops and 11 clears the counter. Scan 0 is always shown.
    assert sorted({int(row[0]) for row in rows}) == [0, 3, 6, 7, 8, 9, 10, 11]
    assert ["3", "2", "Run", "(Start OR Run) AND NOT Stop AND Permissive AND OverloadOk", "true"] in rows
    timer = next(row for row in rows if row[0] == "3" and row[2] == "FbTimer (TON)")
    assert json.loads(timer[3]) == {"IN": True, "PT": 200} and json.loads(timer[4]) == {"ET": 0, "Q": False}


def test_a_partial_run_keeps_its_scans_and_names_the_fault():
    # Scan k divides by 2 - StartCount: the count reaches 2 in scan 9, so scans 0 to 8 are complete.
    text = report(study(lambda body: body + "\nStartCount := 10 / (2 - StartCount);\nStartCount := Starts.CV;\n"))
    assert "Status: **partial**" in text and "reached: 0.9 s" in text
    assert len(table(text, "Scan timeline")) == 9
    diagnostics = text.split("## Diagnostics")[1].split("## ")[0]
    assert "DIVIDE_BY_ZERO: line " in diagnostics and "column " in diagnostics


def test_a_failed_program_reports_no_scans_and_no_success():
    text = report(study(lambda body: "FOR i := 1 TO 3 DO END_FOR;\n"))
    assert "Status: **failed**" in text and "complete" not in text.split("## Execution order")[0].replace("completed", "")
    assert table(text, "Scan timeline") == [] and table(text, "Working") == []
    assert "UNSUPPORTED_SYNTAX: line 1, column 1: FOR is outside the supported subset" in text


def test_limits_and_provenance_travel_with_the_report():
    inputs = study()
    text = report(inputs)
    for item in inputs["result"]["limitations"]:
        assert f"- {item}" in text
    assert "no IEC 61131-3 conformance" in text and "no motor dynamics" in text
    assert inputs["result"]["program"]["body_sha256"] in text
    for item in inputs["result"]["execution"]["input_files"]:
        assert item["sha256"] in text


def test_rendering_changes_no_input_and_repeats_exactly():
    inputs = study()
    before = copy.deepcopy(inputs)
    assert report(inputs) == report(inputs)
    assert inputs == before


@pytest.mark.parametrize("body,status", [(None, "complete"), (lambda body: "Coil := ;\n", "failed")])
def test_the_pdf_carries_status_working_and_limits(body, status):
    pages = PdfReader(BytesIO(render_pdf(report(study(body))))).pages
    text = " ".join(" ".join(page.extract_text().split()) for page in pages)
    for expected in (f"Status: {status}", "Scan timeline", "Working", "Limitations", "no IEC 61131-3 conformance"):
        assert expected in text
