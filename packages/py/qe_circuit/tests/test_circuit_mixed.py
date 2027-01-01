"""Signals and circuits together (WP-6.29) and ideal switches (WP-6.30)."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from circuit_models import mixed, run_mixed, simulate, system
from qe_circuit import transient
from qe_circuit.circuit import studies
from qe_circuit.compile import compile_model
from qe_core.simulation import validate_result
from scipy.optimize import brentq

G = ("g", "ground", {})


def part(name, kind, **p):
    return name, kind, p


def R(name, r):
    return part(name, "resistor", resistance=r)


def L(name, h, **k):
    return part(name, "inductor", inductance=h, **k)


def C(name, c, **k):
    return part(name, "capacitor", capacitance=c, **k)


def V(name="V", **k):
    return part(name, "voltage_source", **k)


def fault(m, start="rest", code=None):
    r = transient(m, fault.folder(), start=start)
    assert r["status"] == "failed" and validate_result(r) == []
    assert code is None or r["diagnostics"][-1]["code"] == code, r["diagnostics"]
    return r["diagnostics"][-1]


@pytest.fixture(autouse=True)
def _folder(tmp_path):
    count = iter(range(10**6))
    fault.folder = lambda: tmp_path / str(next(count))


def mean(t, y, begin, end):
    """Mean of a curve of straight pieces. At a jump there are two points at the same instant, and both count."""
    s = (t > begin) & (t < end)
    return np.trapezoid(np.concatenate([[np.interp(begin, t, y)], y[s], [np.interp(end, t, y)]]), np.concatenate([[begin], t[s], [end]])) / (end - begin)


# ---- 6.29 one step for both sides -----------------------------------------------------------------------------------------------------


LOOP = [part("r", "step", time=1e-3, after=2.0), part("e", "sum", signs="+-"), part("k", "gain", gain=800), part("i", "integrator"), part("a", "controlled_voltage"), R("R", 1000), C("C", 1e-6), part("s", "voltage_sensor"), G]
LOOP_LINES = [("r", "e.in1"), ("s.out", "e.in2"), ("e", "k"), ("k", "i"), ("i", "a.u")]
LOOP_NODES = ["a.p R.p", "R.n C.p s.p", "a.n C.n s.n g.t"]


@pytest.mark.parametrize("method", ["trapezoidal", "gear2"])
def test_a_loop_through_both_sides_against_its_equation(method):
    """Integrator, controlled source, RC and sensor: T v'' + v' + K v = K r, a damped swing."""
    t, (v, u), run = run_mixed(mixed(LOOP, LOOP_LINES, LOOP_NODES, "C.v i.out", stop_s=8e-3, relative_tolerance=1e-6, method=method))
    w = math.sqrt(800 / 1e-3)
    z = 1 / (2e-3 * w)
    s, wd = np.maximum(t - 1e-3, 0), w * math.sqrt(1 - z * z)
    exact = 2 * (1 - np.exp(-z * w * s) * (np.cos(wd * s) + z / math.sqrt(1 - z * z) * np.sin(wd * s)))
    assert np.abs(v - exact).max() < 5e-4 and 1e-3 in t


def test_the_same_loop_written_as_pure_signals():
    t, (v,), _ = run_mixed(mixed(LOOP, LOOP_LINES, LOOP_NODES, "C.v", stop_s=8e-3, relative_tolerance=1e-7))
    pure = [part("r", "step", time=1e-3, after=2.0), part("e", "sum", signs="+-"), part("k", "gain", gain=800), part("i", "integrator"), part("c", "transfer_function", numerator=[1], denominator=[1e-3, 1])]
    from circuit_models import model
    rows, _ = simulate(model(pure, [("r", "e.in1"), ("c", "e.in2"), ("e", "k"), ("k", "i"), ("i", "c")], record="c", stop_s=8e-3, method="rk45", relative_tolerance=1e-9, max_step_s=1e-5))
    a = np.array(rows)
    assert np.abs(v - np.interp(t, a[:, 0], a[:, 1])).max() < 3e-4


def test_a_loop_without_any_state_is_solved_at_once():
    """v = 10 - 3 v through sensor, gain and controlled source, with a divider in between: v = 0.5 u, u = 10 - 3 v, so v = 2."""
    m = mixed([part("c", "constant", value=10), part("e", "sum", signs="+-"), part("k", "gain", gain=3), part("a", "controlled_voltage"), R("R1", 5), R("R2", 5), part("s", "voltage_sensor"), G],
              [("c", "e.in1"), ("s.out", "k"), ("k", "e.in2"), ("e", "a.u")], ["a.p R1.p", "R1.n R2.p s.p", "a.n R2.n s.n g.t"], "s.out a.v")
    _, (v, u), _ = run_mixed(m)
    assert v == pytest.approx(np.full(len(v), 2.0), rel=1e-12) and u[-1] == pytest.approx(4.0)


def test_a_sampled_controller_sees_the_voltage_of_its_instant():
    """RC with a zero-order hold and proportional gain: v[k+1] = a v[k] + (1 - a) K (r - v[k]), exact by hand."""
    a = math.exp(-0.2)
    m = mixed([part("r", "constant", value=1), part("e", "sum", signs="+-"), part("k", "gain", gain=3), part("h", "zero_order_hold", sample_time=2e-4), part("d", "controlled_voltage"),
               R("R", 1000), C("C", 1e-6), part("s", "voltage_sensor"), G],
              [("r", "e.in1"), ("s.out", "e.in2"), ("e", "k"), ("k", "h"), ("h", "d.u")], ["d.p R.p", "R.n C.p s.p", "d.n C.n s.n g.t"], "C.v h.out", stop_s=3e-3, relative_tolerance=1e-7)
    t, (v, u), _ = run_mixed(m, start="given")
    x = 0.0
    for k in range(15):
        assert v[np.argmin(np.abs(t - k * 2e-4))] == pytest.approx(x, abs=2e-5)
        x = a * x + (1 - a) * 3 * (1 - x)


def test_current_sensor_and_controlled_current():
    """i = 2 A from a signal through 3 ohm; the sensor feeds a second source."""
    m = mixed([part("c", "constant", value=2), part("j", "controlled_current"), R("R", 3), part("s", "current_sensor"), part("k", "gain", gain=10), part("a", "controlled_voltage"), R("R2", 5), G],
              [("c", "j.u"), ("s.out", "k"), ("k", "a.u")], ["j.n R.p", "R.n s.p", "s.n j.p a.n R2.n g.t", "a.p R2.p"], "R.v R2.i")
    _, (v, i), _ = run_mixed(m)
    assert v[-1] == pytest.approx(6) and i[-1] == pytest.approx(4)


def test_relay_control_holds_a_voltage_between_its_limits():
    """A relay with hysteresis charges a capacitor: the limits are met to the instant, and the period is that of two exponentials."""
    m = mixed([V(dc=10), part("q", "ideal_switch"), R("R", 1000), C("C", 1e-6), R("RL", 4000), part("s", "voltage_sensor"), part("k", "gain", gain=-1), part("y", "relay", on_point=-4, off_point=-5), G],
              [("s.out", "k"), ("k", "y"), ("y", "q.gate")], ["V.p q.p", "q.n R.p", "R.n C.p RL.p s.p", "V.n C.n RL.n s.n g.t"], "C.v", stop_s=2e-2, relative_tolerance=1e-6)
    assert fault(m, code="NO_REST")["message"].endswith("(start 'given').")
    t, (v,), run = run_mixed(m, start="given")
    late = v[t > 5e-3]
    assert late.max() == pytest.approx(5, abs=1e-6) and late.min() == pytest.approx(4, abs=1e-6)
    up, down = 0.8e-3 * math.log((8 - 4) / (8 - 5)), 4e-3 * math.log(5 / 4)
    on = [c.t for c in run.changes if c.after][2:]
    assert np.diff(on) == pytest.approx(np.full(len(on) - 1, up + down), rel=2e-4)


def test_a_model_with_both_sides_runs_from_the_public_study(tmp_path):
    m = mixed(LOOP, LOOP_LINES, LOOP_NODES, "C.v i.out", stop_s=8e-3)
    r = transient(m, tmp_path)
    assert r["status"] == "complete" and validate_result(r) == [] and r["solver"]["events"] == 0
    assert any(w["element"] == "main/C" for w in r["working"])
    assert transient(m | {"solver": {"method": "rk45", "stop_s": 1}}, tmp_path / "b")["diagnostics"][0]["code"] == "METHOD"
    for study in (studies.operating_point, lambda x: studies.ac(x, [10.0])):
        assert study(m)["diagnostics"][0]["code"] == "MIXED_MODEL"


def test_a_wide_line_into_a_part_is_refused():
    m = mixed([part("c", "constant", value=[1, 2]), part("a", "controlled_voltage"), R("R", 1), G], [("c", "a.u")], ["a.p R.p", "a.n R.n g.t"])
    assert fault(m)["code"] == "SIGNAL_WIDTH"


# ---- 6.30 ideal switches -----------------------------------------------------------------------------------------------------------------


def test_half_wave_rectifier_stops_at_the_exact_angle():
    """R and L behind a diode: i = Vm/Z (sin(wt - f) + sin f e^(-wt/tan f)); the current ends where this is 0 again."""
    w, r, h = 100 * math.pi, 10.0, 0.05
    f, z = math.atan2(w * h, r), math.hypot(r, w * h)
    end = brentq(lambda x: math.sin(x - f) + math.sin(f) * math.exp(-x / math.tan(f)), math.pi, 2 * math.pi - 1e-6) / w
    m = mixed([V(shape="sine", amplitude=100, frequency=50), part("D", "ideal_diode", on_resistance=0), L("L", h), R("R", r), G], [], ["V.p D.p", "D.n L.p", "L.n R.p", "V.n R.n g.t"], "R.i", stop_s=0.04, relative_tolerance=1e-7)
    t, (i,), run = run_mixed(m)
    off = [c.t for c in run.changes if not c.after]
    assert off[0] == pytest.approx(end, abs=2e-8) and off[1] == pytest.approx(end + 0.02, abs=2e-8)
    exact = np.where(t <= end, 100 / z * (np.sin(w * t - f) + math.sin(f) * np.exp(-w * t / math.tan(f))), 0)
    assert np.abs(i - exact)[t < 0.0199].max() < 2e-4


def test_bridge_with_a_smooth_current():
    """Four diodes and a large coil: the mean of |sin| is 2 Vm / pi, and two diodes carry at a time."""
    parts = [V(shape="sine", amplitude=325, frequency=50), *[part(f"D{k}", "ideal_diode", forward_voltage=0.7) for k in "1234"], L("L", 0.5), R("R", 20), G, R("Rg", 1e6)]
    nodes = ["V.p D1.p D4.n", "V.n D3.p D2.n Rg.p", "D1.n D3.n L.p", "L.n R.p", "R.n D2.p D4.p g.t Rg.n"]
    t, (v, i), run = run_mixed(mixed(parts, [], nodes, "R.v V.i", stop_s=0.3, relative_tolerance=1e-6))
    assert mean(t, v, 0.28, 0.3) == pytest.approx(2 * 325 / math.pi - 1.4 - 0.02, rel=3e-4)          # 0.02 V: 10 A through twice 1 milliohm


def test_thyristor_bridge_follows_its_firing_angle():
    """Continuous current: mean = 2 Vm / pi cos(alpha), here for 60 degrees and, as an inverter with a source in the load, 120 degrees."""
    for angle, emf in ((60, 0.0), (120, -200.0)):
        at = angle / 360 * 0.02
        parts = [V(shape="sine", amplitude=325, frequency=50), *[part(f"T{k}", "thyristor") for k in "1234"], L("L", 0.3), R("R", 5), part("E", "voltage_source", dc=emf), G, R("Rg", 1e6),
                 part("a", "pulse", period=0.02, duty=0.1, delay=at), part("b", "pulse", period=0.02, duty=0.1, delay=at + 0.01)]
        nodes = ["V.p T1.p T4.n", "V.n T3.p T2.n Rg.p", "T1.n T3.n L.p", "L.n R.p", "R.n E.p", "E.n T2.p T4.p g.t Rg.n"]
        t, (v, i), _ = run_mixed(mixed(parts, [("a", "T1.gate T2.gate"), ("b", "T3.gate T4.gate")], nodes, "R.v R.i", stop_s=0.5, relative_tolerance=1e-5))
        assert mean(t, i, 0.4, 0.5) == pytest.approx((2 * 325 / math.pi * math.cos(math.radians(angle)) - emf) / 5, rel=5e-3) and i[t > 0.4].min() > 0


def test_a_coil_in_the_source_makes_the_change_of_diodes_take_time():
    """While both pairs of a bridge conduct, the source coil carries the change from -I to I: cos(u) = 1 - 2 w Ls I / Vm."""
    ls, current = 5e-3, 20.0
    parts = [V(shape="sine", amplitude=325, frequency=50), L("Ls", ls), *[part(f"D{k}", "ideal_diode", on_resistance=1e-6) for k in "1234"], part("J", "current_source", dc=current), G, R("Rg", 1e6)]
    nodes = ["V.p Ls.p", "Ls.n D1.p D4.n", "V.n D3.p D2.n Rg.p", "D1.n D3.n J.p", "J.n D2.p D4.p g.t Rg.n"]
    t, (i,), run = run_mixed(mixed(parts, [], nodes, "Ls.i", stop_s=0.1, relative_tolerance=1e-6))
    overlap = math.acos(1 - 2 * 100 * math.pi * ls * current / 325) / (100 * math.pi)
    begins = [c.t for c in run.changes if c.path == "main/D1" and c.after and c.t > 0.04]
    ends = [c.t for c in run.changes if c.path == "main/D3" and not c.after and c.t > 0.04]
    assert begins[0] == pytest.approx(0.04, abs=2e-6) and ends[0] - begins[0] == pytest.approx(overlap, rel=2e-3)


def buck(duty, load, h=1e-4, c=1e-4, at=None, **k):
    return mixed([part("p", "pulse", period=1e-5, duty=duty), V(dc=24), part("S", "ideal_switch", on_resistance=0), part("D", "ideal_diode", on_resistance=0), L("L", h), C("C", c, initial=24 * duty if at is None else at), R("R", load), G],
                 [("p", "S.gate")], ["V.p S.p", "S.n D.n L.p", "L.n C.p R.p", "V.n D.p C.n R.n g.t"], "C.v L.i", **{"stop_s": 2e-3, **k})


def test_buck_converter_with_and_without_a_gap_in_its_current():
    t, (v, i), _ = run_mixed(buck(0.4, 2.0, stop_s=5e-3), start="given")
    late = t > 4.99e-3
    assert mean(t, v, 4.9e-3, 5e-3) == pytest.approx(9.6, rel=1e-3) and np.ptp(i[late]) == pytest.approx(9.6 * 0.6 * 1e-5 / 1e-4, rel=5e-3)
    # With a gap the share M solves the balance of charge: M = 2 / (1 + sqrt(1 + 4 K / D^2)), K = 2 L / (R T), for K < 1 - D.
    d, load, h = 0.3, 100.0, 2e-5
    k = 2 * h / (load * 1e-5)
    m = 2 / (1 + math.sqrt(1 + 4 * k / d**2))
    t, (v, i), run = run_mixed(buck(d, load, h=h, c=5e-5, at=24 * m, stop_s=4e-3, relative_tolerance=1e-5), start="given")
    assert mean(t, v, 3.9e-3, 4e-3) == pytest.approx(24 * m, rel=4e-3) and i[t > 3.9e-3].min() == pytest.approx(0, abs=1e-6)


def test_faults_of_switches_are_named():
    both = mixed([part("one", "constant", value=1), V(dc=100), part("S1", "ideal_switch"), part("S2", "ideal_switch"), R("R", 1), G], [("one", "S1.gate S2.gate")], ["V.p S1.p", "S1.n S2.p R.p", "V.n S2.n R.n g.t"])
    d = fault(both, code="SHORTED_SOURCE")
    assert "S1, S2" in d["message"] and "V" in d["message"]
    coil = mixed([part("p", "step", time=0.5, before=1, after=0), V(dc=10), part("S", "ideal_switch"), L("L", 0.1), R("R", 5), G], [("p", "S.gate")], ["V.p S.p", "S.n L.p", "L.n R.p", "V.n R.n g.t"], stop_s=1)
    d = fault(coil, code="INTERRUPTED_CURRENT")
    assert "S opens" in d["message"] and "diode" in d["message"] and "0.5 s" in d["message"]
    wrong = mixed([V(dc=10), part("D", "ideal_diode"), G], [], ["V.p D.p", "V.n D.n g.t"])
    assert "D are closed together" in fault(wrong, code="SHORTED_SOURCE")["message"]
    assert studies.operating_point(wrong)["diagnostics"][0]["code"] == "SWITCHED_MODEL"


@pytest.mark.parametrize("meter", [[], [("ammeter", "p", "n", {})], [("current_sensor", "p", "n", {})], [("current_sensor", "n", "p", {})], [("ccvs", "cp", "cn", {"transresistance": 1})], [("cccs", "cp", "cn", {"gain": 1})],
                                   [("ammeter", "p", "n", {}), ("current_sensor", "p", "n", {})]])
@pytest.mark.parametrize("source", ["voltage_source", "controlled_voltage", "vcvs", "ccvs"])
def test_shoot_through_is_found_behind_every_meter_and_source(meter, source):
    """Whatever measures the current of a bridge has no voltage of its own, so it does not hide that both switches short the supply."""
    parts, nodes, line = [part("one", "constant", value=1), part("S1", "ideal_switch"), part("S2", "ideal_switch"), R("R", 1), G], ["S1.n S2.p R.p"], [("one", "S1.gate S2.gate")]
    if source == "voltage_source":
        parts.append(part("E", source, dc=100))
    elif source == "controlled_voltage":
        parts += [part("E", source), part("u", "constant", value=100)]
        line.append(("u", "E.u"))
    elif source == "vcvs":
        parts += [part("E", source, gain=100), part("c", "voltage_source", dc=1)]
        nodes.append("c.p E.cp")
    else:
        parts += [part("E", source, transresistance=100), part("c", "current_source", dc=1)]
        nodes.append("c.n E.cp")
    low = "E.n S2.n R.n g.t" + (" c.n E.cn" if source == "vcvs" else " c.p E.cn" if source == "ccvs" else "")
    here = "E.p"
    for k, (kind, a, b, fields) in enumerate(meter):
        parts.append(part(f"M{k}", kind, **fields))
        nodes.append(f"{here} M{k}.{a}")
        here = f"M{k}.{b}"
        if kind in ("ccvs", "cccs"):                  # its output feeds a resistor
            parts.append(R(f"RM{k}", 1))
            nodes.append(f"M{k}.p RM{k}.p")
            low += f" M{k}.n RM{k}.n"
    d = fault(mixed(parts, line, [*nodes, f"{here} S1.p", low]), code="SHORTED_SOURCE")
    assert " s S1, S2 are" in d["message"] and d["element_ref"]["element_id"] == "main/E"


def test_transistor_with_its_diode_carries_both_directions():
    """An LC swing through a transistor that is off after its first half: the way back goes through the diode, then all rests."""
    m = mixed([part("p", "step", time=1e-4, before=1, after=0), C("C", 1e-6, initial=10), part("Q", "transistor_switch"), L("L", 1e-3), G], [("p", "Q.gate")], ["C.p Q.p", "Q.n L.p", "C.n L.n g.t"], "C.v L.i", stop_s=4e-4, relative_tolerance=1e-6)
    t, (v, i), run = run_mixed(m, start="given")
    half = math.pi * math.sqrt(1e-9)
    assert [(c.before, c.after) for c in run.changes] == [(1, 2), (2, 0)]
    assert run.changes[0].t == pytest.approx(half, rel=1e-4) and run.changes[1].t == pytest.approx(2 * half, rel=1e-4)
    assert v[-1] == pytest.approx(10, abs=0.05) and i[-1] == pytest.approx(0, abs=1e-6)


def test_modes_are_added_up_once_and_the_factors_are_kept():
    _, _, run = run_mixed(buck(0.4, 2.0, stop_s=5e-4), start="given")
    assert len(run.system._by_mode) <= 4 and run.rejected < 0.05 * run.steps


def test_the_controller_inside_a_subsystem_and_the_same_bytes_twice():
    inner = {"id": "ctrl", **{k: v for k, v in system([("y", "inport", {}), ("k", "gain", {"gain": 800}), ("e", "sum", {"signs": "+-"}), ("r", "constant", {"value": 2}), ("i", "integrator", {}), ("u", "outport", {})],
                                                   [("r", "e.in1"), ("y", "e.in2"), ("e", "k"), ("k", "i"), ("i", "u")]).items() if k != "id"}}
    m = mixed([("c", "subsystem", {}), part("a", "controlled_voltage"), R("R", 1000), C("C", 1e-6), part("s", "voltage_sensor"), G], [("s.out", "c.y"), ("c.u", "a.u")], LOOP_NODES, "C.v", stop_s=2e-2)
    next(e for e in m["systems"][0]["elements"] if e["id"] == "c")["system"] = "ctrl"
    m["systems"].append(inner)
    _, (v,), _ = run_mixed(m)
    assert v[-1] == pytest.approx(2, abs=1e-3)
    assert json.dumps(compile_model(m), sort_keys=True) == json.dumps(compile_model(json.loads(json.dumps(m))), sort_keys=True)


def test_a_search_that_fails_while_an_event_is_located_shortens_the_step(tmp_path):
    """A gain of 1e160: the step is found, a shorter one inside it is not. A shorter step from the start is then the way on."""
    m = json.loads((Path(__file__).resolve().parents[4] / "examples/circuit/dc-drive.json").read_text(encoding="utf-8"))
    m["solver"] |= {"stop_s": 0.1, "max_steps": 3000}
    next(e for e in m["systems"][0]["elements"] if e["id"] == "controller")["parameters"]["gain"] = 1e160
    r = transient(m, tmp_path)
    assert validate_result(r) == [] and (r["status"] == "complete" or r["diagnostics"][0]["code"] in ("STEP_TOO_SMALL", "STEP_LIMIT"))


@pytest.mark.parametrize("method", ["trapezoidal", "gear2"])
def test_recorded_currents_of_a_switched_circuit_add_up_to_zero(method):
    """Coil, capacitor, load and a diode with a junction capacitance, also at the two points of every switching instant."""
    m = mixed([("V", "voltage_source", {"dc": 20}), ("d", "pwm", {"frequency": 2e4}), ("half", "constant", {"value": 0.4}), ("S", "ideal_switch", {"on_resistance": 0.05}), ("D", "diode", {"junction_capacitance": 1e-9, "transit_time": 1e-8}),
               ("L", "inductor", {"inductance": 1e-4}), ("C", "capacitor", {"capacitance": 1e-5}), ("R", "resistor", {"resistance": 5}), ("g", "ground", {})],
              [("half", "d.duty"), ("d.gate", "S.gate")], ["V.p S.p", "S.n D.n L.p", "L.n C.p R.p", "V.n D.p C.n R.n g.t"], "S.i D.i L.i C.i R.i", stop_s=5e-4, method=method)
    t, (s, d, coil, c, r), _ = run_mixed(m)
    assert np.count_nonzero(np.diff(t) == 0) >= 15
    size = max(abs(coil).max(), abs(s).max())
    assert abs(coil - c - r).max() < 1e-6 * size and abs(s + d - coil).max() < 1e-6 * size


@pytest.mark.parametrize("volts, leak", [(2e3, 1e-9), (1e5, 1e-9), (10.0, 1e-4), (-2e3, 1e-9)])
@pytest.mark.parametrize("coil", [None, 0.0, 1e-3])
def test_the_leakage_of_a_blocking_part_is_no_interrupted_coil(volts, leak, coil):
    """A diode that blocks a supply leaks Goff V, also with a coil in series. Nothing was opened, so there is nothing to report."""
    parts, nodes = [V(dc=volts), part("D", "ideal_diode", off_conductance=leak), R("R", 10), G], ["V.n R.n g.t"]
    a, b = ("n", "p") if volts > 0 else ("p", "n")
    if coil is None:
        nodes += [f"V.p D.{a}", f"D.{b} R.p"]
    else:
        parts.append(L("L", coil or 1e-9))
        nodes += [f"V.p D.{a}", f"D.{b} L.p", "L.n R.p"]
    for start in ("rest", "given"):
        t, (v, i), _ = run_mixed(mixed(parts, [], nodes, "D.v D.i", stop_s=1e-3), start=start)
        want = -abs(volts) * leak / (1 + 10 * leak)
        assert t[-1] == 1e-3 and i[-1] == pytest.approx(want, rel=1e-6) and v[-1] == pytest.approx(want / leak, rel=1e-6)


def test_two_open_switches_share_a_high_voltage_beside_a_coil_at_rest():
    """A step-up converter at 3 kV before its first pulse: the leakage of switch and diode passes the node of the coil, and the coil has no current."""
    m = mixed([part("p", "pulse", period=1e-4, duty=0.5, delay=5e-5), V(dc=3e3), L("L", 1e-2), part("S", "ideal_switch"), part("D", "ideal_diode"), C("C", 1e-6, initial=6e3), R("R", 1e5), G],
              [("p", "S.gate")], ["V.p L.p", "L.n S.p D.p", "D.n C.p R.p", "V.n S.n C.n R.n g.t"], "L.i C.v", stop_s=3e-4)
    t, (i, v), _ = run_mixed(m, start="given")
    assert t[-1] == 3e-4 and i.max() == pytest.approx(3e3 / 1e-2 * 5e-5, rel=1e-2)


def test_a_coil_without_a_way_out_is_still_named():
    """At the start and later, with and without a source, and when two switches in parallel open together."""
    started = mixed([V(dc=10), part("S", "ideal_switch"), L("L", 0.1, initial=1.0), R("R", 5), G], [("p", "S.gate")], ["V.p S.p", "S.n L.p", "L.n R.p", "V.n R.n g.t"])
    started["systems"][0]["elements"].insert(0, {"id": "p", "type": "constant", "parameters": {"value": 0}})
    assert "S opens" in fault(started, code="INTERRUPTED_CURRENT", start="given")["message"]
    alone = mixed([part("p", "step", time=1e-3, before=1, after=0), part("S", "ideal_switch"), L("L", 0.1, initial=1.0), R("R", 5), G], [("p", "S.gate")], ["S.n L.p", "L.n R.p", "S.p R.n g.t"], stop_s=1e-2)
    assert "S opens" in fault(alone, code="INTERRUPTED_CURRENT", start="given")["message"]
    two = mixed([part("p", "step", time=0.5, before=1, after=0), V(dc=1e3), part("S1", "ideal_switch"), part("S2", "ideal_switch"), L("L", 0.1), R("R", 5), G], [("p", "S1.gate S2.gate")], ["V.p S1.p S2.p", "S1.n S2.n L.p", "L.n R.p", "V.n R.n g.t"], stop_s=1)
    assert "opens" in fault(two, code="INTERRUPTED_CURRENT")["message"]


def test_signals_of_sensors_carry_their_units():
    m = mixed([V(dc=10), part("M", "dc_machine", resistance=1, inductance=1e-3, constant=0.1), part("J", "inertia", inertia=0.01), part("i", "current_sensor"), part("v", "voltage_sensor"), part("w", "speed_sensor"), part("a", "angle_sensor"), G],
              [], ["V.p i.p v.p", "i.n M.p", "V.n M.n v.n g.t"], "i.out v.out w.out a.out", shafts=["M.shaft J.shaft w.shaft a.shaft"], stop_s=0.01)
    assert [p.unit for p in studies.Bench(m, mixed=True).probes] == ["A", "V", "rad/s", "rad"]
    from qe_circuit.base import REGISTRY
    from qe_circuit.circuit.coupling import Sensor
    assert all(set(k.output_units) == set(k.outputs) for k in REGISTRY.values() if isinstance(k, type) and issubclass(k, Sensor))


@pytest.mark.parametrize("first, second", [("V1", "V2"), ("V2", "V1")])
def test_a_harmless_ring_hides_no_short(first, second):
    """Two sources, each with a closed switch across it, one of them at 0 V. The order in the file plays no part."""
    volts = {"V1": 0, "V2": 10}
    m = mixed([part("one", "constant", value=1), *(V(k, dc=volts[k]) for k in (first, second)), part("S1", "ideal_switch"), part("S2", "ideal_switch"), G], [("one", "S1.gate S2.gate")], ["V1.p S1.p", "V2.p S2.p", "V1.n S1.n V2.n S2.n g.t"])
    d = fault(m, code="SHORTED_SOURCE")
    assert d["element_ref"]["element_id"] == "main/V2" and " S2 are" in d["message"]


@pytest.mark.parametrize("order", [("D", "S"), ("S", "D")])
@pytest.mark.parametrize("ron", [0, 1e-3])
def test_a_diode_beside_a_switch_hides_no_short(order, ron):
    """A diode that the source drives backwards is no short. The closed switch beside it is, whichever comes first."""
    kinds = {"D": ("ideal_diode", ["V.n", "V.p"]), "S": ("ideal_switch", ["V.p", "V.n"])}
    m = mixed([part("p", "step", time=0.5, before=0, after=1), V(dc=10), *(part(k, kinds[k][0], on_resistance=ron) for k in order), G], [("p", "S.gate")], ["V.p S.p D.n", "V.n S.n D.p g.t"], "S.i", stop_s=1)
    d = fault(m, code="SHORTED_SOURCE")
    assert "0.5 s S are" in d["message"]


def test_diodes_of_a_second_source_still_take_over_at_once():
    """Without any resistance a diode must block in the instant in which a switch closes, also where another source has a harmless ring."""
    m = mixed([part("p", "pulse", period=1e-5, duty=0.5), part("one", "constant", value=1), V("V0", dc=0), part("S0", "ideal_switch", on_resistance=1e-3), V(dc=24), part("S", "ideal_switch", on_resistance=0), part("D", "ideal_diode", on_resistance=0), L("L", 1e-4, initial=6), R("R", 2), G],
              [("p", "S.gate"), ("one", "S0.gate")], ["V0.p S0.p", "V.p S.p", "S.n D.n L.p", "L.n R.p", "V0.n S0.n V.n D.p R.n g.t"], "L.i", stop_s=2e-4)
    t, (i,), _ = run_mixed(m, start="given")
    assert mean(t, i, 1e-4, 2e-4) == pytest.approx(6, rel=1e-2)
