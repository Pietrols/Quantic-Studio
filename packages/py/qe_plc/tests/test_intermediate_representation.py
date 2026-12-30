"""The IR runs a program exactly as the first engine does, and refuses everything it does not know (WP-5.02)."""
import copy
import json
import random

import pytest
from qe_plc import InputEvent, PlcError, run_program
from qe_plc.ir import IrError, Machine, build_subset, digest, load_ir, run_ir
from qe_plc.st import build

STARTER = """PROGRAM Main
VAR_INPUT Start, Stop : BOOL; END_VAR
VAR_OUTPUT Run : BOOL; Speed : REAL; END_VAR
VAR Delay : TON; Count : CTU; N : INT := 3; Limit : TIME := T#1s; END_VAR
IF Stop THEN Run := FALSE; ELSIF Start OR Run THEN Run := TRUE; ELSE N := N - 1; END_IF;
Delay(IN := Run, PT := Limit);
Count(CU := Delay.Q);
Speed := N * 0.1 + 2 ** 0.5;
END_PROGRAM"""


def plain(result):
    """A result without the node names, which the first engine does not have, and without message wording."""
    result = copy.deepcopy(result)
    for scan in result["scans"]:
        for step in scan["steps"]:
            step.pop("node", None)
    result["diagnostics"] = [(d["code"], d["element_ref"]) for d in result["diagnostics"]]
    return json.dumps(result)


def both(source, **run):
    old = run_program(source, **run)
    try:
        return plain(old), plain(run_ir(build_subset(source), **run))
    except PlcError as error:
        d = error.diagnostic().to_dict()
        return plain(old), plain({**old, "status": "failed", "scans": [], "diagnostics": [d]})


class Author:
    """Writes random programs of the subset. Wrong ones are welcome: both engines must refuse them alike."""

    def __init__(self, seed):
        self.r = random.Random(seed)

    def term(self, kind, depth):
        r = self.r
        if r.random() < 0.01:  # now and then a value at the edge of its type
            return {"BOOL": "TRUE", "INT": r.choice(["32767", "-32768"]), "REAL": "3.0e38", "TIME": "T#24d"}[kind]
        if depth <= 0 or r.random() < 0.25:
            return r.choice({"BOOL": ["B1", "B2", "I1", "I2", "TRUE", "FALSE", "T1.Q", "C1.Q", "U1.QU"],
                             "INT": ["N1", "N2", str(r.choice([1, 2, 3, 7, 18])), "C1.CV", "U1.CV", "(-3)"],
                             "REAL": ["R1", "R2", "0.1", "1.5e3", "2.5"],
                             "TIME": ["D1", "T#50ms", "T#1.5s", "T1.ET"]}[kind])
        a = lambda k: self.term(k, depth - 1)  # noqa: E731
        if r.random() < 0.004:  # a wrong type now and then
            kind = r.choice(["BOOL", "INT", "REAL", "TIME"])
        if kind == "BOOL":
            other = r.choice(["INT", "REAL", "TIME"])
            return r.choice([f"({a('BOOL')} {r.choice(['AND', 'OR', 'XOR', '&', '=', '<>'])} {a('BOOL')})", f"NOT {a('BOOL')}",
                             f"({a(other)} {r.choice(['<', '>', '<=', '>=', '=', '<>'])} {a(other)})",
                             f"({a('INT')} {r.choice(['<', '>='])} {a('REAL')})"])
        if kind == "INT":
            return r.choice([f"({a('INT')} {r.choice(['+', '-', '*', '+', '-', '/', 'MOD'])} {a('INT')})", f"(-({a('INT')}))"])
        if kind == "TIME":
            return r.choice([f"({a('TIME')} {r.choice('+-')} {a('TIME')})", f"(-({a('TIME')}))"])
        return r.choice([f"({a('REAL')} {r.choice(['+', '-', '*', '/', '**'])} {a('REAL')})", f"({a('INT')} {r.choice(['+', '*', '/', '**'])} {a('REAL')})",
                         f"({a('INT')} ** {a('INT')})", f"(-({a('REAL')}))"])

    def statement(self, depth):
        r = self.r
        pick = r.random()
        if pick < 0.5:
            name, kind = r.choice([("B1", "BOOL"), ("B2", "BOOL"), ("N1", "INT"), ("N2", "INT"), ("R1", "REAL"), ("R2", r.choice(["REAL", "INT"])), ("D1", "TIME")])
            return f"{name} := {self.term(kind, 3)};"
        if pick < 0.75 and depth:
            inner = " ".join(self.statement(depth - 1) for _ in range(r.randint(1, 3)))
            other = f" ELSIF {self.term('BOOL', 1)} THEN {self.statement(depth - 1)} ELSE {self.statement(depth - 1)}" if r.random() < 0.5 else ""
            return f"IF {self.term('BOOL', 2)} THEN {inner}{other} END_IF;"
        name, ports = r.choice([("T1", [("IN", "BOOL"), ("PT", "TIME")]), ("C1", [("CU", "BOOL"), ("R", "BOOL"), ("PV", "INT")]),
                                ("U1", [("CU", "BOOL"), ("CD", "BOOL"), ("LD", "BOOL"), ("R", "BOOL"), ("PV", "INT")])])
        given = [f"{p} := {self.term(k, 1)}" for p, k in ports if r.random() < 0.7]
        return f"{name}({', '.join(given)});"

    def program(self):
        timer = self.r.choice(["TON", "TOF", "TP"])
        body = "\n".join(self.statement(2) for _ in range(self.r.randint(3, 9)))
        return (f"PROGRAM Fuzz\nVAR_INPUT I1, I2 : BOOL; END_VAR\nVAR_OUTPUT B1, B2 : BOOL; N1, N2 : INT; R1, R2 : REAL; D1 : TIME; END_VAR\n"
                f"VAR T1 : {timer}; C1 : CTU; U1 : CTUD; END_VAR\n{body}\nEND_PROGRAM")


def test_the_example_runs_as_before():
    events = [InputEvent(0, "Start", True), InputEvent(300, "Start", False), InputEvent(2500, "Stop", True)]
    old, new = both(STARTER, period_ms=100, duration_ms=3000, events=events)
    assert old == new and '"status": "success"' in new


@pytest.mark.parametrize("block", range(12))
def test_random_programs_run_as_before(block):
    finished = 0
    for seed in range(100 * block, 100 * block + 100):
        author = Author(seed)
        source = author.program()
        events = [InputEvent(100 * k, name, author.r.random() < 0.5) for k in range(12) for name in ("I1", "I2")]
        old, new = both(source, period_ms=100, duration_ms=1200, events=events)
        assert old == new, source
        finished += '"status": "success"' in old
    assert 25 <= finished <= 75  # both kinds are well represented: runs that end and runs that stop on a fault


def test_the_same_program_gives_the_same_ir_and_layout_does_not_matter():
    first = build_subset(STARTER)
    assert first == build_subset(STARTER) and digest(first) == digest(json.loads(json.dumps(first)))
    spaced = build_subset(STARTER.replace(";", " ; (* note *)\n").replace("Main", "Main // x\n"))

    def ids(node):
        if isinstance(node, dict):
            yield from [node["id"]] if "id" in node else []
            node = list(node.values())
        if isinstance(node, list):
            for child in node:
                yield from ids(child)
    assert list(ids(first)) == list(ids(spaced)) and len(set(ids(first))) == len(list(ids(first))) > 20


def test_every_node_points_at_its_source():
    document, lines = build_subset(STARTER), STARTER.split("\n")
    seen = []

    def walk(node):
        if isinstance(node, dict):
            if "op" in node:
                line, column = node["span"][:2]
                seen.append((node["op"], lines[line - 1][column - 1:]))
            node = list(node.values())
        for child in node if isinstance(node, list) else []:
            walk(child)
    walk(document["units"])
    text = dict(reversed(seen))
    assert text["call_block"].startswith("Delay(") and text["if"].startswith("IF Stop") and text["field"].startswith("Delay.Q")
    assert text["sub"].startswith("- 1") and text["pow"].startswith("** 0.5")
    steps = run_ir(document, period_ms=100, duration_ms=100)["scans"][0]["steps"]
    assert [s["node"].split("/")[1] for s in steps] == ["0", "0", "0", "1", "2", "3"]


def test_a_given_input_is_told_apart_from_an_omitted_one():
    call = build_subset(STARTER)["units"]["MAIN"]["body"][2]
    assert [i["name"] for i in call["inputs"]] == ["CU"]
    assert call["omitted"] == [{"name": "R", "rule": "default_value"}, {"name": "PV", "rule": "default_value"}]


@pytest.mark.parametrize("source,code,where", [
    ("PROGRAM P VAR a : INT; A : BOOL; END_VAR END_PROGRAM", "DUPLICATE_NAME", (1, 24)),
    ("PROGRAM P VAR X : INT; END_VAR\nX := TRUE;\nEND_PROGRAM", "TYPE_MISMATCH", (2, 1)),
    ("PROGRAM P VAR X : INT; END_VAR\n  WHILE TRUE DO END_WHILE;\nEND_PROGRAM", "UNSUPPORTED_SYNTAX", (2, 3)),
    ("PROGRAM P VAR X : INT; END_VAR\nX := 32768;\nEND_PROGRAM", "INT_OVERFLOW", (2, 6)),
])
def test_build_errors_name_line_and_column(source, code, where):
    with pytest.raises(PlcError) as error:
        build_subset(source)
    assert (error.value.code, (error.value.line, error.value.column)) == (code, where)


def test_the_lowest_int_can_still_be_written():
    source = "PROGRAM P VAR X : INT := -32768; Y : INT; END_VAR Y := -32768; END_PROGRAM"
    old, new = both(source, period_ms=10, duration_ms=10)
    assert old == new and '"value": -32768' in new


def test_an_unknown_operation_is_never_skipped():
    for place, kind in ((lambda d: d["units"]["MAIN"]["body"][3], "statement"), (lambda d: d["units"]["MAIN"]["body"][3]["value"]["value"], "expression")):
        document = build_subset(STARTER)
        place(document)["op"] = "future_" + kind
        with pytest.raises(IrError) as error:
            Machine(document, 100)
        assert error.value.code == "IR_UNKNOWN_OPERATION" and error.value.line == 8


@pytest.mark.parametrize("version", ["3.0.0", "2.1.0", None, 1])
def test_another_version_is_refused(version):
    with pytest.raises(IrError) as error:
        load_ir({**build_subset(STARTER), "ir_version": version})
    assert error.value.code == "IR_VERSION"


RICH = """TYPE Mode : (Off, Auto); Limits : STRUCT Low : REAL := 1.5; Log : ARRAY[1..2] OF INT; END_STRUCT; END_TYPE
PROGRAM Main VAR_INPUT I : INT; END_VAR VAR_OUTPUT M : Mode; L : Limits; T : TIME; S : STRING[8]; END_VAR
IF I > 0 AND NOT (I = 5) THEN M := Auto; ELSE L.Log[I + 1] := -I * 2; END_IF;
T := T#1s * I; S := 'ab'; L.Low := L.Low / 2.0 ** 2;
END_PROGRAM"""


UNITS = """FUNCTION Half : INT VAR_INPUT X : INT; END_VAR VAR_IN_OUT Total : INT; END_VAR Total := Total + X; Half := X / 2; END_FUNCTION
FUNCTION_BLOCK Step VAR_INPUT Go : BOOL; END_VAR VAR_OUTPUT N : INT; END_VAR VAR E : R_TRIG; END_VAR
E(CLK := Go); IF E.Q THEN N := LIMIT(0, N + 1, 9); END_IF; END_FUNCTION_BLOCK
PROGRAM Main VAR_OUTPUT A, B : INT; END_VAR VAR S : ARRAY[1..2] OF Step; T : TON; I : INT; END_VAR
FOR I := 1 TO 2 DO S[I](Go := I = 2, N => A); IF I > 5 THEN EXIT; END_IF; END_FOR;
CASE A OF 0, 3..4: B := 1; ELSE B := Half(X := A, Total := B); END_CASE;
T(IN := TRUE, PT := T#1s); WHILE B > 100 DO B := B - 1; CONTINUE; END_WHILE; REPEAT RETURN; UNTIL TRUE END_REPEAT;
END_PROGRAM"""


@pytest.mark.parametrize("good", [build_subset(STARTER), build(RICH), build(UNITS)], ids=["subset", "types", "units"])
def test_a_damaged_document_is_refused_or_still_runs_without_a_crash(good):
    """Each single field replaced by seven wrong values. Nothing but PlcError may leave the engine."""

    def walk(node, path=()):
        for key in list(node) if isinstance(node, dict) else range(len(node)):
            yield (*path, key)
            if isinstance(node[key], (dict, list)):
                yield from walk(node[key], (*path, key))
    refused = total = 0
    for path in list(walk(good)):
        for new in (None, "zz", -1, 1.5, [], {}, True):
            document = copy.deepcopy(good)
            node = document
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = new
            total += 1
            try:
                load_ir(document)
            except IrError:
                refused += 1
                continue
            run_ir(document, period_ms=100, duration_ms=200)
    assert total > 1500 and refused > 0.8 * total  # the rest are harmless, such as another text or another number


def test_a_very_deep_document_is_refused():
    node = {"op": "const", "span": [1, 1, 1, 1], "id": "x", "type": "BOOL", "value": True}
    for i in range(5000):
        node = {"op": "not", "span": [1, 1, 1, 1], "id": str(i), "type": "BOOL", "value": node}
    document = build_subset("PROGRAM P VAR X : BOOL; END_VAR X := TRUE; END_PROGRAM")
    document["units"]["P"]["body"][0]["value"] = node
    with pytest.raises(IrError):
        load_ir(document)


def test_the_deepest_allowed_program_runs():
    source = ("PROGRAM P VAR X : BOOL; N : INT; END_VAR " + "IF TRUE THEN " * 64 + "N := " + "1 + " * 199 + "1;" + " END_IF;" * 64 + " END_PROGRAM")
    old, new = both(source, period_ms=10, duration_ms=10)
    assert old == new and '"value": 200' in new
