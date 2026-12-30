"""Authored programs that fix the behaviour of quantic-st-0.1 before Phase 5 changes the engine (WP-5.00).

Each case is (name, body or whole program, settings). Together they use every operator, type, statement and
block of the subset and raise every diagnostic code of the lexer, parser and scan engine; test_freeze.py reads
those lists from the code and fails when one is not covered here.
"""
from __future__ import annotations

from dataclasses import dataclass

T, F = True, False


@dataclass(frozen=True)
class Case:
    name: str
    source: str
    period_ms: object = 100
    duration_ms: int = 100
    events: tuple = ()  # (time in ms, input, value)


def program(body, inputs="", outputs="", internal=""):
    parts = ["PROGRAM Frozen"]
    for keyword, text in (("VAR_INPUT", inputs), ("VAR_OUTPUT", outputs), ("VAR", internal)):
        if text:
            parts.append(f"{keyword} {text} END_VAR")
    return "\n".join([*parts, body, "END_PROGRAM"])


def scans(**columns):
    """One value for each scan of 100 ms, as events at the scan starts; a value is sent when it changes."""
    events = []
    for name, values in columns.items():
        events += [(100 * k, name, v) for k, v in enumerate(values) if k == 0 or v != values[k - 1]]
    return tuple(events)


def timer(kind, preset, values):
    return Case(f"{kind.lower()}-preset-{preset}",
                program(f"B(IN := I, PT := T#{preset}ms);\nQ := B.Q;\nE := B.ET;", "I : BOOL;",
                        "Q : BOOL; E : TIME;", f"B : {kind};"),
                duration_ms=100 * len(values), events=scans(I=values))


PULSES = (F, T, T, T, T, F, F, T, F, T, T, T)
COUNTERS = """C1(CU := U, R := R, PV := 2); C2(CD := D, LD := L, PV := 2); C3(CU := U, CD := D, R := R, LD := L, PV := 2);
N1 := C1.CV; N2 := C2.CV; N3 := C3.CV; Q1 := C1.Q; Q2 := C2.Q; QU := C3.QU; QD := C3.QD;"""

RUNS = [
    Case("operators-bool", program(
        "A := X AND Y; B := X & Y; C := X OR Y; D := X XOR Y; E := NOT X; G := X = Y; H := X <> Y; J := X OR Y AND NOT X XOR Y;",
        "X, Y : BOOL;", "A, B, C, D, E, G, H, J : BOOL;"),
        duration_ms=400, events=scans(X=(F, F, T, T), Y=(F, T, F, T))),
    Case("operators-int", program(
        "A := X + Y; B := X - Y; C := X * Y; D := X / Y; E := X MOD Y; G := -X; H := X < Y; J := X > Y; K := X <= Y; L := X >= Y;",
        outputs="A, B, C, D, E, G : INT; H, J, K, L : BOOL;", internal="X : INT := -7; Y : INT := 2;")),
    Case("operators-real", program(
        "A := X + Y; B := X - Y; C := X * Y; D := X / Y; E := X ** 3; G := -X + 2; H := X = 1; J := 2 ** 3 ** 2;",
        outputs="A, B, C, D, E, G, J : REAL; H : BOOL;", internal="X : REAL := 0.1; Y : REAL := 4.0;")),
    Case("operators-time", program(
        "A := X + Y; B := X - Y; C := -X; D := X > Y; E := X <> T#1m30s; G := T#1d2h3m4s5ms; H := time#-1.001s;",
        outputs="A, B, C, G, H : TIME; D, E : BOOL;", internal="X : TIME := T#90s; Y : TIME := T#250ms;")),
    Case("statements", program(
        "(* a block comment *) N := N + 1; // a line comment\nIF N = 1 THEN A := 10;\nELSIF N = 2 THEN A := 20;\n"
        "ELSE A := 30; IF N > 3 THEN A := 40; END_IF;\nEND_IF;;\nn := N;",
        outputs="A : INT;", internal="N : INT;"), duration_ms=500),
    Case("initial-values", program("A := A; B := B; C := C; D := D;",
         outputs="A : BOOL := TRUE; B : INT := -5; C : REAL := 1.5e-3; D : TIME := T#-2s;")),
    *[timer(kind, preset, PULSES) for kind in ("TON", "TOF", "TP") for preset in (0, 200)],
    Case("counters", program(COUNTERS, "U, D, R, L : BOOL;", "N1, N2, N3 : INT; Q1, Q2, QU, QD : BOOL;",
                             "C1 : CTU; C2 : CTD; C3 : CTUD;"),
         duration_ms=1200, events=scans(U=(F, T, F, T, F, T, F, T, F, F, F, T), D=(F, F, F, F, T, F, T, T, F, T, F, T),
                                        R=(F, F, F, F, F, F, F, F, T, F, T, F), L=(T, F, F, F, F, F, F, F, F, F, T, F))),
    # The corner cases of research gaps AG7 and AG8. test_corner_cases.py holds their answers worked by hand.
    Case("event-between-scans", program("O := I;", "I : BOOL;", "O : BOOL;"), duration_ms=400,
         events=((100, "I", T), (101, "I", F), (250, "I", T), (299, "I", F))),
    Case("dependent-assignments", program("A := I; B := A; D := C; C := B;", "I : BOOL;", "A, B, C, D : BOOL;"),
         duration_ms=300, events=scans(I=(F, T, F))),
    Case("changed-preset", program(
        "IF S THEN P := T#100ms; ELSE P := T#300ms; END_IF;\nB(IN := TRUE, PT := P); Q := B.Q; E := B.ET;",
        "S : BOOL;", "Q : BOOL; E : TIME;", "P : TIME; B : TON;"), duration_ms=500, events=scans(S=(F, F, T, F, F))),
    Case("omitted-inputs", program(
        "IF G THEN B(IN := TRUE, PT := T#200ms); ELSE B(PT := T#200ms); END_IF;\nQ := B.Q; E := B.ET; C(CU := G); N := C.CV;",
        "G : BOOL;", "Q : BOOL; E : TIME; N : INT;", "B : TON; C : CTU;"), duration_ms=500, events=scans(G=(T, T, F, T, T))),
    Case("skipped-call", program("IF G THEN B(IN := TRUE, PT := T#200ms); END_IF;\nQ := B.Q; E := B.ET;",
                                 "G : BOOL;", "Q : BOOL; E : TIME;", "B : TON;"),
         duration_ms=500, events=scans(G=(T, F, F, T, F))),
    Case("repeated-call", program("C(CU := TRUE, PV := 5); C(CU := FALSE, PV := 5); N := C.CV; Q := C.Q;",
                                  outputs="N : INT; Q : BOOL;", internal="C : CTU;"), duration_ms=600),
    Case("simultaneous-load-and-edge", program("C(CD := D, LD := L, PV := 3); N := C.CV;", "D, L : BOOL;", "N : INT;", "C : CTD;"),
         duration_ms=400, events=scans(D=(T, T, F, T), L=(T, F, F, F))),
]


def fault(name, body, **settings):
    declared = settings.pop("internal", "X, Z : INT; R : REAL; B : BOOL; T1 : TIME; K : TON;")
    return Case(name, program(body, settings.pop("inputs", "I : BOOL;"), "", declared), **settings)


FAULTS = [
    fault("syntax", "X := 1"),
    fault("unsupported-syntax", "FOR X := 1 TO 3 DO END_FOR;"),
    fault("unknown-name", "X := Ghost;"),
    fault("unknown-type", "X := 1;", internal="X : Ghost;"),
    fault("duplicate-name", "X := 1;", internal="X : INT; x : BOOL;"),
    fault("type-mismatch", "X := TRUE;"),
    fault("read-only", "I := TRUE;"),
    fault("int-overflow-static", "X := 32769;"),
    fault("int-overflow-runtime", "X := X + 32767; X := X + 1;"),
    fault("time-overflow-static", "T1 := T#25d;"),
    fault("time-overflow-runtime", "T1 := T1 + T#2147483647ms; T1 := T1 + T#1ms;"),
    fault("time-precision", "T1 := T#0.5ms;"),
    fault("literal-length", "X := " + "9" * 39 + ";"),
    fault("real-range-static", "R := 1.0e39;"),
    fault("real-range-runtime", "R := (0.0 - 1.0) ** 0.5;"),
    fault("nesting-limit", "X := " + "(" * 41 + "1" + ")" * 41 + ";"),
    fault("expression-limit", "X := " + "+".join(["0"] * 201) + ";"),
    fault("divide-by-zero-after-two-scans", "Z := Z + 1; X := 10 / (3 - Z);", duration_ms=500),
    fault("timer-preset", "K(IN := TRUE, PT := T#-1ms);"),
    fault("input-event", "X := 1;", events=((0, "I", 1),)),
    fault("scan-period", "X := 1;", period_ms=0),
    fault("run-limit", "X := 1;", period_ms=1, duration_ms=100_001),
]

CASES = RUNS + FAULTS
