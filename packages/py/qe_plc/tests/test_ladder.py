"""Ladder programs (WP-5.16). Truth tables and times are worked by hand; random rungs are compared with an evaluation of its own."""
import copy
import itertools
import json
import random

import pytest
from qe_plc import run as R
from qe_plc.ir import Machine
from qe_plc.st.project import build_project
from test_controller_runtime import event, model, program, signals, study

COUNT = itertools.count(1)


def new():
    return f"x{next(COUNT)}"


def no(operand):  # an open contact: NO, normally open
    return {"id": new(), "contact": "open", "operand": operand}


def nc(operand):  # a closed contact: NC, normally closed
    return {"id": new(), "contact": "closed", "operand": operand}


def compare(left, op, right):
    return {"id": new(), "compare": op, "left": left, "right": right}


def block(name, power_in, power_out, **arguments):
    return {"id": new(), "block": name, "power_in": power_in, "power_out": power_out, "arguments": arguments}


def series(*parts):
    return {"series": list(parts)}


def parallel(*parts):
    return {"parallel": list(parts)}


def coil(operand, kind="normal"):
    return {"id": new(), "coil": kind, "operand": operand}


def calculate(target, value):
    return {"id": new(), "calculate": target, "value": value}


def rung(condition, *outputs):
    return {"id": new(), "condition": condition, "outputs": list(outputs)}


def ladder(name, rungs, **ports):
    return {**program(name, "", **ports), "body": {"language": "ld", "rungs": list(rungs)}}


def project(*units, **more):
    return {**model(list(units), {}, {}, **more), "schema_version": "1.1.0"}


def machine(*units, period=10):
    built = build_project(project(*units), f"i-{units[-1]['name']}")
    assert built.value, [d.message for d in built.diagnostics]
    return Machine(built.value, period)


def table(rungs, names, out="Y", **ports):
    """The output for every combination of the inputs, the first name changing slowest: '0001' is an AND of two."""
    unit = ladder("P", rungs, **{f"In_{n}": "BOOL" for n in names}, **{f"Out_{out}": "BOOL"}, **ports)
    return "".join(str(int(machine(unit).scan(dict(zip(names, row)))["outputs"][out])) for row in itertools.product((False, True), repeat=len(names)))


def problems(*units):
    return [(d.code, d.severity, d.element_ref["element_type"], d.element_ref["element_id"]) for d in R.check_model(project(*units))]


# truth tables ----------------------------------------------------------------------------------
@pytest.mark.parametrize("condition,names,expected", [
    (no("A"), "A", "01"),
    (nc("A"), "A", "10"),
    (series(), "A", "11"),
    (series(no("A"), no("B")), "AB", "0001"),
    (series(no("A"), nc("B")), "AB", "0010"),
    (parallel(no("A"), no("B")), "AB", "0111"),
    (parallel(nc("A"), nc("B")), "AB", "1110"),
    (parallel(series(no("A"), nc("B")), series(nc("A"), no("B"))), "AB", "0110"),  # one of two
    (series(parallel(no("A"), no("B")), no("C")), "ABC", "00010101"),
    (parallel(series(no("A"), no("B")), no("C")), "ABC", "01010111"),
    (series(no("A"), parallel(no("B"), no("C"))), "ABC", "00000111"),
    (series(parallel(no("A"), no("B")), parallel(no("C"), nc("A"))), "ABC", "00110101"),  # (A or B) and (C or not A)
    (series(no("A"), parallel(no("B"), series(nc("C"), parallel(no("D"), nc("B"))))), "ABCD", "0000000011001111"),  # A and (B or (not C and (D or not B)))
    (parallel(no("A"), series()), "A", "11"),  # a branch without anything in it is a wire
    (series(no("A"), parallel(series(), no("B"))), "AB", "0011"),
    (no("A AND (B OR NOT C)"), "ABC", "00001011"),  # an operand may be an expression
])
def test_truth_tables(condition, names, expected):
    assert table([rung(condition, coil("Y"))], names) == expected


@pytest.mark.parametrize("op,expected", [("=", "010"), ("<>", "101"), ("<", "100"), ("<=", "110"), (">", "001"), (">=", "011")])
def test_comparisons(op, expected):
    m = machine(ladder("P", [rung(compare("N", op, "2 + 3"), coil("Y"))], In_N="INT", Out_Y="BOOL"))
    assert "".join(str(int(m.scan({"N": n})["outputs"]["Y"])) for n in (4, 5, 6)) == expected


def test_the_four_coils_and_a_calculation():
    m = machine(ladder("P", [rung(no("A"), coil("N"), coil("Inv", "negated"), coil("S", "set"), coil("R", "reset"), calculate("C", "C + 10"))],
                       In_A="BOOL", Out_N="BOOL", Out_Inv="BOOL", Out_S="BOOL", Out_R="BOOL", Out_C="INT"))
    m.frame.values["R"] = True
    rows = [list(m.scan({"A": a})["outputs"].values()) for a in (False, True, True, False)]
    assert rows == [[False, True, False, True, 0], [True, False, True, False, 10], [True, False, True, False, 20], [False, True, True, False, 20]]


# order -----------------------------------------------------------------------------------------
def test_seal_in_and_stop():
    m = machine(ladder("P", [rung(series(parallel(no("Start"), no("Run")), nc("Stop")), coil("Run"))], In_Start="BOOL", In_Stop="BOOL", Out_Run="BOOL"))
    presses = [(0, 0), (1, 0), (0, 0), (0, 1), (0, 0), (1, 1), (0, 0)]
    assert [m.scan({"Start": bool(a), "Stop": bool(b)})["outputs"]["Run"] for a, b in presses] == [False, True, True, False, False, False, False]


def test_a_later_rung_is_seen_one_scan_later_and_an_earlier_one_at_once():
    down = [rung(no("A"), coil("M")), rung(no("M"), coil("Y"))]
    up = [rung(no("M"), coil("Y")), rung(no("A"), coil("M"))]
    for rungs, expected in ((down, [0, 1, 1, 0]), (up, [0, 0, 1, 1])):
        m = machine(ladder("P", rungs, In_A="BOOL", Out_Y="BOOL", M="BOOL"))
        assert [int(m.scan({"A": bool(a)})["outputs"]["Y"]) for a in (0, 1, 1, 0)] == expected


def test_outputs_run_in_order_with_the_power_of_the_condition():
    # The first coil changes A itself. The second still gets the power that the condition had.
    m = machine(ladder("P", [rung(nc("A"), coil("A"), coil("B"), calculate("N", "N + SEL(A, 1, 100)"))], Out_A="BOOL", Out_B="BOOL", Out_N="INT"))
    assert [list(m.scan({})["outputs"].values()) for _ in range(3)] == [[True, True, 100], [False, False, 100], [True, True, 200]]


def test_branches_run_from_top_to_bottom():
    # The timer is called in the lower branch. The upper one reads what the scan before left, the contact behind reads the new value.
    flip = block("Edge", "CLK", "Q")
    m = machine(ladder("P", [rung(series(parallel(series(no("Edge.Q"), no("Yes")), flip)), coil("Y")), rung(no("Edge.Q"), coil("Z"))],
                       In_A="BOOL", Out_Y="BOOL", Out_Z="BOOL", Yes="BOOL", Edge="R_TRIG"))
    m.frame.values["YES"] = True
    assert [list(m.scan({})["outputs"].values()) for _ in range(3)] == [[True, True], [True, False], [False, False]]


# blocks ----------------------------------------------------------------------------------------
def test_an_edge_a_counter_and_a_timer():
    edge = ladder("P", [rung(series(no("A"), block("E", "CLK", "Q")), calculate("N", "N + 1"))], In_A="BOOL", Out_N="INT", E="R_TRIG")
    m = machine(edge)
    assert [m.scan({"A": bool(a)})["outputs"]["N"] for a in (0, 1, 1, 0, 1)] == [0, 1, 1, 1, 2]
    counter = ladder("P", [rung(series(no("A"), block("C", "CU", "Q", PV="2", R="Clear", CV="Now")), coil("Full"))],
                     In_A="BOOL", In_Clear="BOOL", Out_Full="BOOL", Out_Now="INT", C="CTU")
    m = machine(counter)
    assert [list(m.scan({"A": bool(a), "Clear": bool(r)})["outputs"].values()) for a, r in ((1, 0), (0, 0), (1, 0), (0, 0), (0, 1))] == [
        [False, 1], [False, 1], [True, 2], [True, 2], [False, 0]]
    # Period 10 ms, preset 20 ms: on at the scan at 10 ms, so the time has passed at 30 ms. Off at 50 ms.
    timer = ladder("P", [rung(series(no("A"), block("T", "IN", "Q", PT="T#20ms", ET="Passed")), coil("Y"))], In_A="BOOL", Out_Y="BOOL", Out_Passed="TIME", T="TON")
    m = machine(timer)
    assert [list(m.scan({"A": bool(a)})["outputs"].values()) for a in (0, 1, 1, 1, 1, 0)] == [
        [False, 0], [False, 0], [False, 10], [True, 20], [True, 20], [False, 0]]


def test_a_block_is_called_without_power_too():
    off = ladder("P", [rung(series(no("A"), block("T", "IN", "Q", PT="T#20ms")), coil("Y"))], In_A="BOOL", Out_Y="BOOL", T="TOF")
    m = machine(off)
    assert [m.scan({"A": bool(a)})["outputs"]["Y"] for a in (1, 0, 0, 0)] == [True, True, True, False]


def test_two_blocks_in_parallel_branches_and_one_behind_them():
    rungs = [rung(series(no("A"), parallel(block("T1", "IN", "Q", PT="T#10ms"), block("T2", "IN", "Q", PT="T#30ms")), nc("T2.Q"), block("E", "CLK", "Q")), calculate("N", "N + 1")),
             rung(no("T2.Q"), coil("Late"))]
    m = machine(ladder("P", rungs, In_A="BOOL", Out_N="INT", Out_Late="BOOL", T1="TON", T2="TON", E="R_TRIG"))
    # T1 is on from the second scan, T2 from the fourth. Between them the contact passes: one edge.
    assert [list(m.scan({"A": True})["outputs"].values()) for _ in range(6)] == [[0, False], [1, False], [1, False], [1, True], [1, True], [1, True]]


def test_own_blocks_and_functions_in_both_languages():
    tick = {**ladder("Tick", [rung(series(no("Go"), block("E", "CLK", "Q")), calculate("N", "N + 1"), coil("Out"))], In_Go="BOOL", Out_Out="BOOL", Out_N="INT", E="R_TRIG"), "kind": "function_block"}
    both = {**ladder("Both", [rung(series(no("A"), no("B")), coil("Both"))], In_A="BOOL", In_B="BOOL"), "kind": "function", "return_type": "BOOL"}
    rungs = [rung(series(no("Both(A, B)"), block("T", "Go", "Out", N="N")), coil("Y"))]
    m = machine(tick, both, ladder("P", rungs, In_A="BOOL", In_B="BOOL", Out_Y="BOOL", Out_N="INT", T="Tick"))
    assert [list(m.scan({"A": bool(a), "B": bool(b)})["outputs"].values()) for a, b in ((1, 0), (1, 1), (1, 1), (0, 1), (1, 1))] == [
        [False, 0], [True, 1], [False, 1], [False, 1], [True, 2]]
    text = program("P", "T(Go := Both(A, B), Out => Y, N => N);", In_A="BOOL", In_B="BOOL", Out_Y="BOOL", Out_N="INT", T="Tick")
    assert machine(tick, both, text).scan({"A": True, "B": True})["outputs"] == {"Y": True, "N": 1}


# random rungs against an evaluation that shares nothing with the compiler -----------------------
class Direct:
    """Walks through the rungs themselves, scan by scan, with a dictionary of values."""

    def __init__(self, rungs):
        self.rungs, self.values, self.clock, self.blocks = rungs, dict.fromkeys(["A", "B", "C", "D", "M1", "M2", "M3"], False) | {"N": 0}, 0, {}

    def power(self, node, arriving):
        if "series" in node:
            for part in node["series"]:
                arriving = self.power(part, arriving)
            return arriving
        if "parallel" in node:
            return any([self.power(part, arriving) for part in node["parallel"]])
        if "contact" in node:
            return arriving and self.values[node["operand"]] == (node["contact"] == "open")
        if "compare" in node:
            n, limit = self.values["N"], int(node["right"])
            return arriving and {"=": n == limit, "<>": n != limit, "<": n < limit, "<=": n <= limit, ">": n > limit, ">=": n >= limit}[node["compare"]]
        name = node["block"]
        if name[0] == "E":
            last, self.blocks[name] = self.blocks.get(name, False), arriving
            return arriving and not last
        since = self.blocks[name] = None if not arriving else self.blocks.get(name) if self.blocks.get(name) is not None else self.clock
        return since is not None and self.clock - since >= 20

    def scan(self, inputs):
        self.values |= inputs
        for row in self.rungs:
            power = self.power(row["condition"], True)
            for out in row["outputs"]:
                if "calculate" in out:
                    self.values["N"] = (self.values["N"] + 1) % 7 if power else self.values["N"]
                elif out["coil"] in ("normal", "negated"):
                    self.values[out["operand"]] = power == (out["coil"] == "normal")
                elif power:
                    self.values[out["operand"]] = out["coil"] == "set"
        self.clock += 10
        return {k: self.values[k] for k in ("M1", "M2", "M3", "N")}


def some_node(rng, depth, blocks):
    kind = rng.random()
    if depth and kind < 0.35:
        return series(*(some_node(rng, depth - 1, blocks) for _ in range(rng.randint(0, 4))))
    if depth and kind < 0.6:
        return parallel(*(some_node(rng, depth - 1, blocks) for _ in range(rng.randint(2, 3))))
    if kind < 0.68 and blocks:
        name = blocks.pop()
        return block(name, "CLK", "Q") if name[0] == "E" else block(name, "IN", "Q", PT="T#20ms")
    if kind < 0.78:
        return compare("N", rng.choice(["=", "<>", "<", "<=", ">", ">="]), str(rng.randint(0, 6)))
    return rng.choice([no, nc])(rng.choice(["A", "B", "C", "D", "M1", "M2", "M3"]))


def test_random_programs_do_what_their_rungs_say():
    rng, lit = random.Random(516), 0
    for _ in range(300):
        blocks = ["E1", "T1", "E2", "T2"]
        rungs = [rung(some_node(rng, 4, blocks), *(calculate("N", "(N + 1) MOD 7") if rng.random() < 0.3 else coil(rng.choice(["M1", "M2", "M3"]), rng.choice(["normal", "negated", "set", "reset"]))
                                                   for _ in range(rng.randint(1, 3)))) for _ in range(rng.randint(1, 5))]
        unit = ladder("P", rungs, In_A="BOOL", In_B="BOOL", In_C="BOOL", In_D="BOOL", Out_M1="BOOL", Out_M2="BOOL", Out_M3="BOOL", Out_N="INT",
                      E1="R_TRIG", E2="R_TRIG", T1="TON", T2="TON")
        m, own = machine(unit), Direct(rungs)
        for _ in range(12):
            inputs = {k: rng.random() < 0.6 for k in "ABCD"}
            expected = own.scan(inputs)
            assert m.scan(inputs)["outputs"] == expected, json.dumps(rungs)
            lit += sum(expected[k] for k in ("M1", "M2", "M3"))
    assert lit > 3000  # the rungs are not all dark


# ladder and Structured Text --------------------------------------------------------------------
STARTER = dict(In_Start="BOOL", In_Stop="BOOL", In_Feedback="BOOL", In_OverloadOk="BOOL", Out_Coil="BOOL", Out_Fault="BOOL", Watch="TON")
TANK = dict(In_Level="REAL", In_Hand="BOOL", Out_Pump="BOOL", Out_Starts="INT", Edge="R_TRIG")
SEQUENCE = dict(In_Go="BOOL", Out_One="BOOL", Out_Two="BOOL", Out_Three="BOOL", T1="TON", T2="TON", T3="TOF")
PAIRS = {
    "starter": (STARTER, """Coil := (Start OR Coil) AND NOT Stop AND OverloadOk AND NOT Fault;
                            Watch(IN := Coil AND NOT Feedback, PT := T#200ms);
                            IF Watch.Q THEN Fault := TRUE; END_IF;
                            IF Stop THEN Fault := FALSE; END_IF;""",
                lambda: [rung(series(parallel(no("Start"), no("Coil")), nc("Stop"), no("OverloadOk"), nc("Fault")), coil("Coil")),
                         rung(series(no("Coil"), nc("Feedback"), block("Watch", "IN", "Q", PT="T#200ms")), coil("Fault", "set")),
                         rung(no("Stop"), coil("Fault", "reset"))],
                [(0, "OverloadOk", True), (300, "Start", True), (400, "Start", False), (450, "Feedback", True), (900, "Stop", True), (1000, "Stop", False), (1010, "Feedback", False),
                 (1300, "Start", True), (1400, "Start", False), (2000, "Stop", True), (2200, "Stop", False), (2300, "Start", True), (2350, "Feedback", True), (2600, "OverloadOk", False)]),
    "tank": (TANK, """IF Level > 2.5 OR Hand THEN Pump := TRUE; END_IF;
                      IF Level < 1.0 AND NOT Hand THEN Pump := FALSE; END_IF;
                      Edge(CLK := Pump);
                      IF Edge.Q THEN Starts := Starts + 1; END_IF;""",
             lambda: [rung(parallel(compare("Level", ">", "2.5"), no("Hand")), coil("Pump", "set")),
                      rung(series(compare("Level", "<", "1.0"), nc("Hand")), coil("Pump", "reset")),
                      rung(series(no("Pump"), block("Edge", "CLK", "Q")), calculate("Starts", "Starts + 1"))],
             [(0, "Level", 1.5), (300, "Level", 2.75), (700, "Level", 1.25), (1100, "Level", 0.5), (1500, "Hand", True), (1900, "Hand", False), (2300, "Level", 3.0)]),
    "sequence": (SEQUENCE, """T1(IN := Go, PT := T#300ms); One := T1.Q;
                              T2(IN := One, PT := T#500ms); Two := T2.Q;
                              T3(IN := Go AND Two, PT := T#400ms); Three := T3.Q;""",
                 lambda: [rung(series(no("Go"), block("T1", "IN", "Q", PT="T#300ms")), coil("One")),
                          rung(series(no("One"), block("T2", "IN", "Q", PT="T#500ms")), coil("Two")),
                          rung(series(no("Go"), no("Two"), block("T3", "IN", "Q", PT="T#400ms")), coil("Three"))],
                 [(200, "Go", True), (1500, "Go", False), (2100, "Go", True), (2300, "Go", False)]),
}


@pytest.mark.parametrize("name", PAIRS)
def test_the_same_program_in_both_languages_gives_the_same_signals(name):
    ports, text, rungs, events = PAIRS[name]
    tags = {k.split("_", 1)[1]: v for k, v in ports.items() if k[:3] in ("In_", "Out")}
    found = []
    for unit in (program("P", text, **ports), ladder("P", rungs(), **ports)):
        m = {**model([unit], {f"P/{t}": t for t in tags}, tags), "schema_version": "1.1.0"}
        result, trace, remarks = R.run_study(m, study(3000, [event(t, "t-" + tag, v) for t, tag, v in events]))
        assert result["status"] == "complete" and remarks == []
        found.append(signals(trace))
    assert found[0] == found[1]
    outputs = [k.split("_", 1)[1] for k in ports if k[:4] == "Out_"]
    assert all(len(found[0][k]) > 2 for k in outputs)  # every output changed


# messages --------------------------------------------------------------------------------------
BAD = [
    (lambda: rung(no("?"), coil("Y")), 0, "INCOMPLETE"),
    (lambda: rung(no("Nobody"), coil("Y")), 0, "UNKNOWN_NAME"),
    (lambda: rung(no("N"), coil("Y")), 0, "TYPE_MISMATCH"),
    (lambda: rung(series(no("A"), no("N")), coil("Y")), 1, "TYPE_MISMATCH"),
    (lambda: rung(no("5"), coil("Y")), 0, "TYPE_MISMATCH"),
    (lambda: rung(no("A AND"), coil("Y")), 0, "SYNTAX"),
    (lambda: rung(no("A B"), coil("Y")), 0, "SYNTAX"),
    (lambda: rung(no("A; Y := TRUE"), coil("Y")), 0, "SYNTAX"),
    (lambda: rung(no("'open"), coil("Y")), 0, None),
    (lambda: rung(compare("N", ">", "TRUE"), coil("Y")), 0, "TYPE_MISMATCH"),
    (lambda: rung(no("A"), coil("A")), 1, "READ_ONLY"),
    (lambda: rung(no("A"), coil("N")), 1, "TYPE_MISMATCH"),
    (lambda: rung(no("A"), coil("N", "set")), 1, "TYPE_MISMATCH"),
    (lambda: rung(no("A"), coil("N", "negated")), 1, "TYPE_MISMATCH"),
    (lambda: rung(no("A"), coil("A OR Y")), 1, "SYNTAX"),
    (lambda: rung(no("A"), coil("TRUE")), 1, "SYNTAX"),
    (lambda: rung(no("A"), coil("Y"), calculate("N", "1.5")), 2, "TYPE_MISMATCH"),
    (lambda: rung(no("A"), calculate("N", "?")), 1, "INCOMPLETE"),
    (lambda: rung(series(no("A"), block("Nobody", "IN", "Q")), coil("Y")), 1, "UNKNOWN_NAME"),
    (lambda: rung(series(no("A"), block("A", "IN", "Q")), coil("Y")), 1, "TYPE_MISMATCH"),
    (lambda: rung(series(no("A"), block("T", "ON", "Q", PT="T#1s")), coil("Y")), 1, "UNKNOWN_NAME"),
    (lambda: rung(series(no("A"), block("T", "PT", "Q")), coil("Y")), 1, "TYPE_MISMATCH"),
    (lambda: rung(series(no("A"), block("T", "IN", "ET", PT="T#1s")), coil("Y")), 1, "TYPE_MISMATCH"),
    (lambda: rung(series(no("A"), block("T", "IN", "IN", PT="T#1s")), coil("Y")), 1, None),
    (lambda: rung(series(no("A"), block("T", "IN", "Q", IN="A")), coil("Y")), 1, "DUPLICATE_NAME"),
    (lambda: rung(series(no("A"), block("T", "IN", "Q", PT="5")), coil("Y")), 1, "TYPE_MISMATCH"),
    (lambda: rung(series(no("A"), block("T", "IN", "Q", PT="?")), coil("Y")), 1, "INCOMPLETE"),
    (lambda: rung(series(no("A"), block("T", "IN", "Q", SPEED="1")), coil("Y")), 1, "UNKNOWN_NAME"),
]


@pytest.mark.parametrize("make,number,code", BAD, ids=range(len(BAD)))
def test_what_is_wrong_is_named_with_its_element(make, number, code):
    bad = make()
    parts = [*(bad["condition"].get("series") or [bad["condition"]]), *bad["outputs"]]
    unit = ladder("P", [rung(no("A"), coil("Z")), bad], In_A="BOOL", Out_Y="BOOL", Out_Z="BOOL", N="INT", T="TON")
    (found, severity, kind, identifier), *_ = problems(unit)
    assert (kind, identifier, severity) == ("elements", parts[number]["id"], "error") and code in (None, found)


def test_every_empty_place_is_named_at_once():
    rungs = [rung(series(no("?"), nc(" ? ")), coil("?")), rung(series(compare("?", "=", "?"), block("?", "IN", "Q", PT="?")), calculate("?", "?"))]
    found = problems(ladder("P", rungs, Out_Y="BOOL"))
    assert len(found) == 9 and {c for c, *_ in found} == {"INCOMPLETE"} and len({i for *_, i in found}) == 6


def test_a_fault_while_running_names_the_element():
    bad = compare("10 / N", ">", "1")
    unit = ladder("P", [rung(no("A"), coil("Y")), rung(series(no("A"), bad), coil("Z"))], In_A="BOOL", Out_Y="BOOL", Out_Z="BOOL", N="INT")
    result, _, found = R.run_study(project(unit), study(100))
    assert result["status"] != "complete"
    fault = next(d for d in found if d.severity == "error")
    assert fault.element_ref["element_id"] == bad["id"] and "rung 2, element 2" in fault.message


def test_a_block_that_no_rung_calls_is_named_at_its_declaration():
    assert problems(ladder("P", [rung(no("A"), coil("Y"))], In_A="BOOL", Out_Y="BOOL", T="TON")) == [("BLOCK_NOT_CALLED", "warning", "variables", "P/T")]


# duplicate outputs -----------------------------------------------------------------------------
def test_a_coil_that_is_written_twice_is_named_and_the_last_one_wins():
    last = coil("  y ")
    unit = ladder("P", [rung(no("A"), coil("Y")), rung(no("B"), last)], In_A="BOOL", In_B="BOOL", Out_Y="BOOL")
    assert problems(unit) == [("DUPLICATE_OUTPUT", "warning", "elements", last["id"])]
    assert "rung 1 element 2" in R.check_model(project(unit))[0].message
    assert table([rung(no("A"), coil("Y")), rung(no("B"), coil("Y"))], "AB") == "0101"


@pytest.mark.parametrize("first,second,named", [
    (lambda: coil("Y", "set"), lambda: coil("Y", "reset"), False), (lambda: coil("Y", "set"), lambda: coil("Y", "set"), False),
    (lambda: coil("Y"), lambda: coil("Y", "set"), True), (lambda: coil("Y", "reset"), lambda: coil("Y", "negated"), True),
    (lambda: coil("Y"), lambda: calculate("Y", "A"), True), (lambda: coil("Y"), lambda: coil("Z"), False),
    (lambda: coil("L[1]"), lambda: coil("L[2]"), False), (lambda: coil("L[1]"), lambda: coil("l[ 1 ]"), True),
])
def test_which_pairs_are_duplicates(first, second, named):
    lamps = {"array": [{"low": 1, "high": 2}], "of": "BOOL"}
    unit = ladder("P", [rung(no("A"), first()), rung(no("B"), second())], In_A="BOOL", In_B="BOOL", Out_Y="BOOL", Out_Z="BOOL", L=lamps)
    assert [c for c, *_ in problems(unit)] == (["DUPLICATE_OUTPUT"] if named else [])


# sizes and damage ------------------------------------------------------------------------------
def test_the_largest_rungs_and_programs_build_and_run():
    wide = rung(parallel(*(series(no("A"), nc("B")) for _ in range(99))), coil("Y"))
    deep = no("A")
    for k in range(16):
        deep = series(deep, nc("B")) if k % 2 else parallel(deep, no("B"))
    both = [rung(series(parallel(*(no("A") for _ in range(95))), parallel(*(no("A") for _ in range(95)))), coil("Y"), coil("Z"))]
    for rungs in ([wide], [rung(deep, coil("Y"))], both, [rung(series(no("A"), nc("B")), coil("Y")) for _ in range(2000)]):
        unit = ladder("P", rungs, In_A="BOOL", In_B="BOOL", Out_Y="BOOL", Out_Z="BOOL")
        assert machine(unit).scan({"A": True, "B": False})["outputs"]["Y"] is True


def test_damaged_rungs_never_raise():
    rng = random.Random(5)
    unit = ladder("P", [rung(series(parallel(no("A"), series(nc("B"), block("T", "IN", "Q", PT="T#1s"))), compare("N", ">", "1")), coil("Y"), calculate("N", "N + 1"))],
                  In_A="BOOL", In_B="BOOL", Out_Y="BOOL", N="INT", T="TON")

    def walk(node, path=()):
        for key in list(node) if isinstance(node, dict) else range(len(node)):
            yield (*path, key)
            if isinstance(node[key], (dict, list)):
                yield from walk(node[key], (*path, key))
    paths = list(walk(unit["body"]))
    for path in paths:
        for value in (None, "", "?", "((", "é", "N", "T", "A" * 1000, "NOT " * 200, 3, [], {}, rng.choice(["(* open", "T#", "1..2", "a.b.c[1](2)"])):
            row = copy.deepcopy(unit)
            node = row["body"]
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = value
            for item in R.check_model(project(row)):
                assert item.code and item.element_ref["element_id"] is not None


def test_a_program_that_runs_nowhere_yet_is_checked_too():
    for unit, kind in ((ladder("P", [rung(no("?"), coil("Y"))], Out_Y="BOOL"), "elements"), (program("P", "Y := Nobody;", Out_Y="BOOL"), "program_units")):
        m = {**project(unit), "controllers": []}
        assert [d.element_ref["element_type"] for d in R.check_model(m)] == [kind]
    assert R.check_model({**project(ladder("P", [rung(no("A"), coil("Y"))], In_A="BOOL", Out_Y="BOOL")), "controllers": []}) == []
    assert R.check_model({**project(), "controllers": []}) == []
