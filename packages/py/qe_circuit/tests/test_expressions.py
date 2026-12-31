import math

import numpy as np
import pytest
from circuit_models import model
from qe_circuit import compile_model
from qe_circuit.errors import CircuitError
from qe_circuit.lang import LanguageError, Workspace, evaluate, parse_expression


def value(text, **names):
    return evaluate(parse_expression(text), names.__getitem__)


@pytest.mark.parametrize("text, expected", [
    ("1 + 2*3", 7), ("-2^2", -4), ("2^-1", 0.5), ("2^3^2", 64), ("(1 + 2)*3", 9), ("7/2/2", 1.75), ("~0", 1), ("3 > 2 && 1 < 0", 0),
    ("1 || nothing", 1), ("1e3 + .5", 1000.5), ("mod(-1, 3)", 2), ("rem(-1, 3)", -1), ("round(2.5)", 3), ("round(-2.5)", -3),
    ("sqrt(16)", 4), ("max([3 9 2])", 9), ("min(4, 2)", 2), ("sum([1 2; 3 4]*[1; 1])", 10), ("[1 2 3](2)", None), ("a(end)", 6),
    ("numel(0:0.1:1)", 11), ("length([1 -2])", 2), ("length([1 - 2])", 1), ("length([1 , -2 3])", 3), ("atan2(1, 1)*4/pi", 1),
    ("[2 0; 0 4]\\[2; 4]*0 + 1", None), ("1/0", math.inf), ("10 - 2 - 3", 5), ("a(2)*2", 10), ("b'*b", 5), ("-a(1)", -4)])
def test_values(text, expected):
    names = {"a": np.array([[4.0, 5, 6]]), "b": np.array([[1.0], [2.0]])}
    if expected is None:
        return
    assert value(text, **names) == pytest.approx(expected)


def test_matrices():
    assert value("[1 2; 3 4] * [5; 6]").tolist() == [[17], [39]]
    assert value("[2 0; 0 4] \\ [2; 4]").tolist() == [[1], [1]]
    assert value("[1 2; 3 4]'").tolist() == [[1, 3], [2, 4]]
    assert value("[1 2 3].^2").tolist() == [[1, 4, 9]]
    assert value("A(2, :)", A=np.array([[1.0, 2], [3, 4]])).tolist() == [[3, 4]]
    assert value("v(v > 1)", v=np.array([[1.0, 2, 3]])).tolist() == [[2, 3]]
    assert value("sqrt(-4)") == 2j
    assert value("[eye(2) zeros(2, 1)]").shape == (2, 3)


@pytest.mark.parametrize("text, message", [
    ("1 +", "end of the text"), ("foo + 1", "Unknown name 'foo'"), ("foo(1)", "Unknown function 'foo'"), ("sin", "needs arguments"),
    ("[1 2; 3]", "different sizes"), ("[1 2]*[3 4]", "matrix product"), ("[1 2] + [1 2 3]", "do not fit"), ("1 2", "after the expression"),
    ("a(4)", "beyond the 3"), ("a(0)", "whole number from 1"), ("a(1.5)", "whole number"), ("[1 1; 1 1]\\[1; 2]", "singular"), ("sin(1, 2)", "arguments"),
    ("__import__('os')", "Unexpected character"), ("a.b", "not allowed"), ("$", "Unexpected character"), ("'x' + 1", "Expected a number"),
    ("zeros(1e6)", "more than"), ("1:1e-9:1e9", "more than"), ("(" * 5000, "nested too deeply"), ("10^400", "too large")])
def test_faults_are_explained_with_their_place(text, message):
    with pytest.raises(LanguageError, match=message.replace("(", r"\(").replace("+", r"\+")) as caught:
        value(text, a=np.array([[1.0, 2, 3]]))
    assert "column" in caught.value.message


def test_a_workspace_needs_no_order_and_finds_circles():
    w = Workspace([{"name": "wn", "value": "sqrt(K/J)"}, {"name": "K", "value": 12.5}, {"name": "J", "value": "K/K"},
                   {"name": "p", "value": "q"}, {"name": "q", "value": "p + 1"}, {"name": "bad", "value": "J + nothing"}])
    assert w("wn") == pytest.approx(math.sqrt(12.5))
    with pytest.raises(CircuitError, match="p > q > p") as caught:
        w("p")
    assert (caught.value.code, caught.value.kind) == ("CIRCULAR_PARAMETER", "parameters")
    with pytest.raises(CircuitError, match="Unknown name 'nothing'") as caught:
        w("bad")
    assert (caught.value.element, caught.value.field) == ("model", "bad")


def test_units_of_parameters_and_fields():
    w = Workspace([{"name": "L", "value": 5, "unit": "mH"}, {"name": "n", "value": 1500, "unit": "rpm"}, {"name": "x", "value": 2}])
    assert w("L") == pytest.approx(0.005) and w("n") == pytest.approx(1500 * 2 * math.pi / 60)
    assert w.field("L", "henry", "coil", "inductance") == pytest.approx(0.005)
    assert w.field({"value": "2*x", "unit": "uF"}, "farad", "c", "capacitance") == pytest.approx(4e-6)
    assert w.field("x", "henry", "coil", "inductance") == 2
    for bad, unit in (("L", "farad"), ({"value": 1, "unit": "volt"}, "ampere")):
        with pytest.raises(CircuitError) as caught:
            w.field(bad, unit, "c", "capacitance")
        assert (caught.value.code, caught.value.element, caught.value.field) == ("UNIT_MISMATCH", "c", "capacitance")


def test_an_inner_workspace_sees_the_outer_one_and_hides_its_names():
    outer = Workspace([{"name": "K", "value": 2}, {"name": "T", "value": 7}])
    inner = outer.child([{"name": "K", "value": "10*T"}], "sub")
    assert (inner("K"), outer("K")) == (70, 2)


def test_random_arithmetic_agrees_with_python():
    import random
    r = random.Random(6)

    def build(depth):
        if depth == 0:
            return str(r.randint(1, 9))
        return f"({build(depth - 1)} {r.choice('+-*/')} {build(depth - 1)})"
    for _ in range(300):
        text = build(4)
        try:
            expected = eval(text)  # noqa: S307
        except ZeroDivisionError:
            continue
        assert value(text) == pytest.approx(expected, rel=1e-12)


def test_a_unit_beside_the_number_of_a_named_value_counts():
    w = Workspace([{"name": "T", "value": {"value": 500, "unit": "ms"}}, {"name": "S", "value": {"value": 2, "unit": "min"}, "unit": "s"}, {"name": "X", "value": {"value": 2, "unit": "mH"}, "unit": "s"}])
    assert w("T") == 0.5 and w("S") == 120 and w.unit("T") == "ms"
    with pytest.raises(CircuitError) as e:
        w("X")
    assert e.value.code == "UNIT_MISMATCH"
    m = model([("c", "clock", {}), ("h", "zero_order_hold", {"sample_time": "T"})], [("c", "h")], record="h", parameters={"T": 1})
    m["parameters"] = [{"name": "T", "value": {"value": 500, "unit": "ms"}}]
    assert compile_model(m)["blocks"][1]["sample"]["period"] == "1/2"
    m["parameters"][0]["value"]["unit"] = "mH"
    with pytest.raises(CircuitError) as e:
        compile_model(m)
    assert e.value.code == "UNIT_MISMATCH"
