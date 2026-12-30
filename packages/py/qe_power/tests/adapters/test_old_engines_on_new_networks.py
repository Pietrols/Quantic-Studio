"""The first two engines give the same answers on a migrated network as on the old file (WP-3.6)."""
import json
from pathlib import Path

import pytest
from qe_core.migrate import network_v02_to_v1
from qe_power.adapters.pandapower import solve
from qe_power.adapters.pandapower.project_v1 import solve_v1
from qe_power.textbook import run_loadflow
from qe_power.textbook.project_v1 import solve_v1 as textbook_v1

FOLDER = Path(__file__).resolve().parents[5] / "examples" / "fourteen_bus"
OLD, REQUEST = (json.loads((FOLDER / name).read_text()) for name in ("network.json", "loadflow-request.json"))
NEW = network_v02_to_v1(OLD, frequency_hz=50)[0]


def numbers(result):
    return {(kind, row[key], field): value for kind, key in (("bus_results", "bus_id"), ("branch_results", "branch_id")) for row in result[kind] for field, value in row.items() if isinstance(value, float)}


def test_reference_adapter():
    before, after = numbers(solve(OLD, REQUEST).value), numbers(solve_v1(NEW, REQUEST).value)
    assert before.keys() == after.keys() and after == pytest.approx(before, abs=1e-9)


def test_textbook_solver():
    before, after = numbers(run_loadflow(OLD, REQUEST, "0" * 64)), numbers(textbook_v1(NEW, REQUEST, "0" * 64).value)
    assert before.keys() == after.keys() and after == pytest.approx(before, abs=1e-9)


def test_what_the_old_form_cannot_hold_is_refused():
    outcome = solve_v1(NEW | {"static_generators": [{"id": "pv", "name": "pv", "bus": {"terminal": NEW["terminals"][0]["id"]}, "control": "pq", "p_mw": 1, "q_mvar": 0}]}, REQUEST)
    assert outcome.value is None and outcome.diagnostics
