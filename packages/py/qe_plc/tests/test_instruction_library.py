"""Library quantic-iec-1.0: every block and function against answers worked by hand (WP-5.07).

A block case lists the calls of each scan and the outputs after it. Scans are 100 ms apart and start at 0 ms.
Rules and sources: docs/specs/instruction-library-1.0.md.
"""
import json
import math
import random

import pytest
from qe_core.automation import load_profile
from qe_plc import PlcError
from qe_plc.ir import run_ir
from qe_plc.library import blocks, functions
from qe_plc.st import build


def scans(kind, calls):
    """Outputs of one instance after each scan. `calls` holds for each scan the arguments of its calls."""
    branches = "\n".join(f"{k}: " + (" ".join(f"B({c});" for c in row) or ";") for k, row in enumerate(calls))
    source = f"PROGRAM P VAR_OUTPUT N : INT := -1; END_VAR VAR B : {kind}; END_VAR\nN := N + 1;\nCASE N OF\n{branches}\nEND_CASE; END_PROGRAM"
    result = run_ir(build(source), period_ms=100, duration_ms=100 * len(calls))
    if result["diagnostics"]:
        return result["diagnostics"][0]["code"], len(result["scans"])
    return [tuple(s["blocks"]["B"].values()) for s in result["scans"]]


T, F = True, False
CASES = {
    # --- edges
    "rising edge once, true from the start": ("R_TRIG", [["CLK := TRUE"], ["CLK := TRUE"], ["CLK := FALSE"], ["CLK := TRUE"]], [(T,), (F,), (F,), (T,)]),
    "falling edge needs a true before it": ("F_TRIG", [["CLK := FALSE"], ["CLK := FALSE"], ["CLK := TRUE"], ["CLK := FALSE"], ["CLK := FALSE"]], [(F,), (F,), (F,), (T,), (F,)]),
    "an edge is seen between calls, not between scans": ("R_TRIG", [["CLK := FALSE"], [], ["CLK := TRUE", "CLK := TRUE"], ["CLK := FALSE", "CLK := TRUE"]], [(F,), (F,), (F,), (T,)]),
    "a skipped call keeps the output": ("R_TRIG", [["CLK := TRUE"], [], [], ["CLK := TRUE"]], [(T,), (T,), (T,), (F,)]),
    "an omitted CLK is the one before": ("R_TRIG", [["CLK := TRUE"], [""], ["CLK := FALSE"], [""]], [(T,), (F,), (F,), (F,)]),
    "never given is FALSE": ("F_TRIG", [[""], [""]], [(F,), (F,)]),
    # --- bistables: (set, reset) = 10, 00, 01, 00, 11
    "set wins": ("SR", [["SET1 := TRUE, RESET := FALSE"], ["SET1 := FALSE"], ["RESET := TRUE"], ["RESET := FALSE"], ["SET1 := TRUE, RESET := TRUE"], ["SET1 := FALSE"]],
                 [(T,), (T,), (F,), (F,), (T,), (F,)]),
    "reset wins": ("RS", [["SET := TRUE, RESET1 := FALSE"], ["SET := FALSE"], ["RESET1 := TRUE"], ["RESET1 := FALSE"], ["SET := TRUE, RESET1 := TRUE"], ["RESET1 := FALSE"]],
                   [(T,), (T,), (F,), (F,), (F,), (T,)]),
    # --- TON: (Q, ET)
    "on-delay": ("TON", [["IN := TRUE, PT := T#200ms"], [""], [""], [""], ["IN := FALSE"], ["IN := TRUE"]], [(F, 0), (F, 100), (T, 200), (T, 200), (F, 0), (F, 0)]),
    "on-delay with preset 0": ("TON", [["IN := TRUE, PT := T#0ms"], [""], ["IN := FALSE"]], [(T, 0), (T, 0), (F, 0)]),
    "on-delay without a preset ever": ("TON", [["IN := TRUE"], [""]], [(T, 0), (T, 0)]),
    "on-delay, preset longer and shorter": ("TON", [["IN := TRUE, PT := T#200ms"], [""], [""], ["PT := T#500ms"], [""], ["PT := T#100ms"]],
                                            [(F, 0), (F, 100), (T, 200), (F, 300), (F, 400), (T, 100)]),
    "on-delay, time without calls counts": ("TON", [["IN := TRUE, PT := T#300ms"], [], [], [""]], [(F, 0), (F, 0), (F, 0), (T, 300)]),
    "on-delay, two calls add no time": ("TON", [["IN := TRUE, PT := T#200ms", ""], ["", ""], [""]], [(F, 0), (F, 100), (T, 200)]),
    "on-delay, a gap between two calls of a scan": ("TON", [["IN := TRUE, PT := T#200ms"], ["IN := FALSE", "IN := TRUE"], [""], [""]], [(F, 0), (F, 0), (F, 100), (T, 200)]),
    # --- TOF
    "off-delay": ("TOF", [["IN := FALSE, PT := T#200ms"], ["IN := TRUE"], ["IN := FALSE"], [""], [""], [""], ["IN := TRUE"]],
                  [(F, 0), (T, 0), (T, 0), (T, 100), (F, 200), (F, 200), (T, 0)]),
    "off-delay with preset 0": ("TOF", [["IN := TRUE, PT := T#0ms"], ["IN := FALSE"]], [(T, 0), (F, 0)]),
    "off-delay starts again": ("TOF", [["IN := TRUE, PT := T#200ms"], ["IN := FALSE"], [""], ["IN := TRUE"], ["IN := FALSE"], [""], [""]],
                               [(T, 0), (T, 0), (T, 100), (T, 0), (T, 0), (T, 100), (F, 200)]),
    "off-delay, preset shorter while it runs": ("TOF", [["IN := TRUE, PT := T#900ms"], ["IN := FALSE"], [""], ["PT := T#100ms"], ["PT := T#900ms"]],
                                                [(T, 0), (T, 0), (T, 100), (F, 100), (F, 100)]),
    # --- TP
    "pulse": ("TP", [["IN := TRUE, PT := T#200ms"], ["IN := FALSE"], ["IN := TRUE"], [""], ["IN := FALSE"], ["IN := TRUE"]],
              [(T, 0), (T, 100), (F, 200), (F, 200), (F, 0), (T, 0)]),
    "pulse with preset 0": ("TP", [["IN := TRUE, PT := T#0ms"], [""], ["IN := FALSE"]], [(F, 0), (F, 0), (F, 0)]),
    "pulse is not started again": ("TP", [["IN := TRUE, PT := T#300ms"], ["IN := FALSE"], ["IN := TRUE"], [""], ["IN := FALSE"]],
                                   [(T, 0), (T, 100), (T, 200), (F, 300), (F, 0)]),
    # --- CTU: (Q, CV)
    "count up and stop at PV": ("CTU", [["CU := TRUE, R := FALSE, PV := 2"], ["CU := TRUE"], ["CU := FALSE"], ["CU := TRUE"], ["CU := FALSE", "CU := TRUE"]],
                                [(F, 1), (F, 1), (F, 1), (T, 2), (T, 2)]),
    "count up, the preset is remembered": ("CTU", [["PV := 2"], ["CU := TRUE"], ["CU := FALSE", "CU := TRUE"]], [(F, 0), (F, 1), (T, 2)]),
    "count up, reset with an edge": ("CTU", [["CU := TRUE, PV := 5"], ["CU := FALSE", "CU := TRUE, R := TRUE"], ["R := FALSE"], ["CU := FALSE", "CU := TRUE"]],
                                     [(F, 1), (F, 0), (F, 0), (F, 1)]),
    "count up with preset 0 and below": ("CTU", [["CU := TRUE, PV := 0"], ["CU := FALSE", "CU := TRUE, PV := -1"]], [(T, 0), (T, 0)]),
    "count up, preset changed": ("CTU", [["CU := TRUE, PV := 1"], ["PV := 3"], ["CU := FALSE", "CU := TRUE"], ["PV := 1"]], [(T, 1), (F, 1), (F, 2), (T, 2)]),
    # --- CTD
    "count down": ("CTD", [["PV := 2"], ["LD := TRUE"], ["LD := FALSE"], ["CD := TRUE"], ["CD := FALSE", "CD := TRUE"], ["CD := FALSE", "CD := TRUE"]],
                   [(T, 0), (F, 2), (F, 2), (F, 1), (T, 0), (T, 0)]),
    "count down, load with an edge": ("CTD", [["PV := 2, LD := TRUE, CD := TRUE"], ["LD := FALSE"], ["CD := FALSE", "CD := TRUE"]], [(F, 2), (F, 2), (F, 1)]),
    # --- CTUD: (QU, QD, CV)
    "count both ways": ("CTUD", [["PV := 2, LD := TRUE"], ["LD := FALSE, CU := TRUE"], ["CD := TRUE"], ["CU := FALSE, CD := FALSE"], ["CU := TRUE, CD := TRUE"], ["R := TRUE, LD := TRUE"]],
                        [(T, F, 2), (T, F, 3), (T, F, 2), (T, F, 2), (T, F, 2), (F, T, 0)]),
    "count both ways, not below 0": ("CTUD", [["CD := TRUE, PV := 1"], ["CD := FALSE", "CD := TRUE"]], [(F, T, 0), (F, T, 0)]),
    "count both ways, not above the INT range": ("CTUD", [["PV := 32767, LD := TRUE"], ["LD := FALSE, CU := TRUE"], ["CU := FALSE", "CU := TRUE"]],
                                                 [(T, F, 32767), (T, F, 32767), (T, F, 32767)]),
}


@pytest.mark.parametrize("name", CASES)
def test_blocks(name):
    kind, calls, expected = CASES[name]
    assert scans(kind, calls) == expected


def test_every_block_has_cases_for_what_can_go_wrong():
    listed = load_profile("quantic-st-1.0", "1.0.0")["library"]
    assert set(listed["blocks"]) == set(blocks.BLOCKS) == {kind for kind, *_ in CASES.values()}
    assert set(listed["functions"]) == set(functions.PARAMETERS)
    assert (listed["library_id"], listed["version"]) == (blocks.LIBRARY, blocks.VERSION)


def test_a_negative_preset_is_a_fault_also_when_it_was_given_before():
    assert scans("TON", [["IN := TRUE, PT := T#100ms"], ["PT := -T#1ms"]]) == ("TIMER_PRESET", 1)


def test_the_first_library_still_resets_an_omitted_input():
    from qe_plc import run_program
    text = "PROGRAM P VAR_OUTPUT Q : BOOL; END_VAR VAR B : TON; N : INT; END_VAR N := N + 1; IF N = 1 THEN B(IN := TRUE, PT := T#100ms); ELSE B(IN := TRUE); END_IF; Q := B.Q; END_PROGRAM"
    old = [s["outputs"]["Q"] for s in run_program(text, period_ms=50, duration_ms=150)["scans"]]
    new = [s["outputs"]["Q"] for s in run_ir(build(text), period_ms=50, duration_ms=150)["scans"]]
    assert old == [False, True, True] and new == [False, False, True]  # after 50 ms PT is 0 in the old one and 100 ms in the new one


def test_outputs_go_to_variables_in_the_call():
    text = "PROGRAM P VAR_OUTPUT Q : BOOL; E : TIME; C : DINT; END_VAR VAR B : TON; U : CTU; END_VAR B(IN := TRUE, PT := T#1s, Q => Q, ET => E); U(CU := TRUE, PV := 1, CV => C); END_PROGRAM"
    assert run_ir(build(text), period_ms=100, duration_ms=300)["scans"][-1]["outputs"] == {"Q": False, "E": 200, "C": 1}


def warnings(body, declarations, units=""):
    return [(w["code"], w["unit"], w["message"].split()[-1] if w["code"] == "" else w["message"].split(" input ")[-1].split(" ")[0]) for w in
            build(f"{units} PROGRAM P VAR {declarations} END_VAR {body} END_PROGRAM")["warnings"]]


def test_an_input_that_no_call_gives_has_a_warning():
    assert warnings("B(IN := TRUE);", "B : TON;") == [("INPUT_NEVER_GIVEN", "P", "PT")]
    assert warnings("B(IN := TRUE); B(PT := T#1s);", "B : TON;") == []
    assert warnings("FOR I := 1 TO 2 DO B[I](CU := TRUE); END_FOR;", "I : INT; B : ARRAY[1..2] OF CTU;") == [("INPUT_NEVER_GIVEN", "P", "R"), ("INPUT_NEVER_GIVEN", "P", "PV")]
    assert [w[0] for w in warnings("", "B : TON;")] == ["BLOCK_NOT_CALLED"]
    units = "FUNCTION_BLOCK F VAR_INPUT A : INT; B : INT := 5; END_VAR VAR T : TP; END_VAR T(IN := A > B, PT := T#1s); END_FUNCTION_BLOCK"
    assert warnings("X();", "X : F;", units) == [("INPUT_NEVER_GIVEN", "P", "A")]  # B has an initial value of its own


# --- functions
def value(expression, kind, declarations=""):
    result = run_ir(build(f"PROGRAM P VAR_OUTPUT X : {kind}; END_VAR VAR {declarations} END_VAR X := {expression}; END_PROGRAM"), period_ms=10, duration_ms=10)
    return result["diagnostics"][0]["code"] if result["diagnostics"] else result["scans"][0]["outputs"]["X"]


@pytest.mark.parametrize("expression,kind,expected", [
    ("MAX(3, 7, 5)", "INT", 7), ("MIN(3, -7, 5)", "INT", -7), ("MAX(1, 2.5)", "REAL", 2.5), ("MAX(T#1s, T#900ms)", "TIME", 1000), ("MAX(1, 40000)", "DINT", 40000),
    ("LIMIT(0, 120, 100)", "INT", 100), ("LIMIT(0, -5, 100)", "INT", 0), ("LIMIT(0, 55, 100)", "INT", 55), ("LIMIT(MX := 10, IN := 50, MN := 0)", "INT", 10),
    ("LIMIT(30, 90, 80)", "INT", 80),  # the example that ABB and CODESYS print
    ("LIMIT(10, 5, 0)", "INT", 0),  # limits the wrong way round: MIN(MAX(5, 10), 0)
    ("SEL(FALSE, 3, 4)", "INT", 3), ("SEL(TRUE, 3, 4)", "INT", 4), ("SEL(TRUE, 'a', 'bcd')", "STRING", "bcd"), ("MUX(0, 30, 40, 50)", "INT", 30), ("MUX(2, 30, 40, 50)", "INT", 50),
    ("MUX(3, 30, 40, 50)", "INT", "INDEX_RANGE"), ("MUX(-1, 30, 40)", "INT", "INDEX_RANGE"),
    ("ABS(-5)", "INT", 5), ("ABS(-2.5)", "REAL", 2.5), ("ABS(-5)", "SINT", 5), ("ABS(INT#-32768)", "INT", "INT_OVERFLOW"), ("SQRT(2.25)", "REAL", 1.5), ("SQRT(-1.0)", "REAL", "REAL_RANGE"), ("SQRT(16)", "REAL", 4.0),
    ("LN(1.0)", "LREAL", 0.0), ("LN(0.0)", "LREAL", "REAL_RANGE"), ("LOG(1000.0)", "REAL", 3.0), ("EXP(0.0)", "REAL", 1.0), ("EXP(1000.0)", "LREAL", "REAL_RANGE"), ("EXPT(2.0, 10)", "REAL", 1024.0),
    ("EXPT(-8.0, 0.5)", "REAL", "REAL_RANGE"), ("EXPT(0.0, -1.0)", "REAL", "REAL_RANGE"), ("SIN(0.0)", "REAL", 0.0), ("COS(0.0)", "REAL", 1.0), ("ASIN(1.5)", "REAL", "REAL_RANGE"),
    ("TRUNC(2.9)", "DINT", 2), ("TRUNC(-2.9)", "DINT", -2), ("TRUNC(3.0e9)", "DINT", "CONVERSION_RANGE"),
    ("SHL(BYTE#16#45, 2)", "BYTE", 0x14), ("SHL(WORD#16#45, 2)", "WORD", 0x114),  # the examples that ABB prints
    ("SHR(BYTE#16#45, 2)", "BYTE", 0x11), ("SHL(BYTE#1, 8)", "BYTE", 0), ("SHR(BYTE#255, 9)", "BYTE", 0), ("SHL(BYTE#255, 0)", "BYTE", 255), ("SHL(BYTE#1, -1)", "BYTE", "SHIFT_COUNT"),
    ("ROL(BYTE#16#45, 2)", "BYTE", 0x15), ("ROR(BYTE#16#45, 2)", "BYTE", 0x51), ("ROL(BYTE#16#45, 10)", "BYTE", 0x15), ("ROR(BYTE#16#81, 0)", "BYTE", 0x81),
    ("LEN('motor')", "INT", 5), ("LEN('')", "INT", 0), ("LEFT('SUSI', 3)", "STRING", "SUS"), ("LEFT('SUSI', 9)", "STRING", "SUSI"), ("RIGHT('SUSI', 3)", "STRING", "USI"), ("RIGHT('SUSI', 0)", "STRING", ""),
    ("MID('SUSI', 2, 2)", "STRING", "US"), ("MID('SUSI', 9, 4)", "STRING", "I"), ("MID('SUSI', 1, 5)", "STRING", "TEXT_POSITION"), ("MID('SUSI', 1, 0)", "STRING", "TEXT_POSITION"), ("LEFT('SUSI', -1)", "STRING", "TEXT_POSITION"),
    ("CONCAT('SUSI', 'WILLI')", "STRING", "SUSIWILLI"), ("CONCAT('a', 'b', 'c', 'd')", "STRING", "abcd"), ("INSERT('SUSI', 'XY', 2)", "STRING", "SUXYSI"),  # as Beckhoff and ABB print
    ("INSERT('SUSI', 'XY', 0)", "STRING", "XYSUSI"), ("INSERT('SUSI', 'XY', 4)", "STRING", "SUSIXY"), ("INSERT('SUSI', 'XY', 5)", "STRING", "TEXT_POSITION"),
    ("DELETE('SUXYSI', 2, 3)", "STRING", "SUSI"), ("DELETE('SUSI', 9, 3)", "STRING", "SU"), ("REPLACE('SUXYSI', 'K', 2, 2)", "STRING", "SKYSI"),
    ("FIND('abcdef', 'de')", "INT", 4), ("FIND('abcdef', 'x')", "INT", 0), ("FIND('abcabc', 'bc')", "INT", 2), ("FIND('abc', '')", "INT", 0),
])
def test_functions(expression, kind, expected):
    found = value(expression, kind)
    assert found == expected and type(found) is type(expected)


@pytest.mark.parametrize("expression,kind,code", [
    ("MAX(3)", "INT", "MISSING_ARGUMENT"), ("SQRT(1.0, 2.0)", "REAL", "MISSING_ARGUMENT"), ("MAX(TRUE, FALSE)", "BOOL", "TYPE_MISMATCH"), ("MAX(1, T#1s)", "TIME", "TYPE_MISMATCH"),
    ("SEL(1, 2, 3)", "INT", "TYPE_MISMATCH"), ("SEL(TRUE, 1, 'a')", "INT", "TYPE_MISMATCH"), ("SHL(5, 1)", "INT", "TYPE_MISMATCH"), ("ABS(U)", "UINT", "TYPE_MISMATCH"), ("LEN(5)", "INT", "TYPE_MISMATCH"),
    ("LIMIT(MN := 1, IN := 2, MAX := 3)", "INT", "UNKNOWN_NAME"), ("LIMIT(1, IN := 2, MX := 3)", "INT", "SYNTAX"), ("SQRT(L)", "REAL", "TYPE_MISMATCH"), ("TRUNC(5)", "INT", "TYPE_MISMATCH"),
    ("SIN(D)", "REAL", "TYPE_MISMATCH"), ("MAX(D, 1.5)", "REAL", "TYPE_MISMATCH"),
])
def test_wrong_function_calls(expression, kind, code):
    with pytest.raises(PlcError) as error:
        value(expression, kind, "U : UINT; L : LINT; D : DINT;")
    assert error.value.code == code


def test_the_longest_text():
    long = "S : STRING[1024]; I : INT;"
    text = f"PROGRAM P VAR_OUTPUT N : INT; END_VAR VAR {long} END_VAR S := 'ab'; FOR I := 1 TO 9 DO S := CONCAT(S, S); END_FOR; N := LEN(S); S := CONCAT(S, 'c'); END_PROGRAM"
    result = run_ir(build(text), period_ms=10, duration_ms=10)
    assert result["diagnostics"][0]["code"] == "STRING_LENGTH"  # 2 * 2**9 = 1024 characters fit, one more does not


def test_a_library_name_may_be_a_variable_but_not_a_unit():
    assert value("Limit + Max", "INT", "Limit : INT := 3; Max : INT := 4;") == 7
    for source in ("FUNCTION LEN : INT END_FUNCTION", "FUNCTION_BLOCK TON END_FUNCTION_BLOCK", "TYPE RS : (A); END_TYPE"):
        with pytest.raises(PlcError) as error:
            build(source + " PROGRAM P END_PROGRAM")
        assert error.value.code == "RESERVED_NAME"


def test_text_functions_agree_with_a_plain_character_loop():
    """Second implementation: characters in a list, positions from 1."""
    r = random.Random(3)
    for _ in range(3000):
        a, b = ("".join(r.choices("abc", k=r.randint(0, 6))) for _ in range(2))
        length, place = r.randint(0, 7), r.randint(1, max(len(a), 1))
        inside = [place <= i < place + length for i in range(1, len(a) + 1)]
        call = lambda name, *v: functions.evaluate(name, v, (), None)  # noqa: E731
        assert call("MID", a, length, place) == "".join(c for c, x in zip(a, inside) if x)
        rest = [c for c, x in zip(a, inside) if not x]
        assert call("DELETE", a, length, place) == "".join(rest)
        assert call("REPLACE", a, b, length, place) == "".join(rest[:place - 1]) + b + "".join(rest[place - 1:])
        assert call("INSERT", a, b, place - 1) == "".join([*a[:place - 1], *b, *a[place - 1:]])
        starts = [i + 1 for i in range(len(a)) if b and all(i + k < len(a) and a[i + k] == c for k, c in enumerate(b))]
        assert call("FIND", a, b) == (starts[0] if starts else 0)


@pytest.mark.parametrize("kind", ["BYTE", "WORD", "DWORD", "LWORD"])
def test_shifts_agree_with_single_steps(kind):
    width = {"BYTE": 8, "WORD": 16, "DWORD": 32, "LWORD": 64}[kind]
    r = random.Random(width)
    for _ in range(200):
        bits = [r.randint(0, 1) for _ in range(width)]  # most significant first
        n, number = r.randint(0, 2 * width), int("".join(map(str, bits)), 2)
        rows = {name: list(bits) for name in functions.SHIFTS}
        for _ in range(n):
            rows["SHL"] = rows["SHL"][1:] + [0]
            rows["SHR"] = [0] + rows["SHR"][:-1]
            rows["ROL"] = rows["ROL"][1:] + rows["ROL"][:1]
            rows["ROR"] = rows["ROR"][-1:] + rows["ROR"][:-1]
        for name, row in rows.items():
            assert functions.evaluate(name, [number, n], [kind, "INT"], kind) == int("".join(map(str, row)), 2), (name, n)


def test_a_document_with_a_changed_function_is_refused():
    from qe_plc.ir import IrError, load_ir
    document = build("PROGRAM P VAR_OUTPUT X : INT; END_VAR X := MAX(X, 5); END_PROGRAM")
    for name, code in (("LEN", "IR_INVALID"), ("NOPE", "IR_INVALID"), ("MIN", None)):
        changed = json.loads(json.dumps(document))
        changed["units"]["P"]["body"][0]["value"]["name"] = name
        if code:
            with pytest.raises(IrError) as error:
                load_ir(changed)
            assert error.value.code == code
        else:
            load_ir(changed)


def test_real_functions_are_rounded_to_their_type():
    single = value("SIN(REAL#0.7)", "REAL")
    assert abs(single - math.sin(0.7)) < 2**-24 and single != math.sin(0.7)  # one unit in the last place of a REAL near 0.64 is 2**-24
    assert value("SIN(0.7)", "LREAL") == math.sin(0.7)
