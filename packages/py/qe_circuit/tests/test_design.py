"""Linear systems and design. References: python-control (stored), exact formulas, and defining equations."""
import contextlib
import json
import math
import time
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from circuit_models import model, simulate, system
from qe_circuit import CircuitError
from qe_circuit.design import (
    LTI,
    analysis,
    bandwidth,
    bode,
    c2d,
    d2c,
    feedback,
    frequency_response,
    impulse,
    linear,
    margins,
    methods,
    nyquist,
    root_locus,
    series,
    ss,
    step,
    tf,
    zpk,
)
from qe_circuit.design import methods as m
from qe_circuit.design.analysis import (
    breakaway,
    closed_loop_stable,
    closed_loop_state,
    encirclements,
)
from qe_circuit.design.linear import pade
from qe_circuit.design.linearise import linearise, operating_point

REF = json.loads((Path(__file__).parent / "data" / "control-reference.json").read_text())
SYSTEMS = REF["systems"]


def cplx(rows):
    return np.array([complex(*r) for r in rows])


@pytest.mark.parametrize("name", SYSTEMS)
@pytest.mark.parametrize("view", ["polynomials", "matrices"])
def test_against_python_control(name, view):
    r = SYSTEMS[name]
    g = tf(r["num"], r["den"])
    if view == "matrices":
        g = LTI(g.a, g.b, g.c, g.d)
        assert g.conversion_error() < 1e-9
    assert frequency_response(g, r["w"]) == pytest.approx(cplx(r["h"]), rel=1e-9)
    closed = feedback(g)
    assert np.sort_complex(closed.poles()) == pytest.approx(cplx(r["closed_poles"]), rel=1e-7)
    assert closed.stable() == r["stable"] == closed_loop_stable(g)
    t = np.array(r["t"])
    assert np.interp(t, *step(closed, 6, 6001)) == pytest.approx(np.array(r["step"]), rel=1e-5, abs=1e-6)
    assert np.interp(t, *impulse(g, 6, 6001)) == pytest.approx(np.array(r["impulse"]), rel=1e-5, abs=1e-5)
    for method, key in (("zoh", "zoh"), ("tustin", "tustin")):
        sampled = c2d(g, 0.1, method)
        num, den = sampled.polynomials()
        want_num, want_den = (np.array(p) / r[key][1][0] for p in r[key])
        assert den == pytest.approx(want_den, abs=1e-9) and np.pad(num, (len(den) - len(num), 0)) == pytest.approx(np.pad(want_num, (len(den) - len(want_num), 0)), abs=1e-9)
        assert frequency_response(d2c(sampled, method), r["w"]) == pytest.approx(cplx(r["h"]), rel=1e-6)
    s = margins(g)
    if r["gm"]:
        assert any(q["margin"] == pytest.approx(r["gm"], rel=1e-6) and q["frequency"] == pytest.approx(r["wpc"], rel=1e-6) for q in s["gain_margins"])
    if r["pm"]:
        assert any(q["margin_deg"] % 360 == pytest.approx(r["pm"] % 360, abs=1e-5) and q["frequency"] == pytest.approx(r["wgc"], rel=1e-6) for q in s["phase_margins"])
    assert s["modulus_margin"] == pytest.approx(r["sm"], rel=1e-4)


def test_systems_with_several_paths():
    r = REF["several paths"]
    a, b, c = (np.array(r[k]) for k in "abc")
    plant, ctrl = ss(a, b, c), ss(-np.eye(2), np.eye(2), 0.3 * np.eye(2), 0.1 * np.eye(2))
    assert np.sort_complex(plant.zeros()) == pytest.approx(cplx(r["zeros"]), rel=1e-7)
    assert feedback(plant, ctrl).at(2j) == pytest.approx(np.array([cplx(x) for x in r["feedback_at_2j"]]), rel=1e-9)
    assert series(plant, ctrl).at(2j) == pytest.approx(np.array([cplx(x) for x in r["series_at_2j"]]), rel=1e-9)
    assert (ctrl * plant).at(2j) == pytest.approx(series(plant, ctrl).at(2j)) and plant[1, 0].at(1j)[0, 0] == pytest.approx(plant.at(1j)[1, 0])
    q, w = np.array(r["q"]), np.array(r["r"])
    assert m.lqr(a, b, q, w)["K"] == pytest.approx(np.array(r["lqr"]), rel=1e-7) and m.lqr(a, b, q, w, dt=1)["K"] == pytest.approx(np.array(r["dlqr"]), rel=1e-7)
    assert m.kalman(a, c, q, w)["L"] == pytest.approx(np.array(r["kalman"]), rel=1e-7)


def test_arithmetic_of_systems():
    s, x = tf([1], [1, 1]), 0.7j
    g, h = tf([1, 2], [1, 3, 5]), s
    for made, value in ((g + h, g.at(x) + h.at(x)), (g - h, g.at(x) - h.at(x)), (2 * g, 2 * g.at(x)), (g * h, g.at(x) * h.at(x)), (g / h, g.at(x) / h.at(x)), (1 + g, 1 + g.at(x)),
                        (g ** 2, g.at(x) ** 2), (feedback(g, h), g.at(x) / (1 + g.at(x) * h.at(x))), (feedback(g, h, 1), g.at(x) / (1 - g.at(x) * h.at(x)))):
        assert made.at(x) == pytest.approx(value)
    assert (g / g).minimal().order == 0
    assert zpk([-1], [-2, -3], 4).polynomials()[0].tolist() == [4, 4]
    assert g.dc_gain() == pytest.approx(0.4) and tf([1], [1, 0]).dc_gain() == math.inf


def test_dead_time_stays_exact():
    g = tf([1], [1, 1], delay=0.5)
    assert g.at(2j)[0, 0] == pytest.approx(np.exp(-1j) / (1 + 2j)) and (g * g).delay == 1.0
    t, y = step(g, 3, 301)
    assert y == pytest.approx(np.where(t < 0.5, 0, 1 - np.exp(-(t - 0.5))), abs=1e-9)
    with pytest.raises(CircuitError, match="dead time"):
        feedback(g)
    sampled = c2d(g, 0.1)
    assert sampled.delay == 0.5 and closed_loop_stable(3 * sampled) and not closed_loop_stable(6 * sampled)


@pytest.mark.parametrize("order", [1, 2, 3, 6])
def test_the_fraction_for_a_dead_time_agrees_with_the_series_of_the_exponential(order):
    num, den = pade(1.0, order).polynomials()
    n, d = ([Fraction(round(v * math.factorial(2 * order) / math.factorial(order) * 1), 1) for v in reversed(p)] for p in (num, den))
    scale = d[0]
    n, d = [v / scale for v in n], [v / scale for v in d]
    # den * exp(-x) = num up to x^(2 order)
    for k in range(2 * order + 1):
        total = sum((d[i] * Fraction((-1) ** (k - i), math.factorial(k - i)) for i in range(min(k, order) + 1)), Fraction(0))
        assert float(total) == pytest.approx(float(n[k] if k <= order else 0), abs=1e-9)


def test_phase_starts_where_the_low_frequency_behaviour_puts_it():
    for g, first, last in ((tf([1], [1, 0, 0]), -180, -180), (tf([1], [1, 1, 0]), -90, -180), (tf([1], [1, 3, 3, 1]), 0, -270), (tf([-1, 1], [1, 1]), 0, -180), (tf([-2], [1, 1]), -180, -270)):
        w, size, phase = bode(g)
        assert phase[0] == pytest.approx(first, abs=3) and phase[-1] == pytest.approx(last, abs=3) and np.abs(np.diff(phase)).max() < 60
    assert bode(tf([10], [1, 0]), [1.0])[1][0] == pytest.approx(20)


def test_several_crossings_are_all_listed():
    """5 (s + 1)^2 / s^3 ... conditionally stable: the loop is stable only between two gains."""
    loop = tf([1, 2, 1], [1, 0, 0, 0])
    s = margins(3 * loop)
    factor = [g["margin"] for g in s["gain_margins"]]
    assert factor == pytest.approx([0.5 / 3], rel=1e-6) and s["closed_loop_stable"]       # may fall to 1/6, not rise to a limit
    assert not margins(0.4 * loop)["closed_loop_stable"]
    two = tf([1, 2, 1], np.polymul([1, 0, 0, 0], np.polymul([0.02, 1], [0.02, 1])))
    limits = sorted(g["margin"] for g in margins(two)["gain_margins"])
    assert len(limits) == 2
    for k, stable in ((limits[0] * 0.99, False), (limits[0] * 1.01, True), (limits[1] * 0.99, True), (limits[1] * 1.01, False)):
        assert closed_loop_stable(k * two) is stable and all(feedback(k * two).poles().real < 0) is stable


def test_a_margin_misleads_with_an_unstable_open_loop():
    loop = tf([2], [1, -1])                          # stable only when the gain stays above 1
    s = margins(loop)
    assert s["closed_loop_stable"] and s["phase_margin_deg"] == pytest.approx(60) and encirclements(loop) == -1
    weak = margins(tf([0.5], [1, -1]))
    assert not weak["closed_loop_stable"] and weak["phase_margins"] == []


def test_nyquist_count_equals_the_change_in_unstable_poles():
    rng = np.random.default_rng(3)
    for _ in range(40):
        den = np.poly(rng.normal(-0.5, 1.2, 4))
        num = rng.normal(size=3) * 5
        if rng.random() < 0.4:
            den = np.polymul(np.poly(rng.normal(-0.5, 1.2, 3)), [1, 0])
        g = tf(num, den)
        closed = feedback(g).poles()
        if np.min(np.abs(closed.real)) < 1e-3 or np.min(np.abs(g.poles().real[np.abs(g.poles()) > 1e-9])) < 1e-3:
            continue
        assert encirclements(g) == np.sum(closed.real > 0) - np.sum(g.poles().real > 1e-9)
    assert nyquist(tf([1], [1, 1]))[2] == 0


def test_dead_time_moves_the_limit_of_stability():
    """K exp(-s) / (s + 1): the limit solves tan w = -w, K = sqrt(1 + w^2)."""
    from scipy.optimize import brentq
    w = brentq(lambda v: math.tan(v) + v, 1.6, 3.1)
    ku, tu = m.ultimate(tf([1], [1, 1], delay=1))
    assert ku == pytest.approx(math.hypot(1, w), rel=1e-9) and tu == pytest.approx(2 * math.pi / w, rel=1e-9)
    for k, stable in ((ku * 0.98, True), (ku * 1.02, False)):
        assert closed_loop_stable(tf([k], [1, 1], delay=1)) is stable


def test_bandwidth_and_root_locus():
    assert bandwidth(tf([1], [2, 1])) == pytest.approx(0.5) and bandwidth(tf([1], [1, 0])) is None
    loop = tf([1], [1, 3, 2, 0])                      # s (s + 1) (s + 2)
    (point, gain), = breakaway(loop)
    assert point.real == pytest.approx(-1 + 1 / math.sqrt(3)) and gain == pytest.approx(2 / (3 * math.sqrt(3)))
    gains, branches = root_locus(loop, [0, 6])
    assert sorted(branches[1].real)[1:] == pytest.approx([0, 0], abs=1e-9) and max(branches[1].imag) == pytest.approx(math.sqrt(2))
    gains, branches = root_locus(loop)
    assert branches.sum(axis=1) == pytest.approx(-3) and np.abs(np.diff(branches, axis=0)).max() < 0.5


def test_systems_that_cannot_exist_are_refused():
    for call, code in ((lambda: tf([1, 0, 0], [1, 1]), "IMPROPER_TRANSFER"), (lambda: (1 / tf([1], [1, 1])).a, "IMPROPER_TRANSFER"), (lambda: feedback(tf([-1], [1])), "ALGEBRAIC_LOOP_NONE"),
                       (lambda: c2d(tf([1], [1, 1]), 0.1) * c2d(tf([1], [1, 1]), 0.2), "SAMPLE_TIMES"), (lambda: zpk([1j], [], 1), "LINEAR_SYSTEM"), (lambda: ss([[1, 2]], [1], [1]), "LINEAR_SYSTEM"),
                       (lambda: d2c(tf([1], [1, 0.5], 0.1)), "NO_COUNTERPART"), (lambda: m.ultimate(tf([1], [1, 1])), "NO_ULTIMATE_GAIN"), (lambda: impulse(tf([1, 0], [1, 1])), "LINEAR_SYSTEM"),
                       (lambda: m.place([[1, 0], [0, 2]], [[1], [0]], [-1, -2]), "NOT_CONTROLLABLE"), (lambda: m.lqr([[1.0, 0], [0, 2]], [[1], [0]], np.eye(2), [[1]]), "NO_RICCATI")):
        with pytest.raises(CircuitError) as caught:
            call()
        assert caught.value.code == code


def test_hidden_states_disappear():
    a = np.diag([-1.0, -2, -3, -4])
    g = ss(a, [[1], [1], [0], [1]], [[1, 0, 1, 2]])           # state 2 is not seen, state 3 not reached
    assert g.minimal().order == 2 and g.minimal().at(1j) == pytest.approx(g.at(1j))


# ---- design --------------------------------------------------------------------------------------------------------------------------


def test_tuning_rules_against_the_loops_they_promise():
    process = tf([2], [5, 1], delay=1)
    p = m.lambda_tuning(2, 5, 1, closed_loop=2)
    loop = m.pid_system(p["K"], p["Ti"]) * process
    t, y = step(loop, 20)                                  # K Kp exp(-s) / (Ti s): the promised open loop is 1 / ((2 + 1) s) with dead time
    assert complex(frequency_response(loop, 0.3)[0]) == pytest.approx(np.exp(-0.3j) / (3 * 0.3j))
    for rule in (m.simc(2, 5, 1), m.amigo(2, 5, 1), m.amigo(2, 5, 1, "PID"), m.lambda_tuning(2, 5, 1, kind="PID"), m.ziegler_nichols_frequency(*m.ultimate(process))):
        s = margins(m.pid_system(rule["K"], rule["Ti"], rule["Td"]) * process)
        assert s["closed_loop_stable"] and rule.working and rule.source
    assert margins(m.pid_system(*[m.amigo(2, 5, 1)[k] for k in ("K", "Ti")]) * process)["modulus_margin"] > 1 / 1.45      # built for a largest sensitivity of 1.4
    assert m.simc(1, 100, 1)["Ti"] == 8


def test_reaction_curve_of_a_known_process():
    r = m.reaction_curve(tf([3], [4, 1], delay=2))
    assert (r["gain"], r["tau"], r["theta"]) == pytest.approx((3, 4, 2), rel=1e-2) and r["L"] == pytest.approx(2, rel=1e-2) and r["a"] == pytest.approx(1.5, rel=1e-2)
    t = np.linspace(0, 40, 4001)
    r = m.reaction_curve(t=t, y=10 + 6 * np.where(t > 2, 1 - np.exp(-(t - 2) / 4), 0), size=2)
    assert (r["gain"], r["tau"], r["theta"]) == pytest.approx((3, 4, 2), rel=1e-2)


def test_lead_and_lag_give_the_margin_they_were_asked_for():
    g = tf([4], [1, 2, 0])
    c = m.lead(g, 50, 5.0)["system"]
    s = margins(c * g)
    assert s["phase_margin_deg"] == pytest.approx(50, abs=1e-6) and s["gain_crossover"] == pytest.approx(5.0)
    g = tf([1], [0.5, 1.5, 1, 0])
    p = m.lag(g, 40, 5.0)
    s = margins(p["system"] * g)
    assert 40 <= s["phase_margin_deg"] < 46 and s["closed_loop_stable"]
    s = 1e-6
    assert abs(s * (p["system"] * g).at(s)[0, 0]) == pytest.approx(5.0, rel=1e-3)      # the velocity constant asked for
    with pytest.raises(CircuitError, match="turn the phase"):
        m.lead(tf([1], [1, 3, 3, 1]), 60, 10)


def test_state_feedback_and_observer_put_the_poles_where_asked():
    rng = np.random.default_rng(2)
    a, b, c = rng.normal(size=(4, 4)), rng.normal(size=(4, 1)), rng.normal(size=(1, 4))
    want = np.array([-1 + 2j, -1 - 2j, -3, -5])
    k, gain = m.place(a, b, want)["K"], m.observer(a, c, want * 3)["L"]
    assert np.sort_complex(np.linalg.eigvals(a - b @ k)) == pytest.approx(np.sort_complex(want), abs=1e-7)
    plant = ss(a, b, c)
    whole = feedback(plant, m.output_feedback(plant, k, gain))
    assert np.poly(whole.poles()) == pytest.approx(np.poly(np.concatenate([want, 3 * want])), rel=1e-6)       # separation of both designs


def test_lqr_beats_its_neighbours():
    a, b, q, r = np.array([[0, 1.0], [2, -1]]), np.array([[0], [1.0]]), np.diag([3.0, 1]), np.array([[0.5]])
    k = m.lqr(a, b, q, r)["K"]
    from scipy.linalg import solve_continuous_lyapunov

    def cost(k):
        f = a - b @ k
        return np.trace(solve_continuous_lyapunov(f.T, -(q + k.T @ r @ k)))
    assert all(cost(k) < cost(k + d) for d in np.array([[[0.01, 0]], [[-0.01, 0]], [[0, 0.01]], [[0, -0.01]]]))


# ---- linearisation -----------------------------------------------------------------------------------------------------------------------


def pendulum(torque=0.0, **solver):
    """x'' = -9.81 sin x - 0.5 x' + u, held at an angle by a constant torque."""
    return model([("u", "constant", {"value": torque}), ("f", "function", {"expression": "-9.81*sin(x) - 0.5*v + u", "inputs": "x, v, u"}), ("v", "integrator", {}), ("x", "integrator", {"initial": 0.1})],
                 [("u", "f.u"), ("f", "v"), ("v", "x f.v"), ("x", "f.x")], record="x v", **solver)


def test_linear_model_of_a_pendulum_at_its_resting_angle():
    p = pendulum(9.81 * 0.5)
    angle = math.asin(0.5)
    found = linearise(p, "u", ["x", "v"])
    assert found.states == ["main/v.x", "main/x.x"] and operating_point(p).state.x == pytest.approx([0, angle], abs=1e-9)
    assert found.system.a == pytest.approx(np.array([[-0.5, -9.81 * math.cos(angle)], [1, 0]]), abs=1e-7) and found.system.b.ravel() == pytest.approx([1, 0], abs=1e-7)


def test_the_linear_model_predicts_a_small_step_of_the_full_one():
    base = 9.81 * 0.5
    small = pendulum(base + 0.01, stop_s=3, relative_tolerance=1e-10, absolute_tolerance=1e-12)
    small["systems"][0]["elements"][3]["parameters"]["initial"] = math.asin(0.5)
    rows, _ = simulate(small)
    t, y = step(linearise(pendulum(base), "u", "x").system, 3, 3001)
    for at, x, _ in rows:
        assert x - math.asin(0.5) == pytest.approx(0.01 * np.interp(at, t, y), abs=2e-6)


def test_a_loop_cut_open_gives_the_loop_itself():
    loop = model([("r", "constant", {"value": 0}), ("e", "sum", {"signs": "+-"}), ("c", "gain", {"gain": 6}), ("g", "transfer_function", {"numerator": [1], "denominator": [1, 3, 2]})],
                 [("r", "e.in1"), ("e", "c"), ("c", "g"), ("g", "e.in2")], record="g")
    closed, opened = linearise(loop, "r", "g").system, linearise(loop, "e", "g", open_at="g")
    x = 1.3j
    want = 6 / (x * x + 3 * x + 2)
    assert closed.at(x)[0, 0] == pytest.approx(want / (1 + want), abs=1e-7)
    assert opened.system.at(x)[0, 0] == pytest.approx(want, abs=1e-7)


def test_modes_are_named_and_what_has_no_linear_model_is_refused():
    parts = [("u", "constant", {"value": 0.2}), ("l", "saturation", {}), ("g", "transfer_function", {})]
    found = linearise(model(parts, [("u", "l"), ("l", "g")], record="g"), "u", "g")
    assert found.system.dc_gain() == pytest.approx(1) and "main/l (saturation) has corners" in found.notes[0]
    parts[0] = ("u", "constant", {"value": 5})
    assert linearise(model(parts, [("u", "l"), ("l", "g")], record="g"), "u", "g").system.dc_gain() == pytest.approx(0)
    for block, code in ((("l", "zero_order_hold", {"sample_time": 1}), "NOT_LINEARISED"), (("l", "transport_delay", {"delay": 1}), "NOT_LINEARISED")):
        with pytest.raises(CircuitError) as caught:
            linearise(model([parts[0], block, parts[2]], [("u", "l"), ("l", "g")], record="g"), "u", "g")
        assert (caught.value.code, caught.value.element) == (code, "main/l")
    with pytest.raises(CircuitError) as caught:
        linearise(model([("u", "constant", {}), ("i", "integrator", {})], [("u", "i")], record="i"), "u", "i")
    assert caught.value.code == "NO_OPERATING_POINT" and caught.value.element == "main/i"
    assert linearise(model([("u", "constant", {}), ("i", "integrator", {})], [("u", "i")], record="i"), "u", "i", time=0.5).system.a == 0


def test_a_line_inside_a_subsystem_can_be_named():
    inner = system([("x", "inport", {}), ("g", "gain", {"gain": 3}), ("y", "outport", {})], [("x", "g"), ("g", "y")], name="amp")
    found = linearise(model([("u", "constant", {}), ("a", "subsystem", {"system": "amp"}), ("f", "transfer_function", {})], [("u", "a.x"), ("a.y", "f")], systems=[inner], record="f"), "u", "main/a/g.out")
    assert found.system.d == pytest.approx(3)


# ---- found by review ------------------------------------------------------------------------------------------------------------------


def test_stability_of_a_loop_that_has_no_solution_is_not_told():
    for loop in (tf([-1], [1]), tf([-1, 2], [1, 3]), tf([-1, 0.5], [1, 0.2], 0.1)):
        for ask in (margins, closed_loop_stable):
            with pytest.raises(CircuitError) as e:
                ask(loop)
            assert e.value.code == "ALGEBRAIC_LOOP_NONE"
    assert closed_loop_stable(tf([-0.5], [1])) and margins(tf([1], [1, 1]))["closed_loop_stable"] is True


def test_a_drawing_without_states_has_a_linear_model():
    m = model([("u", "constant", {"value": 2}), ("k", "gain", {"gain": 3}), ("q", "product", {"operations": "**"}), ("s", "scope", {})], [("u", "k"), ("k", "q.in1 q.in2"), ("q", "s")])
    g = linearise(m, "u", "q").system
    assert g.order == 0 and g.d == pytest.approx(np.array([[36.0]]), rel=1e-6)          # (3u)^2 at u = 2 has the slope 18 u


def test_dead_time_moves_the_sampled_impulse_response():
    t, y = impulse(tf([1], [1, -0.5], 1, 2), 6)
    assert y.tolist() == [0, 0, 0, 1, 0.5, 0.25, 0.125]
    assert impulse(tf([1], [1, -0.5], 1, 9), 3)[1].tolist() == [0, 0, 0, 0]


def test_the_length_of_a_response_is_bounded():
    begin = time.monotonic()
    for call in (lambda: step(tf([1], [1, -0.5], 1e-6), 100), lambda: impulse(tf([1], [1, -0.5], 1e-6), 100), lambda: step(tf([1], [1, 1]), float("inf")), lambda: step(tf([1], [1, 1]), 10, 10**9)):
        with pytest.raises(CircuitError) as e:
            call()
        assert e.value.code == "RESPONSE_LENGTH"
    assert time.monotonic() - begin < 1


TAU = 3 * math.pi / 4          # sqrt(2) e^(-TAU s) / (s + 1) is -1 at s = j, by hand: size sqrt(2)/sqrt(2), phase -45 - 135 degrees


@pytest.mark.parametrize("loop, before, after", [
    (lambda e: tf([math.sqrt(2)], [1, 1], 0, TAU + e), "stable", "unstable"),
    (lambda e: tf([1 + e], [1, 0], 0, math.pi / 2), "stable", "unstable"),                   # integrator with dead time: K T = pi/2
    (lambda e: tf([-1 - e], [1, 1], 0, 0.5), "stable", "unstable"),                          # G(0) = -1: a pole at 0
    (lambda e: tf([6 + e], [1, 3, 2, 0]), "stable", "unstable"),                             # without dead time, by Routh: K = 6
    (lambda e: tf([0.5 + e], [1, 0.5], 0.1), "stable", "unstable"),                          # sampled, pole at -1
    (lambda e: tf([1 - e], [1, -1], 0.1, 0.1), "stable", "unstable"),                        # sampled with dead time: z^2 - z + 1 has size 1
])
def test_the_limit_of_stability_is_not_stable(loop, before, after):
    for e in (1e-4, 1e-7):
        sides = {closed_loop_state(loop(-e)), closed_loop_state(loop(e))}
        assert sides == {before, after}
    at = loop(0.0)
    assert closed_loop_state(at) == "limit" and closed_loop_stable(at) is False
    m_ = margins(at)
    assert m_["closed_loop_stable"] is False and m_["closed_loop_state"] == "limit" and m_["modulus_margin"] < 1e-6
    if not at.dt:
        assert nyquist(at)[2] is None


def test_the_points_of_a_response_are_a_whole_number_from_two_on():
    for call in (step, impulse):
        for points in (1, 0, -3, 2.5, float("nan"), True, "5", float("inf"), float("-inf"), None, complex(2, 0), [2, 3]):
            with pytest.raises(CircuitError) as e:
                call(tf([1], [1, 1]), 1, points)
            assert e.value.code == "RESPONSE_LENGTH" and "whole number" in e.value.message
        assert len(call(tf([1], [1, 1]), 1, 2)[0]) == 2
    assert len(step(tf([1], [1, 0.5], 0.1), 0)[0]) == 1


G = tf([4], [1, 3, 2])
T = np.linspace(0, 8, 200)
A = [[0, 1], [-2, -3]]
CALLS = [
    (linear.ss, {"a": A, "b": [0, 1], "c": [1, 0], "d": 0.0, "dt": 0.0, "delay": 0.0}), (linear.tf, {"num": [1], "den": [1, 1], "dt": 0.0, "delay": 0.0}), (linear.zpk, {"zeros": [], "poles": [-1], "gain": 1.0, "dt": 0.0, "delay": 0.0}),
    (linear.series, {"first": G, "second": G}), (linear.parallel, {"p": G, "q": G}), (linear.feedback, {"forward": G, "back": 1.0, "sign": -1}), (linear.c2d, {"system": G, "dt": 0.1, "method": "zoh"}),
    (linear.d2c, {"system": linear.c2d(G, 0.1), "method": "zoh"}), (linear.pade, {"delay": 1.0, "order": 2}), (linear.describe, {"system": G, "digits": 4}),
    (analysis.frequencies, {"g": G, "points": 50}), (analysis.frequency_response, {"g": G, "w": [1.0]}), (analysis.bode, {"g": G, "w": [1.0]}), (analysis.margins, {"loop": G}), (analysis.nyquist, {"loop": G, "w": [1.0]}),
    (analysis.bandwidth, {"g": G}), (analysis.root_locus, {"loop": G, "gains": [1.0]}), (analysis.breakaway, {"loop": G}), (analysis.closed_loop_state, {"loop": G}), (step, {"g": G, "stop": 1.0, "points": 5}), (impulse, {"g": G, "stop": 1.0, "points": 5}),
    (methods.ultimate, {"process": tf([1], [1, 3, 3, 1])}), (methods.reaction_curve, {"t": T, "y": 1 - np.exp(-T), "size": 1.0}), (methods.ziegler_nichols_step, {"a": 1.0, "dead": 1.0, "kind": "PI"}),
    (methods.ziegler_nichols_frequency, {"ku": 1.0, "tu": 1.0, "kind": "PI"}), (methods.lambda_tuning, {"gain": 1.0, "tau": 1.0, "theta": 0.5, "closed_loop": 1.0, "kind": "PI"}),
    (methods.simc, {"gain": 1.0, "tau": 1.0, "theta": 0.5, "closed_loop": 1.0}), (methods.amigo, {"gain": 1.0, "tau": 1.0, "theta": 0.5, "kind": "PID"}), (methods.pid_system, {"k": 1.0, "ti": 1.0, "td": 0.1, "n": 10.0}),
    (methods.lead, {"process": tf([4], [1, 2, 0]), "phase_margin": 50.0, "crossover": 3.0}), (methods.lag, {"process": tf([1], [1, 1, 0]), "phase_margin": 40.0, "error_constant": 5.0, "reserve": 6.0}),
    (methods.place, {"a": A, "b": [0, 1], "poles": [-3, -4]}), (methods.lqr, {"a": A, "b": [0, 1], "q": np.eye(2), "r": 1.0, "dt": 0.0}), (methods.observer, {"a": A, "c": [1, 0], "poles": [-3, -4]}),
    (methods.kalman, {"a": A, "c": [1, 0], "q": np.eye(2), "r": 1.0, "dt": 0.0}), (methods.output_feedback, {"process": G, "k": [1, 1], "gain": [1, 1]}),
]


@pytest.mark.parametrize("function, fields", CALLS, ids=[f.__name__ for f, _ in CALLS])
def test_wrong_values_are_named_and_never_crash(function, fields):
    """Every argument of every design function with 24 values that do not belong there: an answer or a fault with a code."""
    function(**fields)
    for name in fields:
        for bad in (None, math.inf, -math.inf, math.nan, 2 + 0j, 1 + 1j, "x", "", [], {}, True, -1, 0, 2.5, 5e-324, 1e308, 10**400, [1, 2], [math.nan], ["a"], np.zeros((2, 2)), np.array([]), np.int64(3), object()):
            with contextlib.suppress(CircuitError), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                function(**{**fields, name: bad})


def test_a_pole_on_the_axis_is_named_in_a_bode_plot():
    with pytest.raises(CircuitError, match="1 rad/s") as e:
        bode(tf([1], [1, 0, 1]), [0.5, 1.0, 2.0])
    assert e.value.code == "NOT_COMPUTABLE"
