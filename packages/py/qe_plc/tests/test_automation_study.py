"""Automation studies: links, events, recording limits, faults and the identity of a run (WP-5.03)."""
import copy
import json
import random
from pathlib import Path

import pytest
from qe_core.automation import empty_document, migrate_plc_model, validate_automation
from qe_plc import run as R
from qe_plc.study import run_scan_study

LEGACY = Path(__file__).resolve().parents[4] / "examples/plc/motor_starter"


def var(name, section, kind, **more):
    return {"id": "v-" + name, "name": name, "section": section, "type": kind, **more}


def tag(name, kind="BOOL", **more):
    return {"id": "t-" + name, "name": name, "type": kind, **more}


def event(time, target, value, **more):
    return {"time_ms": time, "target_id": target, "value": value, **more}


def study(**more):
    return {"id": "s1", "name": "Study", "kind": "scan", "instance_id": "i1", "duration_ms": 500, "detail_from_ms": 0, "events": [], **more}


@pytest.fixture
def model():
    return {
        "schema_version": "1.0.0", "project_id": "tank", "name": "Tank", "data_types": [], "devices": [], "processes": [],
        "program_units": [{"id": "p1", "name": "Fill", "kind": "program", "body": {"language": "st", "text": "IF Go THEN Count := Count + Step; END_IF;\nHigh := Count > 5;"},
                           "variables": [var("Go", "input", "BOOL"), var("Step", "input", "INT", initial=1), var("Count", "output", "DINT"), var("High", "output", "BOOL")]}],
        "controllers": [{"id": "c1", "name": "PLC", "profile": {"profile_id": "quantic-st-1.0", "version": "1.0.0"}, "io_modules": [],
                         "resources": [{"id": "r1", "name": "CPU", "tags": [tag("StartPB"), tag("Lamp")],
                                        "tasks": [{"id": "k1", "name": "Main", "kind": "cyclic", "period_ms": 100, "priority": 1}],
                                        "program_instances": [{"id": "i1", "name": "Fill_1", "unit_id": "p1", "task_id": "k1", "connections": [
                                            {"variable_id": "v-Go", "tag_id": "t-StartPB"}, {"variable_id": "v-High", "tag_id": "t-Lamp"}]}]}]}]}


def resource(model):
    return model["controllers"][0]["resources"][0]


def refused(model, row):
    result, trace, found = R.run_study(model, row)
    assert result is None and trace is None
    return [(d.code, d.element_ref["field"]) for d in found]


def test_tags_and_open_inputs_drive_the_program(model):
    before = copy.deepcopy(model)
    row = study(events=[event(150, "v-Step", 3), event(100, "t-StartPB", True), event(400, "t-StartPB", False)])
    result, trace, found = R.run_study(model, row)
    assert not found and model == before
    # Scans start at 0, 100, 200, 300 and 400 ms. Go is true in three of them; Step is 1 at 100 ms and 3 from 200 ms. 1 + 3 + 3 = 7.
    changes = {s["name"]: s["changes"] for s in trace["signals"]}
    assert changes["Go"] == [[0, False], [100, True], [400, False]] and changes["Step"] == [[0, 1], [200, 3]]
    assert changes["Count"] == [[0, 0], [200, 1], [300, 4], [400, 7]] and changes["High"] == [[0, False], [400, True]]
    assert (result["status"], result["scans"], result["reached_ms"], result["period_ms"]) == ("complete", 5, 500, 100)
    assert result["tags"] == {"Go": "StartPB", "High": "Lamp"} and result["last_scan"]["outputs"] == {"Count": 7, "High": True}
    assert [s["scan"] for s in trace["scans"]] == [0, 1, 2, 3, 4] and result["detail"] == {"from_scan": 0, "scans": 5, "complete": True}
    assert next(s for s in result["signals"] if s["name"] == "Count") == {"name": "Count", "role": "output", "type": "DINT", "count": 3, "kept_to_ms": None, "last": 7, "first": 0}
    json.dumps([result, trace], allow_nan=False)


def test_an_input_starts_with_the_value_of_its_tag(model):
    resource(model)["tags"][0]["initial"] = True
    _, trace, _ = R.run_study(model, study(duration_ms=100))
    assert trace["signals"][0]["changes"] == [[0, True]]


def test_a_part_of_a_period_needs_a_whole_scan(model):
    assert R.run_study(model, study(duration_ms=101))[0]["reached_ms"] == 200


@pytest.mark.parametrize("change,answer", [
    ({"kind": "steady"}, ("UNKNOWN_COMMAND", "kind")), ({"instance_id": "gone"}, ("MISSING_LINK", "instance_id")),
    ({"duration_ms": 10_000_100}, ("RUN_LIMIT", "duration_ms")), ({"duration_ms": 0}, ("SCHEMA_INVALID", "duration_ms")),
    ({"events": [event(0, "v-Go", True)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "v-Count", 1)]}, ("EVENT_TARGET", "events.0.target_id")),
    ({"events": [event(0, "t-Lamp", True)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "v-Step", 40000)]}, ("EVENT_VALUE", "events.0.value")),
    ({"events": [event(0, "v-Step", True)]}, ("EVENT_VALUE", "events.0.value")), ({"events": [event(0, "t-StartPB", 1)]}, ("EVENT_VALUE", "events.0.value")),
    ({"events": [event(-1, "v-Step", 1)]}, ("SCHEMA_INVALID", "events.0.time_ms")), ({"events": [event(0, "v-Step", 1, port="overload_event")]}, ("EVENT_TARGET", "events.0.target_id")),
])
def test_what_a_study_cannot_do_is_refused_by_field(model, change, answer):
    assert refused(model, study(**change)) == [answer]


def test_shared_tags_and_event_tasks_wait_for_the_runtime(model):
    shared = copy.deepcopy(model)
    resource(shared)["program_instances"][0]["connections"][1]["tag_id"] = "t-StartPB"
    assert refused(shared, study()) == [("NEEDS_RUNTIME", "instance_id")]
    resource(model)["tasks"][0] = {"id": "k1", "name": "Main", "kind": "event", "trigger_tag_id": "t-StartPB", "priority": 1}
    assert refused(model, study()) == [("NEEDS_RUNTIME", "instance_id")]


def test_a_tag_that_another_program_writes_gives_a_warning(model):
    model["program_units"].append({"id": "p2", "name": "Other", "kind": "program", "body": {"language": "st", "text": "Out := TRUE;"}, "variables": [{**var("Out", "output", "BOOL"), "id": "v2"}]})
    resource(model)["program_instances"].append({"id": "i2", "name": "Other_1", "unit_id": "p2", "task_id": "k1", "connections": [{"variable_id": "v2", "tag_id": "t-StartPB"}]})
    result, _, found = R.run_study(model, study())
    assert result["status"] == "complete" and [(d.code, d.severity) for d in found] == [("OTHER_WRITER", "warning")]


def test_a_fault_keeps_the_scans_before_it_and_names_the_place(model):
    model["program_units"][0]["body"]["text"] = "Count := Count + 1;\nHigh := 10 / (3 - Count) > 0;"
    result, trace, found = R.run_study(model, study(detail_from_ms=10_000))
    assert (result["status"], result["scans"], result["reached_ms"]) == ("stopped", 2, 200)
    assert [(d.code, d.element_ref["element_id"], d.element_ref["field"].split(":")[1], d.severity) for d in found] == [("DIVIDE_BY_ZERO", "p1", "2", "error")]
    # The scan that stopped is shown with its working even when no details were asked for, and its outputs do not count.
    assert result["stopped"]["scan"] == 2 and [s["target"] for s in result["stopped"]["steps"]] == ["Count"] and result["stopped"]["steps"][0]["value"] == 3
    assert result["last_scan"]["outputs"]["Count"] == 2 and trace["scans"] == []
    assert next(s for s in trace["signals"] if s["name"] == "Count")["changes"][-1] == [200, 2]


def test_details_and_changes_stop_at_their_limits_and_say_so(model, monkeypatch):
    model["program_units"][0]["body"]["text"] = "Count := Count + 1;\nHigh := NOT High;"
    whole, _, _ = R.run_study(model, study(duration_ms=100_000))
    monkeypatch.setattr(R, "DETAIL_BYTES", 3000)
    monkeypatch.setattr(R, "CHANGE_BYTES", 24 * 100)
    result, trace, _ = R.run_study(model, study(duration_ms=100_000, detail_from_ms=5_000))
    assert result["scans"] == 1000 and result["last_scan"] == whole["last_scan"] and result["last_scan"]["outputs"] == {"Count": 1000, "High": False}
    assert result["detail"]["from_scan"] == 50 and 0 < result["detail"]["scans"] < 30 and not result["detail"]["complete"]
    rows = {s["name"]: s for s in result["signals"]}
    assert rows["Count"]["count"] == 1000 and rows["Count"]["last"] == 1000 and rows["Count"]["kept_to_ms"] == 5100
    listed = {s["name"]: s["changes"] for s in trace["signals"]}["Count"]
    assert listed == [[100 * k, k] for k in range(51)]


def test_large_values_do_not_make_a_large_answer(model):
    unit = model["program_units"][0]
    unit["variables"].append(var("Table", "output", {"array": [{"low": 1, "high": 1000}], "of": "LINT"}))
    unit["variables"].append(var("Big", "output", "LINT"))
    unit["body"]["text"] = "Big := 9007199254740993;\nTable[1] := Big;"
    result, trace, found = R.run_study(model, study())
    assert not found and trace["scans"][0]["outputs"]["Table"] == {"elements": 1000}
    # A browser reads whole numbers only up to 2**53 - 1, so a larger one travels as text.
    assert result["last_scan"]["outputs"]["Big"] == "9007199254740993" and trace["scans"][0]["steps"][0]["value"] == "9007199254740993"


def test_the_hash_belongs_to_the_calculation(model):
    def digest(m, s):
        return R.input_hash(R.prepare(m, s).value["run"])
    row = study(events=[event(100, "t-StartPB", True)])
    first = digest(model, row)
    renamed = copy.deepcopy(model)
    renamed["name"], renamed["controllers"][0]["name"], resource(renamed)["tags"][0]["name"] = "Other", "Other", "Other"
    assert digest(renamed, {**row, "name": "Other", "id": "s2"}) == first
    for changed in ({**row, "duration_ms": 600}, {**row, "events": []}, {**row, "events": [event(200, "t-StartPB", True)]}):
        assert digest(model, changed) != first
    for text in ("Count := Count + 1;",):
        model["program_units"][0]["body"]["text"] = text
        assert digest(model, row) != first


def legacy(name):
    return json.loads((LEGACY / name).read_text(encoding="utf-8"))


def test_the_motor_starter_gives_what_the_first_engine_gives():
    """Random button presses and overloads: the old study (CC-6) and the new one agree in every scan."""
    model, request, data = legacy("starter.json"), legacy("scan.json"), legacy("starter-events.json")
    project = migrate_plc_model(model).value
    rng = random.Random(503)
    names = {"start": "tag:Start", "stop": "tag:Stop", "permissive": "tag:Permissive"}
    ports = {"ol_event": "overload_event", "ol_reset": "overload_reset"}
    request["execution"]["stop_time_s"] = 3
    seen = set()
    for _ in range(40):
        samples, events, now = [], [], dict.fromkeys((*names, *ports), False)
        for time in sorted({0, *rng.sample(range(10, 3000, 10), 14)}):
            now = {k: rng.random() < {"start": 0.6, "permissive": 0.9}.get(k, 0.2) for k in now}
            samples.append({"time": time / 1000, "values": {k: {"value": v, "status": "valid", "diagnostics": []} for k, v in now.items()}})
            events += [event(time, names[k], v) if k in names else event(time, "process:motor-1", v, port=ports[k]) for k, v in now.items()]
        old, problems = run_scan_study(model, request, {**data, "samples": samples}, input_files=[], timestamp="2026-12-31T00:00:00Z")
        new, trace, found = R.run_study(project, study(instance_id="instance:MotorStarter", duration_ms=3000, events=events))
        assert not problems and not found and new["scans"] == len(old["scans"]) == 30
        for a, b in zip(old["scans"], trace["scans"], strict=True):
            assert (a["inputs"], a["outputs"], a["blocks"], a["process"]) == (b["inputs"], b["outputs"], b["blocks"], b["processes"]["process:motor-1"])
            assert [s["line"] for s in a["statements"]] == [s["line"] for s in b["steps"]]
            after = b["processes"]["process:motor-1"]["after"]
            seen.add((after["contactor_closed"], after["overload_tripped"]))
    assert len(seen) == 3  # running, stopped and tripped all happened


def test_events_of_the_process_and_its_own_signals():
    project = migrate_plc_model(legacy("starter.json")).value
    at = {"instance_id": "instance:MotorStarter"}
    assert refused(project, study(**at, events=[event(0, "process:motor-1", True)])) == [("EVENT_TARGET", "events.0.port")]
    assert refused(project, study(**at, events=[event(0, "process:motor-1", 1, port="overload_event")])) == [("EVENT_TARGET", "events.0.port")]
    assert refused(project, study(**at, events=[event(0, "tag:Feedback", True)])) == [("EVENT_TARGET", "events.0.target_id")]


def two_starters():
    """One program with a forward and a reverse contactor, each with its own feedback and overload relay."""
    names = {"in": ["Fwd", "Rev", "FwdFb", "RevFb", "FwdOl", "RevOl"], "out": ["K1", "K2"]}
    variables = [var(n, "input", "BOOL") for n in names["in"]] + [var(n, "output", "BOOL") for n in names["out"]]
    text = "K1 := Fwd AND NOT Rev AND NOT RevFb AND FwdOl;\nK2 := Rev AND NOT Fwd AND NOT FwdFb AND RevOl;"

    def starter(name, coil, feedback, overload):
        return {"id": name, "kind": "motor_starter", "wiring": {"coil": "t-" + coil, "contactor_feedback": "t-" + feedback, "overload_ok": "t-" + overload}, "initial": {"contactor_closed": False, "overload_tripped": False}}
    return {"schema_version": "1.0.0", "project_id": "reversing", "name": "Reversing", "data_types": [], "devices": [], "processes": [starter("m1", "K1", "FwdFb", "FwdOl"), starter("m2", "K2", "RevFb", "RevOl")],
            "program_units": [{"id": "p1", "name": "Reversing", "kind": "program", "body": {"language": "st", "text": text}, "variables": variables}],
            "controllers": [{"id": "c1", "name": "PLC", "profile": {"profile_id": "quantic-st-1.0", "version": "1.0.0"}, "io_modules": [], "resources": [{
                "id": "r1", "name": "CPU", "tags": [tag(v["name"]) for v in variables], "tasks": [{"id": "k1", "name": "Main", "kind": "cyclic", "period_ms": 100, "priority": 1}],
                "program_instances": [{"id": "i1", "name": "Reversing_1", "unit_id": "p1", "task_id": "k1", "connections": [{"variable_id": v["id"], "tag_id": "t-" + v["name"]} for v in variables]}]}]}]}


def test_every_motor_starter_of_a_program_moves():
    events = [event(0, "t-Fwd", True), event(200, "t-Fwd", False), event(200, "t-Rev", True), event(500, "m2", True, port="overload_event")]
    result, trace, found = R.run_study(two_starters(), study(duration_ms=800, events=events))
    assert not found and [p["id"] for p in result["processes"]] == ["m1", "m2"]
    changes = {s["name"]: s["changes"] for s in trace["signals"]}
    # K1 opens at 300 ms. Its contactor opens with it, so the feedback allows K2 in the scan that starts at 300 ms and ends at 400 ms.
    assert changes["K1"] == [[0, False], [100, True], [300, False]] and changes["m1.contactor_closed"] == changes["K1"]
    # The overload at 500 ms opens the contactor of m2 at the end of that scan; the program sees it one scan later.
    assert changes["K2"] == [[0, False], [400, True], [700, False]] and changes["m2.contactor_closed"] == [[0, False], [400, True], [600, False]]
    assert changes["m2.overload_tripped"] == [[0, False], [600, True]] and changes["m1.overload_tripped"] == [[0, False]]
    assert changes["RevOl"] == [[0, True], [600, False]] and changes["FwdOl"] == [[0, True]]


@pytest.mark.parametrize("change", ["no coil", "second writer", "shared feedback", "feedback is an output"])
def test_a_process_that_this_program_does_not_have_alone_is_refused(change):
    model = two_starters()
    links, processes = resource(model)["program_instances"][0]["connections"], model["processes"]
    if change == "no coil":
        links[:] = [link for link in links if link["tag_id"] != "t-K2"]
    elif change == "second writer":
        model["program_units"].append({"id": "p2", "name": "Other", "kind": "program", "body": {"language": "st", "text": "Out := TRUE;"}, "variables": [{**var("Out", "output", "BOOL"), "id": "v2"}]})
        resource(model)["program_instances"].append({"id": "i2", "name": "Other_1", "unit_id": "p2", "task_id": "k1", "connections": [{"variable_id": "v2", "tag_id": "t-RevFb"}]})
    elif change == "shared feedback":
        processes[1]["wiring"]["contactor_feedback"] = "t-FwdFb"
    else:
        processes[1]["wiring"]["contactor_feedback"] = "t-K1"
    assert refused(model, study()) == [("NEEDS_RUNTIME", "instance_id")]


def test_a_program_may_ignore_the_feedback_of_its_starter():
    model = two_starters()
    links = resource(model)["program_instances"][0]["connections"]
    links[:] = [link for link in links if link["tag_id"] != "t-RevFb"]
    result, trace, _ = R.run_study(model, study(events=[event(0, "t-Rev", True)]))
    assert result["status"] == "complete" and {s["name"]: s["changes"] for s in trace["signals"]}["m2.contactor_closed"] == [[0, False], [100, True]]


def test_errors_of_the_first_language_point_into_the_stored_text():
    project = migrate_plc_model(legacy("starter.json")).value
    project["program_units"][0]["body"]["text"] = "Coil := Start;\nFault := Nothing;\n"
    found = R.prepare(project, study(instance_id="instance:MotorStarter")).diagnostics
    assert [(d.element_ref["element_type"], d.element_ref["field"].split(":")[:2]) for d in found] == [("program_units", ["body", "2"])]
    assert [d.code for d in R.check_model(project)] == [found[0].code]


def test_the_document_is_checked_as_a_whole(model):
    assert validate_automation(empty_document()) == []
    document = {"schema_version": "1.0.0", "model": model, "studies": [study(), study(id="s2", instance_id="gone")]}
    assert validate_automation(document) == []  # links are looked at when a study is checked or run
    assert [(d.code, d.element_ref["element_id"]) for d in R.check_document(document)] == [("MISSING_LINK", "s2")]
    for wrong, code in ((None, "SCHEMA_INVALID"), ([], "SCHEMA_INVALID"), ({**document, "more": 1}, "SCHEMA_INVALID"), ({**document, "schema_version": "2"}, "SCHEMA_VERSION"), ({**document, "studies": [study(), study()]}, "DUPLICATE_ID"),
                        ({**document, "studies": [1]}, "SCHEMA_INVALID"), ({**document, "studies": [study(id="a/b")]}, "ID_CHARACTERS"), ({**document, "studies": [study(kind=[])]}, "UNKNOWN_COMMAND"),
                        ({**document, "studies": [study(events=[event(0, "t-StartPB", float("nan"))])]}, "SCHEMA_INVALID"), ({**document, "studies": [study(events=[1])]}, "SCHEMA_INVALID"), ({**document, "model": 5}, "SCHEMA_INVALID")):
        assert code in [d.code for d in validate_automation(wrong)], wrong


def test_differences_name_the_place():
    assert R.differences({"a": [1, 2]}, {"a": [1, 2]}) == []
    assert R.differences({"a": [1, 2]}, {"a": [1, True]}) == [{"where": "a[1]", "stored": 2, "now": True}]
    assert R.differences({"a": 1}, {"b": 1})[0] == {"where": "a", "stored": 1, "now": None}
