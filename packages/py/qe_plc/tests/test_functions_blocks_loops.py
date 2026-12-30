"""quantic-st-1.0: functions, function blocks, CASE and loops. Every expected value is worked by hand (WP-5.06)."""
import pytest
from qe_plc import InputEvent, PlcError
from qe_plc.ir import run_ir
from qe_plc.st import build


def program(body, variables="", units=""):
    return f"{units}\nPROGRAM P VAR_OUTPUT A, B, C : INT; END_VAR {variables}\n{body}\nEND_PROGRAM"


def run(source, scans=1, events=()):
    return run_ir(build(source), period_ms=10, duration_ms=10 * scans, events=events)


def values(body, variables="", units="", scans=1):
    result = run(program(body, variables, units), scans)
    return result["diagnostics"][0]["code"] if result["diagnostics"] else tuple(result["scans"][-1]["outputs"][k] for k in "ABC")


def refused(body, variables="", units=""):
    with pytest.raises(PlcError) as error:
        build(program(body, variables, units))
    return error.value.code


# --- statements
@pytest.mark.parametrize("body,expected", [
    # start, turns and the value after the loop: the first one beyond the end, or the last one when that does not fit
    ("FOR A := 1 TO 3 DO B := B + A; END_FOR;", (4, 6, 0)), ("FOR A := 10 TO 0 BY -3 DO B := B + 1; END_FOR;", (-2, 4, 0)),
    ("FOR A := 5 TO 1 DO B := 9; END_FOR;", (5, 0, 0)), ("FOR A := 1 TO 1 DO B := 9; END_FOR;", (2, 9, 0)),
    ("FOR A := 32766 TO 32767 DO B := B + 1; END_FOR;", (32767, 2, 0)), ("FOR A := -32767 TO -32768 BY -1 DO B := B + 1; END_FOR;", (-32768, 2, 0)),
    ("C := 3; FOR A := 1 TO C DO C := 1; B := B + 1; END_FOR;", (4, 3, 1)),  # the end is read once
    ("FOR A := 1 TO 9 DO IF A = 4 THEN EXIT; END_IF; B := B + 1; END_FOR;", (4, 3, 0)),
    ("FOR A := 1 TO 5 DO IF A MOD 2 = 0 THEN CONTINUE; END_IF; B := B + A; END_FOR;", (6, 9, 0)),
    ("FOR A := 1 TO 3 DO FOR C := 1 TO 9 DO IF C = 3 THEN EXIT; END_IF; B := B + 1; END_FOR; END_FOR;", (4, 6, 3)),  # EXIT leaves the inner loop only
    ("FOR A := 1 TO 3 DO IF A = 2 THEN RETURN; END_IF; END_FOR; B := 1;", (2, 0, 0)),
    ("WHILE A < 5 DO A := A + 2; END_WHILE;", (6, 0, 0)), ("WHILE A > 5 DO A := 9; END_WHILE;", (0, 0, 0)),
    ("REPEAT A := A + 1; UNTIL TRUE END_REPEAT;", (1, 0, 0)), ("REPEAT A := A + 1; UNTIL A >= 4; END_REPEAT;", (4, 0, 0)),
    ("REPEAT A := A + 1; IF A = 2 THEN CONTINUE; END_IF; B := B + 1; UNTIL A >= 4 END_REPEAT;", (4, 3, 0)),
    ("REPEAT A := A + 1; IF A = 3 THEN EXIT; END_IF; UNTIL FALSE END_REPEAT;", (3, 0, 0)),
    ("A := 1; RETURN; A := 2;", (1, 0, 0)),
])
def test_loops(body, expected):
    assert values(body) == expected


@pytest.mark.parametrize("selector,expected", [(0, 1), (1, 2), (2, 9), (3, 2), (5, 2), (6, 9), (-4, 3), (-3, 3), (-5, 9)])
def test_case(selector, expected):
    assert values(f"A := {selector}; CASE A OF 0: B := 1; 1, 3..5: B := 2; -4..-3: B := 3; ELSE B := 9; END_CASE;") == (selector, expected, 0)


def test_case_takes_one_branch_and_may_take_none():
    assert values("CASE A OF 0: A := 1; 1: A := 2; END_CASE; CASE A OF 5: B := 1; END_CASE;") == (1, 0, 0)
    units = "TYPE Mode : (Off, Slow, Fast); END_TYPE"
    assert values("CASE M OF Off: A := 1; Mode#Slow, Fast: A := 2; END_CASE;", "VAR M : Mode := Fast; END_VAR", units) == (2, 0, 0)
    assert refused("CASE M OF 1: A := 1; END_CASE;", "VAR M : Mode; END_VAR", units) == "TYPE_MISMATCH"


@pytest.mark.parametrize("body,code", [
    ("FOR A := 1 TO 3 DO A := 2; END_FOR;", "LOOP_VARIABLE"), ("FOR A := 1 TO 3 DO FOR A := 1 TO 2 DO END_FOR; END_FOR;", "LOOP_VARIABLE"),
    ("FOR A := 1 TO 3 BY 0 DO END_FOR;", "LOOP_STEP"), ("FOR A := 1 TO 2.5 DO END_FOR;", "TYPE_MISMATCH"), ("FOR A := 1 TO 40000 DO END_FOR;", "INT_OVERFLOW"),
    ("FOR Q := 1 TO 3 DO END_FOR;", "UNKNOWN_NAME"), ("EXIT;", "NOT_IN_LOOP"), ("IF TRUE THEN CONTINUE; END_IF;", "NOT_IN_LOOP"),
    ("WHILE A DO END_WHILE;", "TYPE_MISMATCH"), ("REPEAT UNTIL 1 END_REPEAT;", "TYPE_MISMATCH"), ("CASE A OF 1..3: B := 1; 2: B := 2; END_CASE;", "CASE_LABEL"),
    ("CASE A OF 3..1: B := 1; END_CASE;", "CASE_LABEL"), ("CASE A OF B: C := 1; END_CASE;", "NOT_CONSTANT"), ("CASE A OF 1.5: C := 1; END_CASE;", "SYNTAX"),
    ("CASE TRUE OF 1: C := 1; END_CASE;", "TYPE_MISMATCH"), ("CASE A OF END_CASE;", "SYNTAX"), ("FOR A := 1 TO 3 DO", "SYNTAX"),
])
def test_wrong_statements(body, code):
    assert refused(body) == code


@pytest.mark.parametrize("body,places", [("WHILE TRUE DO END_WHILE;", ("3:1",)), ("REPEAT\nA := 1;\nUNTIL FALSE END_REPEAT;", ("3:1", "4:1")),
                                         ("A := 1;\nWHILE A = 1 DO B := 0; END_WHILE;", ("4:1", "4:16"))])
def test_a_loop_that_does_not_end_stops_with_its_place(body, places):
    result = run(program(body))
    found = result["diagnostics"][0]
    assert (result["status"], found["code"]) == ("failed", "EXECUTION_LIMIT")
    assert found["element_ref"]["field"].removeprefix("source:") in places  # the loop, or the statement inside it


def test_a_step_that_becomes_zero_is_a_fault():
    assert values("FOR A := 1 TO 3 BY C DO END_FOR;") == "LOOP_STEP"


def test_a_long_loop_keeps_the_first_steps_and_counts_the_others():
    result = run(program("FOR A := 1 TO 5000 DO B := 1; END_FOR;"))
    scan = result["scans"][0]
    assert len(scan["steps"]) == 2000 and len(scan["steps"]) + scan["steps_omitted"] == 10000 and scan["outputs"]["A"] == 5001


# --- functions
SCALE = """FUNCTION Scale : REAL
VAR_INPUT Raw : INT; Low : REAL; High : REAL := 100.0; END_VAR
VAR Span : REAL; Calls : INT; END_VAR
Calls := Calls + 1;
Span := High - Low;
Scale := Low + Raw * Span / 1000.0 * Calls;
END_FUNCTION"""


def real(expression, units=SCALE):
    result = run(f"{units}\nPROGRAM P VAR_OUTPUT X : REAL; END_VAR X := {expression}; X := {expression}; END_PROGRAM", scans=3)
    return result["scans"][-1]["outputs"]["X"]


def test_a_function_returns_a_value_and_forgets_everything():
    # 500 of 1000 between 0 and 100 is 50; Calls is 1 in every call
    assert real("Scale(500, 0.0, 100.0)") == 50.0 and real("Scale(Raw := 500, Low := 0.0)") == 50.0
    assert real("Scale(High := 20.0, Raw := 250)") == 5.0  # Low is omitted and starts at 0
    assert real("Scale(Raw := 1000, Low := Scale(500, 0.0, 20.0), High := 30.0) + 1.0") == 31.0


def test_early_return_and_a_result_that_is_never_set():
    units = "FUNCTION F : INT VAR_INPUT X : INT; END_VAR IF X > 2 THEN F := 7; RETURN; END_IF; IF X = 1 THEN F := 5; END_IF; END_FUNCTION"
    assert values("A := F(3); B := F(1); C := F(0);", units=units) == (7, 5, 0)


def test_outputs_and_in_outs_of_a_function():
    units = "FUNCTION Swap : INT VAR_IN_OUT X, Y : INT; END_VAR VAR_OUTPUT Sum : DINT; END_VAR Swap := X; X := Y; Y := Swap; Sum := INT_TO_DINT(X) + Y; END_FUNCTION"
    assert values("A := 1; B := 2; C := Swap(X := A, Y := B, Sum => S); C := C * 10 + DINT_TO_INT(S);", "VAR S : DINT; END_VAR", units) == (2, 1, 13)
    assert values("A := 1; B := 2; Swap(A, B);", units=units) == (2, 1, 0)  # a call can stand alone
    assert values("V[2] := 5; A := 3; Swap(V[A - 1], A); B := V[2];", "VAR V : ARRAY[1..3] OF INT; END_VAR", units) == (5, 3, 0)


def test_two_names_for_one_variable_share_it():
    units = "FUNCTION F : INT VAR_IN_OUT X, Y : INT; END_VAR X := X + 1; Y := Y * 10; F := X; END_FUNCTION"
    assert values("A := 4; B := F(A, A);", units=units) == (50, 50, 0)


def test_a_part_and_its_whole_stay_one_variable():
    units = """TYPE Pair : STRUCT Left, Right : INT; END_STRUCT; END_TYPE
FUNCTION F : INT VAR_INPUT N : Pair; END_VAR VAR_IN_OUT W : Pair; Part : INT; END_VAR W := N; Part := Part + 1; F := W.Left; END_FUNCTION"""
    assert values("N.Left := 7; A := F(N, W, W.Left); B := W.Left; C := N.Left;", "VAR N, W : Pair; END_VAR", units) == (8, 8, 7)


def test_an_input_is_a_copy():
    units = "TYPE V : ARRAY[1..2] OF INT; END_TYPE FUNCTION F : V VAR_INPUT X : V; END_VAR F := X; F[1] := 9; END_FUNCTION"
    assert values("W[1] := 1; U := F(W); A := W[1]; B := U[1];", "VAR U, W : V; END_VAR", units) == (1, 9, 0)


# --- function blocks
COUNTER = """FUNCTION_BLOCK Counter
VAR_INPUT Up : BOOL; Limit : INT := 3; END_VAR
VAR_OUTPUT N : INT; Full : BOOL; END_VAR
VAR Old : BOOL; END_VAR
IF Up AND NOT Old THEN N := N + 1; END_IF;
Old := Up; Full := N >= Limit;
END_FUNCTION_BLOCK"""


def test_two_instances_never_share_memory():
    source = f"""{COUNTER}
PROGRAM P VAR_INPUT X, Y : BOOL; END_VAR VAR_OUTPUT A, B : INT; END_VAR VAR First, Second : Counter; END_VAR
First(Up := X, N => A); Second(Up := Y, Limit := 1); B := Second.N; END_PROGRAM"""
    events = [InputEvent(10 * k, "X", k % 2 == 0) for k in range(6)] + [InputEvent(20, "Y", True)]
    scans = run(source, 6, events)["scans"]
    assert [s["outputs"] for s in scans] == [{"A": a, "B": b} for a, b in zip((1, 1, 2, 2, 3, 3), (0, 0, 1, 1, 1, 1))]
    assert scans[5]["blocks"] == {"First": {"N": 3, "Full": True}, "Second": {"N": 1, "Full": True}}


def test_an_omitted_input_keeps_its_previous_value():
    units = "FUNCTION_BLOCK Keep VAR_INPUT X : INT := 5; END_VAR VAR_OUTPUT Y : INT; END_VAR Y := X; END_FUNCTION_BLOCK"
    assert values("K(); A := K.Y; K(X := 8); K(); B := K.Y;", "VAR K : Keep; END_VAR", units) == (5, 8, 0)
    assert values("K(); A := K.Y; K(X := 8); K(); B := K.Y;", "VAR K : Keep; END_VAR", units, scans=2) == (8, 8, 0)


def test_blocks_inside_blocks_and_arrays_of_blocks():
    source = f"""{COUNTER}
FUNCTION_BLOCK Pair VAR_INPUT Up : BOOL; END_VAR VAR_IN_OUT Total : INT; END_VAR VAR C : ARRAY[1..2] OF Counter; END_VAR
C[1](Up := Up); C[2](Up := NOT Up); Total := Total + C[1].N * 10 + C[2].N;
END_FUNCTION_BLOCK
PROGRAM P VAR_INPUT X : BOOL; END_VAR VAR_OUTPUT A, B : INT; END_VAR VAR One, Two : Pair; I : INT; Many : ARRAY[0..2] OF Counter; END_VAR
One(Up := X, Total := A); Two(Up := NOT X, Total := B);
FOR I := 0 TO 2 DO Many[I](Up := X, Limit := I); END_FOR;
END_PROGRAM"""
    # X: 1 0 1. One counts 1 1 2 and 0 1 1, so A = 10 + 11 + 21. Two counts 0 1 1 and 1 1 2, so B = 1 + 11 + 12.
    scan = run(source, 3, [InputEvent(0, "X", True), InputEvent(10, "X", False), InputEvent(20, "X", True)])["scans"][-1]
    assert scan["outputs"] == {"A": 42, "B": 24}
    assert scan["blocks"]["One.C[1]"] == {"N": 2, "Full": False} and scan["blocks"]["Two.C[2]"] == {"N": 2, "Full": False}
    assert [scan["blocks"][f"Many[{i}]"]["Full"] for i in range(3)] == [True, True, True]
    assert {s["in"] for s in scan["steps"] if "in" in s} >= {"One", "One.C[1]", "Two.C[2]", "Many[2]"}


def test_a_temporary_variable_starts_again_and_an_internal_one_stays():
    units = "FUNCTION_BLOCK F VAR_OUTPUT X, Y : INT; END_VAR VAR S : INT; END_VAR VAR_TEMP W : INT := 2; END_VAR S := S + 1; W := W + 1; X := S; Y := W; END_FUNCTION_BLOCK"
    assert values("I(X => A, Y => B);", "VAR I : F; END_VAR", units, scans=4) == (4, 3, 0)


def test_a_fault_names_the_innermost_unit():
    units = "FUNCTION Inner : INT VAR_INPUT X : INT; END_VAR\nInner := 1 / X;\nEND_FUNCTION FUNCTION Outer : INT VAR_INPUT X : INT; END_VAR Outer := Inner(X); END_FUNCTION"
    result = run(program("A := Outer(0);", units=units))
    assert (result["diagnostics"][0]["code"], result["diagnostics"][0]["element_ref"]["field"]) == ("DIVIDE_BY_ZERO", "source:2:12")


@pytest.mark.parametrize("body,variables,units,code", [
    ("A := F(1);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR F := F(X - 1); END_FUNCTION", "RECURSION"),
    ("A := F(1);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR F := G(X); END_FUNCTION FUNCTION G : INT VAR_INPUT X : INT; END_VAR G := F(X); END_FUNCTION", "RECURSION"),
    ("", "", "FUNCTION_BLOCK F VAR I : F; END_VAR END_FUNCTION_BLOCK", "TYPE_STRUCTURE"),
    ("", "", "FUNCTION_BLOCK F VAR I : G; END_VAR END_FUNCTION_BLOCK FUNCTION_BLOCK G VAR I : ARRAY[1..2] OF F; END_VAR END_FUNCTION_BLOCK", "TYPE_STRUCTURE"),
    ("A := F(1, 2);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR END_FUNCTION", "MISSING_ARGUMENT"), ("A := F(Y := 1);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR END_FUNCTION", "UNKNOWN_NAME"),
    ("A := F(X := 1, X := 2);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR END_FUNCTION", "DUPLICATE_NAME"), ("A := F(1, X := 2);", "", "FUNCTION F : INT VAR_INPUT X, Y : INT; END_VAR END_FUNCTION", "SYNTAX"),
    ("A := F(1.5);", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR END_FUNCTION", "TYPE_MISMATCH"), ("A := F();", "", "FUNCTION F : INT VAR_IN_OUT X : INT; END_VAR END_FUNCTION", "MISSING_ARGUMENT"),
    ("A := F(X := 5);", "", "FUNCTION F : INT VAR_IN_OUT X : INT; END_VAR END_FUNCTION", "SYNTAX"), ("A := F(X := S);", "VAR S : SINT; END_VAR", "FUNCTION F : INT VAR_IN_OUT X : INT; END_VAR END_FUNCTION", "TYPE_MISMATCH"),
    ("FOR A := 1 TO 2 DO F(A); END_FOR;", "", "FUNCTION F : INT VAR_IN_OUT X : INT; END_VAR END_FUNCTION", "LOOP_VARIABLE"), ("A := F(K);", "VAR CONSTANT K : INT := 1; END_VAR", "FUNCTION F : INT VAR_IN_OUT X : INT; END_VAR END_FUNCTION", "READ_ONLY"),
    ("", "", "FUNCTION F : INT VAR_INPUT X : INT; END_VAR X := 1; END_FUNCTION", "READ_ONLY"), ("I(X := 1);", "VAR I : F; END_VAR", "FUNCTION_BLOCK F END_FUNCTION_BLOCK", "UNKNOWN_NAME"),
    ("I(5);", "VAR I : F; END_VAR", "FUNCTION_BLOCK F VAR_INPUT X : INT; END_VAR END_FUNCTION_BLOCK", "SYNTAX"), ("A := I();", "VAR I : F; END_VAR", "FUNCTION_BLOCK F END_FUNCTION_BLOCK", "TYPE_MISMATCH"),
    ("I.X := 1;", "VAR I : F; END_VAR", "FUNCTION_BLOCK F VAR_OUTPUT X : INT; END_VAR END_FUNCTION_BLOCK", "READ_ONLY"), ("A := I.S;", "VAR I : F; END_VAR", "FUNCTION_BLOCK F VAR S : INT; END_VAR END_FUNCTION_BLOCK", "UNKNOWN_NAME"),
    ("I := J;", "VAR I, J : F; END_VAR", "FUNCTION_BLOCK F END_FUNCTION_BLOCK", "TYPE_MISMATCH"), ("", "", "FUNCTION F : INT VAR I : G; END_VAR END_FUNCTION FUNCTION_BLOCK G END_FUNCTION_BLOCK", "BLOCK_SECTION"),
    ("A();", "", "", "TYPE_MISMATCH"), ("G();", "", "", "UNKNOWN_NAME"), ("", "VAR F : INT; END_VAR", "FUNCTION F : INT END_FUNCTION", "DUPLICATE_NAME"), ("", "", "FUNCTION INT_TO_REAL : REAL END_FUNCTION", "RESERVED_NAME"),
    ("A := B2;", "", "FUNCTION F : INT F := A; END_FUNCTION", "UNKNOWN_NAME"), ("", "VAR_EXTERNAL G : INT; END_VAR", "", "UNSUPPORTED_SYNTAX"), ("", "VAR_IN_OUT G : INT; END_VAR", "", "UNSUPPORTED_SYNTAX"),
    ("INT_TO_REAL(1);", "", "", "SYNTAX"), ("A := X + 1;", "VAR X : F; END_VAR", "FUNCTION F : INT END_FUNCTION", "TYPE_MISMATCH"),
    ("", "VAR M : ARRAY[1..60000] OF F; END_VAR", "FUNCTION_BLOCK F VAR V : ARRAY[1..60000] OF INT; END_VAR END_FUNCTION_BLOCK", "MEMORY_LIMIT"), ("", "VAR_OUTPUT V : ARRAY[1..5000] OF INT; END_VAR", "", "MEMORY_LIMIT"),
])
def test_wrong_units_and_calls(body, variables, units, code):
    assert refused(body, variables, units) == code


def test_the_deepest_allowed_chain_of_calls_runs_and_a_deeper_one_is_refused():
    def chain(n, depth):
        units = ["FUNCTION F0 : INT VAR_INPUT X : INT; END_VAR F0 := X; END_FUNCTION"]
        units += [f"FUNCTION F{i} : INT VAR_INPUT X : INT; END_VAR " + "IF X >= 0 THEN " * depth + f"F{i} := 1 + F{i - 1}(X);" + " END_IF;" * depth + " END_FUNCTION" for i in range(1, n)]
        return program(f"A := F{n - 1}(5);", units="\n".join(units))
    lengths = [n for n in range(2, 32) if _builds(chain(n, 10))]
    assert 15 < max(lengths) < 31 and lengths == list(range(2, max(lengths) + 1))
    assert run(chain(max(lengths), 10))["scans"][0]["outputs"]["A"] == 5 + max(lengths) - 1
    with pytest.raises(PlcError) as error:
        build(chain(max(lengths) + 1, 10))
    assert error.value.code == "NESTING_LIMIT" and error.value.line > 0


def _builds(source):
    try:
        build(source)
        return True
    except PlcError:
        return False
