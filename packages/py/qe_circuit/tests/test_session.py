"""The command window (WP-6.20): the language, its commands, and what it refuses."""
import json
import math
import time
from pathlib import Path

import numpy as np
import pytest
from qe_circuit.__main__ import main
from qe_circuit.lang.evaluate import LanguageError
from qe_circuit.lang.session import Session

EXAMPLES = Path(__file__).resolve().parents[4] / "examples/circuit"


def run(text, **options):
    s = Session(**options)
    s.run(text)
    return s


def value(text, name="ans"):
    return run(text).variables[name]


def fails(text, code="LANGUAGE", **options):
    with pytest.raises(LanguageError) as e:
        run(text, **options)
    assert code in (None, e.value.code), e.value
    return e.value


# ---- statements -------------------------------------------------------------------------------------------------------------------


def test_assignment_and_what_is_shown():
    s = run("a = 3\nb = a + 1;\na * b\nc = [1 2; 3 4]")
    assert [o.text for o in s.outputs] == ["a = 3", "ans = 12", "c =\n  1  2\n  3  4"] and s.variables["b"] == 4


def test_loops_and_branches():
    assert value("s = 0; for k = 1:10, if mod(k, 2) == 0, continue, end, if k > 7, break, end, s = s + k; end", "s") == 1 + 3 + 5 + 7
    assert value("n = 27; c = 0; while n ~= 1\n if mod(n, 2)\n n = 3*n + 1;\n else\n n = n/2;\n end\n c = c + 1;\nend", "c") == 111      # Collatz
    assert value("x = 5; if x < 3, y = 1; elseif x < 6, y = 2; else, y = 3; end", "y") == 2
    assert value("t = 0; for v = [1 2; 3 4], t = t + v(1)*v(2); end", "t") == 1 * 3 + 2 * 4


def test_functions_results_and_recursion():
    s = run("""
        [s, p] = both(3, 4);
        f = fact(6);
        only = both(1, 2);
        [~, q] = both(5, 6);
        function [s, p] = both(a, b)
          s = a + b;
          p = a * b;
        end
        function r = fact(n)
          if n <= 1
            r = 1; return
          end
          r = n * fact(n - 1);
        end""")
    assert [s.variables[k] for k in "spfq"] == [7, 12, 720, 30] and s.variables["only"] == 3 and "a" not in s.variables


def test_functions_as_values():
    assert value("k = 3; f = @(x) k*x^2; k = 100; f(2)") == 12              # the value of k at the moment of writing
    assert value("g = @sin; g(0)") == 0
    assert value("fzero(@(x) cos(x) - x, 1)") == pytest.approx(0.7390851332151607, abs=1e-12)
    assert value("integral(@(x) exp(-x^2), 0, 3)") == pytest.approx(math.sqrt(math.pi) / 2 * math.erf(3), rel=1e-12)


def test_writing_into_a_matrix():
    assert value("a = zeros(2, 2); b = a; a(1, 2) = 5; a(3, 3) = 1;", "a").tolist() == [[0, 5, 0], [0, 0, 0], [0, 0, 1]]
    assert value("a = zeros(2, 2); b = a; a(1, 2) = 5;", "b").tolist() == [[0, 0], [0, 0]]
    assert value("a = [1 2; 3 4]; a(2, :) = [7 8]; a(:, 1) = 0;", "a").tolist() == [[0, 2], [0, 8]]
    assert value("for k = 1:4, x(k) = k^2; end", "x").tolist() == [[1, 4, 9, 16]]
    assert value("x = [1; 2]; x(3) = 9;", "x").tolist() == [[1], [2], [9]]
    assert value("a = [1 2; 3 4]; a(a > 2) = 0;", "a").tolist() == [[1, 2], [0, 0]]
    assert "does not fit" in fails("a = zeros(2,2); a(1, :) = [1 2 3];").message


def test_text_and_forms():
    s = run("fprintf('%d of %.2f %s\\n', 3, pi, 'units'); x = sprintf('%g, ', [1 2 3]); disp([1 2]); disp('hi'); y = ['a' 'b' num2str(2.5)];")
    assert [o.text for o in s.outputs] == ["3 of 3.14 units\n", "  1  2", "hi"]
    assert s.variables["x"] == "1, 2, 3, " and s.variables["y"] == "ab2.5"


def test_multiple_results_of_commands():
    s = run("[m, i] = max([3 9 4]); [r, c] = size(ones(2, 5)); [v, d] = eig([2 0; 0 3]); [q, w] = sort([3 1 2]);")
    assert (s.variables["m"], s.variables["i"], s.variables["r"], s.variables["c"]) == (9, 2, 2, 5)
    assert np.diag(s.variables["d"]).tolist() == [2, 3] and s.variables["w"].tolist() == [[2, 3, 1]]


# ---- control work -------------------------------------------------------------------------------------------------------------------------


def test_a_loop_by_hand_and_by_command():
    s = run("""
        s = tf('s');
        g = 10 / (s * (s + 1) * (0.2*s + 1));
        [gm, pm, wg, wp] = margin(g);
        t = feedback(g, 1);
        stable = isstable(t);
        p = pole(tf([1], [1 3 2]));""")
    # phase = -180 where w^2 = 1/0.2, and there |g| = 10 / (w sqrt(1+w^2) sqrt(1+0.04 w^2)) = 10/6
    assert s.variables["wg"] == pytest.approx(math.sqrt(5), rel=1e-8) and s.variables["gm"] == pytest.approx(0.6, rel=1e-8)
    assert s.variables["stable"] is False and sorted(np.ravel(s.variables["p"])) == pytest.approx([-2, -1])


def test_the_variable_s_is_a_step_and_not_a_system():
    s = run("s = tf('s')\nz = tf('z', [], 0.1); d = (z + 1) / (z^2 - 0.5*z); g = (s + 2) / (s^2 + 3*s + 5); one = g / g; p = 3 + 2/s + 0.5*s/(1 + 0.05*s);")
    assert "s" in s.outputs[0].text and s.variables["d"].dt == 0.1 and np.ravel(s.variables["d"].poles()) == pytest.approx([0, 0.5])
    assert s.variables["g"].at(1j)[0, 0] == pytest.approx((1j + 2) / (4 + 3j)) and s.variables["one"].at(3)[0, 0] == pytest.approx(1)
    assert s.variables["p"].at(1j)[0, 0] == pytest.approx(3 + 2 / 1j + 0.5j / (1 + 0.05j))
    for text in ("step(tf('s'))", "bode(ss(1/tf(1, [1 1])))", "s = tf('s'); isstable(ss(s))"):
        assert "future values" in fails(text, "IMPROPER_TRANSFER").message
    assert "sample times differ" in fails("tf('s') * tf(1, [1 -0.5], 0.1)", "SAMPLE_TIMES").message


def test_state_space_design():
    s = run("a = [0 1; 0 0]; b = [0; 1]; [k, S, p] = lqr(a, b, eye(2), 1); kp = place(a, b, [-1+i, -1-i]); r = rank(ctrb(a, b)); d = c2d(ss(a, b, [1 0], 0), 0.1); [ad, bd] = ssdata(d);")
    assert s.variables["k"] == pytest.approx(np.array([[1, math.sqrt(3)]]), rel=1e-9)
    assert s.variables["kp"] == pytest.approx(np.array([[2, 2]]), rel=1e-9) and s.variables["r"] == 2
    assert s.variables["bd"] == pytest.approx(np.array([[0.005], [0.1]]), rel=1e-12)


def test_plots_come_as_points():
    s = run("step(tf(1, [1 1]), 5)\nbode(tf(1, [1 1]))\nrlocus(tf(1, [1 1 0]))\nplot(0:2, [1 4 9])\nnyquist(tf(1, [1 1]))\nnichols(tf(1, [1 1]))")
    assert [o.kind for o in s.outputs] == ["plot"] * 7
    t, y = np.array(s.outputs[0].plot["curves"][0][1]).T
    assert y == pytest.approx(1 - np.exp(-t), abs=1e-9)


def test_tuning_shows_its_working():
    s = run("p = pidtune(delayed(tf(2, [10 1]), 2), 'simc');")
    assert s.variables["p"]["K"] == pytest.approx(10 / (2 * 4)) and "K" in s.outputs[0].text


def test_drawn_models_in_the_window():
    model = json.loads((EXAMPLES / "servo-position-loop.json").read_text())
    s = run("g = minreal(linearise('servo', 'controller', 'angle', 'angle')); p = pole(g); [t, y] = sim('servo');", models={"servo": model})
    assert sorted(np.ravel(s.variables["p"]).real) == pytest.approx([-2.4375, 0], abs=1e-9) and s.variables["t"][-1, 0] > 0
    assert "there are: servo" in fails("sim('other')", None, models={"servo": model}).message


def test_the_tuning_example_runs_from_the_terminal(tmp_path, capsys):
    assert main(["script", str(EXAMPLES / "motor-loop-tuning.qm"), "--model", str(EXAMPLES / "servo-position-loop.json"), "--out", str(tmp_path)]) == 0
    assert "phase margin 60 deg at 6 rad/s" in capsys.readouterr().out and (tmp_path / "plot-1.svg").exists()
    (tmp_path / "bad.qm").write_text("a = 1\nb = undefined_thing(a)\n")
    assert main(["script", str(tmp_path / "bad.qm")]) == 1
    out = capsys.readouterr()
    assert "a = 1" in out.out and "line 2" in out.err


# ---- refusals ----------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["system('ls')", "eval('1')", "fopen('x')", "__import__('os')", "x = pi.__class__", "load('x')", "exec('1')", "a.b.c", "python('1')"])
def test_there_is_no_way_out(text):
    fails(text, None)


def test_an_unknown_command_is_named_with_similar_ones():
    e = fails("x = 1;\ny = marign(tf(1, [1 1]))", "UNKNOWN_NAME")
    assert e.position == (2, 5) and "margin" in e.message


@pytest.mark.parametrize("text, code", [
    ("while 1, end", "STEP_LIMIT"), ("k = 0; while true, k = k + 1; end", "STEP_LIMIT"),
    ("function f(), f(); end\nf()", "CALL_LIMIT"), ("f = @(g) g(g); f(f)", "CALL_LIMIT"),
    ("for k = 1:100000, disp(k); end", "OUTPUT_LIMIT"),
])
def test_programs_without_end_are_stopped(text, code):
    s = Session(max_steps=200_000)
    with pytest.raises(LanguageError) as e:
        s.run(text)
    assert e.value.code == code


def test_the_time_limit_holds():
    begin = time.monotonic()
    fails("a = ones(600, 600); while true, b = a * a; end", "TIME_LIMIT", max_seconds=0.5)
    assert time.monotonic() - begin < 5


@pytest.mark.parametrize("text", ["zeros(1e5, 1e5)", "ones(3000,1) * ones(1,3000)", "x = 1:1e9;", "a(1e9) = 1;", "repmat(ones(1000), 1000, 1000)", "kron(ones(1000), ones(1000))", "linspace(0, 1, 1e12)",
                                  "ones(3000,1) + ones(1,3000)", "sprintf('%999999999d', 1)", "s = 'aaaaaaaaaaaaaaaa'; for k = 1:60, s = [s s]; end",
                                  "g = tf(1, [1 1]); for k = 1:40, g = g * g; end", "tf(1, ones(1, 20000))", "roots(ones(1, 20000))", "diag(ones(1, 100000))", "x = ones(2000, 2000); y = [x x x x x x x x];",
                                  "x = ones(2000, 2000); inv(x);", "x = ones(2000, 2000); x ^ 3;", "sprintf('%99.99f', ones(1, 1e6))", "pade(1, 1e6)", "step(ss(-eye(900), ones(900,1), ones(1,900), 0))",
                                  "function r = f(n), a = ones(2000, 2000); b = a + n; r = f(n + 1); end\nf(1)"])
def test_memory_is_bounded(text):
    begin = time.monotonic()
    try:
        run(text, max_seconds=5)
    except LanguageError:
        pass
    else:
        assert "sprintf" in text       # a width of more than three digits is not a form, the text stays as it is
    assert time.monotonic() - begin < 5


@pytest.mark.parametrize("text, part", [
    ("if 1, x = 2;", "no end"), ("end", "without a beginning"), ("else", "without a beginning"), ("break", "inside a loop"), ("x = 1 2", "after the statement"),
    ("for = 3, end", "loop variable"), ("[a, b] = 5;", "2 results"), ("x = [1 2; 3];", None), ("x = [1 2](5)", None), ("step(3, 4, 5, 6)", "Use: step"),
    ("[1 2; 3 4] ^ inf", "whole exponent"), ("x = 1:3; x(inf)", None), ("zeros(-1, 2)", None), ("x = nan; for k = 1:x, end", None),
    ("x = disp(1)", "no value"), ("tf('q')", "tf('s')"), ("ss([1 2], 1, 1)", None), ("place([1 0; 0 1], [1; 1], [-1 -2])", None), ("x = 'a' * 2", None), ("x.y = 1", None),
])
def test_faults_have_a_sentence(text, part):
    e = fails(text, None)
    assert part is None or part in e.message, e.message
    assert "Traceback" not in e.message and "NoneType" not in e.message


def test_long_work_inside_one_command_meets_the_limits():
    assert "at most 200000" in fails("step(tf(1, [1 -0.5], 0.000001), 100)", "RESPONSE_LENGTH").message
    fails("y = step(tf(1, [1 -0.5], 0.001), 100);", "STEP_LIMIT", max_steps=50_000)
    begin = time.monotonic()
    fails("a = -diag(1:250); g = ss(a, ones(250, 1), ones(1, 250), 0); h = freqresp(g, linspace(1, 9, 20000));", "TIME_LIMIT", max_seconds=1)
    assert time.monotonic() - begin < 4


def test_the_window_names_the_limit_of_stability():
    s = run("g = delayed(tf(sqrt(2), [1 1]), 3*pi/4); margin(g)\nmargin(delayed(tf(sqrt(2), [1 1]), 2))")
    assert "closed loop: at the limit of stability, not stable" in s.outputs[0].text and s.outputs[1].text.endswith("closed loop: stable")
