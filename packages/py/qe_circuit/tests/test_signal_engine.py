import math

import numpy as np
import pytest
from circuit_models import model, simulate, system
from qe_circuit import CircuitError, compile_model
from qe_circuit.base import REGISTRY
from qe_circuit.engine import Engine, Run
from scipy.integrate import solve_ivp
from scipy.linalg import expm


def last(m):
    return simulate(m)[0][-1][1:]


SERVO = ([("r", "step", {}), ("e", "sum", {"signs": "+--"}), ("k", "gain", {"gain": "K"}), ("p", "transfer_function", {"denominator": "[J B]"}),
          ("i", "integrator", {}), ("h", "gain", {"gain": "Kh"}), ("s", "scope", {})],
         [("r", "e.in1"), ("e", "k"), ("k", "p"), ("p", "i h"), ("i", "s e.in2"), ("h", "e.in3")])


@pytest.mark.parametrize("method, extra, tolerance", [("rk45", {}, 1e-5), ("rosenbrock23", {}, 1e-4), ("rk4", {"step_s": 0.01}, 1e-7), ("heun", {"step_s": 0.002}, 2e-5)])
def test_servo_loop_follows_the_exact_second_order_solution(method, extra, tolerance):
    J, B, K, Kh = 0.8, 0.6, 9.0, 0.15
    rows, _ = simulate(model(*SERVO, parameters={"J": J, "B": B, "K": K, "Kh": Kh}, method=method, stop_s=4, **extra))
    w = math.sqrt(K / J)
    z = (B + K * Kh) / (2 * math.sqrt(K * J))
    wd = w * math.sqrt(1 - z * z)
    for t, y in rows:
        assert y == pytest.approx(1 - math.exp(-z * w * t) * (math.cos(wd * t) + z * w / wd * math.sin(wd * t)), abs=tolerance)


def test_a_wide_state_space_model_agrees_with_the_matrix_exponential():
    rng = np.random.default_rng(1)
    a = rng.normal(size=(8, 8)) - 4 * np.eye(8)
    b, c, x0 = rng.normal(size=(8, 2)), rng.normal(size=(3, 8)), rng.normal(size=8)
    m = model([("u", "constant", {"value": [1.0, -2.0]}), ("g", "state_space", {"a": a.tolist(), "b": b.tolist(), "c": c.tolist(), "initial": x0.tolist()})],
              [("u", "g")], record="g", relative_tolerance=1e-9, absolute_tolerance=1e-12)
    steady = -np.linalg.solve(a, b @ [1.0, -2.0])
    assert last(m)[0] == pytest.approx(c @ (expm(a) @ (x0 - steady) + steady), abs=1e-7)


def test_a_nonlinear_model_agrees_with_scipy():
    """Van der Pol: x'' = mu (1 - x^2) x' - x."""
    m = model([("x", "integrator", {"initial": 2}), ("v", "integrator", {}), ("sq", "product", {"operations": "***"}), ("s", "sum", {"signs": "+--"}),
               ("m1", "gain", {"gain": 5}), ("m2", "gain", {"gain": 5})],
              [("v", "x sq.in3 m1"), ("x", "sq.in1 sq.in2 s.in3"), ("sq", "m2"), ("m1", "s.in1"), ("m2", "s.in2"), ("s", "v")],
              record="x v", stop_s=20, relative_tolerance=1e-9, absolute_tolerance=1e-11)
    reference = solve_ivp(lambda t, y: (y[1], 5 * (1 - y[0] ** 2) * y[1] - y[0]), (0, 20), (2, 0), rtol=1e-11, atol=1e-12).y[:, -1]
    assert last(m) == pytest.approx(reference, abs=1e-5)


def test_a_stiff_model_needs_far_fewer_steps_with_the_implicit_method():
    parts = ([("u", "constant", {"value": 1}), ("a", "transfer_function", {"denominator": "[1e-6 1]"}), ("b", "transfer_function", {})], [("u", "a"), ("a", "b")])
    _, slow = simulate(model(*parts, record="b", stop_s=0.05, relative_tolerance=1e-4))
    rows, fast = simulate(model(*parts, record="b", stop_s=0.05, relative_tolerance=1e-4, method="rosenbrock23"))
    assert rows[-1][1] == pytest.approx(1 - math.exp(-0.05), abs=1e-4)
    assert fast.steps < slow.steps / 50


def test_a_rejected_step_stores_nothing_and_is_not_recorded():
    m = model([("u", "sine", {"frequency": 40}), ("z", "unit_delay", {"sample_time": "1/10"}), ("one", "constant", {}), ("n", "sum", {}),
               ("i", "transfer_function", {"denominator": "[1e-3 1]"})],
              [("one", "n.in1"), ("z", "n.in2"), ("n", "z"), ("u", "i")], record="z i", step_s=0.5, max_step_s=0.5)
    rows, run = simulate(m)
    assert run.rejected > 5
    times = [r[0] for r in rows]
    assert times == sorted(times)
    counts = {round(t, 9): n for t, n, _ in rows}
    assert [counts[round(k / 10, 9)] for k in range(11)] == list(range(11))       # one count per sample, none per rejected step


# ---- sampled blocks ---------------------------------------------------------------------------------------------------------


def test_samples_store_together_whatever_their_order():
    """Two counters read each other plus one. Together they stay equal: 1, 2, 3. One after the other would give 1 and 2, then 3 and 4."""
    for names in (("a", "b"), ("b", "a")):
        p, q = names
        m = model([(p, "unit_delay", {"sample_time": 1}), (q, "unit_delay", {"sample_time": 1}), ("one", "constant", {}), ("s1", "sum", {}), ("s2", "sum", {})],
                  [("one", "s1.in1 s2.in1"), (p, "s2.in2"), (q, "s1.in2"), ("s1", p), ("s2", q)], record="a b", stop_s=3)
        assert last(m) == (3, 3)


def test_two_rates_meet_at_exact_times():
    """Periods 1/10 and 3/10 meet at every third sample for ever, though neither is an exact binary number."""
    m = model([("n", "unit_delay", {"sample_time": "1/10"}), ("one", "constant", {}), ("s", "sum", {}), ("h", "zero_order_hold", {"sample_time": "3/10"})],
              [("one", "s.in1"), ("n", "s.in2 h"), ("s", "n")], record="n h", stop_s=30)
    rows, run = simulate(m)
    at = {}
    for t, n, h in rows:
        at[round(t * 10)] = (n, h)
    assert all(at[k] == (k, k - k % 3) for k in range(301))
    assert run.steps < 700


def test_samples_keep_their_times_when_a_run_starts_later():
    m = model([("c", "clock", {}), ("h", "zero_order_hold", {"sample_time": "1/2"})], [("c", "h")], record="h", start_s=0.25, stop_s=1.75, max_step_s=0.05)
    rows, _ = simulate(m)
    assert sorted({v for _, v in rows} - {0.0}) == [0.5, 1.0, 1.5]
    m["solver"]["start_s"] = 0.1 + 0.2 + 0.2      # 0.5, reached with rounding: still a sample
    assert simulate(m)[0][0][1] == pytest.approx(0.5)


def test_offset_and_held_output():
    m = model([("c", "clock", {}), ("h", "zero_order_hold", {"sample_time": 0.5, "offset": 0.2})], [("c", "h")], record="h", stop_s=1.4, max_step_s=0.05)
    rows, _ = simulate(m)
    assert all(h == pytest.approx(0 if t < 0.2 - 1e-9 else 0.2 if t < 0.7 - 1e-9 else 0.7 if t < 1.2 - 1e-9 else 1.2) for t, h in rows if min(abs(t - k) for k in (.2, .7, 1.2)) > 1e-9)


def test_discrete_blocks_against_the_difference_equation():
    """y[k] = 0.9 y[k-1] - 0.2 y[k-2] + u[k-1] + 0.5 u[k-2], in three notations and by hand."""
    m = model([("u", "sine", {"frequency": 3}), ("z", "discrete_transfer_function", {"numerator": [1, 0.5], "denominator": [1, -0.9, 0.2], "sample_time": 0.1}),
               ("f", "discrete_filter", {"numerator": [0, 1, 0.5], "denominator": [1, -0.9, 0.2], "sample_time": 0.1}),
               ("s", "discrete_state_space", {"a": [[0.9, -0.2], [1, 0]], "b": [[1], [0]], "c": [[1, 0.5]], "sample_time": 0.1})],
              [("u", "z f s")], record="z f s", stop_s=2)
    y = [0.0, 0.0]
    for k in range(2, 23):
        u = [math.sin(3 * 0.1 * (j - 2)) if j >= 2 else 0 for j in (k - 1, k - 2)]
        y.append(0.9 * y[-1] - 0.2 * y[-2] + u[0] + 0.5 * u[1])
    assert last(m) == pytest.approx([y[22]] * 3, abs=1e-12)


@pytest.mark.parametrize("method, weights", [("forward", (1, 0)), ("backward", (0, 1)), ("trapezoidal", (0.5, 0.5))])
def test_discrete_integrators_sum_as_their_rule_says(method, weights):
    m = model([("c", "clock", {}), ("i", "discrete_integrator", {"sample_time": 0.25, "gain": 2, "method": method})], [("c", "i")], record="i", stop_s=2)
    u = [0.25 * k for k in range(9)]
    first = weights[1] * 0.5 * u[0]
    assert last(m)[0] == pytest.approx(first + 0.5 * sum(weights[0] * a + weights[1] * b for a, b in zip(u, u[1:], strict=False)))


def test_one_value_beside_several():
    for control, expected in ((0, [7, 7]), (1, [1, 2])):
        m = model([("u", "constant", {"value": [1.0, 2.0]}), ("c", "constant", {"value": control}), ("k", "constant", {"value": 7}), ("w", "switch", {}),
                   ("g", "gain", {"gain": [[1, 1]], "product": "matrix"})], [("u", "w.in1"), ("c", "w.control"), ("k", "w.in2"), ("w", "g")], record="w g")
        w, g = last(m)
        assert w.tolist() == expected and g == sum(expected)


SHAPES = {"sum": [{"signs": "+-"}], "product": [{"operations": "**"}], "integrator": [{"reset": "rising"}, {"reset": "either", "reset_value": "input", "upper": 2}]}


def test_every_block_takes_a_wide_line_or_refuses_it_with_a_sentence():
    """Each input in turn gets two values and the others one, then the reverse, and the model runs with samples and a changing input."""
    ran = refused = 0
    for kind, cls in REGISTRY.items():
        for fields in SHAPES.get(kind, [{}]):
            try:
                ports = cls.ports({k: s.default for k, s in cls.P.items()} | fields)[0]
            except (KeyError, TypeError):
                continue
            for odd in range(len(ports)):
                for wide in (True, False):
                    m = model([("b", kind, fields), ("one", "sine", {}), ("k", "gain", {"gain": [1, 2]})],
                              [("one", "k"), *(("k" if (i == odd) == wide else "one", f"b.{p}") for i, p in enumerate(ports))], stop_s=0.5, max_step_s=0.05)
                    m["record"] = [{"element": "b", "port": o} for o in cls.ports({k: s.default for k, s in cls.P.items()} | fields)[1]]
                    try:
                        engine = Engine(compile_model(m))
                        Run(engine, m["solver"], lambda t, y, e=engine: [check(e, y, (kind, fields, ports[odd], wide))]).run()
                        ran += 1
                    except CircuitError:
                        refused += 1
    assert ran >= 20 and refused >= 5, (ran, refused)


def check(engine, y, case):
    for value, signal in zip(y, engine.ir["signals"], strict=True):
        assert np.size(value) == signal["width"], (case, signal)


def test_a_discrete_integrator_takes_a_wide_signal():
    m = model([("u", "constant", {"value": [1.0, 2.0]}), ("i", "discrete_integrator", {"sample_time": 0.5, "initial": 1}), ("g", "gain", {"gain": [[1, 1]], "product": "matrix"})],
              [("u", "i"), ("i", "g")], record="i g", stop_s=1)
    i, g = last(m)
    assert i.tolist() == [2, 3] and g == 5


# ---- algebraic loops --------------------------------------------------------------------------------------------------------


def loop(k, bias=1.0, extra=()):
    return model([("u", "constant", {"value": bias}), ("s", "sum", {}), ("g", "gain", {"gain": k}), *extra], [("u", "s.in1"), ("g", "s.in2"), ("s", "g")], record="s")


def test_a_loop_with_one_solution():
    assert last(loop(-3))[0] == pytest.approx(0.25, abs=1e-12)      # y = 1 - 3 y
    assert last(loop(5))[0] == pytest.approx(-0.25, abs=1e-12)      # repeated substitution would run away here


def test_a_loop_without_a_solution_and_one_with_many_are_told_apart():
    for bias, code in ((1.0, "ALGEBRAIC_LOOP_NONE"), (0.0, "ALGEBRAIC_LOOP_MANY")):
        with pytest.raises(CircuitError) as caught:      # y = y + 1, and y = y, which the first guess already fits
            simulate(loop(1, bias))
        assert caught.value.code == code and "main/g, main/s" in caught.value.message.replace("main/s, main/g", "main/g, main/s")


def test_a_singular_but_consistent_loop_is_reported_as_having_many_solutions():
    """z1 = z1 - z2 + 1 and z2 = 1 hold for every z1."""
    m = model([("one", "constant", {}), ("a", "sum", {"signs": "+-+"}), ("b", "gain", {"gain": [[1, -1], [0, 0]], "product": "matrix"}),
               ("k", "constant", {"value": [1, 1]}), ("v", "sum", {})], [("k", "v.in1"), ("b", "v.in2"), ("v", "b"), ("one", "a.in1 a.in2 a.in3")], record="v")
    with pytest.raises(CircuitError) as caught:
        simulate(m)
    assert caught.value.code == "ALGEBRAIC_LOOP_MANY"


def test_a_flat_slope_is_not_taken_for_many_solutions():
    """y = y - y^3 has slope 0 at its only solution, 0; y = y - (y - 1)^3 has it at 1."""
    for shift, start in ((0.0, 0.0), (1.0, 1.0)):
        m = model([("s", "sum", {"signs": "+-"}), ("q", "sum", {"signs": "+-"}), ("c", "constant", {"value": shift}), ("p", "product", {"operations": "***"}), ("one", "gain", {})],
                  [("one", "s.in1 q.in1"), ("c", "q.in2"), ("q", "p.in1 p.in2 p.in3"), ("p", "s.in2"), ("s", "one")], record="one")
        assert last(m)[0] == pytest.approx(start, abs=1e-3)      # a threefold root is found to the cube root of the tolerance


def test_nonlinear_loop_and_loop_around_a_state():
    m = model([("x", "integrator", {"initial": 2}), ("s", "sum", {"signs": "+-"}), ("p", "product", {"operations": "***"}), ("n", "gain", {"gain": -1})],
              [("x", "s.in1 n"), ("s", "p.in1 p.in2 p.in3"), ("p", "s.in2"), ("n", "x")], record="x s", stop_s=1)
    x, y = last(m)                                                   # y = x - y^3 at every instant
    assert x == pytest.approx(2 * math.exp(-1), abs=1e-6) and y + y ** 3 == pytest.approx(x, abs=1e-10)


def test_a_state_or_a_delay_breaks_a_loop():
    for kind, fields in (("integrator", {}), ("unit_delay", {"sample_time": 0.1}), ("transfer_function", {})):
        m = model([("s", "sum", {}), ("one", "constant", {}), ("b", kind, fields)], [("one", "s.in1"), ("b", "s.in2"), ("s", "b")], record="s")
        assert compile_model(m)["loops"] == []


# ---- events -----------------------------------------------------------------------------------------------------------------


def ball(e=0.8, stop=3.0, **solver):
    """Height and speed of a ball; the speed is turned around when the height falls through zero."""
    return model([("g", "constant", {"value": -9.81}), ("v", "integrator", {"initial": 5, "reset": "falling", "reset_value": "input"}), ("h", "integrator", {"initial": 0.0}),
                  ("back", "gain", {"gain": -e})], [("g", "v"), ("v", "h back"), ("h", "v.reset"), ("back", "v.value")], record="h v", stop_s=stop, **solver)


def test_bouncing_ball_hits_the_floor_at_the_exact_times():
    _, run = simulate(ball())
    expected, t, v = [], 0.0, 5.0
    while True:
        t += 2 * v / 9.81
        v *= 0.8
        if t > 3.0:
            break
        expected.append(t)
    falls = run.event_times
    for t in expected:
        assert min(abs(t - f) for f in falls) < 1e-9


def test_a_ball_that_bounces_without_end_stops_with_an_explanation():
    limit = 2 * 5 / 9.81 / (1 - 0.8)
    with pytest.raises(CircuitError, match="switches") as caught:
        simulate(ball(stop=limit + 1))
    assert caught.value.code in ("ENDLESS_SWITCHING", "MODES_DO_NOT_SETTLE")


def test_a_relay_loop_swings_with_the_exact_period():
    """x' = 1 or -1, turned at +-0.5: a triangle with period 2."""
    m = model([("i", "integrator", {}), ("r", "relay", {"on_point": 0.5, "off_point": -0.5, "on_value": -1, "off_value": 1})], [("i", "r"), ("r", "i")], record="i r", stop_s=100)
    rows, run = simulate(m)
    assert run.event_times == pytest.approx([0.5 + k for k in range(100)], abs=1e-9)
    assert max(abs(r[1]) for r in rows) == pytest.approx(0.5, abs=1e-9)


def test_an_event_between_two_plot_points_is_found():
    """The threshold is passed at t = 0.123456, far inside a step."""
    m = model([("c", "clock", {}), ("k", "compare", {"operator": ">="}), ("t", "constant", {"value": 0.123456}), ("i", "integrator", {})],
              [("c", "k.in1"), ("t", "k.in2"), ("k", "i")], record="i", max_step_s=1.0)
    rows, run = simulate(m)
    assert rows[-1][1] == pytest.approx(1 - 0.123456, abs=1e-12)
    assert run.steps < 60


def test_a_limited_integrator_leaves_its_limit_at_once():
    """Without the hold it would first have to come back from far beyond the limit."""
    m = model([("u", "pulse", {"period": 4, "duty": 0.5, "high": 1, "low": -1}), ("i", "integrator", {"upper": 0.5, "lower": -0.25})], [("u", "i")], record="i", stop_s=4)
    rows, _ = simulate(m)
    value = dict(rows)
    assert max(value.values()) == 0.5 and rows[-1][1] == -0.25
    assert any(abs(t - 2.75) < 1e-9 for t in value)                  # 0.5 - (t - 2) reaches -0.25


def test_friction_sticks_slides_and_stops_where_mechanics_says():
    """1 kg, Fs = 2 N, Fc = 1 N, force 3 t: breaks away at t = 2/3. Then a push that ends: stops at v0 m / Fc."""
    m = model([("f", "ramp", {"slope": 3}), ("m", "friction_mass", {"static": 2, "coulomb": 1})], [("f", "m.force")], record="m.velocity", stop_s=1)
    rows, run = simulate(m)
    assert run.event_times[0] == pytest.approx(2 / 3, abs=1e-9)
    assert rows[-1][1] == pytest.approx(1.5 * (1 - 4 / 9) - 1 / 3, abs=1e-8)
    m = model([("f", "constant", {"value": 0.5}), ("m", "friction_mass", {"static": 2, "coulomb": 1, "initial": 1})], [("f", "m.force")], record="m.velocity", stop_s=5)
    rows, run = simulate(m)
    assert run.event_times[0] == pytest.approx(2.0, abs=1e-9) and rows[-1][1] == 0.0


def test_two_relays_that_switch_each_other_are_named():
    m = model([("a", "relay", {}), ("b", "relay", {}), ("n", "gain", {"gain": -1}), ("h", "constant", {"value": 0.5}), ("s", "sum", {})],
              [("a", "n"), ("n", "s.in1"), ("h", "s.in2"), ("s", "b a")], record="a b")
    with pytest.raises(CircuitError) as caught:
        simulate(m)
    assert caught.value.code == "MODES_DO_NOT_SETTLE" and "main/a" in caught.value.message


def test_a_jump_is_recorded_from_both_sides():
    m = model([("u", "step", {"time": 0.3, "before": 1, "after": 4})], record="u")
    rows, _ = simulate(m)
    assert [r for r in rows if r[0] == 0.3] == [(0.3, 1), (0.3, 4)]


def test_pulse_edges_do_not_drift():
    m = model([("u", "pulse", {"period": 0.1, "duty": 0.3}), ("i", "integrator", {})], [("u", "i")], record="i", stop_s=100)
    assert last(m)[0] == pytest.approx(30.0, abs=1e-9)


def test_a_pulse_train_can_start_late_or_have_begun_long_ago():
    for start, delay, high, edge in ((60.1, 0, 1, 60.5), (60.6, 0, 0, 61.0), (0, -1000.3, 1, 0.2), (1e6 + 0.25, 0, 1, 1e6 + 0.5)):
        rows, _ = simulate(model([("u", "pulse", {"delay": delay})], record="u", start_s=start, stop_s=start + 1.2))
        assert rows[0][1] == high and next(t for t, v in rows if v != high) == pytest.approx(edge, abs=1e-9)


def test_a_change_inside_a_step_is_seen_without_continuous_states():
    m = model([("u", "sine", {"frequency": 2 * math.pi, "phase": math.pi / 2}), ("r", "relay", {})], [("u", "r")], record="r", method="rk4", step_s=1, stop_s=1)
    rows, _ = simulate(m)
    assert [t for (t, v), (_, w) in zip(rows, rows[1:], strict=False) if v != w] == pytest.approx([0.25, 0.75], abs=1e-9)


# ---- limits and refusals ------------------------------------------------------------------------------------------------------


def test_a_model_that_grows_without_limit_stops_with_its_place():
    m = model([("x", "integrator", {"initial": 1}), ("p", "product", {})], [("x", "p.in1 p.in2"), ("p", "x")], record="x", stop_s=2)    # 1 / (1 - t)
    with pytest.raises(CircuitError) as caught:
        simulate(m)
    assert caught.value.code == "STEP_TOO_SMALL" and caught.value.element == "main/x" and "t = 1" in caught.value.message.replace("0.99999", "1")


def test_a_run_can_be_stopped():
    calls = []
    m = model([("u", "sine", {})], record="u", stop_s=100, max_step_s=0.01)
    _, run = simulate(m, progress=lambda s: calls.append(s) or len(calls) < 3)
    assert run.status == "partial" and 0 < run.state.t < 100
    # Fifty of the longest steps would do, but the edges of the pulse need more than sixty.
    _, run = simulate(model([("u", "pulse", {"period": 0.02})], record="u", max_steps=60))
    assert run.status == "partial" and 0 < run.state.t < 1


@pytest.mark.parametrize("elements, lines, code, element", [
    ([("g", "gain", {})], [], "UNCONNECTED_INPUT", "main/g"),
    ([("g", "gian", {})], [], "UNKNOWN_ELEMENT", "g"),
    ([("c", "constant", {"valu": 1})], [], "UNKNOWN_FIELD", "main/c"),
    ([("c", "constant", {"value": "1 +"})], [], "LANGUAGE", "main/c"),
    ([("c", "constant", {"value": "'text'"})], [], "FIELD_VALUE", "main/c"),
    ([("h", "zero_order_hold", {}), ("c", "constant", {})], [("c", "h")], "MISSING_FIELD", "main/h"),
    ([("h", "zero_order_hold", {"sample_time": 0}), ("c", "constant", {})], [("c", "h")], "FIELD_VALUE", "main/h"),
    ([("h", "zero_order_hold", {"sample_time": "-1/3"}), ("c", "constant", {})], [("c", "h")], "FIELD_VALUE", "main/h"),
    ([("s", "saturation", {"lower": 2}), ("c", "constant", {})], [("c", "s")], "FIELD_VALUE", "main/s"),
    ([("t", "transfer_function", {"numerator": [1, 0, 0]}), ("c", "constant", {})], [("c", "t")], "IMPROPER_TRANSFER", "main/t"),
    ([("i", "inport", {})], [], "PORT_WITHOUT_PARENT", "main/i"),
    ([("a", "constant", {"value": [1, 2]}), ("b", "constant", {"value": [1, 2, 3]}), ("s", "sum", {})], [("a", "s.in1"), ("b", "s.in2")], "SIGNAL_WIDTH", "main/s"),
])
def test_faults_name_the_element(elements, lines, code, element):
    with pytest.raises(CircuitError) as caught:
        compile_model(model(elements, lines))
    assert (caught.value.code, caught.value.element) == (code, element)


def test_division_by_zero_and_wrong_method_are_named():
    m = model([("c", "clock", {}), ("one", "constant", {}), ("p", "product", {"operations": "*/"})], [("one", "p.in1"), ("c", "p.in2")], record="p")
    with pytest.raises(CircuitError, match="Division by zero at t = 0"):
        simulate(m)
    with pytest.raises(CircuitError, match="for circuits"):
        simulate(model([("c", "clock", {})], record="c", method="gear2"))
    with pytest.raises(CircuitError, match="needs a step"):
        simulate(model([("c", "clock", {})], record="c", method="rk4"))


# ---- compiler ---------------------------------------------------------------------------------------------------------------


def nested():
    inner = system([("x", "inport", {}), ("g", "gain", {"gain": "k"}), ("y", "outport", {})], [("x", "g"), ("g", "y")], name="amp", parameters={"k": 1})
    middle = system([("a", "inport", {}), ("one", "subsystem", {"system": "amp", "k": "2*q"}), ("two", "subsystem", {"system": "amp", "k": 5}), ("b", "outport", {})],
                    [("a", "one.x"), ("one.y", "two.x"), ("two.y", "b")], name="pair", parameters={"q": 0})
    return model([("c", "constant", {"value": 3}), ("p", "subsystem", {"system": "pair", "q": "K + 1"}), ("s", "scope", {})], [("c", "p.a"), ("p.b", "s")],
                 systems=[inner, middle], parameters={"K": 6})


def test_hierarchy_opens_up_and_values_come_from_the_caller():
    ir = compile_model(nested())
    assert [b["path"] for b in ir["blocks"]] == ["main/c", "main/p/one/g", "main/p/two/g", "main/s"]
    assert last(nested())[0] == 3 * 14 * 5


def test_an_output_of_a_subsystem_can_be_recorded_by_its_name():
    m = nested()
    m["record"] = [{"element": "p", "port": "b", "label": "outside"}, {"element": "one", "port": "y", "system_path": "main/p", "label": "inside"}, {"element": "s", "port": "in", "label": "scope"}]
    assert last(m) == (210, 42, 210)
    m["record"] = [{"element": "p", "port": "nothing"}]
    with pytest.raises(CircuitError) as e:
        compile_model(m)
    assert e.value.code == "MISSING_LINK"


def test_the_same_model_compiles_to_the_same_bytes_in_any_order_of_its_lists():
    import json
    a, b = nested(), nested()
    for s in b["systems"]:
        s["elements"].reverse()
        s["lines"].reverse()
    b["systems"].reverse()
    assert json.dumps(compile_model(a)) == json.dumps(compile_model(b))
    json.dumps(compile_model(a), allow_nan=False)


def test_an_unknown_parameter_of_a_subsystem_is_refused():
    m = nested()
    m["systems"][0]["elements"][1]["parameters"]["z"] = 1
    with pytest.raises(CircuitError, match="has no parameter 'z'"):
        compile_model(m)


def test_an_older_compiled_form_is_refused():
    from qe_circuit.compile import build
    ir = compile_model(nested()) | {"ir_version": "0.9.0"}
    with pytest.raises(CircuitError, match="Supported version"):
        build(ir)
