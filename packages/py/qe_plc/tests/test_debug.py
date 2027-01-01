"""Debugger: positions, commands, breakpoints, values and overrides (WP-5.09). Places and values are worked by hand."""
import base64
import copy
import json
import random
import zlib
from pathlib import Path

import pytest
from qe_plc.debug import debug
from qe_plc.run import run_study
from qe_plc.st.symbols import symbols
from test_controller_runtime import COUNT, PAIR, TAGS, TWICE, event, model, program, study

EXAMPLE = json.loads((Path(__file__).resolve().parents[4] / "examples/automation/plc_basics/automation.json").read_text(encoding="utf-8"))
HALF = {"id": "Half", "name": "Half", "kind": "function", "return_type": "INT", "variables": [{"id": "Half/A", "name": "A", "section": "input", "type": "INT"}],
        "body": {"language": "st", "text": "Half := A / 2;"}}
INNER = {"id": "Inner", "name": "Inner", "kind": "function_block", "variables": [
    {"id": "Inner/Go", "name": "Go", "section": "input", "type": "BOOL"}, {"id": "Inner/N", "name": "N", "section": "output", "type": "INT"}],
    "body": {"language": "st", "text": "IF Go THEN\n  N := N + 1;\nEND_IF;"}}
MAIN = program("Main", """Block(Go := Run); // 1
Sum := 0; Out := Half(A := Block.N) + 10;
FOR I := 1 TO 2 DO
  Sum := Sum + I;
END_FOR;
IF Run THEN Last := Sum; END_IF;""", In_Run="BOOL", Out_Out="INT", Out_Last="INT", Block="Inner", I="INT", Sum="INT")
NESTED = model([HALF, INNER, MAIN], {"Main/Run": "Run", "Main/Out": "Out", "Main/Last": "Last"}, {"Run": "BOOL", "Out": "INT", "Last": "INT"})


class Session:
    def __init__(self, m, row, **more):
        self.m, self.row, self.more = m, row, more
        self.now = self.ask("start")

    def ask(self, command, state=None, **more):
        found = debug(self.m, self.row, state, command, **{**self.more, **more})
        assert found.value is not None, [d.message for d in found.diagnostics]
        return found.value

    def __call__(self, command, **more):
        self.now = self.ask(command, self.now["state"], **more)
        return self

    @property
    def at(self):
        """(status, scan, unit, line, column)"""
        p = self.now["place"]
        return self.now["status"], self.now["scan"], *((p["unit_name"], *p["span"][:2]) if p else ())

    def tag(self, name):
        return next(t["value"] for t in self.now["tags"] if t["name"] == name)


def problems(m, row, state, command="into", **more):
    found = debug(m, row, state, command, **more)
    assert found.value is None
    return [(d.code, d.element_ref["field"]) for d in found.diagnostics]


# commands --------------------------------------------------------------------------------------
def test_step_into_visits_every_statement_in_its_order():
    s, places = Session(NESTED, study(200, [event(0, "t-Run", True)])), []
    assert s.at == ("boundary", 0)
    while s("into").at[0] == "statement":
        places.append((s.at[2], s.at[3], len(s.now["frames"])))
    assert places == [("Main", 1, 1), ("Inner", 1, 2), ("Inner", 2, 2), ("Main", 2, 1), ("Main", 2, 1), ("Half", 1, 2), ("Main", 3, 1), ("Main", 4, 1), ("Main", 4, 1),
                      ("Main", 6, 1), ("Main", 6, 1)]
    assert s.at == ("boundary", 1) and (s.tag("Out"), s.tag("Last")) == (10, 3)  # 1 / 2 = 0, and 1 + 2


def test_step_over_keeps_the_level_and_step_out_leaves_it():
    s = Session(NESTED, study(200, [event(0, "t-Run", True)]))("over")
    assert s.at[2:] == ("Main", 1, 1)
    assert s("over").at[2:] == ("Main", 2, 1) and s("over").at[2:4] == ("Main", 2) and s("over").at[2:4] == ("Main", 3)
    s = Session(NESTED, study(200, [event(0, "t-Run", True)]))("into")("into")
    assert s.at[2:4] == ("Inner", 1) and [(f["path"], f["span"][0]) for f in s.now["frames"]] == [("Main_1", 1), ("Main_1.Block", 1)]
    assert s("out").at[2:4] == ("Main", 2)
    assert s("out").at == ("boundary", 1)  # the program is the last one of its task


def test_a_step_passes_from_one_program_to_the_next_and_then_to_the_end_of_the_scan():
    s = Session(model([COUNT, TWICE], PAIR, TAGS), study(200, [event(0, "t-Go", True)]))("into")
    assert (s.at[2], s.now["program"]["number"]) == ("Count", 1)
    assert s("out").at[2] == "Twice" and s.tag("N") == 1 and s.tag("D") == 0  # Count has written, Twice has not
    assert s("over").at == ("boundary", 1) and s.tag("D") == 2
    assert s("scan").at == ("finished", 2) and s("into").at == ("finished", 2)


def test_waiting_and_repeating_change_nothing():
    s = Session(NESTED, study(500, [event(0, "t-Run", True)]))("scan")("into")("into")("into")
    first = s.now
    assert s("stay").now == {**first, "reason": "stay"} and s("stay").now["state"] == first["state"]
    one, two = s.ask("into", first["state"]), s.ask("into", first["state"])
    assert one == two and one["time_ms"] == 100


# equal to the study ----------------------------------------------------------------------------
def walked(m, row, command):
    result, trace, _ = run_study(m, row)
    single = [x for x in trace["signals"] if x["role"] != "process"]
    names, found = [x["name"] for x in single], None
    alone = result.get("instance_name")
    if alone:  # a run of one program names its signals like the variables
        names = [f"{alone}.{n}" for n in names]
    s = Session(m, row, watch=names)
    found = [[] for _ in names]
    while True:
        for keep, w in zip(found, s.now["watch"]):
            for change in w["changes"]:
                if keep and keep[-1][0] == change[0]:
                    keep.pop()
                if not keep or keep[-1][1] != change[1]:
                    keep.append(change)
        if s.now["status"] in ("finished", "fault"):
            return s, result, {n: c for n, c in zip(names, found)}, {n: x["changes"] for n, x in zip(names, single)}
        s(command)


@pytest.mark.parametrize("command", ["continue", "scan", "into"])
@pytest.mark.parametrize("number", range(len(EXAMPLE["studies"])))
def test_a_session_walked_to_its_end_gives_the_stored_values(number, command):
    row = {**EXAMPLE["studies"][number]}
    if command == "into":
        row["duration_ms"] = min(row["duration_ms"], 1200)
        row["events"] = [e for e in row["events"] if e["time_ms"] <= row["duration_ms"]]
    s, result, ours, stored = walked(EXAMPLE["model"], row, command)
    assert s.now["status"] == "finished" and s.now["scan"] == result["scans"]
    assert ours == stored


def starter_as_task():
    """The study of the motor starter as a study of its whole task."""
    row = {k: v for k, v in EXAMPLE["studies"][0].items() if k != "instance_id"}
    task = next(i["task_id"] for c in EXAMPLE["model"]["controllers"] for r in c["resources"] for i in r["program_instances"] if i["id"] == EXAMPLE["studies"][0]["instance_id"])
    return {**row, "kind": "controller", "task_id": task}


@pytest.mark.parametrize("row", [*EXAMPLE["studies"], starter_as_task()], ids=lambda r: f"{r['id']}-{r['kind']}")
def test_one_answer_has_the_points_of_the_study_as_they_are(row):
    # Nothing is shifted, joined or left out here: this is what the user sees.
    result, trace, _ = run_study(EXAMPLE["model"], row)
    single = {f"{result['instance_name']}.{x['name']}" if row["kind"] == "scan" else x["name"]: x["changes"] for x in trace["signals"] if x["role"] != "process"}
    now = Session(EXAMPLE["model"], row, watch=list(single))("continue").now
    assert now["status"] == "finished" and {w["name"]: w["changes"] for w in now["watch"]} == single and any(len(c) > 1 for c in single.values())


def test_the_times_of_inputs_outputs_and_values_between_programs():
    m, row = model([COUNT, TWICE], PAIR, TAGS), study(500, [event(200, "t-Go", True)])
    names = ["Go", "Count_1.Go", "N", "Count_1.N", "Twice_1.X", "D"]
    s = Session(m, row, watch=names)("continue")
    # Go is read in the scan at 200 ms; N is ready at its end. Twice comes after Count and has N in the same scan.
    got = {w["name"]: w["changes"] for w in s.now["watch"]}
    assert got["Go"] == got["Count_1.Go"] == [[0, False], [200, True]]
    assert got["N"] == got["Count_1.N"] == got["Twice_1.X"] == [[0, 0], [300, 1], [400, 2], [500, 3]] and got["D"] == [[0, 0], [300, 2], [400, 4], [500, 6]]
    # In the other order Twice has it one scan later.
    late = Session(model([COUNT, TWICE], PAIR, TAGS, order=["Twice", "Count"]), row, watch=["Twice_1.X"])("continue")
    assert late.now["watch"][0]["changes"] == [[0, 0], [400, 1], [500, 2]]


def test_the_motor_starter_moves_in_a_session_as_in_the_study():
    row = EXAMPLE["studies"][0]
    _, trace, _ = run_study(EXAMPLE["model"], row)
    s, closed = Session(EXAMPLE["model"], row), []
    while s.now["status"] != "finished":
        s("scan")
        closed.append(next(t["value"] for t in s.now["tags"] if t["role"] == "process" and t["name"].endswith("contactor closed")))
    changes, period = next(x["changes"] for x in trace["signals"] if x["name"].endswith("contactor_closed")), s.now["period_ms"]
    assert True in closed and closed == [[v for t, v in changes if t <= period * (k + 1)][-1] for k in range(len(closed))]


# breakpoints -----------------------------------------------------------------------------------
def test_a_breakpoint_stops_before_the_first_statement_of_its_line_in_every_turn():
    s = Session(NESTED, study(300, [event(0, "t-Run", True)]), breakpoints=[{"unit_id": "Main", "line": 4}])
    assert [s("continue").at for _ in range(3)] == [("statement", 0, "Main", 4, 3), ("statement", 0, "Main", 4, 3), ("statement", 1, "Main", 4, 3)]
    assert s.now["reason"] == "breakpoint" and s.now["breakpoints"] == [{"unit_id": "Main", "line": 4, "at": 4}]
    assert s("scan").at == ("statement", 1, "Main", 4, 3) and s("scan").at == ("boundary", 2)


def test_a_breakpoint_binds_to_the_next_line_with_a_statement_and_once_to_a_line_with_several():
    rows = [{"unit_id": "Main", "line": 5}, {"unit_id": "Main", "line": 7}, {"unit_id": "gone", "line": 1}, {"unit_id": "Main", "line": 2}]
    s = Session(NESTED, study(100), breakpoints=rows)
    assert [r["at"] for r in s.now["breakpoints"]] == [6, None, None, 2]
    assert s("continue").at[3:] == (2, 1) and s("continue").at[3:] == (6, 1) and s("continue").at[0] == "finished"
    # A step over a call stops at a breakpoint inside it.
    assert Session(NESTED, study(100), breakpoints=[{"unit_id": "Inner", "line": 1}])("over")("over").at[2:4] == ("Inner", 1)


# values ----------------------------------------------------------------------------------------
def test_the_values_beside_the_lines_and_in_the_open_calls():
    s = Session(NESTED, study(300, [event(0, "t-Run", True)]))("into")("into")("into")
    outer, inner = s.now["frames"]
    assert s.at[2:4] == ("Inner", 2) and inner["variables"] == [{"name": "Go", "section": "input", "type": "BOOL", "value": True}, {"name": "N", "section": "output", "type": "INT", "value": 0}]
    assert inner["beside"] == [{"line": 1, "name": None, "value": True}] and outer["beside"] == []
    s("out")
    assert s.now["frames"][0]["beside"] == [{"line": 1, "name": "Block", "value": {"N": 1}}]
    s("scan")
    assert [(b["line"], b["name"], b["value"]) for b in s.now["frames"][0]["beside"]] == [
        (1, "Block", {"N": 1}), (2, "Sum", 0), (2, "Out", 10), (3, "I", 2), (4, "Sum", 3), (6, None, True), (6, "Last", 3)]


def test_watched_names_lead_into_structures_arrays_and_blocks():
    types = [{"id": "P", "name": "Pair", "kind": "structure", "fields": [{"name": "Low", "type": "LINT", "initial": str(2**60)}, {"name": "On", "type": "BOOL"}]}]
    unit = program("Main", "Grid[2, 1] := 7; Delay(IN := TRUE, PT := T#250ms); Two[1](Go := Grid[2, 1] > 1);", Grid={"array": [{"low": 1, "high": 2}, {"low": 0, "high": 1}], "of": "INT"},
                   Set="Pair", Delay="TON", Two={"array": [{"low": 0, "high": 1}], "of": "Inner"})
    m = model([INNER, unit], {}, {}, data_types=types)
    names = ["Main_1.Grid[2,1]", "main_1 . set.LOW", "Main_1.Delay.ET", "Main_1.Delay.PT", "Main_1.Two[1].N", "Main_1.Set", "Main_1.Grid[3,1]", "Main_1.Grid[1]", "Main_1.No", "Main_1", "Nothing",
             "Main_1.Delay.X", "Main_1.Set.Low.X", "Main_1.Grid.X", "Main_1..", "", "Main_1.Set[1]"]
    s = Session(m, study(300), watch=names)("scan")("scan")
    values = [w.get("value", w.get("error")) for w in s.now["watch"]]
    assert values[:6] == [7, str(2**60), 100, 250, 2, {"LOW": str(2**60), "ON": False}] and all("error" in w for w in s.now["watch"][6:])
    assert s.now["watch"][2]["type"] == "TIME" and s.now["watch"][4]["type"] == "INT"
    # The large number survives the way through a browser, because a position is one text.
    assert s("scan").now["watch"][1]["value"] == str(2**60)


# faults and limits -----------------------------------------------------------------------------
def test_a_fault_shows_its_place_and_the_values_and_the_session_can_only_go_back():
    bad = program("Main", "N := N + 1;\nX := 10 / (3 - N);", Out_N="INT", Out_X="INT")
    s = Session(model([bad], {"Main/N": "N"}, {"N": "INT"}), study(500))("scan")("scan")
    before = s.now
    s("continue")
    assert s.at == ("fault", 2, "Main", 2, 9) and s.now["fault"]["code"] == "DIVIDE_BY_ZERO" and s.now["state"] is None
    assert s.now["frames"][0]["variables"][0]["value"] == 3 and s.tag("N") == 2  # nothing of the broken scan counts outside
    assert s.ask("into", before["state"])["place"]["span"][0] == 1


def test_an_endless_loop_ends_with_the_fault_of_the_study():
    s = Session(model([program("Main", "WHILE TRUE DO N := 1; END_WHILE;", N="INT")], {}, {}), study(100))("scan")
    assert s.now["status"] == "fault" and s.now["fault"]["code"] == "EXECUTION_LIMIT"


def test_a_long_way_is_walked_in_parts(monkeypatch):
    monkeypatch.setattr("qe_plc.debug.MOST_STATEMENTS", 10)
    s, parts = Session(model([COUNT, TWICE], PAIR, TAGS), study(5000, [event(0, "t-Go", True)])), 0
    while s("continue").now["status"] == "working":
        parts += 1
    assert parts >= 9 and s.now["status"] == "finished" and s.tag("N") == 50


# overrides -------------------------------------------------------------------------------------
def force(name, value, **more):
    return [{"target_id": name, "value": value, **more}]


def test_an_override_acts_from_the_next_scan_and_the_outside_comes_back_after_it():
    m, row = model([COUNT, TWICE], PAIR, TAGS), study(800, [event(300, "t-Go", True), event(500, "t-Go", False)])
    s = Session(m, row)("scan")("into")
    plain = s.now
    s("stay", forces=force("t-Go", True))
    assert s.now == {**plain, "reason": "stay", "forces": [{"target_id": "t-Go", "value": True, "acting": False}]}  # nothing changes inside the scan that has begun
    s("scan", forces=force("t-Go", True))
    assert (s.at, s.tag("Go"), s.tag("N")) == (("boundary", 2), False, 0)
    s("scan", forces=force("t-Go", True))
    assert (s.tag("Go"), s.tag("N"), next(t["forced"] for t in s.now["tags"] if t["name"] == "Go")) == (True, 1, True)
    s("scan", forces=force("t-Go", False))  # at 300 ms the study presses, the override holds it back
    assert (s.tag("Go"), s.tag("N")) == (False, 1)
    s("scan")  # released: the button outside is still pressed
    assert (s.tag("Go"), s.tag("N"), any(t["forced"] for t in s.now["tags"])) == (True, 2, False)
    s("scan")
    assert (s.tag("Go"), s.tag("N")) == (False, 2)


def test_an_answer_says_which_overrides_act():
    s = Session(model([COUNT, TWICE], PAIR, TAGS), study(900))
    acting = lambda: ([f["acting"] for f in s.now["forces"]], next(t.get("held") for t in s.now["tags"] if t["name"] == "N"))  # noqa: E731
    s("stay", forces=force("t-N", 7))
    assert acting() == ([False], None)
    s("into", forces=force("t-N", 7))
    assert acting() == ([True], 7)
    s("into", forces=force("t-N", 8))  # changed inside the scan: the old one still acts
    assert acting() == ([False], 7)
    s("into")  # released inside the scan
    assert acting() == ([], 7)
    s("scan", forces=force("t-N", 8))
    s("scan", forces=force("t-N", 8))
    assert acting() == ([True], 8)
    s("scan")
    assert acting() == ([], None)


def test_a_program_can_change_a_held_tag_inside_the_scan_but_not_outside():
    s = Session(model([COUNT, TWICE], PAIR, TAGS), study(500, [event(0, "t-Go", True)]))
    hold = force("t-N", 40)
    s("into", forces=hold)
    assert s.tag("N") == 40
    s("out", forces=hold)
    assert s.tag("N") == 1  # Count wrote its own number, Twice reads that
    s("scan", forces=hold)
    assert (s.tag("N"), s.tag("D")) == (40, 2)
    s("scan")
    assert (s.tag("N"), s.tag("D")) == (2, 4)  # the program writes it again


def test_the_relay_of_a_motor_starter_can_be_held_and_comes_back():
    m, row = EXAMPLE["model"], EXAMPLE["studies"][0]
    process = m["processes"][0]["id"]
    hold = force(process, True, port="overload_event")
    s = Session(m, {**row, "events": [e for e in row["events"] if "port" not in e]})
    s("scan", forces=hold)
    relay = {t["name"]: (t["value"], t["forced"]) for t in s.now["tags"] if t["target_id"] == process}
    assert relay[f"{process} overload event"] == (True, True) and relay[f"{process} overload tripped"] == (True, False)
    s("scan")
    assert {t["name"]: t["value"] for t in s.now["tags"]}[f"{process} overload event"] is False


def test_an_override_changes_no_other_value_by_itself():
    s = Session(EXAMPLE["model"], EXAMPLE["studies"][2])
    for _ in range(5):
        s("scan")
    row = next(t for t in s.now["tags"] if t["name"] == "HornAck")
    free, held = s.ask("scan", s.now["state"]), s.ask("scan", s.now["state"], forces=force(row["target_id"], True))
    assert [t["name"] for t, u in zip(free["tags"], held["tags"]) if t["value"] != u["value"]] == ["HornAck"]
    assert free["frames"][0] == held["frames"][0]


def test_open_inputs_are_held_by_program_and_variable_and_in_a_study_of_one_program_by_the_variable():
    m = model([COUNT, TWICE], {}, {})
    assert Session(m, study(300))("scan", forces=force("i-Count", True, port="Count/Go")).now["frames"][0]["variables"][1]["value"] == 1
    alone = {**study(300), "kind": "scan", "instance_id": "i-Count"}
    del alone["task_id"]
    assert Session(m, alone)("scan", forces=force("Count/Go", True)).now["frames"][0]["variables"][1]["value"] == 1


# wrong questions -------------------------------------------------------------------------------
@pytest.mark.parametrize("more,answer", [
    ({"command": "jump"}, ("SCHEMA_INVALID", "command")), ({"command": ["into"]}, ("SCHEMA_INVALID", "command")),
    ({"forces": force("gone", 1)}, ("FORCE_TARGET", "forces.0")), ({"forces": force("t-Go", 1)}, ("FORCE_VALUE", "forces.0")), ({"forces": force("t-N", 10**9)}, ("FORCE_VALUE", "forces.0")),
    ({"forces": force("t-N", 1.0e400)}, ("FORCE_VALUE", "forces.0")), ({"forces": force("t-N", None)}, ("FORCE_VALUE", "forces.0")), ({"forces": [3]}, ("SCHEMA_INVALID", "forces.0")),
    ({"forces": force("", 1)}, ("FORCE_TARGET", "forces.0")), ({"forces": {}}, ("SCHEMA_INVALID", "forces")), ({"forces": force("t-Go", True) * 101}, ("SCHEMA_INVALID", "forces")),
    ({"breakpoints": [{"unit_id": "Count", "line": 0}]}, ("SCHEMA_INVALID", "breakpoints.0")), ({"breakpoints": [{"unit_id": ["x"], "line": 1}]}, ("SCHEMA_INVALID", "breakpoints.0")),
    ({"breakpoints": "x"}, ("SCHEMA_INVALID", "breakpoints")), ({"watch": [1]}, ("SCHEMA_INVALID", "watch")), ({"watch": ["x"] * 51}, ("SCHEMA_INVALID", "watch")),
])
def test_a_wrong_question_is_refused_by_field(more, answer):
    m, row = model([COUNT, TWICE], PAIR, TAGS), study(300)
    assert problems(m, row, debug(m, row).value["state"], **more) == [answer]


def test_a_refused_override_is_named():
    m, row = model([COUNT, TWICE], PAIR, TAGS), study(300)
    assert debug(m, row, debug(m, row).value["state"], "into", forces=force("t-N", "x")).diagnostics[0].message == "The override of N does not fit INT"


def packed(state):
    return base64.b64encode(zlib.compress(json.dumps(state).encode())).decode()


def test_a_damaged_or_foreign_position_is_refused():
    m, row = model([COUNT, TWICE], PAIR, TAGS), study(500, [event(0, "t-Go", True)])
    s = Session(m, row)("scan", forces=force("t-N", 3))("into", forces=force("t-N", 3))
    state = json.loads(zlib.decompress(base64.b64decode(s.now["state"])))
    assert problems(m, row, s.now["state"][:-8]) == problems(m, row, None) == problems(m, row, "x") == problems(m, row, 5) == [("DEBUG_POSITION", "state")]
    other = model([COUNT, TWICE], PAIR, TAGS, period=50)
    assert problems(other, row, s.now["state"]) == [("DEBUG_POSITION", "state")]
    assert problems(m, {**row, "duration_ms": 100}, s.now["state"]) == [("DEBUG_POSITION", "state")]
    for change in ({"statements": 99}, {"statements": -1}, {"statements": True}, {"held": {"t-N": "x"}}, {"held": {"": 1}}, {"before": {"zz": 1}}, {"checkpoint": None}, {"debug_version": 2}):
        assert problems(m, row, packed({**state, **change})) == [("DEBUG_POSITION", "state")], change
    rnd = random.Random(5)

    def spoil(node):
        while isinstance(node, (dict, list)) and node:
            key = rnd.choice(list(node)) if isinstance(node, dict) else rnd.randrange(len(node))
            if not isinstance(node[key], (dict, list)) or rnd.random() < 0.3:
                node[key] = rnd.choice([None, True, -1, 2**70, 1.5, "x", [], {}, float("nan")])
                return
            node = node[key]
    for _ in range(400):
        wrong = copy.deepcopy(state)
        spoil(wrong)
        json.dumps((debug(m, row, packed(wrong), rnd.choice(["into", "stay", "continue"])).value or {}), allow_nan=False)


def test_a_study_that_cannot_run_cannot_be_debugged():
    m = model([program("Main", "X := ;", X="INT")], {}, {})
    assert [d.code for d in debug(m, study(100)).diagnostics] == ["SYNTAX"]
    assert debug(m, {"id": 3}).value is None


def test_a_study_of_all_tasks_is_not_walked_through():
    row = {k: v for k, v in study(100).items() if k != "task_id"} | {"kind": "resource", "resource_id": "r1", "costs": []}
    assert [(d.code, d.element_ref["field"]) for d in debug(model([COUNT, TWICE], PAIR, TAGS), row).diagnostics] == [("NEEDS_RUNTIME", "kind")]


def test_what_the_editor_offers_belongs_to_the_language():
    new, old = symbols("quantic-st-1.0", "1.0.0"), symbols("quantic-st-0.1", "0.1.0")
    assert "FOR" in new["words"] and "FOR" not in old["words"] and "VAR" not in new["words"]
    assert new["blocks"]["TON"] == {"inputs": {"IN": "BOOL", "PT": "TIME"}, "outputs": {"Q": "BOOL", "ET": "TIME"}} and new["functions"]["LIMIT"] == ["MN", "IN", "MX"]
    assert "INT_TO_REAL" in new["conversions"] and not old["conversions"] and not old["functions"]
