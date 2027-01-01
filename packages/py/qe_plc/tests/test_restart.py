"""Restarts and kept values of a CPU (WP-5.13). All values are worked by hand."""
import copy
import json
import random

import pytest
from qe_core.automation.study import validate_study_row
from qe_plc import run as R
from test_controller_runtime import event, program
from test_limits import dog, pulses, watch
from test_resource import TICK, ask, cpu, go, table


def off(study, *rows, **more):
    """A study with restarts: (time, mode) or (time, mode, ms off)."""
    return {**study, "restarts": [{"time_ms": r[0], "mode": r[1], "off_ms": r[2] if len(r) > 2 else 0} for r in rows], **more}


def keep(unit, *names):
    """The program with these variables marked retain."""
    return {**unit, "variables": [{**v, "retain": True} if v["name"] in names else v for v in unit["variables"]]}


def codes(found):
    return [d.code for d in found]


def values(result):
    """{path: value} of the kept values at the end, tags with their name."""
    found = {row["name"]: row["value"] for row in result["memory"]["tags"]}
    return found | {f"{p['instance_id'][2:]}.{row['path']}": row.get("value", row.get("state")) for p in result["memory"]["programs"] for row in p["values"] if len(row) > 2}


BOTH = program("Both", "A := A + 1; B := B + 1; OutA := A; OutB := B;", Out_OutA="INT", Out_OutB="INT", A="INT", B="INT")


# what is kept ----------------------------------------------------------------------------------
def test_warm_keeps_what_is_marked_and_cold_keeps_nothing():
    m = cpu({"Main": (10, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT", "Y": "INT"}, {"Both/OutA": "X", "Both/OutB": "Y"})
    # Runs at 0, 10, 20 ms count to 3. The controller is off at 25 ms and runs again from 25 ms on: 25, 35.
    warm, signals, found, _ = go(m, off(ask(40), (25, "warm")))
    # The tag X is not kept, so it is 0 at 25 ms until the first run, which ends at the same moment, writes 4.
    assert signals["X"] == [[0, 1], [10, 2], [20, 3], [25, 0], [25, 4], [35, 5]] and signals["Y"] == [[0, 1], [10, 2], [20, 3], [25, 0], [25, 1], [35, 2]] and found == []
    assert warm["restarts"] == [{"time_ms": 25, "mode": "warm", "off_ms": 0, "on_ms": 25, "was": "running", "dropped": 0, "kept": 1, "motors": []}] and warm["stops"] == []
    assert values(warm) == {"Both.A": 5} and warm["status"] == "complete"
    cold, signals, *_ = go(m, off(ask(40), (25, "cold")))
    assert signals["X"] == signals["Y"] == [[0, 1], [10, 2], [20, 3], [25, 0], [25, 1], [35, 2]] and cold["restarts"][0]["kept"] == 0


def test_while_it_is_off_nothing_runs_and_the_tags_show_their_start_values():
    m = cpu({"Main": (10, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT", "Y": "INT"}, {"Both/OutA": "X", "Both/OutB": "Y"})
    m["controllers"][0]["resources"][0]["tags"][1]["initial"] = 7
    result, signals, *_ = go(m, off(ask(80), (25, "warm", 30)))
    assert signals["X"] == [[0, 1], [10, 2], [20, 3], [25, 0], [55, 4], [65, 5], [75, 6]] and signals["Y"] == [[0, 1], [10, 2], [20, 3], [25, 7], [55, 1], [65, 2], [75, 3]]
    assert [r[1] for r in table(result)] == [0, 10, 20, 55, 65, 75] and result["restarts"][0]["on_ms"] == 55
    # The study can end while it is off.
    result, *_ = go(m, off(ask(50), (25, "warm", 30)))
    assert result["restarts"][0]["on_ms"] is None and result["status"] == "complete" and values(result) == {"Both.A": 3}


def test_a_kept_tag_and_one_that_a_program_overwrites():
    m = cpu({"Main": (10, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT", "Y": "INT"}, {"Both/OutA": "X", "Both/OutB": "Y"})
    for tag in m["controllers"][0]["resources"][0]["tags"]:
        tag["retain"] = True
    result, signals, found, _ = go(m, off(ask(60, {"Main": 4}), (25, "warm", 10)))
    # 24 ms: the third run ended. Both tags keep 3 while the controller is off. The run from 35 to 39 ms writes 4 and 1.
    assert signals["X"][3:6] == [[24, 3], [39, 4], [49, 5]] and signals["Y"][3:6] == [[24, 3], [39, 1], [49, 2]] and values(result)["X"] == 6
    assert codes(found) == ["RETAIN_SHORT"] * 2 and "Tag X is kept, but Both_1 writes it from OutA" in found[0].message
    fine = go({**m, "program_units": [keep(BOTH, "A", "OutA", "OutB")]}, off(ask(60), (25, "warm")))[2]
    assert fine == []


def test_a_kept_timer_goes_on_and_its_clock_stands_while_the_controller_is_off():
    late = program("Late", "T1(IN := Go, PT := T#50ms); Q := T1.Q; Et := T1.ET;", In_Go="BOOL", Out_Q="BOOL", Out_Et="TIME", T1="TON")
    tags, links = {"Go": "BOOL", "Q": "BOOL", "Et": "TIME"}, {"Late/Go": "Go", "Late/Q": "Q", "Late/Et": "Et"}
    study = off(ask(200, events=[event(10, "t-Go", True)]), (35, "warm", 100))
    # IN is seen at 10 ms. At 30 ms the time is 20 ms. Off from 35 to 135 ms: at 135 ms it is 25 ms, at 155 ms 45 ms, at 165 ms the 50 ms are over.
    _, signals, *_ = go(cpu({"Main": (10, 1, ["Late"])}, [keep(late, "T1")], tags, links), study)
    assert signals["Q"] == [[0, False], [165, True]] and [135, 25] in signals["Et"] and [155, 45] in signals["Et"]
    # Without retain it begins again at 135 ms.
    _, signals, *_ = go(cpu({"Main": (10, 1, ["Late"])}, [late], tags, links), study)
    assert signals["Q"] == [[0, False], [185, True]]


def test_an_edge_that_is_kept_does_not_count_twice():
    unit = program("Parts", "E(CLK := Go); IF E.Q THEN N := N + 1; END_IF; Out := N;", In_Go="BOOL", Out_Out="INT", N="INT", E="R_TRIG")
    study = off(ask(60, events=[event(5, "t-Go", True)]), (25, "warm"))
    count = lambda *names: go(cpu({"Main": (10, 1, ["Parts"])}, [keep(unit, *names)], {"Go": "BOOL", "Out": "INT"}, {"Parts/Go": "Go", "Parts/Out": "Out"}), study)[1]["Out"][-1][1]  # noqa: E731
    # Go stays TRUE over the restart. With a new edge detector the same part is counted again.
    assert count("N", "E") == 1 and count("N") == 2


def test_blocks_arrays_and_structures():
    pump = {"id": "Pump", "name": "Pump", "kind": "function_block", "variables": [{"id": "p-n", "name": "N", "section": "internal", "type": "INT", "retain": True}, {"id": "p-m", "name": "M", "section": "internal", "type": "INT"},
            {"id": "p-t", "name": "Delay", "section": "internal", "type": "TON"}, {"id": "p-q", "name": "Q", "section": "output", "type": "INT"}], "body": {"language": "st", "text": "N := N + 1; M := M + 1; Delay(IN := TRUE, PT := T#1s); Q := 100 * N + M;"}}
    unit = program("Use", "Loose(); Whole(); Two[2](); List[2] := List[2] + 1; Point.X := Point.X + 1.0; Out := Loose.Q; Out2 := Whole.Q; Out3 := Two[2].Q;", Out_Out="INT", Out_Out2="INT", Out_Out3="INT", Loose="Pump", Whole="Pump",
                   Two={"array": [{"low": 1, "high": 2}], "of": "Pump"}, List={"array": [{"low": 1, "high": 3}], "of": "INT"}, Point="Spot")
    m = cpu({"Main": (10, 1, ["Use"])}, [keep(unit, "Whole", "List", "Point", "Two"), pump], {"A": "INT", "B": "INT", "C": "INT"}, {"Use/Out": "A", "Use/Out2": "B", "Use/Out3": "C"})
    m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": "X", "type": "REAL"}, {"name": "Y", "type": "REAL"}]}]
    result, signals, *_ = go(m, off(ask(40), (25, "warm")))
    # Three runs before, two after. In the block that is not marked only its own marked variable goes on.
    assert (signals["A"][-1][1], signals["B"][-1][1], signals["C"][-1][1]) == (502, 505, 505)
    kept = values(result)
    assert set(kept) == {"Use.Loose.N", *(f"Use.{b}.{v}" for b in ("Whole", "Two[1]", "Two[2]") for v in ("N", "M", "Delay", "Q")), "Use.List", "Use.Point"}
    assert kept["Use.List"] == [0, 5, 0] and kept["Use.Point"] == {"X": 5.0, "Y": 0.0} and kept["Use.Two[1].N"] == 0 and kept["Use.Whole.Delay"]["block"]["ET"] == 35


def test_whole_numbers_that_a_browser_cannot_hold_are_kept_exactly():
    big = 2**53 + 1  # 9007199254740993, the first whole number that a binary64 number cannot hold
    unit = keep(program("P", "N := N + 1; M := M - 1; W := ROL(W, 1); L[2] := L[2] + 1; S.X := S.X + 1; U := U + 1; Out := N;", Out_Out="LINT", N="LINT", M="LINT", U="ULINT", W="LWORD", L={"array": [{"low": 1, "high": 2}], "of": "LINT"}, S="Spot"), "N", "M", "U", "W", "L", "S")
    for name, value in {"N": str(big), "M": str(-big), "U": str(2**64 - 9), "W": str(2**63), "L": [1, str(big)], "S": {"X": str(big)}}.items():
        next(v for v in unit["variables"] if v["name"] == name)["initial"] = value
    m = cpu({"Main": (10, 1, ["P"])}, [unit], {"Out": "LINT"}, {"P/Out": "Out"})
    m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": "X", "type": "LINT"}]}]
    m["controllers"][0]["resources"][0]["tags"][0]["retain"] = True
    result, *_ = go(m, off(ask(30), (15, "warm")))
    # Runs at 0, 10, 15 and 25 ms: four times one.
    four = {"Out": str(big + 4), "P.N": str(big + 4), "P.M": str(-big - 4), "P.U": str(2**64 - 5), "P.W": 8, "P.L": [1, str(big + 4)], "P.S": {"X": str(big + 4)}}
    assert values(result) == four
    # And through the document into another study: one more run.
    result, _, found, _ = go(m, off(ask(10), memory=json.loads(json.dumps(result["memory"]))))
    assert values(result)["P.N"] == str(big + 5) and values(result)["P.L"] == [1, str(big + 5)] and not [d for d in found if d.code.startswith("KEPT")]


def test_two_copies_of_one_program_keep_their_own_values():
    unit = keep(program("Add", "S := S + Step; Out := S;", In_Step="INT", Out_Out="INT", S="INT"), "S")
    m = cpu({"Main": (10, 1, ["Add"])}, [unit], {"One": "INT", "Two": "INT", "A": "INT", "B": "INT"}, {"Add/Step": "One", "Add/Out": "A"})
    resource = m["controllers"][0]["resources"][0]
    resource["tags"][0]["initial"], resource["tags"][1]["initial"] = 1, 10
    resource["program_instances"].append({"id": "i-More", "name": "More", "unit_id": "Add", "task_id": "k-Main", "connections": [{"variable_id": "Add/Step", "tag_id": "t-Two"}, {"variable_id": "Add/Out", "tag_id": "t-B"}]})
    result, signals, *_ = go(m, off(ask(40), (25, "warm")))
    assert signals["A"][-1][1] == 5 and signals["B"][-1][1] == 50 and values(result) == {"Add.S": 5, "More.S": 50}


# when it is switched off -----------------------------------------------------------------------
def test_off_in_the_middle_of_a_run_the_run_gives_nothing():
    m = cpu({"Main": (20, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT"}, {"Both/OutA": "X"})
    # Runs of 10 ms. The one from 20 ms is cut at 25 ms, so A is still 1. The next one runs from 25 to 35 ms.
    result, signals, _, trace = go(m, off(ask(60, {"Main": 10}), (25, "warm")))
    assert signals["X"] == [[0, 0], [10, 1], [25, 0], [35, 2], [55, 3]] and result["restarts"][0]["dropped"] == 1
    assert table(result) == [("Main", 0, 0, 10, [[0, 10]]), ("Main", 25, 25, 35, [[25, 35]]), ("Main", 45, 45, 55, [[45, 55]]), ("Main", 20, 20, None, [[20, 25]])] and result["unfinished"] == 0 and len(trace["scans"]) == 3
    # Switched off at the very end of a run, the run counts.
    assert go(m, off(ask(60, {"Main": 10}), (30, "warm")))[1]["X"][:5] == [[0, 0], [10, 1], [30, 2], [30, 0], [40, 3]]


def test_a_cut_run_leaves_kept_blocks_and_arrays_as_they_were():
    unit = program("Cnt", "C(CU := NOT Last, PV := 9); Last := NOT Last; L[1] := L[1] + 1; Out := C.CV;", Out_Out="INT", C="CTU", Last="BOOL", L={"array": [{"low": 1, "high": 2}], "of": "INT"})
    m = cpu({"Main": (20, 1, ["Cnt"])}, [keep(unit, "C", "Last", "L")], {"Out": "INT"}, {"Cnt/Out": "Out"})
    # Runs of 10 ms. Edges of CU in the runs of 0, 40, 80 ms. The run of 40 ms is cut at 45 ms, so its edge and its addition do not count.
    result, *_ = go(m, off(ask(46, {"Main": 10}), (45, "warm", 50)))
    kept = values(result)
    assert kept["Cnt.C"]["block"]["CV"] == 1 and kept["Cnt.Last"] is False and kept["Cnt.L"] == [2, 0]


def test_off_with_interrupted_tasks_and_a_full_queue():
    m = cpu({"Slow": (100, 9, ["Both"]), "Hit": ("Go", 1, ["Tick"])}, [keep(BOTH, "A"), keep(TICK, "N")], {"Go": "BOOL", "Hits": "INT"}, {"Tick/N": "Hits"})
    study = watch(ask(200, {"Slow": 50, "Hit": 10}, pulses(20, 23, 26, 29, 90)), Hit={"queue": 5})
    result, signals, *_ = go(m, off(study, (35, "warm")))
    # At 35 ms: one hit counted (20 to 30), one runs since 30, two wait, and Slow was interrupted at 20.
    assert result["restarts"][0]["dropped"] == 4 and values(result) == {"Both.A": 2, "Tick.N": 2}
    task = {t["name"]: t for t in result["tasks"]}
    assert (task["Hit"]["releases"], task["Hit"]["runs"], task["Slow"]["releases"], task["Slow"]["runs"]) == (5, 2, 3, 2) and sum(r[3] is None for r in table(result)) == 4
    assert signals["Hits"] == [[0, 0], [30, 1], [35, 0], [100, 2]]  # N is an output that is kept, the tag Hits is not


def test_two_restarts_and_the_order_at_one_moment():
    m = cpu({"Main": (10, 1, ["Both"]), "Hit": ("Go", 0, ["Tick"])}, [keep(BOTH, "A"), TICK], {"Go": "BOOL", "X": "INT"}, {"Both/OutA": "X"})
    result, signals, found, _ = go(m, off(ask(60, events=[event(15, "t-Go", True), event(40, "t-Go", False), event(42, "t-Go", True), event(50, "t-Go", False), event(55, "t-Go", True)]), (15, "warm"), (40, "cold", 5)))
    # 15 ms: the restart comes before the event and the new start after it, so the edge is lost and the task sees the new value.
    assert [r[1] for r in table(result) if r[0] == "Hit"] == [55] and signals["X"] == [[0, 1], [10, 2], [15, 0], [15, 3], [25, 4], [35, 5], [40, 0], [45, 1], [55, 2]]
    assert codes(found) == ["EVENT_WHILE_OFF"] and "Go became TRUE at 15 ms while the controller did not run, and 1 more times" in found[0].message


def test_a_value_from_outside_goes_on_without_the_controller():
    unit = program("Read", "Out := In;", In_In="INT", Out_Out="INT")
    m = cpu({"Main": (10, 1, ["Read"])}, [unit], {"In": "INT", "Out": "INT"}, {"Read/In": "In", "Read/Out": "Out"})
    _, signals, found, _ = go(m, off(ask(60, events=[event(5, "t-In", 1), event(22, "t-In", 2), event(28, "t-In", 3)]), (20, "cold", 20)))
    assert signals["Out"] == [[0, 0], [10, 1], [20, 0], [40, 3]] and codes(found) == ["EVENT_TOO_SHORT"]  # nobody saw the 2


def plain(sizes, restarts, until):
    """Cyclic tasks with restarts in steps of one millisecond, written without looking at the engine: (ended runs, counters that are kept, counters that are not)."""
    ready, rows, begin, off_until = [], [], 0, None
    kept, loose = [0] * len(sizes), [0] * len(sizes)
    for now in range(until + 1):
        for job in [j for j in ready if j["left"] == 0]:
            rows.append((job["task"], job["release"], job["start"], now))
            kept[job["task"]] += 1
            loose[job["task"]] += 1
            ready.remove(job)
        if now == until:
            return rows, kept, loose
        for start, mode, length in restarts:
            if start == now:
                ready, off_until, loose = [], now + length, [0] * len(sizes)
                kept = kept if mode == "warm" else [0] * len(sizes)
        if off_until is not None and now < off_until:
            continue
        if off_until is not None:
            begin, off_until = now, None
        for k, (period, _, cost) in enumerate(sizes):
            if (now - begin) % period == 0 and not any(j["task"] == k for j in ready):
                ready.append({"task": k, "release": now, "left": cost, "start": None})
        if ready:
            job = min(ready, key=lambda j: (sizes[j["task"]][1], j["release"], j["task"]))
            job["start"] = now if job["start"] is None else job["start"]
            job["left"] -= 1
    return None


def test_random_restarts_agree_with_a_simulation_in_steps_of_time():
    rnd = random.Random(5130)
    for _ in range(150):
        sizes = [(rnd.randint(3, 40), rnd.randint(0, 3), rnd.randint(1, 12)) for _ in range(rnd.randint(1, 4))]
        until, restarts, free = rnd.randint(40, 250), [], 1
        while free < until and len(restarts) < 4:
            restarts.append((rnd.randint(free, until - 1), rnd.choice(("warm", "cold")), rnd.choice((0, 0, rnd.randint(1, 40)))))
            free = restarts[-1][0] + restarts[-1][2] + 1
        names = ["T0", "T1", "T2", "T3"][:len(sizes)]
        units = [{**copy.deepcopy(keep(BOTH, "A")), "id": n, "name": n} for n in names]
        for unit in units:
            unit["variables"] = [{**v, "id": f"{unit['name']}/{v['name']}"} for v in unit["variables"]]
        m = cpu({n: (period, priority, [n]) for n, (period, priority, _) in zip(names, sizes)}, units, {f"Loose{n}": "INT" for n in names}, {f"{n}/OutB": f"Loose{n}" for n in names})
        result, signals, *_ = go(m, off(ask(until, {n: s[2] for n, s in zip(names, sizes)}), *restarts))
        rows, kept, loose = plain(sizes, restarts, until)
        assert [r[:4] for r in table(result) if r[3] is not None] == [(names[k], *rest) for k, *rest in rows], (sizes, restarts, until)
        assert [values(result)[f"{n}.A"] for n in names] == kept and [signals[f"Loose{n}"][-1][1] for n in names] == loose


# after a stop ----------------------------------------------------------------------------------
def test_a_controller_that_stopped_goes_on_at_its_next_restart():
    unit = keep(program("Risk", "N := N + 1; Out := 100 / (3 - N);", Out_Out="INT", N="INT"), "N")
    m = cpu({"Main": (10, 1, ["Risk"])}, [unit], {"Out": "INT"}, {"Risk/Out": "Out"})
    # N is 3 in the run of 20 ms, which divides by zero. Nothing of it counts, so N is still 2, and every warm start fails again.
    result, signals, found, _ = go(m, off(ask(100), (50, "warm"), (70, "cold")))
    assert [(s["time_ms"], s["code"], s["until_ms"], s["program"]) for s in result["stops"]] == [(20, "DIVIDE_BY_ZERO", 50, "i-Risk"), (50, "DIVIDE_BY_ZERO", 70, "i-Risk")] and result["stops"][0]["steps"]
    assert result["status"] == "stopped" and result["reached_ms"] == 90 and [r["was"] for r in result["restarts"]] == ["stopped", "stopped"]
    assert signals["Out"] == [[0, 50], [10, 100], [50, 0], [70, 50], [80, 100]] and codes(found)[:2] == [s["code"] for s in result["stops"]] and "went on with the restart at 50 ms" in found[0].message
    assert [d.severity for d in found] == ["warning", "warning", "error"] and values(result) == {"Risk.N": 2}


def test_after_a_watchdog_the_restart_gives_a_whole_study_with_a_violated_limit():
    m = dog(cpu({"Main": (50, 5, ["Both"]), "Long": ("Go", 1, ["Tick"])}, [keep(BOTH, "A"), TICK], {"X": "INT", "Go": "BOOL"}, {"Both/OutA": "X"}), Main=20)
    result, signals, found, _ = go(m, watch(off(ask(200, {"Main": 5, "Long": 30}, [event(52, "t-Go", True)]), (100, "warm"))))
    # Main starts at 50, is interrupted at 52 and its watchdog expires at 70 ms. From 100 ms on all is normal.
    assert result["stops"][0]["time_ms"] == 70 and codes(found) == ["WATCHDOG"] and found[0].severity == "warning" and result["status"] == "complete" and not result["limits"]["kept"]
    assert signals["X"] == [[0, 0], [5, 1], [100, 0], [105, 2], [155, 3]] and R.limit_assessment(result) == "violated"
    # The run that was cut and the one that held the CPU both stay in the schedule, without an end.
    assert [r for r in table(result) if r[3] is None] == [("Main", 50, 50, None, [[50, 52]]), ("Long", 52, 52, None, [[52, 70]])]


# motor -----------------------------------------------------------------------------------------
def motor(*kept):
    unit = keep(program("Motor", "Coil := (Start OR Coil) AND NOT Stop;", In_Start="BOOL", In_Stop="BOOL", Out_Coil="BOOL"), *kept)
    process = {"id": "m1", "kind": "motor_starter", "wiring": {"coil": "t-Coil", "contactor_feedback": "t-Fb", "overload_ok": "t-Ok"}, "initial": {"contactor_closed": False, "overload_tripped": False}}
    return cpu({"Main": (10, 1, ["Motor"])}, [unit], dict.fromkeys(("Start", "Stop", "Coil", "Fb", "Ok"), "BOOL"), {"Motor/Start": "Start", "Motor/Stop": "Stop", "Motor/Coil": "Coil"}, [process])


def test_a_motor_starts_by_itself_only_when_its_program_kept_the_command():
    pressed = [event(5, "t-Start", True), event(15, "t-Start", False)]
    _, signals, found, trace = go(motor(), off(ask(80, events=pressed), (35, "warm", 20)))
    contactor = {s["name"]: s["changes"] for s in trace["signals"]}["m1.contactor_closed"]
    assert contactor == [[0, False], [10, True], [35, False]] and signals["Coil"] == contactor and found == []
    result, signals, found, trace = go(motor("Coil"), off(ask(80, events=pressed), (35, "warm", 20)))
    contactor = {s["name"]: s["changes"] for s in trace["signals"]}["m1.contactor_closed"]
    assert contactor == [[0, False], [10, True], [35, False], [55, True]] and result["restarts"][0]["motors"] == ["m1"]
    assert codes(found) == ["MOTOR_RESTARTS"] and "The contactor of m1 was closed before the restart at 35 ms and closed again" in found[0].message
    # A cold restart forgets the command as well.
    assert go(motor("Coil"), off(ask(80, events=pressed), (35, "cold", 20)))[0]["restarts"][0]["motors"] == []


# kept values in another study ------------------------------------------------------------------
def test_a_study_that_begins_with_kept_values_goes_on_like_the_restarted_one():
    unit = keep(program("Late", "T1(IN := N > 1, PT := T#50ms); N := N + 1; Q := T1.Q; Out := N;", Out_Q="BOOL", Out_Out="INT", N="INT", T1="TON"), "T1", "N")
    m = cpu({"Main": (10, 1, ["Late"])}, [unit], {"Q": "BOOL", "Out": "INT"}, {"Late/Q": "Q", "Late/Out": "Out"})
    whole = go(m, off(ask(135), (35, "warm")))[1]
    first = go(m, off(ask(35)))[0]
    second, signals, found, _ = go(m, off(ask(100), memory=first["memory"]))
    # The restarted run went on at 35 ms. What it did at 35 + t, the second study does at t.
    assert whole["Out"][-1] == [125, 14] and signals["Out"][-1] == [90, 14] and whole["Q"][1:] == [[75, True]] and signals["Q"][1:] == [[40, True]] and found == []
    assert values(first)["Late.T1"]["block"]["start"] == -15 and values(second)["Late.T1"]["block"]["start"] == -115 and first["memory"]["source"] == "S, until 35 ms" and validate_study_row(off(ask(5), memory=first["memory"])) == []


def test_a_changed_program_takes_what_still_fits():
    old = keep(program("P", "A := 5; B := 6; C := 7; D := 1.5; T1(IN := TRUE, PT := T#1s); S.X := 2.0;", A="INT", B="INT", C="INT", D="REAL", T1="TON", S="Spot"), "A", "B", "C", "D", "T1", "S")
    m = cpu({"Main": (10, 1, ["P"])}, [old])
    m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": "X", "type": "REAL"}]}]
    memory = go(m, off(ask(10)))[0]["memory"]
    new = keep(program("P", "Out := a;", Out_Out="INT", a="INT", Bee="INT", C="REAL", D="REAL", T1="TOF", S="Spot", Fresh="INT"), "a", "Bee", "C", "D", "T1", "S", "Fresh")
    m = cpu({"Main": (10, 1, ["P"])}, [new], {"Out": "INT"}, {"P/Out": "Out"})
    m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": "X", "type": "REAL"}, {"name": "Z", "type": "REAL", "initial": 9.0}]}]
    result, signals, found, _ = go(m, off(ask(10), memory=memory))
    # A in other capitals is the same name. The structure keeps X and gets the start value of its new field.
    assert signals["Out"] == [[0, 5]] and values(result)["P.S"] == {"X": 2.0, "Z": 9.0} and values(result)["P.D"] == 1.5 and values(result)["P.C"] == 0.0
    assert [(d.code, d.message.split(" has ")[0].split("value of ")[-1].split(" does")[0]) for d in found if d.code.startswith("KEPT")] == [("KEPT_NEW", "P_1.Bee"), ("KEPT_TYPE", "P_1.C"), ("KEPT_TYPE", "P_1.T1"), ("KEPT_NEW", "P_1.S.Z"), ("KEPT_NEW", "P_1.Fresh"), ("KEPT_GONE", "P_1.B")]


def test_fields_of_a_kept_structure_are_compared_one_by_one():
    def plant(fields, **start):
        unit = keep(program("P", "Out := S.X; List[2].P.X := List[2].P.X;", Out_Out="LINT", S="Spot", List={"array": [{"low": 1, "high": 2}], "of": "Box"}), "S", "List")
        next(v for v in unit["variables"] if v["name"] == "S").update(start)
        m = cpu({"Main": (10, 1, ["P"])}, [unit], {"T": {"array": [{"low": 1, "high": 2}], "of": "INT"}})
        m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": n, "type": t} for n, t in fields.items()]}, {"id": "box", "name": "Box", "kind": "structure", "fields": [{"name": "P", "type": "Spot"}]}]
        return m

    def begin(m, kept):
        result, _, found, _ = go(m, off(ask(10), memory=kept))
        return values(result)["P.S"], values(result)["P.List"], [(d.code, d.message.split("P_1.")[1].split(" ")[0]) for d in found if d.code.startswith("KEPT")]
    memory = go(plant({"X": "INT", "Y": "INT"}, initial={"X": 7, "Y": 8}), off(ask(10)))[0]["memory"]
    same = {"X": 7, "Y": 8}, [{"P": {"X": 0, "Y": 0}}] * 2, []
    assert begin(plant({"X": "INT", "Y": "INT"}), memory) == same and begin(plant({"y": "INT", "x": "INT"}), memory)[0] == {"Y": 8, "X": 7}
    # A TIME is stored as a number as well, but 7 pieces are not 7 ms. The other field is taken. In an array the field is named once.
    m = plant({"X": "TIME", "Y": "INT"}, initial={"X": 500})
    m["program_units"][0]["body"]["text"] = ";"
    assert begin(m, memory) == ({"X": 500, "Y": 8}, [{"P": {"X": 0, "Y": 0}}] * 2, [("KEPT_TYPE", "S.X"), ("KEPT_TYPE", "List[].P.X")])
    # A new field has the start value of its variable, not the one of its type; a removed one is named.
    assert begin(plant({"X": "INT", "Z": "INT"}, initial={"Z": 9}), memory) == ({"X": 7, "Z": 9}, [{"P": {"X": 0, "Z": 0}}] * 2, [("KEPT_NEW", "S.Z"), ("KEPT_GONE", "S.Y"), ("KEPT_NEW", "List[].P.Z"), ("KEPT_GONE", "List[].P.Y")])


def test_fields_of_a_kept_tag_are_compared_too():
    def plant(kind):
        unit = keep(program("P", "Out.Y := Out.Y + 1;", Out_Out="Spot"), "Out")
        m = cpu({"Main": (10, 1, ["P"])}, [unit], {"Place": "Spot"}, {"P/Out": "Place"})
        m["data_types"] = [{"id": "spot", "name": "Spot", "kind": "structure", "fields": [{"name": "X", "type": kind, "initial": 5}, {"name": "Y", "type": "INT"}]}]
        m["controllers"][0]["resources"][0]["tags"][0]["retain"] = True
        return m
    memory = go(plant("INT"), off(ask(30)))[0]["memory"]
    assert memory["tags"] == [{"id": "t-Place", "name": "Place", "type": "SPOT", "value": {"X": 5, "Y": 3}, "shape": {"type": "SPOT", "fields": {"X": "INT", "Y": "INT"}}}]
    assert values(go(plant("INT"), off(ask(10), memory=memory))[0])["Place"] == {"X": 5, "Y": 4}
    result, _, found, _ = go(plant("TIME"), off(ask(10), memory=memory))
    assert values(result)["Place"] == {"X": 5, "Y": 4} and [d.message.split(" has")[0] for d in found] == ["P_1.Out.X", "Place.X"]


def test_another_function_block_takes_nothing_from_the_one_before_it():
    def block(name):
        return {"id": name, "name": name, "kind": "function_block", "variables": [{"id": f"{name}-n", "name": "N", "section": "internal", "type": "INT"}, {"id": f"{name}-q", "name": "Q", "section": "output", "type": "INT"}], "body": {"language": "st", "text": "N := N + 1; Q := N;"}}

    def plant(kind, *kept, **more):
        unit = keep(program("P", "B(); Out := B.Q;", Out_Out="INT", B=kind, **more), *kept)
        return cpu({"Main": (10, 1, ["P"])}, [unit, block("Old"), block("New")], {"Out": "INT"}, {"P/Out": "Out"})
    memory = go(plant("Old", "B"), off(ask(30)))[0]["memory"]
    assert [row for row in memory["programs"][0]["values"]] == [{"path": "B", "type": "Old"}, {"path": "B.N", "type": "INT", "value": 3}, {"path": "B.Q", "type": "INT", "value": 3}]
    begin = lambda m, kept=memory: (lambda r: (r[1]["Out"][-1][1], [(d.code, d.message.split("P_1.")[1].split(" ")[0]) for d in r[2] if d.code.startswith("KEPT")]))(go(m, off(ask(10), memory=kept)))  # noqa: E731
    assert begin(plant("Old", "B")) == (4, [])
    # The same names in another block mean something else: it starts from 0, and one message names the block.
    assert begin(plant("New", "B")) == (1, [("KEPT_TYPE", "B")])
    # Without the row of the block nobody knows what its values belonged to. A library block in its place, and a block that is not kept any more.
    bare = {**memory, "programs": [{**memory["programs"][0], "values": memory["programs"][0]["values"][1:]}]}
    assert begin(plant("Old", "B"), bare) == (1, [("KEPT_NEW", "B")])
    other = keep(program("P", "B(IN := TRUE, PT := T#1s);", Out_Out="INT", B="TON"), "B")
    assert begin(cpu({"Main": (10, 1, ["P"])}, [other], {"Out": "INT"}, {"P/Out": "Out"})) == (0, [("KEPT_TYPE", "B")])
    assert begin(plant("Old")) == (1, [("KEPT_GONE", "B")])


def test_kept_tags_and_running_programs_that_are_gone():
    unit = keep(program("P", "Out := Out + 1;", Out_Out="INT"), "Out")
    m = cpu({"Main": (10, 1, ["P"])}, [unit], {"Out": "INT", "Other": "INT"}, {"P/Out": "Out"})
    m["controllers"][0]["resources"][0]["tags"][0]["retain"] = True
    memory = go(m, off(ask(30)))[0]["memory"]
    assert go(m, off(ask(10), memory=memory))[1]["Out"] == [[0, 4]]
    strange = {**memory, "tags": [{"id": "t-Out", "name": "Out", "type": "BOOL", "value": True}, {"id": "t-x", "name": "Old", "type": "INT", "value": 1}], "programs": [*memory["programs"], {"instance_id": "i-Gone", "values": []}]}
    found = go(m, off(ask(10), memory=strange))[2]
    assert [d.message.split(" has")[0] for d in found] == ["The kept value of i-Gone", "Out", "The kept value of Old"]


def test_damaged_kept_values_never_raise():
    unit = keep(program("P", "A := A + 1; T1(IN := TRUE, PT := T#1s); L[1] := 3; S := 'ab';", A="LINT", T1="TON", L={"array": [{"low": 1, "high": 2}], "of": "INT"}, S={"string_length": 5}), "A", "T1", "L", "S")
    m, rnd = cpu({"Main": (10, 1, ["P"])}, [unit]), random.Random(513)
    memory = go(m, off(ask(20)))[0]["memory"]
    odd = [None, True, -1, 2**70, 1.5, float("inf"), "", "x" * 600, [], {}, [1, 2], {"block": {}}]

    def spots(node, path=()):
        for key in list(node) if isinstance(node, dict) else range(len(node)) if isinstance(node, list) else ():
            yield (*path, key)
            yield from spots(node[key], (*path, key))
    places, seen = list(spots(memory)), set()
    for _ in range(600):
        bad = copy.deepcopy(memory)
        *way, last = rnd.choice(places)
        node = bad
        for key in way:
            node = node[key]
        if rnd.random() < 0.3:
            del node[last]
        else:
            node[last] = rnd.choice(odd)
        result, _, found = R.run_study(m, off(ask(20), memory=bad))
        assert result is not None or any(d.severity == "error" for d in found)
        seen |= set(codes(found))
    assert {"SCHEMA_INVALID", "MEMORY_VERSION", "KEPT_TYPE", "KEPT_GONE", "KEPT_NEW"} <= seen


# forms and old studies -------------------------------------------------------------------------
def test_without_restarts_everything_is_as_before():
    m = cpu({"Main": (10, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT"}, {"Both/OutA": "X"})
    old, new = go(m, ask(50, {"Main": 3}))[0], go(m, off(ask(50, {"Main": 3})))[0]
    assert not {"restarts", "stops", "memory"} & set(old) and {k: v for k, v in new.items() if k not in ("restarts", "stops", "memory")} == old


@pytest.mark.parametrize(("rows", "answer"), [
    ([(100, "warm")], ("RESTART_TIME", "restarts.0.time_ms")), ([(10, "warm", 20), (30, "warm")], ("RESTART_TIME", "restarts.1.time_ms")), ([(20, "warm"), (10, "cold")], ("RESTART_TIME", "restarts.1.time_ms")),
    ([(0, "warm")], ("SCHEMA_INVALID", "restarts.0.time_ms")), ([(10, "hot")], ("SCHEMA_INVALID", "restarts.0.mode")), ([(10, "warm", -1)], ("SCHEMA_INVALID", "restarts.0.off_ms"))])
def test_restarts_that_cannot_be_are_refused(rows, answer):
    result, _, found = R.run_study(cpu({"Main": (10, 1, ["Both"])}, [BOTH]), off(ask(100), *rows))
    assert result is None and [(d.code, d.element_ref["field"]) for d in found] == [answer]


def test_a_stored_run_with_restarts_calculates_again_to_the_same():
    m = cpu({"Main": (10, 1, ["Both"])}, [keep(BOTH, "A")], {"X": "INT"}, {"Both/OutA": "X"})
    study = off(ask(100, {"Main": 3}), (25, "warm", 7), (60, "cold"))
    first, again = (R.run_study(m, json.loads(json.dumps(study))) for _ in range(2))
    assert R.differences(first[0], again[0]) == [] and first[1] == again[1]
    ready = R.prepare(m, study).value["run"]
    assert R.input_hash(ready) != R.input_hash(R.prepare(m, off(ask(100, {"Main": 3}), (25, "warm", 7))).value["run"])


def test_studies_can_follow_each_other_without_an_end():
    unit = keep(program("Late", "T1(IN := TRUE, PT := T#50ms); Q := T1.Q; Et := T1.ET;", Out_Q="BOOL", Out_Et="TIME", T1="TON"), "T1")
    m = cpu({"Main": (10, 1, ["Late"])}, [unit], {"Q": "BOOL", "Et": "TIME"}, {"Late/Q": "Q", "Late/Et": "Et"})
    first, *_ = go(m, off(ask(30)))
    assert values(first)["Late.T1"]["block"]["start"] == -30
    # 30 ms are over. The next study reaches 50 ms at 20 ms.
    second, signals, *_ = go(m, off(ask(40), memory=first["memory"]))
    assert signals["Et"][:3] == [[0, 30], [10, 40], [20, 50]] and signals["Q"][-1] == [20, True] and values(second)["Late.T1"]["block"]["start"] == -70

    def started(memory, start):
        memory = copy.deepcopy(memory)
        memory["programs"][0]["values"][0]["state"]["block"]["start"] = start
        return memory
    # As long ago as a TIME can say: the document stays as it is from study to study, and the timer is over, also with the longest PT.
    oldest = started(first["memory"], -(2**31 - 1))
    third, signals, found, _ = go(m, off(ask(40), (15, "warm"), memory=oldest))
    assert values(third)["Late.T1"]["block"]["start"] == -(2**31 - 1) and found == [] and signals["Q"][0] == [0, True] and validate_study_row(off(ask(5), memory=third["memory"])) == []
    # A timer cannot have been started after the end of the run that kept it.
    _, signals, found, _ = go(m, off(ask(40), memory=started(first["memory"], 1)))
    assert codes(found) == ["KEPT_TYPE"] and signals["Et"][0] == [0, 0]


def test_the_deepest_types_and_the_longest_names_make_a_document_that_can_be_read():
    # Structures in arrays in structures, as deep as the language allows, and function blocks with names of 64 letters inside each other.
    name, part = (lambda k: f"B{k:02d}".ljust(64, "x")), (lambda k: f"V{k:02d}".ljust(64, "x"))
    types = [{"id": f"s{k}", "name": f"S{k}", "kind": "structure", "fields": [{"name": "V", "type": "INT"}, *([{"name": "N", "type": {"array": [{"low": 1, "high": 1}], "of": f"S{k + 1}"}}] if k < 14 else [])]} for k in range(15)]
    plain = [{"id": f"t{k}", "name": f"T{k}", "kind": "structure", "fields": [{"name": "N", "type": f"T{k + 1}" if k < 29 else "INT"}]} for k in range(30)]
    blocks = [{"id": f"b{k}", "name": name(k), "kind": "function_block", "variables": [{"id": f"b{k}-v", "name": "V", "section": "internal", "type": "INT"}, *([{"id": f"b{k}-n", "name": part(k), "section": "internal", "type": name(k + 1)}] if k < 29 else [])],
               "body": {"language": "st", "text": "V := V + 1;" + (f" {part(k)}();" if k < 29 else "")}} for k in range(30)]
    unit = keep(program("P", "S.V := S.V + 1; F();", S="S0", F=name(0), Deep="T0"), "S", "F", "Deep")
    m = {**cpu({"Main": (10, 1, ["P"])}, [unit, *blocks]), "data_types": [*types, *plain]}
    first, *_ = go(m, off(ask(30)))
    study = json.loads(json.dumps(off(ask(10), memory=first["memory"])))
    assert validate_study_row(study) == [] and max(len(r["path"]) for r in first["memory"]["programs"][0]["values"]) == 1 + 29 * 65 + 2
    result, _, found, _ = go(m, study)
    kept = {r["path"]: r.get("value") for r in result["memory"]["programs"][0]["values"]}
    assert kept["S"]["V"] == 4 and kept[".".join(["F", *(part(k) for k in range(29)), "V"])] == 4 and not [d for d in found if d.code.startswith("KEPT")]


def test_more_kept_values_than_a_document_holds_are_said_and_still_kept_inside_the_study():
    unit = program("P", "L1[1] := L1[1] + 1; Out := L1[1];", Out_Out="LINT", **{f"L{k}": {"array": [{"low": 1, "high": 60000}], "of": "LREAL" if k > 1 else "LINT"} for k in range(1, 6)})
    for v in unit["variables"][1:]:
        v["retain"] = True
        if v["name"] != "L1":
            v["initial"] = [0.1234567890123456] * 60000
    unit["variables"][1]["initial"] = [str(2**62)] * 60000
    m = cpu({"Main": (10, 1, ["P"])}, [unit], {"Out": "LINT"}, {"P/Out": "Out"})
    result, signals, found, _ = go(m, off(ask(30), (15, "warm")))
    assert result["memory"] is None and codes(found) == ["KEPT_TOO_MANY"] and signals["Out"][-1][1] in (2**62 + 4, str(2**62 + 4)) and result["status"] == "complete"
