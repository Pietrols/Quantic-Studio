"""Structured Text examples of an owned book, run by the engine (WP-5.06). The programs stay in the private library.

Messages give the name of the example only, never a program or a value from the book (AGENTS.md rule 6).
"""
import sys
from pathlib import Path

import pytest
from qe_plc import InputEvent, PlcError
from qe_plc.ir import run_ir
from qe_plc.st import build

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from private_fixtures import load_private_fixture  # noqa: E402


def works(program, run):
    if "refused" in run:
        with pytest.raises(PlcError) as error:
            build(program)
        return error.value.code == run["refused"]
    events = [InputEvent(0, name, value) for name, value in run["inputs"].items()]
    result = run_ir(build(program), period_ms=10, duration_ms=10, events=events)
    if "fault" in run:
        return result["diagnostics"][0]["code"] == run["fault"]
    return not result["diagnostics"] and result["scans"][0]["outputs"] == run["outputs"]


def test_bolton_structured_text_examples():
    examples = load_private_fixture("bolton-structured-text.json")["examples"]
    wrong = [e["name"] for e in examples for run in e["runs"] if not works(e["program"], run)]
    assert not wrong, f"{len(wrong)} runs differ: {sorted(set(wrong))}"
