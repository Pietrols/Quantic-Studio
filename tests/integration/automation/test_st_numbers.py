"""Numbers of quantic-st-1.0 against an independent oracle: NumPy fixed-width types and exact fractions (WP-5.05)."""
import itertools
import math
import random
from fractions import Fraction

import numpy as np
import pytest
from qe_plc import PlcError
from qe_plc.ir import Machine
from qe_plc.ir.types import ORDER, common, widens
from qe_plc.st import build

NUMPY = {"SINT": np.int8, "INT": np.int16, "DINT": np.int32, "LINT": np.int64, "USINT": np.uint8, "UINT": np.uint16,
         "UDINT": np.uint32, "ULINT": np.uint64, "BYTE": np.uint8, "WORD": np.uint16, "DWORD": np.uint32, "LWORD": np.uint64}
INTEGERS = ("SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT")
BITS = ("BYTE", "WORD", "DWORD", "LWORD")
FAULT = "fault"


def ends(kind):
    info = np.iinfo(NUMPY[kind])
    return int(info.min), int(info.max)


def samples(kind, seed=1):
    low, high = ends(kind)
    near = {low, low + 1, high, high - 1, 0, 1, 2, 3, 7, 10, high // 2, high // 2 + 1, math.isqrt(high), math.isqrt(high) + 1, -1, -2, -7, low // 2}
    r = random.Random(seed)
    return sorted(v for v in near | {r.randint(low, high) for _ in range(6)} if low <= v <= high)


def runner(inputs, output, expression):
    """A function that runs one scan of X := expression."""
    machine = Machine(build(f"PROGRAM P VAR_INPUT {inputs} END_VAR VAR_OUTPUT X : {output}; END_VAR X := {expression}; END_PROGRAM"), 10)

    def run(**values):
        try:
            return machine.scan(values)["outputs"]["X"]
        except PlcError as error:
            return error.code
    return run


@pytest.mark.parametrize("kind", INTEGERS)
def test_whole_number_arithmetic(kind):
    low, high = ends(kind)
    exact = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b,
             "/": lambda a, b: math.trunc(Fraction(a, b)), "MOD": lambda a, b: a - b * math.trunc(Fraction(a, b))}
    for op, calculate in exact.items():
        run = runner(f"A, B : {kind};", kind, f"A {op} B")
        for a, b in itertools.product(samples(kind), samples(kind, 2)):
            if op in ("/", "MOD") and b == 0:
                assert run(A=a, B=b) == "DIVIDE_BY_ZERO"
                continue
            want = calculate(a, b)
            assert run(A=a, B=b) == (want if low <= want <= high else "INT_OVERFLOW"), (a, op, b)
            if low <= want <= high and op in "+-*":  # the fixed-width machine agrees whenever it does not wrap
                with np.errstate(over="ignore"):
                    assert int({"+": np.add, "-": np.subtract, "*": np.multiply}[op](NUMPY[kind](a), NUMPY[kind](b))) == want
    for op, compare in {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal, "=": np.equal, "<>": np.not_equal}.items():
        run = runner(f"A, B : {kind};", "BOOL", f"A {op} B")
        for a, b in itertools.product(samples(kind), repeat=2):
            assert run(A=a, B=b) is bool(compare(NUMPY[kind](a), NUMPY[kind](b)))


@pytest.mark.parametrize("kind", BITS)
def test_bit_operations(kind):
    for op, calculate in {"AND": np.bitwise_and, "OR": np.bitwise_or, "XOR": np.bitwise_xor}.items():
        run = runner(f"A, B : {kind};", kind, f"A {op} B")
        for a, b in itertools.product(samples(kind), samples(kind, 2)):
            assert run(A=a, B=b) == int(calculate(NUMPY[kind](a), NUMPY[kind](b)))
    run = runner(f"A : {kind};", kind, "NOT A")
    for a in samples(kind):
        assert run(A=a) == int(np.invert(NUMPY[kind](a)))


def reals(seed):
    r = random.Random(seed)
    values = [0.0, 1.0, -1.0, 0.1, 1 / 3, 2.5, 16777216.0, 16777217.0, 1e-45, 1.2e-38, 3.4e38, -3.4e38, 1e20, -1e-20]
    return values + [r.uniform(-1, 1) * 10 ** r.randint(-30, 30) for _ in range(20)]


@pytest.mark.parametrize("kind,number", [("REAL", np.float32), ("LREAL", np.float64)])
def test_real_arithmetic_is_ieee_754(kind, number):
    for op, calculate in {"+": np.add, "-": np.subtract, "*": np.multiply, "/": np.divide}.items():
        run = runner(f"A, B : {kind};", kind, f"A {op} B")
        for a, b in itertools.product(reals(1), reals(2)):
            if op == "/" and number(b) == 0:
                assert run(A=a, B=b) == "DIVIDE_BY_ZERO"
                continue
            with np.errstate(all="ignore"):
                want = float(calculate(number(a), number(b)))
            assert run(A=a, B=b) == (want if math.isfinite(want) else "REAL_RANGE"), (a, op, b)


@pytest.mark.parametrize("source", [*INTEGERS, *BITS])
def test_conversions_between_whole_numbers(source):
    for target in (*INTEGERS, *BITS):
        if target == source:
            continue
        run = runner(f"A : {source};", target, f"{source}_TO_{target}(A)")
        low, high = ends(target)
        same_width = NUMPY[source]().itemsize == NUMPY[target]().itemsize and (source in BITS) != (target in BITS)
        for a in samples(source):
            if same_width:
                want = int(np.array([a], NUMPY[source]).view(NUMPY[target])[0])  # the same bits
            else:
                want = a if low <= a <= high else "CONVERSION_RANGE"
            assert run(A=a) == want, (source, target, a)


@pytest.mark.parametrize("source,number", [("REAL", np.float32), ("LREAL", np.float64)])
def test_a_real_becomes_the_nearest_whole_number_and_a_tie_the_even_one(source, number):
    values = [0.5, 1.5, 2.5, 3.5, -0.5, -1.5, -2.5, 1.4, 1.6, -1.4, 127.4, 127.5, -128.5, -128.6, 32767.5, 2147483648.0, 1e30, -1e30, 9.2e18]
    for target in INTEGERS:
        run = runner(f"A : {source};", target, f"{source}_TO_{target}(A)")
        low, high = ends(target)
        for a in values:
            want = int(np.rint(number(a)))
            assert run(A=a) == (want if low <= want <= high else "CONVERSION_RANGE"), (target, a)


def test_the_documented_rockwell_rounding_table():
    """Rockwell Automation, Studio 5000 instruction set, 'REAL to Integer' (accessed 2026-12-30)."""
    run = runner("A : REAL;", "DINT", "REAL_TO_DINT(A)")
    table = {-2.5: -2, -1.6: -2, -1.5: -2, -1.4: -1, 1.4: 1, 1.5: 2, 1.6: 2, 2.5: 2}
    assert {a: run(A=a) for a in table} == table


def test_a_value_widens_by_itself_only_when_nothing_can_be_lost():
    for source, target in itertools.permutations(INTEGERS, 2):
        assert widens(source, target) is all(ends(target)[0] <= v <= ends(target)[1] for v in ends(source)), (source, target)
    for source, (target, number) in itertools.product(INTEGERS, {"REAL": np.float32, "LREAL": np.float64}.items()):
        low, high = ends(source)
        exact = all(int(number(v)) == v for v in {low, low + 1, high, high - 1, high // 2 + 1, high - 2})
        assert widens(source, target) is exact, (source, target)
    for left, right in itertools.product(ORDER, repeat=2):
        joined = common(left, right)
        holders = [t for t in ORDER if (t == left or widens(left, t)) and (t == right or widens(right, t))]
        assert (joined in holders) if holders else joined is None
        assert joined is None or all(joined == h or widens(joined, h) or h in ("REAL", "LREAL") for h in holders)


def test_every_whole_number_that_widens_to_real_keeps_its_value():
    run = runner("A : INT;", "BOOL", "REAL_TO_INT(A * 1.0) = A")
    assert all(run(A=a) is True for a in range(-32768, 32768, 97))


class Expression:
    """Random typed expressions with their value worked out here, by exact arithmetic."""

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.inputs = {f"V{i}": (k, self.r.choice(samples(k, seed))) for i, k in enumerate(self.r.choices(INTEGERS, k=5))}

    def make(self, depth):
        r = self.r
        if depth == 0:
            name = r.choice(list(self.inputs))
            return name, *self.inputs[name]
        left, right, op = self.make(depth - 1), self.make(r.randint(0, depth - 1)), r.choice(["+", "-", "*", "/", "MOD"])
        text = f"({left[0]} {op} {right[0]})"
        holders = [t for t in ("SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "LINT", "ULINT")
                   if all(ends(t)[0] <= v <= ends(t)[1] for k in (left[1], right[1]) for v in ends(k))]
        if not holders:
            return text, None, None
        kind, a, b = holders[0], left[2], right[2]
        if FAULT in (a, b) or op in ("/", "MOD") and b == 0:
            return text, kind, FAULT
        q = math.trunc(Fraction(a, b)) if b else 0
        value = {"+": a + b, "-": a - b, "*": a * b, "/": q, "MOD": a - b * q}[op]
        return text, kind, value if ends(kind)[0] <= value <= ends(kind)[1] else FAULT


def test_random_mixed_expressions():
    seen = {"value": 0, FAULT: 0, "refused": 0}
    for seed in range(1500):
        author = Expression(seed)
        try:
            text, kind, want = author.make(3)
        except (TypeError, KeyError):  # a part has no common type, so the whole has none
            text, kind, want = None, None, None
        if text is None:
            seen["refused"] += 1
            continue
        declared = " ".join(f"{n} : {k};" for n, (k, _) in author.inputs.items())
        if kind is None:
            with pytest.raises(PlcError) as error:
                build(f"PROGRAM P VAR_INPUT {declared} END_VAR VAR_OUTPUT X : LINT; END_VAR X := {text}; END_PROGRAM")
            assert error.value.code == "TYPE_MISMATCH"
            seen["refused"] += 1
            continue
        got = runner(declared, kind, text)(**{n: v for n, (_, v) in author.inputs.items()})
        assert got == want if want != FAULT else got in ("INT_OVERFLOW", "DIVIDE_BY_ZERO"), (text, author.inputs)
        seen[FAULT if want == FAULT else "value"] += 1
    assert seen["value"] > 300 and seen[FAULT] > 200, seen
