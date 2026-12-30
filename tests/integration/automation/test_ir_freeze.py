"""Every program frozen in WP-5.00 gives the stored trace through the intermediate representation (WP-5.02)."""
import json
import sys
from pathlib import Path

import pytest
from qe_plc import InputEvent, PlcError
from qe_plc.ir import build_subset, run_ir

BENCH = Path(__file__).resolve().parents[2] / "benchmarks/automation"
sys.path.insert(0, str(BENCH))
from freeze import digest, faults  # noqa: E402
from freeze_cases import CASES  # noqa: E402

STORED = json.loads((BENCH / "frozen/quantic-st-0.1.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_the_stored_trace_is_repeated(case):
    stored = STORED[case.name]
    try:
        document = build_subset(case.source)
    except PlcError as error:
        assert (stored["status"], stored["faults"]) == ("failed", faults([error.diagnostic().to_dict()]))
        return
    result = run_ir(document, period_ms=case.period_ms, duration_ms=case.duration_ms, events=[InputEvent(*e) for e in case.events])
    for scan in result["scans"]:
        for step in scan["steps"]:
            assert step.pop("node").startswith("Frozen/")
    assert (result["status"], result["reached_time_ms"], faults(result["diagnostics"])) == (stored["status"], stored["reached_ms"], stored["faults"])
    assert digest(result["scans"]) == stored["working_sha256"]
