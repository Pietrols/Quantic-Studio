"""Circuits of a project: document, catalogue, open ends, and looking into stored waveforms (WP-6.04)."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_circuit import project
from qe_circuit.base import REGISTRY, REQUIRED
from qe_circuit.catalogue import catalogue
from qe_circuit.waveforms import WaveformReader
from qe_core.simulation import validate_result

SERVO = json.loads((Path(__file__).resolve().parents[4] / "examples/circuit/servo-position-loop.json").read_text(encoding="utf-8"))


def copy(**solver):
    out = json.loads(json.dumps(SERVO))
    out["solver"] |= solver
    return out


def test_the_catalogue_can_be_sent_and_says_what_the_classes_say():
    rows = catalogue()
    json.dumps(rows, allow_nan=False)
    assert {r["type"] for r in rows} == set(REGISTRY) and "Other" not in {r["group"] for r in rows}
    for row in rows:
        for field, (name, spec) in zip(row["fields"], REGISTRY[row["type"]].P.items(), strict=True):
            assert (field["name"], field["unit"], field["required"]) == (name, spec.unit, spec.default is REQUIRED)
            if isinstance(spec.default, float) and math.isinf(spec.default):
                assert field["default"] is None and field["default_text"]


def test_a_view_of_a_draft_never_ends_in_an_exception():
    for bad in (None, 5, {}, {"systems": 5}, {"schema_version": "1.0.0", "circuits": None}, {"schema_version": "1.0.0", "circuits": [{"model": None, "diagram": None}]}):
        assert project.validate_document(bad), bad
        assert project.check_document(bad)[1], bad


def test_the_first_limit_that_is_reached_ends_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "MOST_BYTES", -1)
    r = project.run_circuit(copy(stop_s=5.0), tmp_path)
    assert r["status"] == "partial" and r["diagnostics"][-1]["code"] == "WAVEFORM_LIMIT" and validate_result(r) == []


def test_rows_run_across_the_chunks_of_the_file(tmp_path):
    parts = []
    r = project.run_circuit(copy(), tmp_path, report=parts.append)
    assert r["status"] == "complete" and parts == sorted(parts) and 0 <= parts[0] and parts[-1] <= 1
    reader = WaveformReader(tmp_path / project.NAME)
    raw, total = reader.read(), reader.header["rows"]
    for first, count in ((0, 3), (total - 2, 10), (total, 5), (total + 9, 1), (0, total + 5)):
        got, n = project.rows(tmp_path, first, count)
        assert n == total and np.array_equal(np.array(got).reshape(-1, raw.shape[1]), raw[first:first + count])


def test_two_runs_are_compared_number_by_number(tmp_path):
    project.run_circuit(copy(), tmp_path / "a")
    project.run_circuit(copy(), tmp_path / "b")
    project.run_circuit(copy(stop_s=1.0), tmp_path / "c")
    assert project.differences(tmp_path / "a", tmp_path / "b") == []
    assert project.differences(tmp_path / "a", tmp_path / "c")[0]["where"] == "signals and rows"


@pytest.mark.parametrize("change, same", [("name", True), ("order", True), ("value", False)])
def test_only_what_the_engine_calculates_with_counts_for_the_fingerprint(change, same):
    m = copy()
    if change == "name":
        m["name"] = "x"
    elif change == "order":
        m["systems"][0]["elements"].reverse()
        m["systems"][0]["lines"].reverse()
    else:
        m["parameters"][0]["value"] *= 2
    assert (project.input_hash(m) == project.input_hash(SERVO)) is same
