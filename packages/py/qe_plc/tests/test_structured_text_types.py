"""quantic-st-1.0: types, literals, arrays, structures and what is refused before a run (WP-5.05)."""
import random

import pytest
from qe_plc import InputEvent, PlcError
from qe_plc.ir import run_ir
from qe_plc.st import build
from qe_plc.st.lexer import tokenize


def program(body, outputs="", more="", types=""):
    return f"{types}\nPROGRAM P\nVAR_OUTPUT {outputs} END_VAR\n{more}\n{body}\nEND_PROGRAM"


def run(body, outputs="", more="", types="", events=(), scans=1):
    result = run_ir(build(program(body, outputs, more, types)), period_ms=10, duration_ms=10 * scans, events=events)
    if result["diagnostics"]:
        return result["diagnostics"][0]["code"]
    return result["scans"][-1]["outputs"]


def refused(*args, **kwargs):
    with pytest.raises(PlcError) as error:
        build(program(*args, **kwargs))
    return error.value.code, error.value.line, error.value.column


# Literals, each with the value worked by hand.
@pytest.mark.parametrize("kind,text,value", [
    ("INT", "1_000", 1000), ("INT", "-32768", -32768), ("INT", "INT#-5", -5), ("INT", "16#7FFF", 32767), ("WORD", "2#1010_0101", 165),
    ("WORD", "8#17", 15), ("DWORD", "DWORD#16#FFFF_FFFF", 4294967295), ("LINT", "-9223372036854775808", -9223372036854775808),
    ("ULINT", "18446744073709551615", 18446744073709551615), ("BOOL", "BOOL#1", True), ("REAL", "REAL#5", 5.0), ("LREAL", "1.5e-3", 0.0015),
    ("TIME", "T#1h2m3s4ms", 3_723_004), ("TIME", "TIME#-1.5s", -1500), ("TIME", "T#1d_2h", 93_600_000), ("STRING", "'a$'b$$c$41$L'", "a'b$cA\n"),
    ("STRING", "''", ""), ("REAL", "7 / 2", 3.0), ("REAL", "7.0 / 2", 3.5), ("INT", "2 + 3 * 4", 14), ("LREAL", "-2.0 ** 2", -4.0),
    ("DINT", "30_000 + 30_000", 60000), ("INT", "-7 / 2", -3), ("INT", "-7 MOD 3", -1), ("INT", "+5", 5),
])
def test_literals(kind, text, value):
    assert run(f"X := {text};", f"X : {kind};") == {"X": value}


@pytest.mark.parametrize("body,outputs,code,column", [
    ("X := 32768;", "X : INT;", "INT_OVERFLOW", 6), ("X := -1;", "X : UINT;", "INT_OVERFLOW", 6), ("X := 256;", "X : BYTE;", "INT_OVERFLOW", 6),
    ("X := 3.5e38;", "X : REAL;", "REAL_RANGE", 6), ("X := 1.0e999;", "X : LREAL;", "REAL_RANGE", 6), ("X := 2#12;", "X : INT;", "SYNTAX", 6),
    ("X := " + "9" * 39 + ";", "X : LREAL;", "LITERAL_LENGTH", 6), ("X := 'abc;", "X : STRING;", "SYNTAX", 6), ("X := '$zz';", "X : STRING;", "SYNTAX", 6),
    ("X := 'abcdef';", "X : STRING[5];", "STRING_LENGTH", 6), ("X := T#0.5ms;", "X : TIME;", "TIME_PRECISION", 6),
    ("X := 1.0;", "X : INT;", "TYPE_MISMATCH", 6), ("X := Y;", "X : INT; Y : DINT;", "TYPE_MISMATCH", 6), ("X := Y;", "X : REAL; Y : DINT;", "TYPE_MISMATCH", 6),
    ("X := Y;", "X : UINT; Y : INT;", "TYPE_MISMATCH", 6), ("X := Y;", "X : UINT; Y : WORD;", "TYPE_MISMATCH", 6), ("X := 1;", "X : BOOL;", "TYPE_MISMATCH", 6),
    ("X := Y + Z;", "X : LREAL; Y : LINT; Z : REAL;", "TYPE_MISMATCH", 8), ("X := Y AND 1.0;", "X : WORD; Y : WORD;", "TYPE_MISMATCH", 8),
    ("X := Y + 1;", "X : WORD; Y : WORD;", "TYPE_MISMATCH", 8), ("X := TRUE < FALSE;", "X : BOOL;", "TYPE_MISMATCH", 11), ("X := -Y;", "X : UINT; Y : UINT;", "TYPE_MISMATCH", 6),
    ("X := T#1s * 1.5;", "X : TIME;", "TYPE_MISMATCH", 11), ("X := T#1s / T#1s;", "X : TIME;", "TYPE_MISMATCH", 11), ("X := T#1s + 5;", "X : TIME;", "TYPE_MISMATCH", 11),
    ("X := Q;", "X : INT;", "UNKNOWN_NAME", 6), ("X := HYPOT(1.0);", "X : REAL;", "UNKNOWN_NAME", 6), ("X := INT_TO_DATE(1);", "X : INT;", "UNKNOWN_NAME", 6),
    ("X := INT_TO_REAL(70000);", "X : REAL;", "INT_OVERFLOW", 18), ("X := A[3];", "X : INT; A : ARRAY[0..2] OF INT;", "INDEX_RANGE", 8),
    ("X := A[1.0];", "X : INT; A : ARRAY[0..2] OF INT;", "TYPE_MISMATCH", 8), ("X := A[1, 1];", "X : INT; A : ARRAY[0..2] OF INT;", "TYPE_MISMATCH", 6),
    ("X := A;", "X : INT; A : ARRAY[0..2] OF INT;", "TYPE_MISMATCH", 6), ("X := A = A;", "X : BOOL; A : ARRAY[0..2] OF INT;", "TYPE_MISMATCH", 8),
    ("X.3 := TRUE;", "X : WORD;", "UNSUPPORTED_SYNTAX", 3), ("X.Y := 1;", "X : INT;", "UNKNOWN_NAME", 1), ("IF 1 THEN X := 1; END_IF;", "X : INT;", "TYPE_MISMATCH", 4),
    ("X := 1", "X : INT;", "SYNTAX", 1), ("X + 1;", "X : INT;", "SYNTAX", 3), ("X := 1;;; Y", "X : INT;", "SYNTAX", 1), ("GOTO X;", "X : INT;", "UNSUPPORTED_SYNTAX", 1),
    ("X := (1 + 2;", "X : INT;", "SYNTAX", 12), ("5 := X;", "X : INT;", "SYNTAX", 1), ("X := ? ;", "X : INT;", "SYNTAX", 6), ("(* open", "X : INT;", "SYNTAX", 1),
])
def test_refused_before_a_run(body, outputs, code, column):
    found = refused(body, outputs)
    assert found[0] == code and (found[1] != 5 or found[2] == column), found


@pytest.mark.parametrize("outputs,types,code", [
    ("X : INT; x : INT;", "", "DUPLICATE_NAME"), ("X : FLOAT;", "", "UNKNOWN_TYPE"), ("INT : INT;", "", "RESERVED_NAME"), ("X : INT := 40000;", "", "INT_OVERFLOW"),
    ("X : INT := TRUE;", "", "TYPE_MISMATCH"), ("X : ARRAY[5..1] OF INT;", "", "ARRAY_BOUNDS"), ("X : ARRAY[1..2] OF INT := [1, 2, 3];", "", "ARRAY_BOUNDS"),
    ("X : ARRAY[0..99999] OF INT;", "", "TYPE_STRUCTURE"), ("X : ARRAY[0..1] OF ARRAY[0..1] OF INT;", "", "UNSUPPORTED_SYNTAX"), ("X : STRING[0];", "", "SYNTAX"),
    ("X : S;", "TYPE S : STRUCT A : S; END_STRUCT; END_TYPE", "TYPE_STRUCTURE"), ("X : A;", "TYPE A : B; B : A; END_TYPE", "TYPE_STRUCTURE"),
    ("X : S;", "TYPE S : STRUCT A : INT; a : INT; END_STRUCT; END_TYPE", "DUPLICATE_NAME"), ("X : E;", "TYPE E : (A, a); END_TYPE", "DUPLICATE_NAME"),
    ("X : E := C;", "TYPE E : (A, B); END_TYPE", "UNKNOWN_NAME"), ("X : S := (Z := 1);", "TYPE S : STRUCT A : INT; END_STRUCT; END_TYPE", "UNKNOWN_NAME"),
    ("X : INT;", "TYPE INT : (A); END_TYPE", "RESERVED_NAME"), ("X : POINTER;", "", "UNSUPPORTED_SYNTAX"), ("X : TONR;", "", "UNKNOWN_TYPE"),
])
def test_wrong_declarations(outputs, types, code):
    assert refused("", outputs, types=types)[0] == code


TYPES = """TYPE
  Mode : (Off, Auto, Manual) := Auto;
  Limits : STRUCT Low : REAL := 1.5; High : REAL; Log : ARRAY[1..3] OF INT := [7, 2(8)]; END_STRUCT;
  Level : REAL := 2.5;
  Plant : STRUCT L : Limits; M : Mode; H : Level; END_STRUCT;
END_TYPE"""


def test_start_values_follow_the_types():
    assert run("", "P1 : Plant; M : Mode; H : Level; H2 : Level := 4; A : ARRAY[0..1] OF Limits := [(High := 9.0)];", types=TYPES) == {
        "P1": {"L": {"LOW": 1.5, "HIGH": 0.0, "LOG": [7, 8, 8]}, "M": "Auto", "H": 2.5}, "M": "Auto", "H": 2.5, "H2": 4.0,
        "A": [{"LOW": 1.5, "HIGH": 9.0, "LOG": [7, 8, 8]}, {"LOW": 1.5, "HIGH": 0.0, "LOG": [7, 8, 8]}]}


def test_a_structure_is_copied_and_never_shared():
    out = run("B := A; B.LOG[2] := 99; C := A.LOG; C[1] := 5; A.High := B.Low;", "A, B : Limits; C : ARRAY[1..3] OF INT;", types=TYPES)
    assert out["A"] == {"LOW": 1.5, "HIGH": 1.5, "LOG": [7, 8, 8]} and out["B"]["LOG"] == [7, 99, 8] and out["C"] == [5, 8, 8]


def test_a_step_keeps_the_value_it_had():
    result = run_ir(build(program("B := A; B.Low := 3.0;", "A, B : Limits;", types=TYPES)), period_ms=10, duration_ms=10)
    assert result["scans"][0]["steps"][0]["value"]["LOW"] == 1.5
    assert [s["target"] for s in result["scans"][0]["steps"]] == ["B", "B.LOW"]


def test_two_and_three_dimensions_have_their_last_index_fastest():
    # element [2, 0] of [1..2, 0..2] is number (2 - 1) * 3 + 0 = 3; [1, -1, 1] of [0..1, -1..0, 1..2] is ((1 * 2) + 0) * 2 + 0 = 4
    out = run("A[2, 0] := 5; B[1, -1, 1] := 6; X := A[2, 0] * 10 + B[1, -1, 1];", "A : ARRAY[1..2, 0..2] OF INT; B : ARRAY[0..1, -1..0, 1..2] OF INT; X : INT;")
    assert out == {"A": [0, 0, 0, 5, 0, 0], "B": [0, 0, 0, 0, 6, 0, 0, 0], "X": 56}


@pytest.mark.parametrize("index,good", [(0, False), (1, True), (3, True), (4, False), (-1, False)])
def test_an_index_is_checked_at_run_time(index, good):
    source = "PROGRAM P VAR_INPUT I : INT; END_VAR VAR_OUTPUT X : INT; END_VAR VAR A : ARRAY[1..3] OF INT := [1, 2, 3]; END_VAR\nX := A[I];\nEND_PROGRAM"
    result = run_ir(build(source), period_ms=10, duration_ms=10, events=[InputEvent(0, "I", index)])
    if good:
        assert result["scans"][0]["outputs"] == {"X": index}
    else:
        assert (result["diagnostics"][0]["code"], result["diagnostics"][0]["element_ref"]["field"]) == ("INDEX_RANGE", "source:2:8")


def test_enumerations():
    assert run("X := Manual; A := X = Mode#Manual; B := X <> Auto;", "X : Mode; A, B : BOOL;", types=TYPES) == {"X": "Manual", "A": True, "B": True}
    assert refused("X := Off;", "X : Mode;", types=TYPES + " TYPE Other : (Off, On); END_TYPE")[0] == "UNKNOWN_NAME"  # two types have Off
    assert refused("X := Mode#Gone;", "X : Mode;", types=TYPES)[0] == "UNKNOWN_NAME"
    assert refused("A := X < Auto;", "X : Mode; A : BOOL;", types=TYPES)[0] == "TYPE_MISMATCH"
    assert refused("X := 1;", "X : Mode;", types=TYPES)[0] == "TYPE_MISMATCH"


def test_text():
    assert run("X := 'motor'; A := X = 'motor'; B := X < 'pump'; Y := X;", "X : STRING[10]; Y : STRING; A, B : BOOL;") == {"X": "motor", "Y": "motor", "A": True, "B": True}
    assert run("Y := 'too long'; X := Y;", "X : STRING[3]; Y : STRING;") == "STRING_LENGTH"


@pytest.mark.parametrize("body,value", [("X := T#1s * 3;", 3000), ("X := 3 * T#1s;", 3000), ("X := T#1s / 3;", 333), ("X := -T#1s / 3;", -333),
                                        ("X := T#2.5s - T#1ms;", 2499), ("X := T#24d * 2;", "TIME_OVERFLOW"), ("X := T#1s / 0;", "DIVIDE_BY_ZERO"),
                                        ("X := DINT_TO_TIME(1500);", 1500), ("X := REAL_TO_TIME(1.5);", 2), ("X := -T#24d - T#1d;", "TIME_OVERFLOW")])
def test_time_is_exact_in_whole_milliseconds(body, value):
    found = run(body, "X : TIME;")
    assert found == (value if isinstance(value, str) else {"X": value})


def test_operands_decide_the_type_of_a_calculation():
    assert run("I := 300; X := I * 200;", "X : DINT; I : INT;") == "INT_OVERFLOW"
    assert run("I := 300; X := I * DINT#200;", "X : DINT; I : INT;") == {"X": 60000, "I": 300}
    assert run("I := 300; X := I * 200000;", "X : DINT; I : INT;") == {"X": 60000000, "I": 300}
    assert run("I := 40000; J := -1; X := I + J;", "X : DINT; I : UINT; J : INT;") == {"X": 39999, "I": 40000, "J": -1}


@pytest.mark.parametrize("body,outputs,code", [
    ("X := X + 1;", "X : SINT := 127;", "INT_OVERFLOW"), ("X := 1.0e38; X := X * 10.0;", "X : REAL;", "REAL_RANGE"), ("X := 0.0; X := 1.0 / X;", "X : REAL;", "DIVIDE_BY_ZERO"),
    ("X := -1.0; X := X ** 0.5;", "X : REAL;", "REAL_RANGE"), ("Y := 1.0e39; X := LREAL_TO_REAL(Y);", "X : REAL; Y : LREAL;", "REAL_RANGE"),
    ("Y := 300; X := INT_TO_SINT(Y);", "X : SINT; Y : INT;", "CONVERSION_RANGE"), ("A := FALSE; X := 0; A := A AND (1 / X = 1);", "X : INT; A : BOOL;", "DIVIDE_BY_ZERO"),
])
def test_faults_stop_the_run(body, outputs, code):
    assert run(body, outputs) == code


def test_constants_and_inputs_cannot_be_written():
    more = "VAR CONSTANT K : INT := 5; END_VAR VAR_INPUT I : INT; END_VAR VAR_TEMP W : INT := 3; END_VAR"
    assert run("X := K + W; W := W + 1;", "X : INT;", more, scans=3) == {"X": 8}  # a temporary variable starts again in every scan
    assert refused("K := 1;", "X : INT;", more)[0] == "READ_ONLY" and refused("I := 1;", "X : INT;", more)[0] == "READ_ONLY"
    assert refused("", "X : INT;", "VAR CONSTANT K : INT; END_VAR")[0] == "CONSTANT"


@pytest.mark.parametrize("kind,value,good", [("INT", 32767, True), ("INT", 32768, False), ("INT", True, False), ("REAL", 1, True), ("REAL", float("nan"), False),
                                             ("REAL", 1e39, False), ("REAL", 10**400, False), ("STRING[2]", "abc", False), ("BYTE", -1, False), ("Mode", "Auto", True), ("Mode", "auto2", False)])
def test_an_input_value_must_fit_its_type(kind, value, good):
    document = build(program("", "X : INT;", f"VAR_INPUT I : {kind}; END_VAR", TYPES))
    result = run_ir(document, period_ms=10, duration_ms=10, events=[InputEvent(0, "I", value)])
    assert (result["status"] == "success") is good and (good or result["diagnostics"][0]["code"] == "INPUT_EVENT")


def test_limits_have_a_diagnostic():
    assert refused("X := " + "(" * 41 + "1" + ")" * 41 + ";", "X : INT;")[0] == "NESTING_LIMIT"
    assert refused("X := " + "-" * 5000 + "1;", "X : INT;")[0] == "NESTING_LIMIT"
    assert refused("X := 1" + " + 1" * 200 + ";", "X : INT;")[0] == "EXPRESSION_LIMIT"
    assert refused("IF TRUE THEN " * 65 + "END_IF; " * 65, "X : INT;")[0] == "NESTING_LIMIT"
    assert refused("X := " + "A[" * 60 + "1" + "]" * 60 + ";", "X : INT; A : ARRAY[0..1] OF INT;")[0] == "NESTING_LIMIT"
    deep = "IF TRUE THEN " * 64 + "X := " + "(" * 40 + "1" + ")" * 40 + " + 1" * 199 + ";" + "END_IF; " * 64
    assert run(deep, "X : INT;") == {"X": 200}


def test_word_salad_gives_a_diagnostic_and_nothing_else():
    """Random words and characters never raise anything but PlcError, always inside the text."""
    words = """PROGRAM END_PROGRAM VAR VAR_INPUT END_VAR TYPE END_TYPE STRUCT END_STRUCT ARRAY OF IF THEN ELSE END_IF := => ; : , . .. ( ) [ ] # + - * /
    ** = <> < AND NOT MOD TRUE 1 2.5 16#FF T#5s 'x' X Y INT REAL STRING BOOL Mode CONSTANT $ @ (* *) // 1..2 X_TO_Y INT_TO_REAL""".split()
    good = program("IF X > 1 THEN Y := X + A[1]; ELSE Y := INT_TO_REAL(3) ** 2; END_IF;", "X : INT; Y : REAL; A : ARRAY[0..2] OF INT := [1, 2, 3];", types=TYPES)
    r = random.Random(5)
    failed = 0
    for _ in range(4000):
        if r.random() < 0.5:
            source = " ".join(r.choices(words, k=r.randint(1, 40)))
        else:
            tokens = [t.text for t in tokenize(good)[:-1]]
            for _ in range(r.randint(1, 3)):
                i = r.randrange(len(tokens))
                tokens[i:i + r.randint(0, 2)] = r.choices(words, k=r.randint(0, 2))
            source = " ".join(tokens)
        try:
            run_ir(build(source), period_ms=10, duration_ms=10)
        except PlcError as error:
            failed += 1
            lines = source.split("\n")
            assert 1 <= error.line <= len(lines) and 1 <= error.column <= len(lines[error.line - 1]) + 1, (error, source)
            assert error.code not in ("IR_INVALID", "IR_UNKNOWN_OPERATION"), source
    assert failed > 3000


def test_words_of_other_parts_of_a_project_are_ordinary_names():
    assert run("Step := Step + 1; Task := Step * 2;", "Step, Task : INT;") == {"Step": 1, "Task": 2}
