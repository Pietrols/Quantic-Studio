"""Controller runtime: order, shared tags, boundaries, faults and checkpoints of one task (WP-5.08). Expected values are worked by hand."""
import copy
import json
import random
from pathlib import Path

import pytest
from qe_core.automation import migrate_plc_model, validate_automation
from qe_plc import run as R
from qe_plc import values as T
from qe_plc.ir.machine import DamagedState
from qe_plc.runtime import Controller, Stopped
from qe_plc.study import run_scan_study

LEGACY = Path(__file__).resolve().parents[4] / "examples/plc/motor_starter"


def program(name, text, **ports):
    """A program unit. Ports as In_X="BOOL" for an input, Out_X="INT" for an output, any other name for an internal variable."""
    rows = [{"id": f"{name}/{k.split('_', 1)[1] if k[:3] in ('In_', 'Out') else k}", "name": k.split("_", 1)[1] if k[:3] in ("In_", "Out") else k,
             "section": "input" if k[:3] == "In_" else "output" if k[:4] == "Out_" else "internal", "type": t} for k, t in ports.items()]
    return {"id": name, "name": name, "kind": "program", "variables": rows, "body": {"language": "st", "text": text}}


def model(units, links, tags, order=None, period=100, **more):
    """One controller with one task. `links` maps "Program/Variable" to a tag; every program runs once, in `order`."""
    order = order or [u["name"] for u in units if u["kind"] == "program"]
    return {"schema_version": "1.0.0", "project_id": "p", "name": "P", "data_types": more.get("data_types", []), "devices": [], "processes": more.get("processes", []), "program_units": units,
            "controllers": [{"id": "c1", "name": "PLC", "profile": {"profile_id": "quantic-st-1.0", "version": "1.0.0"}, "io_modules": [], "resources": [{
                "id": "r1", "name": "CPU", "tags": [{"id": "t-" + k, "name": k, **(v if isinstance(v, dict) and "type" in v else {"type": v})} for k, v in tags.items()],
                "tasks": [{"id": "k1", "name": "Main", "kind": "cyclic", "period_ms": period, "priority": 1}],
                "program_instances": [{"id": f"i-{n}", "name": f"{n}_1", "unit_id": n, "task_id": "k1", "connections": [
                    {"variable_id": k, "tag_id": "t-" + v} for k, v in links.items() if k.split("/")[0] == n]} for n in order]}]}]}


def study(duration=500, events=(), **more):
    return {"id": "s1", "name": "Study", "kind": "controller", "task_id": "k1", "duration_ms": duration, "detail_from_ms": 0, "events": list(events), **more}


def event(time, target, value, **more):
    return {"time_ms": time, "target_id": target, "value": value, **more}


def signals(trace):
    return {s["name"]: s["changes"] for s in trace["signals"]}


def refused(m, row):
    result, trace, found = R.run_study(m, row)
    assert result is None and trace is None
    return [(d.code, d.element_ref["field"]) for d in found]


COUNT = program("Count", "IF Go THEN N := N + 1; END_IF;", In_Go="BOOL", Out_N="INT")
TWICE = program("Twice", "D := X * 2;", In_X="INT", Out_D="INT")
PAIR = {"Count/Go": "Go", "Count/N": "N", "Twice/X": "N", "Twice/D": "D"}
TAGS = {"Go": "BOOL", "N": "INT", "D": "INT"}


# order and boundaries ---------------------------------------------------------------------------
def test_a_later_program_sees_the_value_of_the_same_scan_and_an_earlier_one_a_scan_later():
    go = [event(100, "t-Go", True), event(300, "t-Go", False)]
    result, trace, found = R.run_study(model([COUNT, TWICE], PAIR, TAGS), study(events=go))
    # Go is TRUE in the scans at 100 and 200 ms. What a scan writes counts from its end.
    assert not found and result["status"] == "complete" and signals(trace) == {
        "Go": [[0, False], [100, True], [300, False]], "N": [[0, 0], [200, 1], [300, 2]], "D": [[0, 0], [200, 2], [300, 4]]}
    assert [p["inputs"] for p in trace["scans"][1]["programs"]] == [{"Go": True}, {"X": 1}]
    _, trace, _ = R.run_study(model([COUNT, TWICE], PAIR, TAGS, order=["Twice", "Count"]), study(events=go))
    # Twice runs first now and reads the N of the scan before.
    assert signals(trace)["N"] == [[0, 0], [200, 1], [300, 2]] and signals(trace)["D"] == [[0, 0], [300, 2], [400, 4]]


@pytest.mark.parametrize("time,scan", [(0, 0), (1, 1), (99, 1), (100, 1), (101, 2), (200, 2)])
def test_an_event_counts_from_the_first_scan_that_starts_at_its_time_or_later(time, scan):
    _, trace, _ = R.run_study(model([COUNT, TWICE], PAIR, TAGS), study(events=[event(time, "t-Go", True)]))
    assert [s["programs"][0]["inputs"]["Go"] for s in trace["scans"]] == [k >= scan for k in range(5)]


def test_events_of_one_time_keep_the_order_of_the_study():
    both = [event(100, "t-Go", True), event(100, "t-Go", False)]
    m = model([COUNT, TWICE], PAIR, TAGS)
    assert signals(R.run_study(m, study(events=both))[1])["N"] == [[0, 0]]
    assert signals(R.run_study(m, study(events=both[::-1]))[1])["N"][-1] == [500, 4]


def test_the_last_writer_of_a_tag_wins_and_programs_between_see_the_first():
    one, two = program("One", "V := 1;", Out_V="INT"), program("Two", "V := 2;", Out_V="INT")
    look = program("Look", "Seen := X;", In_X="INT", Out_Seen="INT")
    links = {"One/V": "V", "Two/V": "V", "Look/X": "V", "Look/Seen": "Seen"}
    result, trace, found = R.run_study(model([one, look, two], links, {"V": "INT", "Seen": "INT"}), study(200))
    assert signals(trace) == {"V": [[0, 0], [100, 2]], "Seen": [[0, 0], [100, 1]]}
    assert [(d.code, d.severity) for d in found] == [("SEVERAL_WRITERS", "warning")] and "Two_1, wins" in found[0].message
    assert result["status"] == "complete"


def test_a_program_can_take_back_what_the_operator_set():
    """A request bit: the operator sets it, the program does the work once and clears it."""
    unit = program("Serve", "IF Asked THEN Done := Done + 1; END_IF;\nClear := FALSE;", In_Asked="BOOL", Out_Clear="BOOL", Out_Done="INT")
    m = model([unit], {"Serve/Asked": "Request", "Serve/Clear": "Request", "Serve/Done": "Done"}, {"Request": "BOOL", "Done": "INT"})
    _, trace, found = R.run_study(m, study(600, [event(150, "t-Request", True), event(400, "t-Request", True)]))
    assert not found and signals(trace) == {"Request": [[0, False], [200, True], [300, False], [400, True], [500, False]], "Done": [[0, 0], [300, 1], [500, 2]]}


def test_a_tag_starts_with_its_own_value_and_two_instances_of_a_program_have_their_own_memory():
    m = model([COUNT], {"Count/Go": "Go", "Count/N": "N"}, {"Go": {"type": "BOOL", "initial": True}, "N": {"type": "INT", "initial": 40}, "M": "INT"})
    second = {**copy.deepcopy(m["controllers"][0]["resources"][0]["program_instances"][0]), "id": "i2", "name": "Count_2"}
    second["connections"] = [{"variable_id": "Count/N", "tag_id": "t-M"}]
    m["controllers"][0]["resources"][0]["program_instances"].append(second)
    result, trace, _ = R.run_study(m, study(300, [event(100, "i2", True, port="Count/Go")]))
    # N shows the start value of its tag until the program writes its own count.
    assert signals(trace) == {"Go": [[0, True]], "N": [[0, 40], [100, 1], [200, 2], [300, 3]], "M": [[0, 0], [200, 1], [300, 2]], "Count_2.Go": [[0, False], [100, True]]}
    assert [p["instance_name"] for p in result["programs"]] == ["Count_1", "Count_2"]


def test_structures_and_arrays_travel_as_copies():
    kinds = [{"id": "d1", "name": "Pair", "kind": "structure", "fields": [{"name": "A", "type": "INT"}, {"name": "B", "type": "REAL"}]}]
    row = {"array": [{"low": 1, "high": 2}], "of": "Pair"}
    make = program("Make", "Out[1].A := Out[1].A + 1;", Out_Out=row)
    take = program("Take", "Mine := X;\nMine[1].A := Mine[1].A + 100;\nSum := Mine[1].A;", In_X=row, Mine=row, Out_Sum="INT")
    m = model([make, take], {"Make/Out": "P", "Take/X": "P", "Take/Sum": "Sum"}, {"P": row, "Sum": "INT"}, data_types=kinds)
    _, trace, found = R.run_study(m, study(300))
    assert not found and signals(trace) == {"Sum": [[0, 0], [100, 101], [200, 102], [300, 103]]}
    assert trace["scans"][2]["programs"][0]["outputs"]["Out"][0] == {"A": 3, "B": 0.0}


# the same as one program alone --------------------------------------------------------------------
def test_a_task_with_one_program_gives_the_scans_of_that_program_alone():
    rng = random.Random(508)
    unit = program("Mix", "T(IN := A, PT := T#250ms);\nC(CU := T.Q, R := B, PV := 3);\nQ := C.Q;\nN := C.CV;\nIF A AND NOT B THEN Z := Z + 0.1; END_IF;",
                   In_A="BOOL", In_B="BOOL", Out_Q="BOOL", Out_N="INT", Out_Z="REAL", T="TON", C="CTU")
    m = model([unit], {"Mix/A": "A", "Mix/B": "B", "Mix/Q": "Q", "Mix/N": "N", "Mix/Z": "Z"}, {"A": "BOOL", "B": "BOOL", "Q": "BOOL", "N": "INT", "Z": "REAL"})
    for _ in range(20):
        events = [event(rng.randrange(0, 8000), rng.choice(["t-A", "t-B"]), rng.random() < 0.7) for _ in range(40)]
        alone = {**study(8000, events), "kind": "scan", "instance_id": "i-Mix"}
        del alone["task_id"]
        a, ta, fa = R.run_study(m, alone)
        b, tb, fb = R.run_study(m, study(8000, events))
        assert not [d for d in fa + fb if d.severity == "error"] and a["scans"] == b["scans"] == 80
        for x, y in zip(ta["scans"], tb["scans"], strict=True):
            assert {k: x[k] for k in ("inputs", "outputs", "steps", "blocks")} == {k: y["programs"][0][k] for k in ("inputs", "outputs", "steps", "blocks")}
        assert signals(ta) == signals(tb)


def test_the_motor_starter_as_a_task_gives_what_the_first_engine_gives():
    legacy, request, data = (json.loads((LEGACY / n).read_text(encoding="utf-8")) for n in ("starter.json", "scan.json", "starter-events.json"))
    project, rng = migrate_plc_model(legacy).value, random.Random(58)
    task = project["controllers"][0]["resources"][0]["tasks"][0]["id"]
    names, ports = {"start": "tag:Start", "stop": "tag:Stop", "permissive": "tag:Permissive"}, {"ol_event": "overload_event", "ol_reset": "overload_reset"}
    request["execution"]["stop_time_s"] = 3
    seen = set()
    for _ in range(30):
        samples, events = [], []
        for time in sorted({0, *rng.sample(range(10, 3000, 10), 14)}):
            now = {k: rng.random() < {"start": 0.6, "permissive": 0.9}.get(k, 0.2) for k in (*names, *ports)}
            samples.append({"time": time / 1000, "values": {k: {"value": v, "status": "valid", "diagnostics": []} for k, v in now.items()}})
            events += [event(time, names[k], v) if k in names else event(time, "process:motor-1", v, port=ports[k]) for k, v in now.items()]
        old, problems = run_scan_study(legacy, request, {**data, "samples": samples}, input_files=[], timestamp="2026-12-31T00:00:00Z")
        new, trace, found = R.run_study(project, study(3000, events, task_id=task))
        assert not problems and not [d for d in found if d.severity == "error"] and new["scans"] == 30
        for a, b in zip(old["scans"], trace["scans"], strict=True):
            mine = b["programs"][0]
            assert (a["inputs"], a["outputs"], a["blocks"], a["process"]) == (mine["inputs"], mine["outputs"], mine["blocks"], b["processes"]["process:motor-1"])
            after = b["processes"]["process:motor-1"]["after"]
            seen.add((after["contactor_closed"], after["overload_tripped"]))
    assert len(seen) == 3


# faults ---------------------------------------------------------------------------------------------
def broken():
    bad = program("Bad", "Q := 10 / (3 - X);", In_X="INT", Out_Q="INT")
    last = program("Last", "L := X;", In_X="INT", Out_L="INT")
    return model([COUNT, bad, last], {"Count/Go": "Go", "Count/N": "N", "Bad/X": "N", "Bad/Q": "Q", "Last/X": "N", "Last/L": "L"},
                 {"Go": {"type": "BOOL", "initial": True}, "N": "INT", "Q": "INT", "L": "INT"})


def test_a_fault_stops_the_controller_and_nothing_of_the_scan_gets_out():
    result, trace, found = R.run_study(broken(), study(1000))
    # N reaches 3 inside the third scan. Count had finished, but its 3 never counts outside; Last did not run.
    assert (result["status"], result["scans"], result["reached_ms"]) == ("stopped", 2, 200)
    assert signals(trace)["N"] == [[0, 0], [100, 1], [200, 2]] and signals(trace)["L"] == [[0, 0], [100, 1], [200, 2]] and signals(trace)["Q"] == [[0, 0], [100, 5], [200, 10]]
    stop = result["stopped"]
    assert (stop["scan"], stop["time_ms"], stop["program"], stop["finished"], stop["inputs"]) == (2, 200, "i-Bad", ["i-Count"], {"X": 3})
    assert [(d.code, d.element_ref["element_id"], d.element_ref["field"].split(":")[1], d.severity) for d in found] == [("DIVIDE_BY_ZERO", "Bad", "1", "error")]


def test_the_runtime_itself_goes_back_to_the_last_commit_and_does_not_go_on():
    controller = Controller(R.prepare(broken(), study(1000)).value["run"])
    controller.cycle()
    controller.cycle()
    before = copy.deepcopy(controller.tags)
    with pytest.raises(Stopped) as stop:
        controller.cycle([("t-Q", 99)])
    assert stop.value.number == 1 and controller.tags == before and controller.cycles == 2
    for action in (controller.cycle, controller.checkpoint):
        with pytest.raises(RuntimeError):
            action()


def test_an_endless_loop_stops_at_its_limit_and_names_its_program():
    m = model([COUNT, program("Loop", "WHILE TRUE DO X := X + 1; IF X > 5 THEN X := 0; END_IF; END_WHILE;", X="INT")], {"Count/Go": "Go"}, {"Go": "BOOL"})
    result, _, found = R.run_study(m, study())
    assert result["status"] == "stopped" and result["scans"] == 0 and result["last_scan"] is None and result["stopped"]["program"] == "i-Loop" and found[-1].code == "EXECUTION_LIMIT"


# checkpoints ------------------------------------------------------------------------------------------
def rich():
    """Timers, counters, edges, a bistable, a user block with a nested block, an array of blocks, text, time, a structure and a motor starter."""
    inner = {**program("Pulse", "E(CLK := I);\nIF E.Q THEN K := K + 1; END_IF;\nO := K;", In_I="BOOL", Out_O="INT", E="R_TRIG", K="INT"), "kind": "function_block"}
    kinds = [{"id": "d1", "name": "Mode", "kind": "enumeration", "values": ["Off", "On"]}, {"id": "d2", "name": "Rec", "kind": "structure", "fields": [{"name": "M", "type": "Mode"}, {"name": "V", "type": "LREAL"}]}]
    first = program("First", "T1(IN := A, PT := T#230ms); T2(IN := NOT A, PT := T#170ms); P1(IN := A, PT := T#150ms);\nC1(CU := T1.Q, CD := B, R := FALSE, LD := FALSE, PV := 4);\nS(SET1 := T1.Q, RESET := B);\n"
                    "FOR I := 1 TO 3 DO W[I](I := A XOR (I = 2)); END_FOR;\nCoil := S.Q1 AND Fb = Coil OR A;\nSum := W[1].O * 100 + W[2].O * 10 + C1.CV;\nR.V := R.V * 1.01 + 0.3; IF P1.Q THEN R.M := On; ELSE R.M := Off; END_IF;\nBig := Big + 9007199254740993;\nAgo := T2.ET;",
                    In_A="BOOL", In_B="BOOL", In_Fb="BOOL", Out_Coil="BOOL", Out_Sum="INT", Out_R="Rec", Out_Ago="TIME", Big="LINT", I="INT",
                    T1="TON", T2="TOF", P1="TP", C1="CTUD", S="SR", W={"array": [{"low": 1, "high": 3}], "of": "Pulse"})
    second = program("Second", "IF Sum MOD 2 = 0 THEN Note := CONCAT(IN1 := LEFT(IN := Note, L := 5), IN2 := 'x'); END_IF;\nLong := R.V; F(CLK := Ol); IF F.Q THEN Trips := Trips + 1; END_IF;",
                     In_Sum="INT", In_R="Rec", In_Ol="BOOL", Out_Note={"string_length": 9}, Out_Long="LREAL", Out_Trips="INT", F="F_TRIG")
    tags = {"A": "BOOL", "B": "BOOL", "Fb": "BOOL", "K1": "BOOL", "Ol": "BOOL", "Sum": "INT", "Rec1": "Rec"}
    links = {"First/A": "A", "First/B": "B", "First/Fb": "Fb", "First/Coil": "K1", "First/Sum": "Sum", "First/R": "Rec1", "Second/Sum": "Sum", "Second/R": "Rec1", "Second/Ol": "Ol"}
    process = {"id": "m1", "kind": "motor_starter", "wiring": {"coil": "t-K1", "contactor_feedback": "t-Fb", "overload_ok": "t-Ol"}, "initial": {"contactor_closed": False, "overload_tripped": False}}
    return model([inner, first, second], links, tags, order=["First", "Second"], data_types=kinds, processes=[process])


def rich_run(seed, cycles=60):
    rng = random.Random(seed)
    events = [event(rng.randrange(0, cycles * 100), t, rng.random() < 0.5) for t in ("t-A", "t-B") for _ in range(25)]
    events += [event(rng.randrange(0, cycles * 100), "m1", rng.random() < 0.4, port=p) for p in ("overload_event", "overload_reset") for _ in range(12)]
    prepared = R.prepare(rich(), study(cycles * 100, events))
    assert prepared.value, prepared.diagnostics
    return prepared.value["run"]


def drive(controller, run, until):
    """Cycles up to number `until`, with the events that are due."""
    scans = []
    while controller.cycles < until:
        low, high = (controller.cycles - 1) * 100, controller.cycles * 100
        due = [(tuple(t[1:].split(".")) if t[0] == "." else t, v) for time, t, v in run["events"] if low < time <= high or time == 0 == controller.cycles]
        scans.append(controller.cycle(due))
    return scans


def test_a_run_stopped_at_any_cycle_goes_on_as_if_it_never_stopped():
    for seed in (1, 2, 3):
        run = rich_run(seed)
        whole, end = Controller(run), 60
        scans = drive(whole, run, end)
        assert len({s["programs"][0]["outputs"]["Sum"] for s in scans}) > 8 and scans[-1]["programs"][1]["outputs"]["Trips"] > 0
        for stop in (0, 1, 7, 23, 38, 59, 60):
            first = Controller(run)
            drive(first, run, stop)
            paper = json.dumps(first.checkpoint(), allow_nan=False)  # through text, as a file would keep it
            second = Controller.resume(json.loads(json.dumps(run)), json.loads(paper))
            drive(first, run, min(end, stop + 5))  # the old one goes on and must not touch the new one
            assert drive(second, run, end) == scans[stop:]
            assert second.checkpoint() == whole.checkpoint()


def test_a_real_in_a_checkpoint_is_a_single_precision_number():
    kind = {"array": [[1, 2]], "of": "REAL"}
    assert T.held([0.5, T.round32(0.1)], kind, {}) and not T.held([0.5, 0.1], kind, {}) and not T.held([0.5], kind, {}) and T.held(0.1, "LREAL", {})


def test_a_damaged_or_foreign_checkpoint_is_refused_at_its_place():
    run = rich_run(1)
    controller = Controller(run)
    drive(controller, run, 20)
    good = json.loads(json.dumps(controller.checkpoint()))
    Controller.resume(run, good)
    first = ("programs", 0, "values")
    for path, value, word in [
        (("checkpoint_version",), "2", "version"), (("identity",), "x", "another controller"), (("cycles",), -1, "cycles"), (("cycles",), True, "cycles"), (("cycles",), 21, "another cycle"),
        (("programs",), [], "programs"), (("tags", "t-Sum"), 40000, "t-Sum"), (("tags", "t-Sum"), True, "t-Sum"), (("tags", "t-Rec1", "M"), "Fast", "t-Rec1"), (("tags", "t-Rec1", "V"), float("nan"), "t-Rec1"),
        ((*first, "BIG"), 2**70, "i-First.Big"), ((*first, "BIG"), 1.0, "i-First.Big"), ((*first, "T1", "block", "Q"), 1, "T1.Q"), ((*first, "C1", "block", "CV"), 40000, "C1.CV"), ((*first, "C1", "block"), {}, "C1"),
        ((*first, "T1"), None, "T1"), ((*first, "W"), [], "W"), ((*first, "W", 1, "E", "given", "CLK"), "no", "W[2].E.CLK"), ((*first, "W", 0), 5, "W[1]"), ((*first, "SUM"), None, "Sum"),
        (("processes", 0, "state", "contactor_closed"), 1, "m1"), (("processes", 0, "held"), {}, "m1"), (("programs", 1, "scans"), 3, "i-Second"), (("programs", 1, "recorded"), -1, "i-Second"),
    ]:
        bad = copy.deepcopy(good)
        place = bad
        for key in path[:-1]:
            place = place[key]
        place[path[-1]] = value
        with pytest.raises(DamagedState, match=r".*" + word.replace("[", r"\[").replace("]", r"\]").replace(".", r"\.")):
            Controller.resume(run, bad)
    for bad in (None, [], {}, {**good, "more": 1}):
        with pytest.raises(DamagedState):
            Controller.resume(run, bad)
    # Another program, order or link is another controller. Other events are not.
    other = copy.deepcopy(run)
    other["programs"].reverse()
    with pytest.raises(DamagedState):
        Controller.resume(other, good)
    Controller.resume({**run, "events": [], "duration_ms": 100}, good)


# what is refused, and what is only said ------------------------------------------------------------------
@pytest.mark.parametrize("change,answer", [
    ({"task_id": "gone"}, ("MISSING_LINK", "task_id")), ({"task_id": 5}, ("SCHEMA_INVALID", "task_id")), ({"duration": 5_000_100}, ("RUN_LIMIT", "duration_ms")),
    ({"events": [event(0, "t-N", 5)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "t-D", 5)]}, ("EVENT_TARGET", "events.0.target_id")),
    ({"events": [event(0, "gone", 5)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "i-Count", True, port="Count/Go")]}, ("EVENT_TARGET", "events.0.target_id")),
    ({"events": [event(0, "t-Go", True, port="x")]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "t-Go", 1)]}, ("EVENT_VALUE", "events.0.value")),
])
def test_what_a_study_of_a_task_cannot_do_is_refused_by_field(change, answer):
    assert refused(model([COUNT, TWICE], PAIR, TAGS), study(**change)) == [answer]


def test_an_event_on_a_written_tag_is_taken_when_a_program_reads_it_first():
    m = model([COUNT, TWICE], PAIR, TAGS, order=["Twice", "Count"])
    _, trace, _ = R.run_study(m, study(events=[event(200, "t-N", 7)]))
    assert signals(trace)["D"] == [[0, 0], [300, 14], [400, 0]] and signals(trace)["N"] == [[0, 0], [200, 7], [300, 0]]


def test_the_limit_of_work_counts_every_program():
    m = model([COUNT, TWICE], PAIR, TAGS, period=1)
    assert refused(m, study(50_001)) == [("RUN_LIMIT", "duration_ms")]
    assert R.prepare(m, study(50_000)).value


def test_an_empty_task_an_event_task_and_a_program_that_does_not_build():
    m = model([COUNT], {}, {"Go": "BOOL"})
    m["controllers"][0]["resources"][0]["tasks"].append({"id": "k2", "name": "Alarm", "kind": "event", "trigger_tag_id": "t-Go", "priority": 0})
    m["controllers"][0]["resources"][0]["tasks"].append({"id": "k3", "name": "Idle", "kind": "cyclic", "period_ms": 10, "priority": 2})
    assert refused(m, study(task_id="k2")) == [("NEEDS_RUNTIME", "task_id")] and refused(m, study(task_id="k3")) == [("EMPTY_TASK", "task_id")]
    m = model([COUNT, program("Wrong", "Q := Nothing;", Out_Q="INT")], {}, {})
    assert [f.split(":")[0] for _, f in refused(m, study())] == ["body"]


def test_events_that_no_scan_can_see_give_a_warning():
    m = model([COUNT, TWICE], PAIR, TAGS)

    def said(*events):
        found = R.run_study(m, study(events=[event(t, "t-Go", v) for t, v in events]))[2]
        assert all(d.severity == "warning" for d in found)
        return [d.code for d in found]
    assert said((110, True), (190, False)) == ["EVENT_TOO_SHORT"]  # pressed and released between two scans
    assert said((110, True), (201, False)) == [] and said((400, True)) == [] and said((401, True)) == ["EVENT_TOO_LATE"]
    assert said((110, False), (190, True)) == []  # nothing is lost: it was FALSE before
    assert said((50, True), (110, False), (190, True)) == ["EVENT_TOO_SHORT"]


def test_a_tag_of_another_task_and_a_starter_shared_between_tasks():
    m = model([COUNT, TWICE], PAIR, TAGS)
    r = m["controllers"][0]["resources"][0]
    r["tasks"].append({"id": "k2", "name": "Slow", "kind": "cyclic", "period_ms": 1000, "priority": 2})
    r["program_instances"][0]["task_id"] = "k2"
    result, trace, found = R.run_study(m, study())
    assert [p["instance_id"] for p in result["programs"]] == ["i-Twice"] and [(d.code, d.severity) for d in found] == [("OTHER_WRITER", "warning")]
    shared = rich()
    r = shared["controllers"][0]["resources"][0]
    r["tasks"].append({"id": "k2", "name": "Slow", "kind": "cyclic", "period_ms": 1000, "priority": 2})
    r["program_instances"][0]["task_id"] = "k2"
    assert refused(shared, study()) == [("NEEDS_RUNTIME", "task_id")]


def test_work_is_counted_for_each_program():
    loop = program("Loop", "FOR I := 1 TO N DO S := S + 1; END_FOR;", In_N="INT", I="INT", S="DINT")
    result, _, _ = R.run_study(model([COUNT, loop], {"Count/Go": "Go", "Count/N": "N", "Loop/N": "N"}, {"Go": {"type": "BOOL", "initial": True}, "N": "INT"}), study(400))
    # IF and assignment; FOR, four turns and four assignments in the last scan.
    assert [(w["instance_id"], w["most_statements"], w["at_scan"]) for w in result["work"]] == [("i-Count", 2, 0), ("i-Loop", 9, 3)]
    assert all(w["limit"] >= 100_000 for w in result["work"])


def test_names_do_not_belong_to_the_calculation_but_order_does():
    def digest(m, s=None):
        return R.input_hash(R.prepare(m, s or study()).value["run"])
    m = model([COUNT, TWICE], PAIR, TAGS)
    renamed = copy.deepcopy(m)
    r = renamed["controllers"][0]["resources"][0]
    r["tags"][1]["name"], r["tasks"][0]["name"], r["program_instances"][0]["name"], renamed["name"] = "Tag9", "Task9", "Run9", "Project9"
    assert digest(renamed, study(name="Other", id="s9")) == digest(m)
    assert digest(model([COUNT, TWICE], PAIR, TAGS, order=["Twice", "Count"])) != digest(m) != digest(m, study(600))


def test_a_stored_task_run_is_plain_json_and_repeats():
    a, b = (R.run_study(rich(), study(3000, [event(100, "t-A", True)])) for _ in range(2))
    assert not R.differences(json.loads(json.dumps(a[:2], allow_nan=False)), json.loads(json.dumps(b[:2])))
    # Whole numbers beyond what a browser reads exactly travel as text, and only there.
    assert a[0]["detail"]["scans"] == 30


def test_the_kind_decides_the_fields_of_a_study():
    document = {"schema_version": "1.0.0", "model": model([COUNT], {}, {}), "studies": [study()]}
    assert not [d for d in validate_automation(document) if d.severity == "error"]
    for change in ({"instance_id": "i1"}, {"kind": "scan"}):
        assert [d.code for d in validate_automation({**document, "studies": [{**study(), **change}]}) if d.severity == "error"] == ["SCHEMA_INVALID"]
    assert R.check_document(document) == []


@pytest.mark.parametrize("order,at", [(["C", "B", "A"], 300), (["A", "B", "C"], 200)])
def test_the_exercise_of_the_learning_note(order, at):
    units = [program(name, "Y := X;", In_X="INT", Out_Y="INT") for name in "ABC"]
    links = {"A/X": "Sensor", "A/Y": "X1", "B/X": "X1", "B/Y": "Y1", "C/X": "Y1", "C/Y": "Valve"}
    _, trace, _ = R.run_study(model(units, links, dict.fromkeys(("Sensor", "X1", "Y1", "Valve"), "INT"), order=order, period=50), study(events=[event(120, "t-Sensor", 7)]))
    assert signals(trace)["Valve"] == [[0, 0], [at, 7]]


@pytest.mark.parametrize("name", ["i-Flag|Flag/On", "i-Flag@Flag/On", "@m@overload_event"])
def test_an_open_input_is_never_taken_for_a_tag_whose_id_looks_like_it(name):
    # IDs of an imported project may hold any character but a "." (review of WP-5.08).
    flag = program("Flag", "Lamp := On;", In_On="BOOL", Out_Lamp="BOOL")
    m = model([COUNT, flag], {"Count/Go": "Go", "Count/N": "N"}, {"Go": "BOOL", "N": "INT"})
    row = json.loads(json.dumps(m).replace('"t-N"', json.dumps(name)))
    result, trace, found = R.run_study(row, study(300, [event(0, "t-Go", True), event(100, "i-Flag", True, port="Flag/On")]))
    assert not found and result["status"] == "complete" and signals(trace) == {
        "Go": [[0, True]], "N": [[0, 0], [100, 1], [200, 2], [300, 3]], "Flag_1.On": [[0, False], [100, True]], "Flag_1.Lamp": [[0, False], [200, True]]}
