"""A program stored in a CC-22 project builds, runs and reports its errors with the ID of its program unit (WP-5.05)."""
import copy

import pytest
from qe_core.automation import validate_project
from qe_plc import InputEvent
from qe_plc.ir import run_ir
from qe_plc.st import build_project


def var(name, section, kind, **more):
    return {"id": "v-" + name, "name": name, "section": section, "type": kind, **more}


@pytest.fixture
def project():
    return {
        "schema_version": "1.0.0", "project_id": "tank", "name": "Tank",
        "data_types": [
            {"id": "t1", "name": "Mode", "kind": "enumeration", "values": ["Off", "Auto"]},
            {"id": "t2", "name": "Limits", "kind": "structure", "fields": [{"name": "Low", "type": "REAL", "initial": 20.0}, {"name": "High", "type": "REAL", "initial": 80.0}]}],
        "program_units": [{"id": "p1", "name": "Fill", "kind": "program", "body": {"language": "st", "text":
            "Level := UINT_TO_REAL(WORD_TO_UINT(Raw)) * 100.0 / 20000.0;\nIF Level < Set.Low THEN Valve := State = Auto;\nELSIF Level >= Set.High THEN Valve := FALSE; END_IF;\nTotal := Total + 1;"},
            "variables": [var("Raw", "input", "WORD"), var("Valve", "output", "BOOL"), var("Level", "output", "REAL", unit="%"),
                          var("Set", "internal", "Limits", initial={"Low": 25.0}), var("State", "internal", "Mode", initial="auto"),
                          var("Total", "internal", "ULINT", initial="18446744073709551600")]}],
        "controllers": [{"id": "c1", "name": "PLC", "profile": {"profile_id": "quantic-st-1.0", "version": "1.0.0"}, "io_modules": [],
                         "resources": [{"id": "r1", "name": "CPU", "tags": [], "tasks": [{"id": "k1", "name": "Main", "kind": "cyclic", "period_ms": 100, "priority": 1}],
                                        "program_instances": [{"id": "i1", "name": "Fill_1", "unit_id": "p1", "task_id": "k1", "connections": []}]}]}],
        "devices": [], "processes": []}


def test_a_stored_program_runs(project):
    before = copy.deepcopy(project)
    built = build_project(project, "i1")
    assert built.ok, built.diagnostics
    # The invented sensor gives 20000 at 100 %, so 5000 is 25 % and 16000 is 80 %.
    events = [InputEvent(0, "Raw", 4999), InputEvent(100, "Raw", 5000), InputEvent(200, "Raw", 16001)]
    result = run_ir(built.value, period_ms=100, duration_ms=300, events=events)
    assert [s["outputs"]["Valve"] for s in result["scans"]] == [True, True, False]
    assert [round(s["outputs"]["Level"], 3) for s in result["scans"]] == [24.995, 25.0, 80.005]
    assert result["scans"][2]["steps"][-1]["value"] == 18446744073709551603
    assert project == before


@pytest.mark.parametrize("text,code,field", [("Valve := 1;", "TYPE_MISMATCH", "body:1:10"), ("\n  Valve := ;", "SYNTAX", "body:2:12"), ("Total := T#1s;", "TYPE_MISMATCH", "body:1:10")])
def test_a_build_error_names_the_program_unit_and_the_place(project, text, code, field):
    project["program_units"][0]["body"]["text"] = text
    found = build_project(project, "i1").diagnostics[0]
    assert (found.code, found.element_ref) == (code, {"element_type": "program_units", "element_id": "p1", "field": field})


def test_wrong_links_and_profiles(project):
    assert build_project(project, "gone").diagnostics[0].code == "MISSING_LINK"
    project["controllers"][0]["profile"] = {"profile_id": "quantic-st-0.1", "version": "0.1.0"}
    assert {d.code for d in validate_project(project)} == {"PROFILE_TYPE"}
    assert not build_project(project, "i1").ok
