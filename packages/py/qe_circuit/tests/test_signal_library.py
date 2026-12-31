import math

import numpy as np
import pytest
from circuit_models import model, simulate, system

from qe_circuit import CircuitError, compile_model


def last(m):
    return simulate(m)[0][-1][1:]


def at(rows, t, column=1):
    """Values recorded at one time, before and after a jump."""
    return [r[column] for r in rows if abs(r[0] - t) < 1e-12]


# ---- conditional subsystems ---------------------------------------------------------------------------------------------------


def conditional(states="hold", **solver):
    """An integrator of 1 that runs while a pulse is high: 1 s on, 1 s off."""
    inner = system([("on", "enable", {"states": states}), ("u", "inport", {}), ("i", "integrator", {}), ("y", "outport", {})], [("u", "i"), ("i", "y")], name="part")
    return model([("c", "pulse", {"period": 2, "duty": 0.5}), ("one", "constant", {}), ("s", "subsystem", {"system": "part"}), ("w", "scope", {})],
                 [("c", "s.on"), ("one", "s.u"), ("s.y", "w")], systems=[inner], **{"stop_s": 5, **solver})


def test_an_enabled_subsystem_rests_with_its_outputs_and_states_held():
    rows, _ = simulate(conditional())
    for t, y in rows:
        whole, part = divmod(t, 2)
        assert y == pytest.approx(whole + min(part, 1), abs=1e-9)


def test_states_can_start_again_at_each_enable():
    rows, _ = simulate(conditional("reset"))
    assert at(rows, 1.0) == pytest.approx([1.0, 1.0]) and at(rows, 2.0) == pytest.approx([1.0, 0.0]) and at(rows, 3.0) == pytest.approx([1.0, 1.0])


def test_a_condition_inside_a_condition():
    inner = system([("on", "enable", {}), ("i", "integrator", {}), ("one", "constant", {}), ("y", "outport", {})], [("one", "i"), ("i", "y")], name="inner")
    outer = system([("on", "enable", {}), ("a", "inport", {}), ("p", "subsystem", {"system": "inner"}), ("y", "outport", {})], [("a", "p.on"), ("p.y", "y")], name="outer")
    m = model([("slow", "pulse", {"period": 4, "duty": 0.5}), ("fast", "pulse", {"period": 2, "duty": 0.25}), ("o", "subsystem", {"system": "outer"}), ("w", "scope", {})],
              [("slow", "o.on"), ("fast", "o.a"), ("o.y", "w")], systems=[inner, outer], stop_s=8)
    assert last(m)[0] == pytest.approx(1.0, abs=1e-9)      # fast is on 4 x 0.5 s, half of them while slow is on


def test_a_triggered_subsystem_counts_edges_exactly():
    inner = system([("t", "trigger", {"edge": "either"}), ("n", "unit_delay", {"sample_time": "trigger"}), ("one", "constant", {}), ("s", "sum", {}), ("y", "outport", {})],
                   [("one", "s.in1"), ("n", "s.in2"), ("s", "n y")], name="count")
    m = model([("c", "pulse", {"period": 0.1, "duty": 0.5, "delay": 0.05}), ("p", "subsystem", {"system": "count"}), ("w", "scope", {})], [("c", "p.t"), ("p.y", "w")], systems=[inner], stop_s=1.01)
    rows, _ = simulate(m)
    assert rows[0][1] == 0 and rows[-1][1] == 20           # edges at 0.05, 0.10, ... 1.00


@pytest.mark.parametrize("element, code", [(("i", "integrator", {}), "CONTINUOUS_IN_TRIGGERED"), (("i", "unit_delay", {"sample_time": 1}), "CONTINUOUS_IN_TRIGGERED")])
def test_what_cannot_live_in_a_triggered_subsystem(element, code):
    inner = system([("t", "trigger", {}), ("one", "constant", {}), element], [("one", "i")], name="part")
    m = model([("c", "pulse", {}), ("p", "subsystem", {"system": "part"})], [("c", "p.t")], systems=[inner])
    with pytest.raises(CircuitError) as caught:
        compile_model(m)
    assert caught.value.code == code
    with pytest.raises(CircuitError, match="inside a triggered subsystem"):
        compile_model(model([("c", "constant", {}), ("h", "unit_delay", {"sample_time": "trigger"})], [("c", "h")]))
    with pytest.raises(CircuitError, match="inside a subsystem"):
        compile_model(model([("c", "constant", {}), ("e", "enable", {})], [("c", "e")]))


# ---- dead time -----------------------------------------------------------------------------------------------------------------


def test_dead_time_moves_a_smooth_signal_and_a_jump():
    m = model([("s", "sine", {"frequency": 3}), ("d", "transport_delay", {"delay": 0.4, "initial": 0}), ("u", "step", {"time": 0.3, "after": 2}), ("e", "transport_delay", {"delay": 0.25, "initial": 0})],
              [("s", "d"), ("u", "e")], record="d e", stop_s=3, max_step_s=0.02)
    rows, _ = simulate(m)
    assert max(abs(y - (math.sin(3 * (t - 0.4)) if t > 0.4 else 0)) for t, y, _ in rows) < 1e-6
    assert at(rows, 0.55, 2) == [0, 2]


def test_a_loop_with_dead_time_against_the_method_of_steps():
    """x' = -x(t - 1), x = 1 before the start: 1 - t, then 1 - t + (t - 1)^2 / 2, then minus (t - 2)^3 / 6."""
    m = model([("x", "integrator", {"initial": 1}), ("d", "transport_delay", {"delay": 1, "initial": 1}), ("n", "gain", {"gain": -1})], [("x", "d"), ("d", "n"), ("n", "x")], record="x", stop_s=3)
    rows, _ = simulate(m)
    for t, x in rows:
        exact = 1 - t + (max(t - 1, 0) ** 2) / 2 - (max(t - 2, 0) ** 3) / 6
        assert x == pytest.approx(exact, abs=1e-6)      # the slope of x' has corners at t = 1 and 2, which the cubic rounds off


def test_an_initial_value_leaves_a_dead_time_as_a_jump_and_wide_signals_pass():
    m = model([("c", "constant", {"value": [3, 4]}), ("d", "transport_delay", {"delay": 0.5, "initial": 1})], [("c", "d")], record="d")
    rows, _ = simulate(m)
    before, after = at(rows, 0.5)
    assert before.tolist() == [1, 1] and after.tolist() == [3, 4]


# ---- tables, logic, functions ---------------------------------------------------------------------------------------------------


def test_tables():
    table = {"inputs": [0, 1, 3], "outputs": [0, 10, 0]}
    m = model([("c", "clock", {}), ("a", "lookup_table", table), ("b", "lookup_table", {**table, "outside": "extend"}),
               ("g", "gain", {"gain": 2}), ("z", "lookup_table_2d", {"rows": [0, 1], "columns": [0, 2, 4], "outputs": [[0, 2, 4], [10, 12, 14]]}),
               ("k", "constant", {"value": 0.25})], [("c", "a b g"), ("k", "z.row"), ("g", "z.column")], record="a b z", stop_s=4)
    rows, _ = simulate(m)
    for t, a, b, z in rows:
        assert a == pytest.approx(10 * t if t <= 1 else max(15 - 5 * t, 0)) and b == pytest.approx(10 * t if t <= 1 else 15 - 5 * t)
        assert z == pytest.approx(2.5 + min(2 * t, 4))
    assert {0.0, 1.0, 3.0} <= {round(r[0], 9) for r in rows}        # the corners are step ends


def test_time_table_jumps_where_two_times_are_equal():
    m = model([("s", "time_table", {"times": [0, 1, 1, 2], "values": [0, 1, 5, 6]}), ("i", "integrator", {})], [("s", "i")], record="s i", stop_s=3)
    rows, _ = simulate(m)
    assert at(rows, 1.0) == [1, 5] and rows[-1][2] == pytest.approx(0.5 + 5.5 + 6, abs=1e-9)


def test_logic_truth_tables():
    for op, table in {"and": "0001", "or": "0111", "xor": "0110", "nand": "1110", "nor": "1000"}.items():
        got = ""
        for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
            m = model([("a", "constant", {"value": a}), ("b", "constant", {"value": b}), ("l", "logic", {"operator": op})], [("a", "l.in1"), ("b", "l.in2")], record="l")
            got += f"{last(m)[0]:.0f}"
        assert got == table


def test_function_block():
    m = model([("c", "clock", {}), ("v", "constant", {"value": [1, 2]}), ("f", "function", {"expression": "u^2 + 2*v + t", "inputs": "u, v"})], [("c", "f.u"), ("v", "f.v")], record="f", stop_s=2)
    assert last(m)[0].tolist() == [8, 10]
    for text, code in (("u +", "LANGUAGE"), ("w", "UNKNOWN_NAME"), ("sqrt(-1-u)", "FIELD_VALUE"), ("1/(u-u)", "NOT_FINITE")):
        with pytest.raises(CircuitError) as caught:
            simulate(model([("c", "constant", {}), ("f", "function", {"expression": text})], [("c", "f.u")], record="f"))
        assert (caught.value.code, caught.value.element) == (code, "main/f")


def test_wide_signals_join_and_split():
    m = model([("a", "constant", {"value": 7}), ("b", "constant", {"value": [8, 9]}), ("m", "mux", {}), ("p", "selector", {"indices": [3, 1]}), ("x", "min_max", {}), ("k", "constant", {"value": 8.5})],
              [("a", "m.in1"), ("b", "m.in2 x.in1"), ("k", "x.in2"), ("m", "p")], record="p x")
    p, x = last(m)
    assert p.tolist() == [9, 7] and x.tolist() == [8.5, 9]
    with pytest.raises(CircuitError, match="index 4 is beyond"):
        compile_model(model([("b", "constant", {"value": [8, 9]}), ("p", "selector", {"indices": [4]})], [("b", "p")]))


def test_noise_repeats_with_its_seed_and_has_its_statistics():
    def run(seed):
        return np.array(simulate(model([("n", "noise", {"sample_time": "1/1000", "mean": 2, "deviation": 3, "seed": seed})], record="n", stop_s=5))[0])[:, 1]
    a = run(4)
    assert np.array_equal(a, run(4)) and not np.array_equal(a, run(5))
    values = np.array(list(dict.fromkeys(a)))
    assert len(values) == 5001 and abs(values.mean() - 2) < 4 * 3 / 5001 ** 0.5 and abs(values.std() - 3) < 0.15


def test_rate_limiter():
    m = model([("u", "step", {"after": 1}), ("r", "rate_limiter", {"rising": 2, "sample_time": 0.1})], [("u", "r")], record="r", stop_s=1)
    rows, _ = simulate(m)
    assert at(rows, 0.2)[-1] == pytest.approx(0.6) and rows[-1][1] == 1


# ---- PID -----------------------------------------------------------------------------------------------------------------------


def pid_loop(kind="pid", stop=20, plant=(1, 1, 0), **fields):
    return model([("r", "step", {}), ("c", kind, fields), ("g", "transfer_function", {"denominator": list(plant)})], [("r", "c.setpoint"), ("c", "g"), ("g", "c.measurement")], record="g c", stop_s=stop)


def test_pid_without_limits_equals_the_loop_written_as_equations():
    from scipy.integrate import solve_ivp
    k, ti, td, n, b = 2.0, 1.5, 0.3, 8.0, 0.6

    def f(t, z):                                # y, y', I, xf of 1 / (s (s + 1))
        y, dy, i, xf = z
        u = k * (b - y) + i + k * n * (-y - xf)
        return dy, -dy + u, k * (1 - y) / ti, (-y - xf) * n / td
    reference = solve_ivp(f, (0, 20), (0, 0, 0, 0), rtol=1e-10, atol=1e-12).y[0, -1]
    assert last(pid_loop(gain=k, integral_time=ti, derivative_time=td, filter=n, setpoint_weight=b))[0] == pytest.approx(reference, abs=1e-6)


def test_back_calculation_ends_the_windup():
    """A drive limit of 0.1 with and without tracking: the overshoot falls to a fraction."""
    with_tracking = simulate(pid_loop(gain=1, integral_time=1, lower=-0.1, upper=0.1, stop=80))[0]
    wound_up = simulate(pid_loop(gain=1, integral_time=1, lower=-0.1, upper=0.1, stop=80, tracking_time=1e6))[0]
    a, b = (max(r[1] for r in rows) - 1 for rows in (with_tracking, wound_up))
    assert a < 0.4 * b and all(-0.1 <= r[2] <= 0.1 for r in with_tracking)


def test_the_sampled_pid_follows_its_difference_equations_and_approaches_the_continuous_one():
    k, ti, td, n, h = 2.0, 1.5, 0.3, 8.0, 0.1
    m = model([("r", "step", {}), ("y", "sine", {"frequency": 2, "amplitude": 0.5}), ("c", "discrete_pid", {"gain": k, "integral_time": ti, "derivative_time": td, "filter": n, "upper": 1.2, "sample_time": h})],
              [("r", "c.setpoint"), ("y", "c.measurement")], record="c", stop_s=3)
    rows, _ = simulate(m)
    i = d = 0.0
    old, tt = 0.0, (ti * td) ** 0.5
    for j in range(31):
        y = 0.5 * math.sin(2 * h * j)
        d = td / (td + n * h) * d - k * td * n / (td + n * h) * (y - old)
        v = k * (1 - y) + i + d
        u = min(v, 1.2)
        assert at(rows, h * j)[-1] == pytest.approx(u, abs=1e-9)
        i += k * h / ti * (1 - y) + h / tt * (u - v)
        old = y
    fine = last(pid_loop("discrete_pid", gain=k, integral_time=ti, derivative_time=td, sample_time="1/2000", stop=5))[0]
    assert fine == pytest.approx(last(pid_loop(gain=k, integral_time=ti, derivative_time=td, stop=5))[0], abs=2e-3)
