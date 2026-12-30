"""Declared limits, exact literals and REAL overflow (WP-2.6 acceptance).

Expected values are worked by hand: 1.001 s is 1001 ms; the largest finite binary32 value is
(2 - 2**-23) * 2**127, about 3.4028235e38; 1e38 multiplied by itself nine times is 1e342, which no
IEEE 754 binary64 intermediate can hold (its largest value is about 1.8e308).
"""
from __future__ import annotations

import pytest
from qe_plc import run_program
from qe_plc.lexer import MAX_DIGITS, time_literal_ms
from qe_plc.parser import MAX_EXPRESSION_DEPTH, MAX_EXPRESSION_NESTING, MAX_IF_NESTING


def run(body):
    source = f"PROGRAM P\nVAR X : INT; R : REAL; B : BOOL; END_VAR\n{body}\nEND_PROGRAM"
    return run_program(source, period_ms=10, duration_ms=10)


def fault(body):
    result = run(body)
    assert result["status"] == "failed" and result["scans"] == []
    item = result["diagnostics"][0]
    return item["code"], item["element_ref"]["field"]


def parens(count):
    return "X := " + "(" * count + "1" + ")" * count + ";"


def chain(operators):
    return "X := " + "+".join(["0"] * (operators + 1)) + ";"


def ifs(count):
    return "IF TRUE THEN " * count + "X := 1;" + " END_IF;" * count


@pytest.mark.parametrize("make,limit,code,column", [
    # "X := " takes five characters, so parenthesis n stands in column 5 + n.
    (parens, MAX_EXPRESSION_NESTING, "NESTING_LIMIT", 5 + MAX_EXPRESSION_NESTING + 1),
    # Operator n of 0+0+0 stands in column 5 + 2n.
    (chain, MAX_EXPRESSION_DEPTH - 1, "EXPRESSION_LIMIT", 5 + 2 * MAX_EXPRESSION_DEPTH),
    # "IF TRUE THEN " takes 13 characters, so IF n starts in column 13(n - 1) + 1.
    (ifs, MAX_IF_NESTING, "NESTING_LIMIT", 13 * MAX_IF_NESTING + 1),
])
def test_each_limit_is_exact_and_names_its_position(make, limit, code, column):
    assert run(make(limit))["status"] == "success"
    assert fault(make(limit + 1)) == (code, f"source:3:{column}")
    assert fault(make(20_000))[0] == code


def test_every_limit_at_once_still_runs():
    n = MAX_EXPRESSION_NESTING
    inner = "X := " + "(" * n + chain(MAX_EXPRESSION_DEPTH - 1)[5:-1] + ")" * n + ";"
    body = "IF TRUE THEN " * MAX_IF_NESTING + inner + " END_IF;" * MAX_IF_NESTING
    assert run(body)["status"] == "success"


def test_nesting_is_counted_per_place_not_in_total():
    assert run("X := " + "+".join(["((1))"] * 100) + ";")["status"] == "success"
    assert run((ifs(2) + "\n") * 100)["status"] == "success"


def test_every_whole_millisecond_literal_is_exact():
    # 1.001 s was refused before: 1.001 * 1000 is 1000.9999999999999 in floating point.
    for ms in range(10_000):
        assert time_literal_ms(f"{ms // 1000}.{ms % 1000:03d}s", "", 1, 1) == ms
    assert time_literal_ms("1m2.003s", "-", 1, 1) == -62_003


@pytest.mark.parametrize("body,code", [
    ("B := T#0.0001s = T#0ms;", "TIME_PRECISION"),
    ("B := T#2147483648ms > T#0ms;", "TIME_OVERFLOW"),
    ("B := T#" + "9" * 5000 + "ms > T#0ms;", "LITERAL_LENGTH"),
    ("B := " + "9" * 5000 + " > 1;", "LITERAL_LENGTH"),
    ("B := " + "9" * MAX_DIGITS + " > 1;", "INT_OVERFLOW"),
    ("B := 1.0e999 > 1.0;", "REAL_RANGE"),
    ("B := 3.5e38 > 1.0;", "REAL_RANGE"),
])
def test_literals_outside_their_type_name_line_and_column(body, code):
    assert fault(body) == (code, "source:3:6")


def test_leading_zeros_and_the_largest_real_are_accepted():
    result = run("X := " + "0" * 5000 + "7;\nR := 3.4028234663852886e38;")
    assert result["status"] == "success"
    assert [step["value"] for step in result["scans"][0]["steps"]] == [7, (2 - 2**-23) * 2.0**127]


def test_an_intermediate_overflow_never_looks_like_a_valid_comparison():
    # Before the fix the product became infinity, "infinity > 1" was TRUE and the run was a success.
    product = "*".join(["1.0e38"] * 9)
    assert fault(f"B := {product} > 1.0;")[0] == "REAL_RANGE"
    assert fault(f"B := ({product}) - ({product}) = 0.0;")[0] == "REAL_RANGE"
