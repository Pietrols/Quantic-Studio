"""Deadlines, budgets, watchdogs and event queues of a CPU (WP-5.12). Schedules are worked by hand; random sets are compared with a plain simulation."""
import copy
import random

import pytest
from qe_core.automation.study import validate_study_row
from qe_plc import run as R
from test_controller_runtime import COUNT, PAIR, TAGS, TWICE, event, program
from test_resource import TICK, ask, cpu, go, table

LOOP = program("Loop", "FOR I := 1 TO Turns DO S := S + 1; END_FOR;", In_Turns="INT", I="INT", S="DINT")


def watch(study, watchdogs=(), **limits):
    """A study with limits: `limits` maps a task to its deadline_ms, budget_us and queue."""
    return {**study, "limits": [{"task_id": f"k-{n}", **row} for n, row in limits.items()]}


def dog(m, **times):
    for task in m["controllers"][0]["resources"][0]["tasks"]:
        if task["name"] in times:
            task["watchdog_ms"] = times[task["name"]]
    return m


def limits(result):
    return {t["name"]: row for t, row in zip(result["tasks"], result["limits"]["tasks"])}


def codes(found):
    return [d.code for d in found]


# deadlines and budget --------------------------------------------------------------------------
def test_a_missed_deadline_is_counted_and_the_schedule_returns_to_normal():
    # Slow: 60 ms every 100 ms. Trip: 50 ms, released once at 110 ms, more urgent. The second run of Slow ends at 210 ms, 10 ms late.
    m = cpu({"Slow": (100, 5, ["Tick"]), "Trip": ("Go", 1, ["Count"])}, [TICK, COUNT], {"Go": "BOOL"})
    result, _, found, _ = go(m, watch(ask(500, {"Slow": 60, "Trip": 50}, [event(110, "t-Go", True)])))
    assert table(result)[:4] == [("Slow", 0, 0, 60, [[0, 60]]), ("Trip", 110, 110, 160, [[110, 160]]), ("Slow", 100, 100, 210, [[100, 110], [160, 210]]), ("Slow", 300, 300, 360, [[300, 360]])]
    slow, trip = limits(result)["Slow"], limits(result)["Trip"]
    # Its next release at 200 ms came 10 ms too early for a run of its own. From 300 ms on all is as before.
    assert (slow["deadline_ms"], slow["missed"], slow["first_missed_ms"], slow["margin_ms"], slow["lost"], slow["first_lost_ms"]) == (100, 1, 200, -10, 1, 200)
    assert (trip["deadline_ms"], trip["missed"], trip["margin_ms"]) == (None, 0, None)
    assert codes(found) == ["RELEASE_SKIPPED", "DEADLINE_MISSED"] and "first at 200 ms" in found[1].message and result["status"] == "complete" and not result["limits"]["kept"]
    # The event task gets a deadline of its own. 50 ms are enough for a run of 50 ms.
    assert limits(go(m, watch(ask(500, {"Trip": 50}, [event(110, "t-Go", True)]), Trip={"deadline_ms": 50}))[0])["Trip"]["margin_ms"] == 0
    assert limits(go(m, watch(ask(500, {"Trip": 50}, [event(110, "t-Go", True)]), Trip={"deadline_ms": 49}))[0])["Trip"]["missed"] == 1


def test_a_deadline_at_the_end_of_the_study():
    m = cpu({"Main": (100, 5, ["Tick"])}, [TICK])
    missed = lambda until, **row: limits(go(m, watch(ask(until, {"Main": 80}), Main=row))[0])["Main"]["missed"]  # noqa: E731
    # The run ends at 80 ms. A study that stops before the deadline cannot know more than that nothing was missed yet.
    assert [missed(60, deadline_ms=d) for d in (59, 60, 61)] == [1, 1, 0] and missed(80, deadline_ms=80) == 0


def test_a_loop_that_grows_exceeds_its_budget_and_nothing_else():
    # Counted by hand, one millisecond each: the FOR statement is 1, every turn is 1, and its one statement is 1 (docs/specs/automation-ir.md).
    # 5 turns: 1 + 5 x 2 = 11 ms. 40 turns: 1 + 40 x 2 = 81 ms.
    m = cpu({"Main": (100, 5, ["Loop"])}, [LOOP], {"Turns": "INT"}, {"Loop/Turns": "Turns"})
    study = ask(300, {"Main": (0, 1_000_000)}, [event(0, "t-Turns", 5), event(100, "t-Turns", 40), event(200, "t-Turns", 5)])
    runs = [("Main", 0, 0, 11, [[0, 11]]), ("Main", 100, 100, 181, [[100, 181]]), ("Main", 200, 200, 211, [[200, 211]])]
    assert table(go(m, study)[0]) == runs
    for budget, over, first in ((11_000, 1, 181), (80_999, 1, 181), (81_000, 0, None), (10_999, 3, 11)):
        result, _, found, _ = go(m, watch(study, Main={"budget_us": budget}))
        main = limits(result)["Main"]
        assert (main["over_budget"], main["first_over_ms"]) == (over, first) and ("OVER_BUDGET" in codes(found)) == (over > 0) and table(result) == runs


def test_interruptions_do_not_count_against_the_budget():
    m = cpu({"Fast": (10, 1, ["Tick"]), "Slow": (100, 5, ["Loop"])}, [TICK, LOOP])
    result, *_ = go(m, watch(ask(100, {"Fast": 5, "Slow": 20}), Slow={"budget_us": 20_000}))
    assert limits(result)["Slow"]["over_budget"] == 0 and limits(result)["Slow"]["longest_elapsed_ms"] == 35  # 20 ms of its own from 5 ms on, and three times 5 ms


# watchdog --------------------------------------------------------------------------------------
def test_a_watchdog_stops_the_controller_in_the_run():
    m = dog(cpu({"Main": (100, 5, ["Count"])}, [COUNT], TAGS, {"Count/N": "N", "Count/Go": "Go"}), Main=30)
    result, signals, found, trace = go(m, watch(ask(300, {"Main": 40}, [event(0, "t-Go", True)])))
    assert result["status"] == "stopped" and result["reached_ms"] == 30 and result["stopped"] == {"scan": 0, "time_ms": 30, "task": "k-Main", "started_ms": 0, "code": "WATCHDOG"}
    # Nothing of the run counts, and it stays in the schedule without an end.
    assert signals["N"] == [[0, 0]] and table(result) == [("Main", 0, 0, None, [[0, 30]])] and trace["scans"] == [] and codes(found) == ["WATCHDOG"] and found[0].severity == "error"
    assert "started at 0 ms and had not ended after 30 ms" in found[0].message and limits(result)["Main"]["longest_elapsed_ms"] == 30
    # It never ended. Its deadline of 20 ms was over for 10 ms when the controller stopped, so the margin is -10 ms or worse.
    late = limits(go(m, watch(ask(300, {"Main": 40}), Main={"deadline_ms": 20}))[0])["Main"]
    assert (late["missed"], late["first_missed_ms"], late["margin_ms"]) == (1, 20, -10) and limits(result)["Main"]["margin_ms"] is None


def test_a_run_that_ends_when_its_watchdog_expires_was_in_time():
    m = dog(cpu({"Main": (100, 5, ["Tick"])}, [TICK]), Main=40)
    assert go(m, watch(ask(300, {"Main": 40})))[0]["status"] == "complete"
    assert go(m, watch(ask(300, {"Main": (40_000, 1)})))[0]["reached_ms"] == 40  # one nanosecond more is too long
    # A study that ends at that moment does not see it.
    assert go(m, watch(ask(40, {"Main": 50})))[0]["status"] == "complete"


def test_the_watchdog_runs_on_while_its_task_is_interrupted():
    m = cpu({"Fast": (10, 1, ["Tick"]), "Slow": (100, 5, ["Loop"])}, [TICK, LOOP])
    # Slow starts at 5 ms, has the CPU for 5 of each 10 ms and needs 12 ms: it would end at 5 + 12 + 2 x 5 = 27 ms.
    study = watch(ask(100, {"Fast": 5, "Slow": 12}))
    assert go(dog(copy.deepcopy(m), Slow=22), study)[0]["status"] == "complete"
    result, *_ = go(dog(copy.deepcopy(m), Slow=18), study)
    # 5 + 18 = 23 ms: Fast has the CPU then, and Slow is the one whose time is over.
    assert result["stopped"]["task"] == "k-Slow" and result["reached_ms"] == 23 and ("Fast", 20, 20, None, [[20, 23]]) in table(result)


def test_a_watchdog_before_a_fault_and_a_fault_before_a_watchdog():
    bad = program("Bad", "N := N / (N - N);", Out_N="INT")
    m = cpu({"Main": (100, 5, ["Bad"])}, [bad], {"N": "INT"}, {"Bad/N": "N"})
    first, *_ = go(dog(copy.deepcopy(m), Main=30), watch(ask(200, {"Main": 31})))
    second, _, found, _ = go(dog(copy.deepcopy(m), Main=30), watch(ask(200, {"Main": 30})))
    assert first["stopped"]["code"] == "WATCHDOG" and "steps" not in first["stopped"]
    assert second["reached_ms"] == 30 and second["stopped"]["program"] == "i-Bad" and codes(found)[-1] != "WATCHDOG"


def test_two_watchdogs_at_one_moment_name_the_more_urgent_task():
    m = dog(cpu({"A": (100, 5, ["Tick"]), "B": ("Go", 1, ["Count"])}, [TICK, COUNT], {"Go": "BOOL"}), A=30, B=20)
    result, *_ = go(m, watch(ask(100, {"A": 50, "B": 50}, [event(10, "t-Go", True)])))
    assert result["reached_ms"] == 30 and result["stopped"]["task"] == "k-B"


# event queue -----------------------------------------------------------------------------------
def pulses(*times):
    return [e for t in times for e in (event(t, "t-Go", True), event(t + 1, "t-Go", False))]


def test_a_queue_fills_overflows_and_empties():
    m = cpu({"Main": (1000, 9, ["Tick"]), "Hit": ("Go", 1, ["Count"])}, [TICK, COUNT], {"Go": "BOOL"})
    study = ask(200, {"Hit": 20}, pulses(10, 12, 14, 16, 150))
    alone = go(m, watch(study))[0]
    assert [r[:4] for r in table(alone) if r[0] == "Hit"] == [("Hit", 10, 10, 30), ("Hit", 150, 150, 170)] and limits(alone)["Hit"]["lost"] == 3
    result, _, found, _ = go(m, watch(study, Hit={"queue": 2, "deadline_ms": 40}))
    # 12 and 14 wait, 16 finds the queue full. The answer time counts from the release: 58 - 12 and so on.
    assert [r[:4] for r in table(result) if r[0] == "Hit"] == [("Hit", 10, 10, 30), ("Hit", 12, 30, 50), ("Hit", 14, 50, 70), ("Hit", 150, 150, 170)]
    hit = limits(result)["Hit"]
    assert (hit["queue"], hit["most_queued"], hit["lost"], hit["first_lost_ms"], hit["missed"], hit["first_missed_ms"], hit["margin_ms"]) == (2, 2, 1, 16, 1, 54, -16)
    assert codes(found) == ["RELEASE_SKIPPED", "DEADLINE_MISSED"] and "Its queue of 2 was full" in found[0].message
    three = go(m, watch(study, Hit={"queue": 3}))[0]
    assert limits(three)["Hit"]["lost"] == 0 and three["limits"]["kept"]


def test_releases_that_still_wait_at_the_end_are_listed():
    m = cpu({"Main": (1000, 9, ["Tick"]), "Hit": ("Go", 1, ["Count"])}, [TICK, COUNT], {"Go": "BOOL"})
    result, *_ = go(m, watch(ask(40, {"Hit": 20}, pulses(10, 12, 14)), Hit={"queue": 5, "deadline_ms": 26}))
    assert [r[:4] for r in table(result) if r[0] == "Hit"] == [("Hit", 10, 10, 30), ("Hit", 12, 30, None), ("Hit", 14, None, None)]
    task = result["tasks"][1]
    assert task["releases"] == task["runs"] + task["skipped"] + 2 and limits(result)["Hit"]["missed"] == 2  # at 38 and at 40 ms


def test_simultaneous_releases_go_into_their_queues_and_an_own_edge_comes_last():
    # Each run of Hit makes a new edge of its own tag as long as K is below 2. The release from outside at 5 ms was first.
    own = program("Own", "K := K + 1; Out := K < 3;", Out_Out="BOOL", K="INT")
    m = cpu({"Main": (1000, 9, ["Tick"]), "Hit": ("Go", 1, ["Own"]), "Too": ("Go", 2, ["Count"])}, [TICK, own, COUNT], {"Go": "BOOL"}, {"Own/Out": "Go"})
    result, *_ = go(m, watch(ask(100, {"Hit": 10, "Too": 1}, [event(0, "t-Go", True), event(5, "t-Go", False), event(6, "t-Go", True), event(7, "t-Go", False)]), Hit={"queue": 4}, Too={"queue": 4}))
    assert [r[:3] for r in table(result) if r[0] == "Hit"][:3] == [("Hit", 0, 0), ("Hit", 6, 10), ("Hit", 10, 20)]
    # The two tasks are released by the same edges; the less urgent one keeps them until it gets the CPU.
    assert [r[1] for r in table(result) if r[0] == "Too"][:3] == [0, 6, 10]


# together --------------------------------------------------------------------------------------
def plain(tasks, events, until):
    """Queues and watchdogs in steps of one millisecond, written without looking at the engine: (rows, stop, lost)."""
    ready, rows, waiting, lost = [], [], {k: [] for k in range(len(tasks))}, [0] * len(tasks)

    def release(k, now):
        if not any(j["task"] == k for j in ready):
            ready.append({"task": k, "release": now, "left": tasks[k]["cost"], "start": None})
        elif len(waiting[k]) < tasks[k]["queue"]:
            waiting[k].append(now)
        else:
            lost[k] += 1

    for now in range(until + 1):
        for job in [j for j in ready if j["left"] == 0]:
            rows.append((job["task"], job["release"], job["start"], now))
            ready.remove(job)
            if waiting[job["task"]]:
                release(job["task"], waiting[job["task"]].pop(0))
        if now == until:
            return rows, None, lost
        late = [j for j in ready if j["start"] is not None and tasks[j["task"]]["dog"] and now - j["start"] >= tasks[j["task"]]["dog"]]
        if late:
            return rows, now, lost
        for k in [k for k, t in enumerate(tasks) if t["event"] and now in events]:
            release(k, now)
        for k in [k for k, t in enumerate(tasks) if not t["event"] and now % t["period"] == 0]:
            release(k, now)
        if ready:
            job = min(ready, key=lambda j: (tasks[j["task"]]["priority"], j["release"], j["task"]))
            job["start"] = now if job["start"] is None else job["start"]
            job["left"] -= 1
    return None


def test_random_sets_with_queues_and_watchdogs_agree_with_a_simulation_in_steps_of_time():
    rnd, stopped, dropped = random.Random(512), 0, 0
    for _ in range(200):
        tasks = [{"event": k == 0, "period": rnd.randint(5, 40), "priority": rnd.randint(0, 3), "cost": rnd.randint(1, 9), "queue": rnd.randint(0, 3) if k == 0 else 0, "dog": rnd.choice((0, 0, rnd.randint(8, 30)))} for k in range(rnd.randint(2, 4))]
        until, names = rnd.randint(40, 200), "ABCD"
        times = sorted(rnd.sample(range(0, until - 1, 2), rnd.randint(1, 15)))
        units = [{**copy.deepcopy(TICK), "id": n, "name": n, "variables": [{**v, "id": f"{n}/{v['name']}"} for v in TICK["variables"]]} for n in names[:len(tasks)]]
        m = cpu({n: ("Go" if t["event"] else t["period"], t["priority"], [n]) for n, t in zip(names, tasks)}, units, {"Go": "BOOL"})
        dog(m, **{n: t["dog"] for n, t in zip(names, tasks) if t["dog"]})
        study = watch(ask(until, {n: t["cost"] for n, t in zip(names, tasks)}, pulses(*times)), A={"queue": tasks[0]["queue"]})
        result, *_ = go(m, study)
        rows, stop, lost = plain(tasks, set(times), until)
        assert [r[:4] for r in table(result) if r[3] is not None] == [(names[k], *rest) for k, *rest in rows], (tasks, times)
        assert (result["reached_ms"] if result["stopped"] else None) == stop and [t["skipped"] for t in result["tasks"]] == lost
        assert all(t["releases"] == t["runs"] + t["skipped"] + sum(r[0] == t["name"] and r[3] is None for r in table(result)) for t in result["tasks"])
        stopped, dropped = stopped + (stop is not None), dropped + sum(lost)
    assert stopped > 20 and dropped > 50  # the sets really reach these cases


def test_a_study_without_limits_is_what_it_was():
    m = cpu({"Fast": (10, 1, ["Count"]), "Slow": (100, 5, ["Twice"])}, [COUNT, TWICE], TAGS, PAIR)
    study = ask(300, {"Fast": 2, "Slow": 40}, [event(5, "t-Go", True)])
    old, *_ = go(m, study)
    assert "limits" not in old and go(dog(copy.deepcopy(m), Slow=1), study)[0] == old and R.limit_assessment(old) == "not_evaluated"
    new, *_ = go(m, watch(study))
    assert {k: v for k, v in new.items() if k != "limits"} == old and new["limits"]["kept"] and R.limit_assessment(new) == "passed"


def test_messages_have_one_order_whatever_the_order_of_the_limits():
    m = cpu({"Fast": (10, 1, ["Tick"]), "Slow": (50, 5, ["Loop"]), "Hit": ("Go", 3, ["Count"])}, [TICK, LOOP, COUNT], {"Go": "BOOL"})
    rows = {"Fast": {"budget_us": 1000}, "Slow": {"budget_us": 1000}, "Hit": {"deadline_ms": 1, "queue": 1}}
    study, seen = ask(200, {"Fast": 4, "Slow": 35, "Hit": 9}, pulses(20, 23, 26)), []
    for order in (list(rows), list(reversed(rows))):
        _, _, found, _ = go(m, watch(study, **{n: rows[n] for n in order}))
        seen.append([(d.code, d.message) for d in found])
    assert seen[0] == seen[1] and len(seen[0]) >= 5 and [c for c, _ in seen[0]][0] == "OVER_BUDGET"


@pytest.mark.parametrize(("rows", "field"), [
    ([{"task_id": "gone"}], "limits.0.task_id"), ([{"task_id": "k-Main", "queue": 1}], "limits.0.queue"), ([{"task_id": "k-Main", "queue": 0}], None), ([], None)])
def test_limits_of_a_wrong_task_are_refused(rows, field):
    result, _, found = R.run_study(cpu({"Main": (100, 5, ["Tick"])}, [TICK]), {**ask(100), "limits": rows})
    assert (result is not None) == (field is None) and [d.element_ref["field"] for d in found if d.severity == "error"] == ([field] if field else [])


@pytest.mark.parametrize(("rows", "answer"), [
    ("none", ("SCHEMA_INVALID", "limits")), ([{}], ("SCHEMA_INVALID", "limits.0")), ([{"task_id": "k-Main", "more": 1}], ("SCHEMA_INVALID", "limits.0")), ([{"task_id": 5}], ("SCHEMA_INVALID", "limits.0")),
    ([{"task_id": "k-Main", "deadline_ms": 0}], ("SCHEMA_INVALID", "limits.0.deadline_ms")), ([{"task_id": "k-Main", "budget_us": 1.5}], ("SCHEMA_INVALID", "limits.0.budget_us")),
    ([{"task_id": "k-Main", "queue": 101}], ("SCHEMA_INVALID", "limits.0.queue")), ([{"task_id": "k-Main", "queue": True}], ("SCHEMA_INVALID", "limits.0.queue")), ([{"task_id": "k-Main"}] * 2, ("DUPLICATE_LINK", "limits.1.task_id"))])
def test_limits_of_a_wrong_form_are_refused(rows, answer):
    study = {**ask(100), "limits": rows}
    assert [(d.code, d.element_ref["field"]) for d in validate_study_row(study)] == [answer]


def test_only_a_study_of_a_cpu_has_limits():
    task = {k: v for k, v in ask(100).items() if k not in ("resource_id", "costs")} | {"kind": "controller", "task_id": "k-Main", "limits": []}
    assert [d.element_ref["field"] for d in validate_study_row(task)] == ["limits"]
