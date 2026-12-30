"""Random programs with loops, CASE and functions against the same program in Python (WP-5.06).

The author below writes each program twice: as Structured Text and as Python source. Python runs the second one, so
the expected values do not come from the engine.
"""
import random

import pytest
from qe_plc.ir import run_ir
from qe_plc.st import build

NAMES = "ABCDE"


class Author:
    def __init__(self, seed):
        self.r, self.loops, self.used = random.Random(seed), 0, 0

    def number(self, depth=2):
        r = self.r
        if depth == 0 or r.random() < 0.3:
            pick = r.choice([*NAMES, str(r.randint(0, 9))])
            return pick, pick
        left, right = self.number(depth - 1), self.number(depth - 1)
        op = r.choice(["+", "-", "*", "MOD", "F"])
        if op == "F":
            return f"F(X := {left[0]}, Y := {right[0]})", f"F({left[1]}, {right[1]})"
        if op == "MOD":
            n = r.randint(2, 9)
            return f"({left[0]} MOD {n})", f"fmod({left[1]}, {n})"
        return f"({left[0]} {op} {right[0]})", f"({left[1]} {op} {right[1]})"

    def test(self):
        left, right, op = self.number(1), self.number(1), self.r.choice(["<", ">", "<=", ">=", "=", "<>"])
        return f"{left[0]} {op} {right[0]}", f"{left[1]} { {'=': '==', '<>': '!='}.get(op, op)} {right[1]}"

    def body(self, depth, pad, inside):
        st, py = [], []
        for _ in range(self.r.randint(1, 3)):
            a, b = self.statement(depth, pad, inside)
            st.append(a)
            py += b
        return " ".join(st), py

    def statement(self, depth, pad, inside):
        r, space = self.r, " " * pad
        pick = r.choice(["assign"] * 3 + (["if", "case", "for", "while", "repeat"] if depth else []) + (["exit", "continue"] if inside else []) + ["return"] * (r.random() < 0.1))
        if pick == "assign":
            name, (st, py) = r.choice(NAMES), self.number()
            return f"{name} := ({st}) MOD 97;", [f"{space}{name} = fmod({py}, 97)"]
        if pick in ("exit", "continue"):
            st, py = self.test()
            return f"IF {st} THEN {pick.upper()}; END_IF;", [f"{space}if {py}:", *(self.before(space) if pick == "continue" else []), f"{space} {'break' if pick == 'exit' else 'continue'}"]
        if pick == "return":
            return "RETURN;", [f"{space}return A, B, C, D, E"]
        if pick == "if":
            (t1, p1), (t2, p2) = self.test(), self.test()
            (s1, b1), (s2, b2), (s3, b3) = (self.body(depth - 1, pad + 1, inside) for _ in range(3))
            return (f"IF {t1} THEN {s1} ELSIF {t2} THEN {s2} ELSE {s3} END_IF;",
                    [f"{space}if {p1}:", *b1, f"{space}elif {p2}:", *b2, f"{space}else:", *b3])
        if pick == "case":
            st, py = self.number(1)
            (s1, b1), (s2, b2), (s3, b3) = (self.body(depth - 1, pad + 1, inside) for _ in range(3))
            return (f"CASE ({st}) MOD 7 OF 0: {s1} -3..-1, 2..4: {s2} ELSE {s3} END_CASE;",
                    [f"{space}K = fmod({py}, 7)", f"{space}if K == 0:", *b1, f"{space}elif -3 <= K <= -1 or 2 <= K <= 4:", *b2, f"{space}else:", *b3])
        self.used += 1
        var, (low, high, step) = f"I{self.used}", (r.randint(-3, 3), r.randint(-3, 6), r.choice([1, 2, -1]))
        keep, self.tail = getattr(self, "tail", None), None
        if pick == "for":
            st, py = self.body(depth - 1, pad + 1, True)
            found = (f"FOR {var} := {low} TO {high} BY {step} DO {st} A := (A + {var}) MOD 97; END_FOR;",
                     [f"{space}for {var} in range({low}, {high + (1 if step > 0 else -1)}, {step}):", *py, f"{space} A = fmod(A + {var}, 97)"])
        else:
            limit = r.randint(1, 5)
            head = f"{var} := {var} + 1;"
            if pick == "while":
                st, py = self.body(depth - 1, pad + 1, True)
                found = (f"{var} := 0; WHILE {var} < {limit} DO {head} {st} END_WHILE;", [f"{space}{var} = 0", f"{space}while {var} < {limit}:", f"{space} {var} += 1", *py])
            else:
                self.tail = [f"if {var} >= {limit}: break"]  # CONTINUE in a REPEAT goes to the UNTIL test
                st, py = self.body(depth - 1, pad + 1, True)
                found = (f"{var} := 0; REPEAT {head} {st} UNTIL {var} >= {limit} END_REPEAT;",
                         [f"{space}{var} = 0", f"{space}while True:", f"{space} {var} += 1", *py, f"{space} if {var} >= {limit}: break"])
        self.tail = keep
        return found

    def before(self, space):
        return [f"{space} {line}" for line in getattr(self, "tail", None) or []]

    def programs(self):
        st, py = self.body(3, 1, False)
        loops = "".join(f"I{i + 1}, " for i in range(self.used)) + "Unused"
        text = f"""FUNCTION F : DINT VAR_INPUT X, Y : DINT; END_VAR
IF X > Y THEN F := X - Y; RETURN; END_IF; F := Y MOD 11; END_FUNCTION
PROGRAM P VAR_OUTPUT A, B, C, D, E : DINT; END_VAR VAR {loops} : DINT; END_VAR A := 1; B := 2; C := 3; D := 4; E := 5; {st} END_PROGRAM"""
        code = "\n".join(["def run():", " A, B, C, D, E = 1, 2, 3, 4, 5", *py, " return A, B, C, D, E"])
        return text, code


def fmod(a, n):
    """MOD keeps the sign of the left operand."""
    return abs(a) % n if a >= 0 else -(abs(a) % n)


def f(x, y):
    return x - y if x > y else fmod(y, 11)


@pytest.mark.parametrize("block", range(8))
def test_random_control_flow(block):
    turns = 0
    for seed in range(100 * block, 100 * block + 100):
        text, code = Author(seed).programs()
        space = {"F": f, "fmod": fmod}
        exec(compile(code, "author", "exec"), space)  # our own generated text, in a test only
        result = run_ir(build(text), period_ms=10, duration_ms=10)
        assert not result["diagnostics"], (result["diagnostics"], text)
        assert tuple(result["scans"][0]["outputs"].values()) == space["run"](), text
        turns += sum(s["kind"] == "loop" for s in result["scans"][0]["steps"])
    assert turns > 50  # enough of the programs reach a loop
