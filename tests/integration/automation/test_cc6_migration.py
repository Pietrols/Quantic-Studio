"""A CC-6 model becomes a CC-22 project on a copy and still gives the frozen traces of WP-5.00."""
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest
from qe_core.automation import fingerprint, migrate_plc_model, to_plc_model, validate_project
from qe_plc import PlcError
from qe_plc.parser import BLOCKS, parse
from qe_plc.study import compose, run_scan_study

ROOT = Path(__file__).resolve().parents[3]
BENCH = ROOT / "tests/benchmarks/automation"
sys.path.insert(0, str(BENCH))
from freeze import STUDIES, digest, faults  # noqa: E402
from freeze_cases import CASES  # noqa: E402

STORED = json.loads((BENCH / "frozen/quantic-st-0.1.json").read_text())


def model_of(case):
    """The CC-6 model of a frozen case. CC-6 has BOOL I/O only, so other outputs become internal."""
    program = parse(case.source)
    variables, instances = [], []
    for row in program.decls.values():
        if row.type in BLOCKS:
            instances.append({"name": row.name, "block": row.type})
            continue
        section = {"var": "internal"}.get(row.section, row.section)
        entry = {"name": row.name, "section": section if row.type == "BOOL" else "internal", "type": row.type}
        if section != "input":
            entry["initial"] = row.initial
        variables.append(entry)
    body = re.split(r"END_VAR", case.source, flags=re.I)[-1] if "END_VAR" in case.source.upper() else case.source.split("\n", 1)[1]
    body = body[: body.upper().rindex("END_PROGRAM")]
    return {"schema_version": "0.1.0", "controller_id": "plc", "name": case.name, "language": "quantic-st-0.1",
            "program": {"program_id": program.name, "body": body}, "variables": variables, "instances": instances,
            "task": {"task_id": "main", "kind": "cyclic", "period_ms": 100}, "devices": [], "process": None}


def models():
    for case in CASES:
        try:
            yield case.name, model_of(case)
        except (PlcError, IndexError, ValueError):
            continue  # a case that must fail to parse has no model


MODELS = dict(models())


def test_most_frozen_cases_have_a_model():
    assert len(MODELS) >= 25


@pytest.mark.parametrize("name", MODELS)
def test_a_model_survives_the_round_trip_exactly(name):
    model = MODELS[name]
    before = copy.deepcopy(model)
    project = migrate_plc_model(model)
    assert project.ok, project.diagnostics
    assert model == before and validate_project(project.value) == []
    back = to_plc_model(project.value)
    assert back.ok, back.diagnostics
    assert back.value == model and compose(back.value) == compose(model)


@pytest.mark.parametrize("study", STUDIES)
def test_a_migrated_project_gives_the_frozen_study(study):
    folder, *names = STUDIES[study]
    paths = [ROOT / folder / n for n in names]
    raw = [p.read_bytes() for p in paths]
    model, request, events = map(json.loads, raw)
    project = migrate_plc_model(model).value
    assert project["migrated_from"]["sha256"] == fingerprint(model)
    files = [{"path": n, "role": r, "sha256": digest(d)} for n, r, d in zip(names, ("model", "request", "data"), raw)]
    result, diagnostics = run_scan_study(to_plc_model(json.loads(json.dumps(project))).value, request, events,
                                         input_files=files, timestamp="2026-12-30T00:00:00Z")
    result["execution"]["provenance"].pop("solver_version")
    assert digest(result) == STORED["studies"][study]["result_sha256"]
    assert faults(diagnostics) == STORED["studies"][study]["faults"]
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths] == [hashlib.sha256(d).hexdigest() for d in raw]


def starter():
    return json.loads((ROOT / "examples/plc/motor_starter/starter.json").read_text())


def test_words_that_only_the_new_language_reserves_still_migrate():
    model = starter()
    model["variables"].append({"name": "DO", "section": "internal", "type": "BOOL"})
    model["variables"].append({"name": model["program"]["program_id"] + "_1", "section": "output", "type": "BOOL"})
    project = migrate_plc_model(model)
    assert project.ok, project.diagnostics
    assert to_plc_model(project.value).value == model


@pytest.mark.parametrize("change,element,field", [
    (lambda p: p["controllers"][0]["resources"][0]["tags"].append({"id": "t9", "name": "Extra", "type": "BOOL"}), "t9", "id"),
    (lambda p: p["controllers"].append({**copy.deepcopy(p["controllers"][0]), "id": "c2", "resources": [], "io_modules": []}), None, "controllers"),
    (lambda p: p["data_types"].append({"id": "e", "name": "E", "kind": "enumeration", "values": ["A"]}), None, "data_types"),
    (lambda p: p["program_units"][0]["variables"][-1].update(retain=True), None, "section"),
])
def test_a_project_with_newer_parts_is_not_written_as_cc6(change, element, field):
    project = migrate_plc_model(starter()).value
    change(project)
    got = to_plc_model(project)
    assert not got.ok and got.diagnostics[0].code == "NOT_REPRESENTABLE"
    assert got.diagnostics[0].element_ref["field"] == field
    assert element is None or got.diagnostics[0].element_ref["element_id"] == element


def test_a_wrong_model_is_not_migrated():
    model = starter()
    model["variables"][0]["name"] = "IF"
    assert not migrate_plc_model(model).ok
