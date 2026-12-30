"""Run the frozen cases and compare or store their traces (WP-5.00).

    uv run python tests/benchmarks/automation/freeze.py            compares with the stored traces
    uv run python tests/benchmarks/automation/freeze.py --write    stores new ones

Storing is a decision: a changed trace of quantic-st-0.1 needs a Changed design entry in its WP. The stored
traces come from the engine itself. They show that behaviour has not changed, not that it is right.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from freeze_cases import CASES
from qe_plc import InputEvent, run_program, run_scan_study

ROOT = Path(__file__).resolve().parents[3]
STORE = Path(__file__).with_name("frozen") / "quantic-st-0.1.json"
# Every shipped CC-6 project: (folder, model file, request file, event file).
STUDIES = {
    "table-fixture": ("tests/fixtures/plc/motor_starter", "model.json", "scan.json", "events.json"),
    "shipped-example": ("examples/plc/motor_starter", "starter.json", "scan.json", "starter-events.json"),
}


def digest(data) -> str:
    raw = data if isinstance(data, bytes) else json.dumps(data, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def faults(diagnostics):
    """Code and position. The wording may improve without a change of behaviour."""
    return [[item["code"], item["element_ref"]["field"]] for item in diagnostics]


def run_case(case):
    result = run_program(case.source, period_ms=case.period_ms, duration_ms=case.duration_ms,
                         events=[InputEvent(*event) for event in case.events])
    # One readable row for each scan; the digest covers the whole working (statements, values and images).
    return {"source_sha256": digest(case.source.encode()), "status": result["status"], "reached_ms": result["reached_time_ms"],
            "faults": faults(result["diagnostics"]),
            "scans": [[s["time_ms"], s["inputs"], s["outputs"], s["blocks"]] for s in result["scans"]],
            "working_sha256": digest(result["scans"])}


def run_study(folder, *names):
    raw = [(ROOT / folder / name).read_bytes() for name in names]
    files = [{"path": name, "role": role, "sha256": digest(data)}
             for name, role, data in zip(names, ("model", "request", "data"), raw)]
    result, diagnostics = run_scan_study(*(json.loads(data) for data in raw), input_files=files,
                                         timestamp="2026-12-30T00:00:00Z")
    result["execution"]["provenance"].pop("solver_version")  # a release number is not behaviour
    return {"files": {item["path"]: item["sha256"] for item in files}, "status": result["execution"]["status"],
            "faults": faults(diagnostics),
            "scans": [[s["start_ms"], s["inputs"], s["outputs"], s["blocks"], s["process"] and s["process"]["after"]]
                      for s in result["scans"]],
            "result_sha256": digest(result)}


def current():
    return {"language": "quantic-st-0.1", "cases": {case.name: run_case(case) for case in CASES},
            "studies": {name: run_study(*where) for name, where in STUDIES.items()}}


def differences(stored, now):
    found = [] if stored["language"] == now["language"] else ["language"]
    for group in ("cases", "studies"):
        for name in sorted(stored[group].keys() | now[group].keys()):
            old, new = stored[group].get(name), now[group].get(name)
            if old is None or new is None:
                found.append(f"{group}/{name}: {'not stored' if old is None else 'removed'}")
            else:
                found += [f"{group}/{name}: {key}" for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)]
    return found


def dumps(value):
    """JSON with one line for each scan, so that a change can be read in a diff."""
    def block(entries, indent):
        pad = " " * indent
        return "{\n" + ",\n".join(f"{pad}{json.dumps(k)}: {v}" for k, v in entries) + "\n" + " " * (indent - 1) + "}"

    def record(item):
        rows = []
        for key, part in item.items():
            text = json.dumps(part, sort_keys=True)
            if key == "scans" and part:
                text = "[\n    " + ",\n    ".join(json.dumps(row, sort_keys=True) for row in part) + "]"
            rows.append((key, text))
        return block(rows, 3)

    return block([("language", json.dumps(value["language"])),
                  *((group, block([(name, record(item)) for name, item in value[group].items()], 2))
                    for group in ("cases", "studies"))], 1) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="store the present behaviour as the frozen one")
    now = json.loads(json.dumps(current()))
    if parser.parse_args().write:
        STORE.write_text(dumps(now), encoding="utf-8")
        print(f"Stored {len(now['cases'])} cases and {len(now['studies'])} studies")
        return 0
    found = differences(json.loads(STORE.read_text(encoding="utf-8")), now)
    print("\n".join(found) or f"No difference in {len(now['cases'])} cases and {len(now['studies'])} studies")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
