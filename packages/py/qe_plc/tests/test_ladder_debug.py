"""The debugger in ladder programs (WP-5.16): steps from element to element, breakpoints on rungs and power flow, worked by hand."""
import json

from qe_plc import run as R
from test_controller_runtime import event, model, program, study
from test_debug import Session
from test_ladder import block, calculate, coil, compare, ladder, nc, no, parallel, rung, series

# 1:  --[ Start ]--+--[/ Stop ]------( Run )      elements 1 Start, 2 Run, 3 Stop, 4 coil
#     --[ Run   ]--+
# 2:  --[ Run ]--[ Edge ]--[ N < 2 ]--( N := N + 1 )      elements 1, 2, 3 and 4
# 3:  --+--[/ Run ]--+--( Idle )                         elements 1, 2 and 3
#       +--[ N > 5 ]-+
RUNGS = [rung(series(parallel(no("Start"), no("Run")), nc("Stop")), coil("Run")),
         rung(series(no("Run"), block("Edge", "CLK", "Q"), compare("N", "<", "2")), calculate("N", "N + 1")),
         rung(parallel(nc("Run"), compare("N", ">", "5")), coil("Idle"))]
UNIT = ladder("P", RUNGS, In_Start="BOOL", In_Stop="BOOL", Out_Run="BOOL", Out_Idle="BOOL", Out_N="INT", Edge="R_TRIG")
LINKS = {f"P/{n}": n for n in ("Start", "Stop", "Run", "Idle", "N")}
MODEL = {**model([UNIT], LINKS, {"Start": "BOOL", "Stop": "BOOL", "Run": "BOOL", "Idle": "BOOL", "N": "INT"}), "schema_version": "1.1.0"}
STUDY = study(500, [event(100, "t-Start", True), event(200, "t-Start", False)])


def power(session):
    return session.now["frames"][0]["power"]


def test_steps_go_from_element_to_element_and_show_the_power_so_far():
    s = Session(MODEL, STUDY)
    assert power(s) == []  # nothing has run yet
    s("scan")
    assert s.at[:2] == ("boundary", 1) and power(s) == [[3, 1]]  # without power on the left the closed contact passes nothing on
    places = []
    for _ in range(12):
        s("into")
        places.append((list(s.at[3:]), power(s)))
    # Scan at 100 ms with Start on: (place that runs next, what is lit by then). The calculation is asked first and then done.
    assert places == [
        ([1, 1], []), ([1, 2], [[1, 1]]), ([1, 3], [[1, 1]]), ([1, 4], [[1, 1], [1, 3]]),
        ([2, 1], [[1, 1], [1, 3]]), ([2, 2], [[1, 1], [1, 3], [2, 1]]), ([2, 3], [[1, 1], [1, 3], [2, 1], [2, 2]]),
        ([2, 4], [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]]), ([2, 4], [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]]),
        ([3, 1], [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]]), ([3, 2], [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]]), ([3, 3], [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]])]
    s("scan")
    assert power(s) == [[1, 1], [1, 3], [2, 1], [2, 2], [2, 3]] and s.tag("N") == 1 and s.tag("Run") is True
    s("scan")  # 200 ms: Start is off, the contact of the coil holds it, the edge is over
    assert power(s) == [[1, 2], [1, 3], [2, 1]] and s.tag("N") == 1


def test_a_breakpoint_stands_on_a_rung():
    unit = UNIT["id"]
    s = Session(MODEL, STUDY, breakpoints=[{"unit_id": unit, "line": 2}, {"unit_id": unit, "line": 9}])
    s("continue")
    assert s.at == ("statement", 0, "P", 2, 1) and s.now["breakpoints"] == [{"unit_id": unit, "line": 2, "at": 2}, {"unit_id": unit, "line": 9, "at": None}]
    s("continue")
    assert s.at == ("statement", 1, "P", 2, 1)


def test_no_answer_shows_what_the_compiler_made():
    s = Session(MODEL, STUDY)
    for _ in range(9):
        s("into")
    text = json.dumps({k: v for k, v in s.now.items() if k != "state"})
    assert "power 1" not in text and "POWER" not in text
    names = [v["name"] for v in s.now["frames"][0]["variables"]]
    assert names == ["Start", "Stop", "Run", "Idle", "N", "Edge"]
    beside = Session(MODEL, STUDY)("scan").now["frames"][0]["beside"]
    assert [(b["line"], b["name"]) for b in beside if b["name"]] == [(1, "Run"), (2, "Edge"), (3, "Idle")] and beside[0]["value"] is False and beside[-1]["value"] is True


def test_a_program_in_structured_text_has_no_power():
    text = program("P", "Run := Start;", In_Start="BOOL", Out_Run="BOOL")
    s = Session(model([text], {"P/Start": "Start", "P/Run": "Run"}, {"Start": "BOOL", "Run": "BOOL"}), study(300))
    assert "power" not in s("scan").now["frames"][0]


def test_inside_a_ladder_block_the_power_is_its_own():
    inner = {**ladder("Inner", [rung(no("Go"), coil("Out"))], In_Go="BOOL", Out_Out="BOOL"), "kind": "function_block"}
    outer = ladder("P", [rung(series(nc("Off"), block("B", "Go", "Out")), coil("Y"))], In_Off="BOOL", Out_Y="BOOL", B="Inner")
    m = {**model([inner, outer], {"P/Off": "Off", "P/Y": "Y"}, {"Off": "BOOL", "Y": "BOOL"}), "schema_version": "1.1.0"}
    s = Session(m, study(300))
    for _ in range(4):
        s("into")
    frames = s.now["frames"]  # 1:1 Off, 1:2 the call, inside 1:1 Go and 1:2 Out
    assert [f["unit_name"] for f in frames] == ["P", "Inner"] and [f["power"] for f in frames] == [[[1, 1]], [[1, 1]]] and s.at[2:] == ("Inner", 1, 2)
    assert next(v["value"] for v in frames[0]["variables"] if v["name"] == "B") == {"Go": True, "Out": False}


def test_the_working_of_a_run_names_rung_and_element():
    _, trace, found = R.run_study(MODEL, STUDY)
    steps = trace["scans"][1]["programs"][0]["steps"] if "programs" in trace["scans"][1] else trace["scans"][1]["steps"]
    rows = [(s["line"], s.get("target") or s.get("instance") or s["kind"], s.get("expression"), s.get("value")) for s in steps[:4]]
    assert found == [] and rows == [(1, "power 1:1", "Start", True), (1, "power 1:2", "Run", False), (1, "power 1:3", "NOT Stop", True), (1, "Run", "power", True)]


def test_rungs_without_a_condition_still_show_power_and_place():
    # Codex finding on PR 134: rungs that are all unconditional make no temporaries. The frame is still a ladder frame.
    unit = ladder("P", [rung(series(), coil("Run"))], Out_Run="BOOL")
    m = {**model([unit], {"P/Run": "Run"}, {"Run": "BOOL"}), "schema_version": "1.1.0"}
    s = Session(m, study(300))
    assert power(s) == []
    s("into")
    assert power(s) == [] and s.at[2:] == ("P", 1, 1)
    s("scan")
    assert power(s) == [] and s.tag("Run") is True
