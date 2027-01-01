"""All tasks of a CPU together (WP-5.11). Schedules and values are worked by hand; random sets are compared with a plain simulation in steps of time."""
import copy
import json
import math
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest
from qe_plc import run as R
from qe_plc import schedule
from test_controller_runtime import COUNT, PAIR, TAGS, TWICE, event, model, program

EXAMPLE = json.loads((Path(__file__).resolve().parents[4] / "examples/automation/plc_basics/automation.json").read_text(encoding="utf-8"))
TICK = program("Tick", "N := N + 1;", Out_N="INT")


def cpu(tasks, units, tags=None, links=None, processes=()):
    """A CPU. `tasks` maps a name to (period or trigger tag, priority, programs); a program may appear once."""
    m = model(units, links or {}, tags or {}, processes=list(processes))
    resource = m["controllers"][0]["resources"][0]
    resource["tasks"] = [{"id": f"k-{n}", "name": n, "priority": p, **({"kind": "cyclic", "period_ms": when} if isinstance(when, int) else {"kind": "event", "trigger_tag_id": f"t-{when}"})} for n, (when, p, _) in tasks.items()]
    where = {name: f"k-{n}" for n, (_, _, programs) in tasks.items() for name in programs}
    for instance in resource["program_instances"]:
        instance["task_id"] = where[instance["name"][:-2]]
    return m


def ask(duration, costs=None, events=(), detail=0):
    """`costs` maps a task to milliseconds for each run, or to (microseconds for a run, nanoseconds for a statement)."""
    rows = [{"task_id": f"k-{n}", "run_us": c[0] if isinstance(c, tuple) else round(c * 1000), "statement_ns": c[1] if isinstance(c, tuple) else 0} for n, c in (costs or {}).items()]
    return {"id": "s", "name": "S", "kind": "resource", "resource_id": "r1", "duration_ms": duration, "detail_from_ms": detail, "events": list(events), "costs": rows}


def go(m, row):
    result, trace, found = R.run_study(m, row)
    assert result is not None, [d.message for d in found]
    json.dumps([result, trace], allow_nan=False)
    return result, {s["name"]: s["changes"] for s in trace["signals"]}, found, trace


def table(result):
    """[(task, release, start, end, segments)]"""
    names = [t["name"] for t in result["tasks"]]
    return [(names[k], release, start, end, parts) for k, release, start, end, _, parts in result["schedule"]["rows"]]


def trio(*sizes):
    """Three tasks with one counting program each: (name, period, priority)."""
    units = [{**copy.deepcopy(TICK), "id": n, "name": n, "variables": [{**v, "id": f"{n}/{v['name']}"} for v in TICK["variables"]]} for n, _, _ in sizes]
    return cpu({n: (period, priority, [n]) for n, period, priority in sizes}, units)


# schedules by hand -----------------------------------------------------------------------------
def test_an_urgent_task_interrupts_and_the_other_goes_on():
    # Fast: 2 ms every 10 ms. Slow: 15 ms every 40 ms.  F 0-2, S 2-10, F 10-12, S 12-19 (8 + 7 = 15), F 20-22, F 30-32
    result, *_ = go(trio(("Slow", 40, 5), ("Fast", 10, 1)), ask(40, {"Slow": 15, "Fast": 2}))
    assert table(result) == [("Fast", 0, 0, 2, [[0, 2]]), ("Fast", 10, 10, 12, [[10, 12]]), ("Slow", 0, 2, 19, [[2, 10], [12, 19]]), ("Fast", 20, 20, 22, [[20, 22]]), ("Fast", 30, 30, 32, [[30, 32]])]
    slow, fast = result["tasks"]
    assert (slow["worst_response_ms"], slow["longest_delay_ms"], slow["interrupted"], slow["longest_run_ms"]) == (19, 2, 1, 15) and (fast["worst_response_ms"], fast["runs"], fast["interrupted"]) == (2, 4, 0)
    assert result["load_percent"] == 57.5 and result["status"] == "complete" and result["unfinished"] == 0  # (15 + 4 x 2) / 40


def test_equal_priority_waits_its_turn_and_the_project_order_breaks_a_tie():
    # Both released at 0: A is first in the project. B waits and is not interrupted by the release of A at 10, because it waits longer.
    result, *_ = go(trio(("A", 10, 3), ("B", 20, 3)), ask(20, {"A": 6, "B": 6}))
    assert table(result) == [("A", 0, 0, 6, [[0, 6]]), ("B", 0, 6, 12, [[6, 12]]), ("A", 10, 12, 18, [[12, 18]])]


def test_a_task_that_still_runs_skips_its_next_release():
    result, _, found, _ = go(trio(("Long", 10, 1)), ask(40, {"Long": 14}))
    assert table(result) == [("Long", 0, 0, 14, [[0, 14]]), ("Long", 20, 20, 34, [[20, 34]])]
    task = result["tasks"][0]
    assert (task["releases"], task["runs"], task["skipped"]) == (4, 2, 2) and [(d.code, d.severity) for d in found] == [("RELEASE_SKIPPED", "warning")] and "2 times, first at 10 ms" in found[0].message


def test_an_end_and_a_release_at_one_moment_do_not_overlap():
    result, _, found, _ = go(trio(("Full", 10, 1)), ask(30, {"Full": 10}))
    assert (result["tasks"][0]["runs"], result["tasks"][0]["skipped"], result["load_percent"]) == (3, 0, 100.0) and not found


def test_what_has_not_ended_at_the_end_of_the_study_is_listed_without_an_end():
    result, signals, *_ = go(trio(("Slow", 100, 2), ("Fast", 10, 1)), ask(25, {"Slow": 40, "Fast": 1}))
    assert table(result)[-1] == ("Slow", 0, 1, None, [[1, 10], [11, 20], [21, 25]]) and result["unfinished"] == 1 and signals["Slow_1.N"] == [[0, 0]]


def test_the_time_of_a_run_grows_with_its_statements():
    unit = program("Main", "FOR I := 1 TO K DO N := N + 1; END_FOR;", In_K="INT", Out_N="INT", I="INT")
    m = cpu({"Main": (10, 1, ["Main"])}, [unit])
    result, *_ = go(m, ask(20, {"Main": (100, 1500)}, [event(10, "i-Main", 4, port="Main/K")]))
    (_, _, _, first, _), (_, _, _, second, _) = table(result)
    statements = [r[4] for r in result["schedule"]["rows"]]
    assert first == round(0.1 + statements[0] * 0.0015, 6) and second == round(10.1 + statements[1] * 0.0015, 6) and statements[1] - statements[0] == 8  # a turn and an assignment, four times


# schedules against another method --------------------------------------------------------------
def plain(sizes, costs, until):
    """The same schedule in steps of one millisecond, written without looking at the engine: [(task, release, start, end)]."""
    ready, rows = [], []
    for now in range(until):
        for k, (_, period, priority) in enumerate(sizes):
            if now % period == 0 and not any(j["task"] == k for j in ready):
                ready.append({"task": k, "priority": priority, "release": now, "left": costs[k], "start": None})
        if ready:
            job = sorted(ready, key=lambda j: (j["priority"], j["release"], j["task"]))[0]
            job["start"] = now if job["start"] is None else job["start"]
            job["left"] -= 1
            if job["left"] == 0:
                rows.append((sizes[job["task"]][0], job["release"], job["start"], now + 1))
                ready.remove(job)
    return rows


def test_random_task_sets_agree_with_a_simulation_in_steps_of_time():
    rnd = random.Random(511)
    for _ in range(60):
        sizes = [(n, rnd.randint(2, 30), rnd.randint(0, 3)) for n in "ABCD"[:rnd.randint(1, 4)]]
        costs = [rnd.randint(1, 9) for _ in sizes]
        until = rnd.randint(20, 150)
        result, *_ = go(trio(*sizes), ask(until, {n: c for (n, _, _), c in zip(sizes, costs)}))
        assert [r[:4] for r in table(result) if r[3] is not None] == plain(sizes, costs, until), (sizes, costs)


def test_the_worst_response_time_agrees_with_the_published_equation():
    # Joseph and Pandya, The Computer Journal 29 (1986) 390-395: R = C + sum over more urgent tasks of ceil(R / T) C, for tasks that end within their period.
    rnd, done = random.Random(86), 0
    while done < 40:
        sizes = [(n, rnd.randint(4, 24), k) for k, n in enumerate("ABC")]
        costs, answers = [rnd.randint(1, 5) for _ in sizes], []
        for k, (_, period, _) in enumerate(sizes):
            response, before = costs[k], 0
            while response != before and response <= period:
                before = response
                response = costs[k] + sum(math.ceil(before / sizes[j][1]) * costs[j] for j in range(k))
            answers.append(response if response <= period else None)
        if None in answers:
            continue
        done += 1
        until = math.lcm(*(s[1] for s in sizes))
        result, *_ = go(trio(*sizes), ask(min(until, 3000), {n: c for (n, _, _), c in zip(sizes, costs)}))
        assert [t["worst_response_ms"] for t in result["tasks"]] == answers  # all tasks start together at 0, which is the worst case


# values ----------------------------------------------------------------------------------------
def as_task(row):
    return next(i["task_id"] for c in EXAMPLE["model"]["controllers"] for r in c["resources"] for i in r["program_instances"] if i["id"] == row["instance_id"]) if "instance_id" in row else row["task_id"]


@pytest.mark.parametrize("number", range(len(EXAMPLE["studies"])))
def test_one_cyclic_task_without_execution_time_equals_the_study_of_the_task(number):
    row, task = EXAMPLE["studies"][number], as_task(EXAMPLE["studies"][number])
    whole = {k: v for k, v in row.items() if k != "instance_id"} | {"kind": "controller", "task_id": task}
    resource = next(r["id"] for c in EXAMPLE["model"]["controllers"] for r in c["resources"] if any(t["id"] == task for t in r["tasks"]))
    both = {k: v for k, v in whole.items() if k != "task_id"} | {"kind": "resource", "resource_id": resource, "costs": []}
    one, one_trace, _ = R.run_study(EXAMPLE["model"], whole)
    all_, all_trace, _ = R.run_study(EXAMPLE["model"], both)
    assert one["scans"] == all_["scans"] > 3 and len(one_trace["scans"]) == len(all_trace["scans"])
    for a, b in zip(one_trace["scans"], all_trace["scans"]):
        assert (a["time_ms"], a["programs"], a["processes"]) == (b["time_ms"], b["programs"], b["processes"])


def test_a_faster_task_reads_what_the_slower_one_gave_and_not_what_it_calculates():
    # Count runs 6 ms every 20 ms, Twice 1 ms every 5 ms and more urgent. N counts at 7 ms (1 + 6: Twice runs 0-1, 5-6), so 8 ms.
    m = cpu({"Count": (20, 5, ["Count"]), "Twice": (5, 1, ["Twice"])}, [COUNT, TWICE], TAGS, PAIR)
    result, signals, *_ = go(m, ask(40, {"Count": 6, "Twice": 1}, [event(0, "t-Go", True)]))
    assert [r[3] for r in table(result) if r[0] == "Count"] == [8, 28] and signals["N"] == [[0, 0], [8, 1], [28, 2]]
    assert signals["D"] == [[0, 0], [11, 2], [31, 4]]  # Twice starts at 10 and at 30, and ends 1 ms later


def test_a_value_that_changes_during_an_interruption_is_named_and_does_not_reach_the_interrupted_task():
    # Sum adds X twice, so a change in the middle would give an odd number.
    fast, slow = program("Fast", "X := X + 1;", Out_X="INT"), program("Sum", "A := X; B := X; Out := A + B;", In_X="INT", Out_Out="INT", A="INT", B="INT")
    m = cpu({"Slow": (100, 9, ["Sum"]), "Fast": (10, 1, ["Fast"])}, [slow, fast], {"X": "INT", "Total": "INT"}, {"Fast/X": "X", "Sum/X": "X", "Sum/Out": "Total"})
    result, signals, found, _ = go(m, ask(100, {"Slow": 25, "Fast": 1}))
    assert table(result)[-1][0] == "Fast" and signals["Total"] == [[0, 0], [28, 2]]  # it started at 1 ms with X = 1, and ran 1-10, 11-20, 21-28
    assert [d.code for d in found] == ["CHANGED_WHILE_INTERRUPTED"] and "Fast changed X while task Slow was interrupted, in 1 of its runs, first at 11 ms" in found[0].message


def test_two_tasks_that_write_one_tag():
    one, two = program("One", "Y := 1;", Out_Y="INT"), program("Two", "Y := 2;", Out_Y="INT")
    m = cpu({"A": (10, 1, ["One"]), "B": (10, 2, ["Two"])}, [one, two], {"Y": "INT"}, {"One/Y": "Y", "Two/Y": "Y"})
    _, signals, found, _ = go(m, ask(20, {"A": 1, "B": 2}))
    assert signals["Y"] == [[0, 0], [1, 1], [3, 2], [11, 1], [13, 2]] and [d.code for d in found] == ["SEVERAL_WRITERS"] and "belong to different tasks" in found[0].message


# events ----------------------------------------------------------------------------------------
def test_an_event_task_starts_at_the_edge_and_not_at_a_scan():
    m = cpu({"Main": (100, 5, ["Count"]), "Alarm": ("Trip", 0, ["Tick"])}, [COUNT, TICK], {**TAGS, "Trip": "BOOL", "Hits": "INT"}, {"Count/Go": "Go", "Count/N": "N", "Tick/N": "Hits"})
    result, signals, found, _ = go(m, ask(300, {"Main": 10, "Alarm": 2}, [event(105, "t-Trip", True), event(120, "t-Trip", True), event(130, "t-Trip", False), event(250, "t-Trip", True)]))
    assert [r for r in table(result) if r[0] == "Alarm"] == [("Alarm", 105, 105, 107, [[105, 107]]), ("Alarm", 250, 250, 252, [[250, 252]])]  # TRUE again at 120 is no edge
    assert ("Main", 100, 100, 112, [[100, 105], [107, 112]]) in table(result) and signals["Hits"] == [[0, 0], [107, 1], [252, 2]] and result["tasks"][1]["trigger"] == "Trip"
    assert found == []  # nobody reads Trip, and its FALSE was needed for the second edge


def test_a_program_can_start_an_event_task():
    set_ = program("Set", "C := C + 1; Out := C = 2;", Out_Out="BOOL", C="INT")
    m = cpu({"Main": (10, 5, ["Set"]), "Next": ("Flag", 7, ["Tick"])}, [set_, TICK], {"Flag": "BOOL"}, {"Set/Out": "Flag"})
    result, *_ = go(m, ask(40, {"Main": 1, "Next": 1}))
    assert [r for r in table(result) if r[0] == "Next"] == [("Next", 11, 11, 12, [[11, 12]])]


def test_tasks_that_release_each_other_without_end_are_stopped():

    c = program("C", "Q := TRUE;", Out_Q="BOOL")
    off = program("Off", "X := FALSE; Y := TRUE;", Out_X="BOOL", Out_Y="BOOL")
    on = program("On", "Y := FALSE; X := TRUE;", Out_X="BOOL", Out_Y="BOOL")

    links = {"Off/X": "X", "Off/Y": "Y", "On/X": "X", "On/Y": "Y", "C/Q": "Q"}
    m = cpu({"Main": (10, 1, ["C"]), "K1": ("X", 2, ["Off"]), "K2": ("Y", 2, ["On"])}, [c, off, on], dict.fromkeys(("X", "Y", "Q"), "BOOL"), links)
    result, _, found, _ = go(m, ask(50, events=[event(5, "t-X", True)]))
    assert result["status"] == "stopped" and result["stopped"]["code"] == "EVENT_LOOP" and result["reached_ms"] == 5
    assert found[-1].code == "EVENT_LOOP" and found[-1].severity == "error" and found[-1].element_ref["field"] == "costs"
    # With an execution time the chain goes on in time, and the study ends.
    assert go(m, ask(50, {"K1": 1, "K2": 1}, [event(5, "t-X", True)]))[0]["status"] == "complete"


def test_a_study_of_events_has_a_limit_of_runs(monkeypatch):
    monkeypatch.setattr("qe_plc.resource.MAX_SCANS", 30)
    m = cpu({"Main": (100, 5, ["Count"]), "Alarm": ("Trip", 0, ["Tick"])}, [COUNT, TICK], {"Trip": "BOOL"})
    result, _, found, _ = go(m, ask(1000, events=[event(k, "t-Trip", k % 2 == 0) for k in range(100)]))
    assert result["stopped"]["code"] == "RUN_LIMIT" and found[-1].severity == "error" and found[-1].element_ref["field"] == "duration_ms"
    assert R.run_study(m, ask(100_000))[2][0].code == "RUN_LIMIT"


def test_runs_of_a_task_without_a_program_count_too(monkeypatch):
    monkeypatch.setattr("qe_plc.resource.MAX_SCANS", 30)
    m = cpu({"Main": (100, 5, ["Tick"]), "Empty": (1, 1, [])}, [TICK])
    assert [d.code for d in R.run_study(m, ask(40))[2]] == ["RUN_LIMIT"]
    # Event tasks are counted while the study runs.
    m = cpu({"Main": (100, 5, ["Count"]), "Empty": ("Trip", 0, [])}, [COUNT], {**TAGS, "Trip": "BOOL"}, {"Count/Go": "Go"})
    result, *_ = go(m, ask(100, events=[event(k, "t-Trip", k % 2 == 0) for k in range(100)]))
    assert result["stopped"]["code"] == "RUN_LIMIT" and result["tasks"][1]["runs"] == 29


def test_a_value_that_no_task_reads_in_time_is_named():
    m = cpu({"Main": (100, 5, ["Count"])}, [COUNT], TAGS, {"Count/Go": "Go", "Count/N": "N"})
    _, _, found, _ = go(m, ask(300, events=[event(110, "t-Go", True), event(150, "t-Go", False), event(400, "t-Go", True)]))
    assert [d.code for d in found] == ["EVENT_TOO_LATE", "EVENT_TOO_SHORT"] and "Go becomes TRUE at 110 ms and FALSE at 150 ms" in found[1].message
    # Reached by a run that starts between the two events, the same pulse is seen.
    assert [d.code for d in go(m, ask(300, events=[event(110, "t-Go", True), event(210, "t-Go", False)]))[2]] == []


def test_messages_come_in_the_order_of_time():
    m = cpu({"Main": (100, 5, ["Count"])}, [COUNT], TAGS, {"Count/Go": "Go", "Count/N": "N"})
    # The run from 0 to 250 ms makes the release of 100 ms get lost and hides the pulse, whichever comes first.
    for start, codes in ((10, ["EVENT_TOO_SHORT", "RELEASE_SKIPPED"]), (110, ["RELEASE_SKIPPED", "EVENT_TOO_SHORT"])):
        assert [d.code for d in go(m, ask(300, {"Main": 250}, [event(start, "t-Go", True), event(start + 20, "t-Go", False)]))[2]] == codes


def test_the_order_of_signals_does_not_depend_on_the_hash_seed_of_python():
    script = ("import hashlib, json, sys; sys.path.insert(0, sys.argv[1]); from test_resource import *; tags = {f'Trip{n}': 'BOOL' for n in 'ABCDEF'}\n"
              "m = cpu({'Main': (100, 5, ['Tick'])} | {t: (t, 1, []) for t in tags}, [TICK], tags); ready = R.prepare(m, ask(10)).value['run']\n"
              "result, _, _, trace = go(m, ask(10)); print(json.dumps([R.input_hash(ready), [s['name'] for s in result['signals']], [s['name'] for s in trace['signals']]]))")
    answers = {subprocess.run([sys.executable, "-c", script, str(Path(__file__).parent)], env={**os.environ, "PYTHONHASHSEED": str(seed)}, capture_output=True, text=True, check=True).stdout for seed in range(1, 6)}
    assert len(answers) == 1 and [n for n in json.loads(answers.pop())[1] if n.startswith("Trip")] == [f"Trip{n}" for n in "ABCDEF"]


def test_an_event_task_that_had_to_wait_did_not_see_its_short_pulse():
    m = cpu({"Busy": (100, 1, ["Tick"]), "Alarm": ("Go", 5, ["Count"])}, [TICK, COUNT], {**TAGS, "Hits": "INT"}, {"Count/Go": "Go", "Count/N": "N", "Tick/N": "Hits"})
    short = [event(5, "t-Go", True), event(6, "t-Go", False)]
    # Busy has the CPU until 20 ms. Alarm was released at 5 ms, starts at 20 ms and reads FALSE.
    result, signals, found, _ = go(m, ask(50, {"Busy": 20}, short))
    assert [r[:3] for r in table(result) if r[0] == "Alarm"] == [("Alarm", 5, 20)] and signals["N"] == [[0, 0]]
    assert [d.code for d in found] == ["EVENT_TOO_SHORT"] and "Go becomes TRUE at 5 ms and FALSE at 6 ms" in found[0].message
    # With a free CPU it starts at the edge and sees the pulse.
    assert go(m, ask(50, None, short))[1]["N"][-1][1] == 1 and go(m, ask(50, None, short))[2] == []


# motor starter ---------------------------------------------------------------------------------
def test_another_task_sees_the_feedback_of_a_motor_starter():
    drive, look = program("Drive", "Coil := Go AND Ok;", In_Go="BOOL", In_Ok="BOOL", Out_Coil="BOOL"), program("Look", "Seen := Fb;", In_Fb="BOOL", Out_Seen="BOOL")
    process = {"id": "m1", "kind": "motor_starter", "wiring": {"coil": "t-Coil", "contactor_feedback": "t-Fb", "overload_ok": "t-Ok"}, "initial": {"contactor_closed": False, "overload_tripped": False}}
    m = cpu({"Drive": (20, 1, ["Drive"]), "Look": (10, 2, ["Look"])}, [drive, look], dict.fromkeys(("Go", "Coil", "Fb", "Ok", "Seen"), "BOOL"),
            {"Drive/Go": "Go", "Drive/Ok": "Ok", "Drive/Coil": "Coil", "Look/Fb": "Fb", "Look/Seen": "Seen"}, [process])
    result, signals, *_ = go(m, ask(100, {"Drive": 2, "Look": 1}, [event(5, "t-Go", True), event(50, "m1", True, port="overload_event")]))
    # Drive reads Go at 20 and ends at 22: coil and contactor. Look starts at 22 and says so at 23.
    assert signals["Coil"][:2] == [[0, False], [22, True]] and signals["Fb"][:2] == [[0, False], [22, True]] and signals["Seen"][:2] == [[0, False], [23, True]]
    # The relay trips with the next run of Drive (60 to 62): the contactor opens at once, the coil one run later, when Drive reads the relay.
    assert signals["Ok"] == [[0, True], [62, False]] and signals["Fb"][-1] == [62, False] and signals["Coil"][-1] == [82, False] and result["processes"] == [{"id": "m1", "coil": "Coil", "task": "k-Drive"}]


# faults and refusals ---------------------------------------------------------------------------
def test_a_fault_stops_all_tasks_at_its_own_time():
    bad = program("Bad", "N := N + 1; X := 10 / (2 - N);", Out_N="INT", X="INT")
    m = cpu({"Slow": (100, 9, ["Bad"]), "Fast": (10, 1, ["Tick"])}, [bad, TICK], {"N": "INT", "C": "INT"}, {"Bad/N": "N", "Tick/N": "C"})
    result, signals, found, _ = go(m, ask(500, {"Slow": 15, "Fast": 1}))
    # The second run starts at 101 and is interrupted at 110, so the fault counts at 117. Fast has given its value at 111.
    assert (result["status"], result["reached_ms"], result["stopped"]["task"], result["stopped"]["started_ms"]) == ("stopped", 117, "k-Slow", 101) and result["stopped"]["program"] == "i-Bad"
    assert signals["N"] == [[0, 0], [17, 1]] and signals["C"][-1] == [111, 12] and found[-1].code == "DIVIDE_BY_ZERO" and found[-1].element_ref["field"].startswith("body:1:")


@pytest.mark.parametrize("change,answer", [
    ({"resource_id": "gone"}, ("MISSING_LINK", "resource_id")), ({"costs": [{"task_id": "x", "run_us": 0, "statement_ns": 0}]}, ("MISSING_LINK", "costs.0.task_id")),
    ({"costs": [{"task_id": "k1", "run_us": -1, "statement_ns": 0}]}, ("SCHEMA_INVALID", "costs.0.run_us")), ({"costs": [{"task_id": "k1", "run_us": 0, "statement_ns": 1.5}]}, ("SCHEMA_INVALID", "costs.0.statement_ns")),
    ({"costs": [{"task_id": "k1"}]}, ("SCHEMA_INVALID", "costs.0")), ({"costs": None}, ("SCHEMA_INVALID", "costs")), ({"costs": [{"task_id": "k1", "run_us": 0, "statement_ns": 0}] * 2}, ("DUPLICATE_LINK", "costs.1.task_id")),
    ({"events": [event(0, "t-D", 1)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "t-N", 1)]}, ("EVENT_TARGET", "events.0.target_id")), ({"events": [event(0, "t-Go", 1)]}, ("EVENT_VALUE", "events.0.value")),
])
def test_a_wrong_study_is_refused_by_field(change, answer):
    m = model([COUNT, TWICE], PAIR, TAGS)
    found = R.run_study(m, ask(300) | change)
    assert found[0] is None and [(d.code, d.element_ref["field"]) for d in found[2]] == [answer]


def test_a_cpu_without_programs_and_a_coil_of_two_tasks_are_refused():
    assert R.run_study(model([], {}, {}), ask(100))[2][0].code == "EMPTY_TASK"
    one, two = program("One", "C := TRUE;", Out_C="BOOL"), program("Two", "C := FALSE;", Out_C="BOOL")
    process = {"id": "m1", "kind": "motor_starter", "wiring": {"coil": "t-C", "contactor_feedback": "t-F", "overload_ok": "t-O"}, "initial": {"contactor_closed": False, "overload_tripped": False}}
    m = cpu({"A": (10, 1, ["One"]), "B": (10, 2, ["Two"])}, [one, two], dict.fromkeys("CFO", "BOOL"), {"One/C": "C", "Two/C": "C"}, [process])
    assert [d.code for d in R.run_study(m, ask(100))[2]] == ["NEEDS_RUNTIME"]


def test_details_and_lists_have_limits_and_name_them(monkeypatch):
    m = trio(("Slow", 50, 5), ("Fast", 10, 1))
    result, _, _, trace = go(m, ask(200, {"Slow": 12, "Fast": 1}, detail=60))
    assert trace["scans"][0]["time_ms"] >= 60 and [s["scan"] for s in trace["scans"]] == list(range(trace["scans"][0]["scan"], result["scans"])) and result["detail"]["complete"]
    monkeypatch.setattr("qe_plc.resource.MOST_RUNS_LISTED", 5)
    result, *_ = go(m, ask(200, {"Slow": 12, "Fast": 1}))
    assert len(result["schedule"]["rows"]) == 5 and result["schedule"]["listed_to_ms"] == 40


def test_the_time_of_timers_is_the_start_of_the_task():
    timer = program("Main", "T1(IN := TRUE, PT := T#25ms); Out := T1.Q; E := T1.ET;", Out_Out="BOOL", Out_E="TIME", T1="TON")
    m = cpu({"Main": (10, 5, ["Main"]), "Fast": (40, 1, ["Tick"])}, [timer, TICK])
    _, signals, *_ = go(m, ask(60, {"Fast": 3, "Main": 1}))
    # Main starts at 3 (after Fast), 10, 20, 30, 43 (after Fast), 50. The timer counts from 3.
    assert signals["Main_1.E"] == [[0, 0], [11, 7], [21, 17], [31, 25]] and signals["Main_1.Out"] == [[0, False], [31, True]]


def test_one_moment_has_a_limit_of_runs():
    assert schedule.MOST_AT_ONCE >= 32  # every task of a CPU can be released at one moment
