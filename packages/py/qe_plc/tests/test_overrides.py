"""Overrides of a study (WP-5.15). Times and values are worked by hand."""
import copy
import json
import random

import pytest
from qe_core.automation import validate_automation
from qe_plc import run as R
from test_channels import LINE, channel, plant, raw
from test_controller_runtime import (
    COUNT,
    PAIR,
    TAGS,
    TWICE,
    event,
    model,
    program,
    refused,
    signals,
    study,
)
from test_debug import Session
from test_resource import ask, cpu, go

PLANT = [{"id": "m1", "kind": "motor_starter", "initial": {"contactor_closed": False, "overload_tripped": False}, "wiring": {"coil": "t-Coil", "contactor_feedback": "t-Feedback", "overload_ok": "t-Ok"}}]
STARTER = program("Starter", "Coil := (Start OR Coil) AND Ok; Seen := Feedback;", In_Start="BOOL", In_Feedback="BOOL", In_Ok="BOOL", Out_Coil="BOOL", Out_Seen="BOOL")
WIRES = {f"Starter/{n}": n for n in ("Start", "Feedback", "Ok", "Coil", "Seen")}


def hold(target, value, since, until=None, port=None):
    return {"target_id": target, "value": value, "from_ms": since, **({"until_ms": until} if until is not None else {}), **({"port": port} if port else {})}


def both(events, overrides, duration=800, m=None):
    """(result, signals) of the same task as a study of the task, and of its CPU without execution times."""
    m = m or model([COUNT, TWICE], PAIR, TAGS)
    found = []
    for row in (study(duration, events), ask(duration, {}, events)):
        result, trace, messages = R.run_study(m, {**row, "overrides": overrides})
        assert result is not None and result["status"] == "complete", [d.message for d in messages]
        json.dumps([result, trace], allow_nan=False)
        found.append((result, signals(trace), [d.code for d in messages]))
    return found


# an input --------------------------------------------------------------------------------------
def test_a_held_input_and_the_plant_again_after_it():
    """Go is TRUE from 100 to 600 ms outside and held at FALSE from 250 to 450 ms. Scans of 100 ms: FALSE counts at 300 and 400 ms, and at 500 ms the plant is back."""
    events = [event(100, "t-Go", True), event(600, "t-Go", False)]
    (task, seen, codes), (whole, other, more) = both(events, [hold("t-Go", False, 250, 450)])
    assert seen["Go"] == [[0, False], [100, True], [300, False], [500, True], [600, False]] and seen["N"] == [[0, 0], [200, 1], [300, 2], [600, 3]]
    assert task["overrides"] == [{"label": "Go", "value": False, "from_ms": 250, "until_ms": 450, "acted_from_ms": 300, "acted_until_ms": 500, "differed": 2, "first_differed_ms": 300}]
    # A CPU holds the tag from the very moment. Its task reads at 300 and 400 ms, so the program does the same.
    assert other["Go"] == [[0, False], [100, True], [250, False], [450, True], [600, False]] and [v for _, v in other["N"]] == [0, 1, 2, 3]
    assert whole["overrides"] == [{"label": "Go", "value": False, "from_ms": 250, "until_ms": 450, "acted_from_ms": 250, "acted_until_ms": 450, "differed": 1, "first_differed_ms": 250}]
    assert codes == more == ["OVERRIDDEN"]


def test_what_happens_outside_while_a_tag_is_held_is_there_afterwards():
    events = [event(100, "t-Go", True), event(300, "t-Go", False), event(400, "t-Go", True)]
    for _, seen, _ in both(events, [hold("t-Go", False, 200, 500)]):
        assert seen["Go"] == [[0, False], [100, True], [200, False], [500, True]]
    for _, seen, _ in both(events[:2], [hold("t-Go", True, 200, 500)]):
        assert seen["Go"] == [[0, False], [100, True], [500, False]]


@pytest.mark.parametrize("since,until,runs", [(200, 300, [2]), (200, 301, [2, 3]), (201, 300, []), (201, 301, [3]), (0, 100, [0]), (700, None, [7]), (0, None, list(range(8)))])
def test_it_begins_with_its_first_time_and_ends_before_its_last(since, until, runs):
    _, trace, found = R.run_study(model([COUNT, TWICE], PAIR, TAGS), {**study(800), "overrides": [hold("t-Go", True, since, until)]})
    assert [s["scan"] for s in trace["scans"] if s["programs"][0]["inputs"]["Go"]] == runs
    assert ("OVERRIDE_NEVER" in [d.code for d in found]) is (not runs)


# an output -------------------------------------------------------------------------------------
def test_a_held_output_hides_what_the_program_writes_from_the_outside():
    """N counts 1, 2, 3, .. and is held at 40 from 200 to 400 ms. Twice runs after Count in the same scan: it sees what Count wrote there, because nothing holds a tag between two programs.
    At 200 ms the 2 of the scan before counts, and at the same moment the override."""
    (task, seen, _), (whole, other, _) = both([event(0, "t-Go", True)], [hold("t-N", 40, 200, 400)], 600)
    assert seen["N"] == [[0, 0], [100, 1], [200, 2], [200, 40], [500, 5], [600, 6]] and seen["D"] == [[0, 0], [100, 2], [200, 4], [300, 6], [400, 8], [500, 10], [600, 12]]
    assert (task["overrides"][0]["differed"], task["overrides"][0]["first_differed_ms"]) == (2, 200)
    # Without execution time the run at 0 ms gives its 1 at 0 ms. At 400 ms the override is over, and the run of that moment writes the next value.
    assert other["N"] == [[0, 1], [100, 2], [200, 40], [400, 5], [500, 6]] and whole["overrides"][0]["differed"] == 3


def test_programs_that_read_a_held_output_in_the_next_scan_see_it():
    _, trace, _ = R.run_study(model([COUNT, TWICE], PAIR, TAGS, order=["Twice", "Count"]), {**study(600, [event(0, "t-Go", True)]), "overrides": [hold("t-N", 40, 200, 400)]})
    # Twice reads N at the start of the scans at 200 and 300 ms, where it is held, and at 400 ms, where it still has the value until Count writes the next one.
    assert signals(trace)["D"] == [[0, 0], [200, 2], [300, 80], [600, 10]]


# the motor starter -----------------------------------------------------------------------------
def test_a_held_coil_moves_the_motor_and_a_held_feedback_does_not():
    m = model([STARTER], WIRES, {n: "BOOL" for n in ("Start", "Feedback", "Ok", "Coil", "Seen")}, processes=PLANT)
    for result, seen, _ in both([], [hold("t-Coil", True, 200, 400)], 700, m):
        motor = seen["m1.contactor_closed"]
        assert motor[0] == [0, False] and [v for _, v in motor] == [False, True, False] and result["overrides"][0]["differed"] >= 2
    for _, seen, _ in both([], [hold("t-Feedback", True, 200, 400)], 700, m):
        assert seen["m1.contactor_closed"] == [[0, False]] and [v for _, v in seen["Seen"]] == [False, True, False] and seen["Feedback"] == [[0, False], [200, True], [400, False]]


# channels, triggers, restart -------------------------------------------------------------------
def test_a_held_tag_of_a_channel_and_the_channel_again_after_it():
    m = plant(channel(scaling=LINE))
    for result, seen, _ in both([raw(0, 4000), raw(300, 8000)], [hold("t-Level", 99.0, 200, 500), hold("t-LevelOk", False, 200, 500)], 700, m):
        assert seen["Level"] == [[0, 20.0], [200, 99.0], [500, 40.0]] and seen["LevelOk"] == [[0, True], [200, False], [500, True]]
        assert seen["LT101 raw"] == [[0, 4000], [300, 8000]] and {r["label"]: r["first_differed_ms"] for r in result["overrides"]} == {"Level": 200, "LevelOk": 200}


def test_an_override_of_a_trigger_starts_its_task_once():
    count = program("Count", "N := N + 1;", Out_N="INT")
    m = cpu({"Main": (100, 5, ["Idle"]), "Alarm": ("Go", 1, ["Count"])}, [program("Idle", "X := X + 1;", X="INT"), count], {"Go": "BOOL", "N": "INT"}, {"Count/N": "N"})
    _, seen, _, _ = go(m, {**ask(1000, {}, [event(300, "t-Go", True), event(600, "t-Go", False), event(700, "t-Go", True)]), "overrides": [hold("t-Go", True, 150, 250), hold("t-Go", False, 650, 800)]})
    # Up at 150 by hand, down at 250, up at 300 outside, down at 600; the edge at 700 is held back and comes at 800.
    assert seen["N"] == [[0, 0], [150, 1], [300, 2], [800, 3]]


def test_an_override_goes_through_a_restart():
    m = cpu({"Main": (100, 5, ["Count"])}, [COUNT], {"Go": "BOOL", "N": "INT"}, {"Count/Go": "Go", "Count/N": "N"})
    _, seen, _, _ = go(m, {**ask(900, {}, [event(0, "t-Go", True)]), "overrides": [hold("t-N", 7, 200, 600)], "restarts": [{"time_ms": 350, "mode": "cold", "off_ms": 100}]})
    # The program starts again at 450 ms and has counted to 2 at 550 ms. The output stays at 7 all the time, and shows the 3 of the run at 650 ms.
    assert seen["N"] == [[0, 1], [100, 2], [200, 7], [650, 3], [750, 4], [850, 5]]


def test_the_longer_run_of_a_task_reads_a_held_tag_at_its_start():
    m = cpu({"Main": (100, 5, ["Count"])}, [COUNT], {"Go": "BOOL", "N": "INT"}, {"Count/Go": "Go", "Count/N": "N"})
    _, seen, _, _ = go(m, {**ask(500, {"Main": 30}), "overrides": [hold("t-Go", True, 110, 210)]})
    assert seen["N"] == [[0, 0], [230, 1]]  # not the run at 100 ms, which began before it, and not the one at 300 ms


# open places and refusals ----------------------------------------------------------------------
def test_places_without_a_tag_are_held_through_their_program():
    m = model([COUNT], {}, {})
    result, trace, _ = R.run_study(m, {**study(400), "overrides": [hold("i-Count", True, 100, 300, port="Count/Go"), hold("i-Count", 9, 0, port="Count/N")]})
    assert signals(trace) == {"Count_1.Go": [[0, False], [100, True], [300, False]], "Count_1.N": [[0, 9]]} and [r["label"] for r in result["overrides"]] == ["Count_1.N", "Count_1.Go"]


@pytest.mark.parametrize("rows,expected", [
    ([hold("gone", True, 0)], ("OVERRIDE_TARGET", "overrides.0.target_id")), ([hold("i-Count", True, 0, port="Count/Go")], ("OVERRIDE_TARGET", "overrides.0.target_id")),
    ([hold("i-Count.Count/Go", True, 0)], ("OVERRIDE_TARGET", "overrides.0.target_id")), ([hold("t-Go", 1, 0)], ("OVERRIDE_VALUE", "overrides.0.value")), ([hold("t-N", 10**9, 0)], ("OVERRIDE_VALUE", "overrides.0.value")),
    ([hold("t-Go", True, 800)], ("OVERRIDE_TIME", "overrides.0.from_ms")),
    ([hold("t-Go", True, 100, 300), hold("t-Go", False, 299, 400)], ("OVERRIDE_TWICE", "overrides.1.from_ms")), ([hold("t-Go", True, 100), hold("t-Go", False, 500)], ("OVERRIDE_TWICE", "overrides.1.from_ms")),
    ([hold("t-Go", True, 500), hold("t-Go", False, 100)], ("OVERRIDE_TWICE", "overrides.1.from_ms")), ([hold("t-Go", True, 500), hold("t-Go", False, 500)], ("OVERRIDE_TWICE", "overrides.1.from_ms"))])
def test_what_makes_no_sense_is_refused_by_name(rows, expected):
    for row in (study(800), ask(800)):
        assert refused(model([COUNT, TWICE], PAIR, TAGS), {**row, "overrides": rows}) == [expected]


def test_one_override_may_follow_another_without_a_gap():
    for _, seen, _ in both([], [hold("t-Go", False, 300, 500), hold("t-Go", True, 100, 300), hold("t-Go", True, 500, 600)]):
        assert seen["Go"] == [[0, False], [100, True], [300, False], [500, True], [600, False]]


@pytest.mark.parametrize("rows,field", [(3, "overrides"), ([3], "overrides.0"), ([{"target_id": "t", "value": 1}], "overrides.0"), ([hold("t", None, 0)], "overrides.0"), ([{**hold("t", 1, 0), "x": 1}], "overrides.0"), ([hold(3, 1, 0)], "overrides.0"),
                                        ([hold("t", 1, -1)], "overrides.0.from_ms"), ([hold("t", 1, True)], "overrides.0.from_ms"), ([hold("t", 1, 5, 5)], "overrides.0.until_ms"), ([hold("t", 1, 5, 2.5)], "overrides.0.until_ms"),
                                        ([hold("t", float("inf"), 0)], "overrides.0"), ([hold("t", 1, 0)] * 101, "overrides")])
def test_damaged_rows_are_named(rows, field):
    document = {"schema_version": "1.0.0", "model": model([COUNT, TWICE], PAIR, TAGS), "studies": [{**study(), "overrides": rows}]}
    assert [d.element_ref["field"] for d in validate_automation(document)][:1] == [field]


def test_a_study_of_one_program_has_no_overrides():
    row = {"id": "s", "name": "S", "kind": "scan", "instance_id": "i-Count", "duration_ms": 100, "detail_from_ms": 0, "events": [], "overrides": []}
    assert [(d.code, d.element_ref["field"]) for d in validate_automation({"schema_version": "1.0.0", "model": model([COUNT], {}, {}), "studies": [row]})] == [("SCHEMA_INVALID", "overrides")]


# hash, session ---------------------------------------------------------------------------------
def test_an_empty_list_changes_nothing_and_an_override_changes_the_hash():
    m = model([COUNT, TWICE], PAIR, TAGS)
    for row in (study(800, [event(0, "t-Go", True)]), ask(800, {}, [event(0, "t-Go", True)])):
        plain, empty = R.prepare(m, row).value, R.prepare(m, {**row, "overrides": []}).value
        assert plain == empty and "overrides" not in R.simulate(plain)[0]
        assert R.prepare(m, {**row, "overrides": [hold("t-Go", True, 100)]}).value["run"] != plain["run"]


def test_a_session_and_the_study_of_its_list_agree_at_every_scan():
    """Random overrides, given step by step in a session, and the same ones as rows of a study."""
    chance = random.Random(15)
    m, steps = model([COUNT, TWICE], PAIR, TAGS), 14
    for _ in range(12):
        events = [event(t * 50, "t-Go", chance.random() < 0.5) for t in range(steps * 2)]
        rows = []
        for name in ("Go", "N", "D"):
            at = chance.randrange(4)
            while at < steps - 1:
                end = at + chance.randint(1, 5)
                rows.append(hold(f"t-{name}", chance.random() < 0.5 if name == "Go" else chance.randint(-9, 9), at * 100, end * 100))
                at = end + chance.randrange(3)
        session, seen = Session(m, study(steps * 100, events)), []
        for k in range(steps):
            session("scan", forces=[{"target_id": r["target_id"], "value": r["value"]} for r in rows if r["from_ms"] <= k * 100 < r["until_ms"]])
            seen.append({t["name"]: (t["value"], t["forced"]) for t in session.now["tags"]})
        whole = Session(m, {**study(steps * 100, events), "overrides": rows})
        for k in range(steps):
            whole("scan")
            assert {t["name"]: (t["value"], t["forced"]) for t in whole.now["tags"]} == seen[k]
        _, trace, _ = R.run_study(m, {**study(steps * 100, events), "overrides": rows})
        assert {n: c[-1][1] for n, c in signals(trace).items() if n in ("N", "D")} == {n: seen[-1][n][0] for n in ("N", "D")}


def test_a_session_shows_what_the_study_holds_and_can_hold_something_else():
    s = Session(model([COUNT, TWICE], PAIR, TAGS), {**study(800), "overrides": [hold("t-Go", True, 100, 300)]})
    go_row = lambda: next(t for t in s.now["tags"] if t["name"] == "Go")  # noqa: E731
    assert go_row()["forced"] is False
    s("scan")("scan")
    assert (go_row()["value"], go_row()["held"], go_row()["by"]) == (True, True, "study")
    s("scan", forces=[{"target_id": "t-Go", "value": False}])
    assert go_row()["value"] is False and "by" not in go_row()


def test_the_model_and_the_study_are_not_changed():
    m, row = model([COUNT, TWICE], PAIR, TAGS), {**study(800), "overrides": [hold("t-Go", True, 100, 300)]}
    before = copy.deepcopy((m, row))
    R.run_study(m, row)
    assert (m, row) == before


# against a simulation in steps of one millisecond ------------------------------------------------
def walk(sizes, events, holds, restarts, until):
    """Tasks (period, priority, cost) with the program `N := N + X; Out := N + Y`, Y being the Out of the task before, written without looking at the engine.
    Returns the tags {name: value} at the end of each millisecond. `holds` are (tag, value, from, until)."""
    count = len(sizes)
    outside, written = {f"X{k}": 0 for k in range(count)}, {f"O{k}": 0 for k in range(count)}
    memory, ready, begin, asleep, stuck, seen = [0] * count, [], 0, None, {}, []

    def tag(name):
        return held[name] if name in held else stuck.get(name, written[name]) if name in written else outside[name]
    held = {}
    for now in range(until):
        for job in [j for j in ready if j["left"] == 0]:
            ready.remove(job)
            name = f"O{job['task']}"
            written[name] = job["out"]
            if name not in held:
                stuck.pop(name, None)
        for start, length in restarts:
            if start == now:
                memory, ready, asleep = [0] * count, [], now + length
                for name in written:
                    written[name] = 0
                    if name not in held:
                        stuck.pop(name, None)
        for at, name, value in events:
            if at == now:
                outside[name] = value
        active = {name: value for name, value, a, b in holds if a <= now < b}
        for name in held:
            if name not in active and name in written:
                stuck[name] = held[name]  # keeps the value until the program writes again
        held = active
        if asleep is not None and now < asleep:
            seen.append({n: tag(n) for n in [*outside, *written]})
            continue
        if asleep is not None:
            begin, asleep = now, None
        for k, (period, _, cost) in enumerate(sizes):
            if (now - begin) % period == 0 and not any(j["task"] == k for j in ready):
                ready.append({"task": k, "release": now, "left": cost, "out": None})
        seen.append({n: tag(n) for n in [*outside, *written]})
        if ready:
            job = min(ready, key=lambda j: (sizes[j["task"]][1], j["release"], j["task"]))
            if job["out"] is None:
                k = job["task"]
                memory[k] += tag(f"X{k}")
                job["out"] = memory[k] + tag(f"O{(k - 1) % count}")
            job["left"] -= 1
    return seen


def test_random_overrides_agree_with_a_simulation_in_steps_of_time():
    chance = random.Random(5150)
    for _ in range(150):
        until, sizes = chance.randint(40, 160), [(chance.randint(3, 30), chance.randint(0, 3), chance.randint(1, 9)) for _ in range(chance.randint(1, 3))]
        names, tags = [f"T{k}" for k in range(len(sizes))], [f"{p}{k}" for k in range(len(sizes)) for p in "XO"]
        units = [program(n, "N := N + X; Out := N + Y;", In_X="DINT", In_Y="DINT", Out_Out="DINT", N="DINT") for n in names]
        links = {f"{n}/{port}": tag for k, n in enumerate(names) for port, tag in (("X", f"X{k}"), ("Y", f"O{(k - 1) % len(names)}"), ("Out", f"O{k}"))}
        m = cpu({n: (period, priority, [n]) for n, (period, priority, _) in zip(names, sizes)}, units, dict.fromkeys(tags, "DINT"), links)
        events = sorted((chance.randrange(until), f"X{chance.randrange(len(sizes))}", chance.randint(-3, 9)) for _ in range(chance.randint(0, 8)))
        holds = []
        for tag in tags:
            at = chance.randrange(until)
            while at < until - 1 and chance.random() < 0.7:
                end = at + chance.randint(1, 50)
                holds.append((tag, chance.randint(-99, 99), at, end))
                at = end + chance.choice((0, 0, chance.randint(1, 20)))
        restarts, free = [], 1
        while free < until and chance.random() < 0.4:
            restarts.append((chance.randint(free, until - 1), chance.choice((0, chance.randint(1, 20)))))
            free = restarts[-1][0] + restarts[-1][1] + 1
        row = {**ask(until, {n: s[2] for n, s in zip(names, sizes)}, [event(t, f"t-{tag}", v) for t, tag, v in events]), "overrides": [hold(f"t-{tag}", v, a, b) for tag, v, a, b in holds],
               "restarts": [{"time_ms": t, "mode": "cold", "off_ms": length} for t, length in restarts]}
        _, seen, _, _ = go(m, row)
        for now, expected in enumerate(walk(sizes, events, holds, restarts, until)):
            found = {tag: next(v for t, v in reversed(seen[tag]) if t <= now) for tag in tags}
            assert found == expected, (now, sizes, events, holds, restarts)
