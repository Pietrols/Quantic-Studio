"""Logic and circuit together (WP-6.37)."""
import math

import numpy as np
import pytest
from circuit_models import damaged, mixed, run_mixed
from qe_circuit.circuit import studies
from qe_circuit.study import transient
from qe_core.simulation import validate_result
from test_circuit_mixed import G, V, part

LOGIC = {"supply": 5.0, "low": 0.3, "high": 0.6, "resistance_low": 50.0, "resistance_high": 100.0, "pull": 2e4}
S, LOW, HIGH = 5.0, 1.5, 3.0


def model(parts, nodes=(), digital=(), lines=(), record="", **solver):
    m = mixed([*parts, G], lines, nodes, record or None, relative_tolerance=solver.pop("relative_tolerance", 1e-6), **solver)
    m["systems"][0]["nodes"] += [{"id": f"d_{k}", "kind": "digital", "terminals": [dict(zip(("element", "port"), e.split("."), strict=True)) for e in ends.split()]} for k, ends in enumerate(digital)]
    return m


def pin(name, **fields):
    return part(name, "logic_pin", **{**LOGIC, **fields})


def flips(t, y):
    """Times at which a recorded level changes."""
    return t[1:][np.diff(y) != 0]


def pattern(name, times, levels):
    return part(name, "logic_pattern", times=times, levels=levels)


R1K, C1N = part("R", "resistor", resistance=1000), part("C", "capacitor", capacitance=1e-9)


def test_an_edge_through_a_resistor_and_a_capacitor_arrives_when_the_exponential_says_so():
    m = model([pattern("u", [0, 1e-6, 11e-6], "010"), pin("a"), R1K, C1N, pin("b"), part("g", "not_gate", rise=10e-9, fall=20e-9)], ["a.p R.p", "R.n C.p b.p", "a.n C.n b.n g.t"],
              ["u.out a.d", "b.d g.in1", "g.out"], record="C.v b.d g.out", stop_s=2e-5)
    m["systems"][0]["elements"][5]["id"] = "inv"
    m["systems"][0]["nodes"][-2]["terminals"][1]["element"] = m["systems"][0]["nodes"][-1]["terminals"][0]["element"] = "inv"
    m["record"][2]["element"] = "inv"
    t, (_, b, out), _ = run_mixed(m)
    up = 1e-6 + 1100e-9 * math.log(S / (S - HIGH))
    full = S * (1 - math.exp(-10e-6 / 1.1e-6))
    down = 11e-6 + 1050e-9 * math.log(full / LOW)
    assert flips(t, b) == pytest.approx([up, down], abs=1e-10) and flips(t, out)[1:] == pytest.approx([up + 20e-9, down + 10e-9], abs=1e-10)


def test_oscillator_of_one_inverter():
    """The threshold pair makes the period: charge from low to high and back, through the output resistance as well."""
    m = model([part("inv", "not_gate"), pin("a"), R1K, C1N, pin("b")], ["a.p R.p", "R.n C.p b.p", "a.n C.n b.n g.t"], ["inv.out a.d", "b.d inv.in1"], record="b.d", stop_s=2e-5)
    t, (b,), _ = run_mixed(m, start="given")
    period = 1100e-9 * math.log((S - LOW) / (S - HIGH)) + 1050e-9 * math.log(HIGH / LOW)
    ups = flips(t, b)[2::2]
    assert np.diff(ups) == pytest.approx(period, rel=5e-5) and len(ups) > 10


def test_an_edge_takes_its_time():
    m = model([pattern("u", [0, 1e-6, 3e-6], "010"), pin("a", edge_time=1e-7), R1K], ["a.p R.p", "R.n a.n g.t"], ["u.out a.d"], record="a.d R.v", stop_s=4e-6)
    m["systems"][0]["elements"][2]["parameters"]["resistance"] = 1e6
    t, (d, v), _ = run_mixed(m)
    assert flips(t, d) == pytest.approx([1e-6 + 0.6e-7, 3e-6 + 0.7e-7], abs=1e-10)
    assert np.interp(1.05e-6, t, v) == pytest.approx(2.5, abs=1e-3) and np.interp(2e-6, t, v) == pytest.approx(5 * 1e6 / (1e6 + 100), rel=1e-6)


def test_an_overloaded_output_reads_low():
    """High behind 100 ohm on a load of 25 ohm is 1 V, and that is a low level whatever the output wants."""
    m = model([part("one", "logic_constant"), pin("a"), R1K], ["a.p R.p", "R.n a.n g.t"], ["one.out a.d"], record="a.d R.v")
    m["systems"][0]["elements"][2]["parameters"]["resistance"] = 25
    _, (d, v), _ = run_mixed(m)
    assert v[-1] == pytest.approx(1.0) and d[-1] == 0


def test_open_drain_bus_rises_through_its_resistor():
    parts = [pattern("u", [0, 1e-6, 2e-6], "101"), part("x", "buffer", output="open_drain"), pin("a"), V(dc=5), part("P", "resistor", resistance=4700), part("C", "capacitor", capacitance=1e-10)]
    m = model(parts, ["V.p P.p", "P.n a.p C.p", "V.n a.n C.n g.t"], ["u.out x.in1", "x.out a.d"], record="a.d C.v", stop_s=6e-6)
    t, (d, v), _ = run_mixed(m)
    low = 5 * 50 / 4750
    assert flips(t, d)[1] == pytest.approx(2e-6 + 4.7e-7 * math.log((S - low) / (S - HIGH)), abs=1e-10) and v[0] == pytest.approx(5, rel=1e-4)


def test_a_counter_counts_the_periods_of_a_sine():
    parts = [V(dc=2.5, shape="sine", amplitude=2.4, frequency=1000, phase=-math.pi / 2), pin("a"), part("n", "counter", bits=4, initial=0)]
    m = model(parts, ["V.p a.p", "V.n a.n g.t"], ["a.d n.clk", *[f"n.q{k}" for k in range(4)]], record="n.q0 n.q1 n.q2 n.q3", stop_s=9.9e-3)
    t, q, _ = run_mixed(m)
    assert sum(int(q[k][-1]) << k for k in range(4)) == 10
    assert flips(t, q[0])[0] == pytest.approx((math.pi / 2 + math.asin(0.5 / 2.4)) / (2000 * math.pi), abs=2e-9)


def test_levels_and_signals():
    """A signal becomes a level, passes a delay of 1 ms and becomes a gate; the switch charges a capacitor."""
    parts = [part("s", "sine", frequency=2 * math.pi * 50), part("a", "signal_to_logic", threshold=0, hysteresis=0.2), part("b", "buffer", rise=1e-3, fall=1e-3), part("c", "logic_to_signal", high=2), part("k", "gain", gain=1),
             V(dc=10), part("S", "ideal_switch"), R1K]
    m = model(parts, ["V.p S.p", "S.n R.p", "V.n R.n g.t"], ["a.d b.in1", "b.out c.d"], [("s", "a.in"), ("c.out", "k"), ("k", "S.gate")], record="R.v", stop_s=0.04)
    t, (v,), run = run_mixed(m, start="given")
    late = math.asin(0.1) / (100 * math.pi) + 1e-3
    assert [c.t for c in run.changes if c.path.endswith("/S")] == pytest.approx([late, 0.01 + late, 0.02 + late, 0.03 + late], abs=1e-9) and v.max() == pytest.approx(10, rel=1e-4)


def oscillator():
    return model([part("inv", "not_gate"), pin("a"), R1K, C1N, pin("b")], ["a.p R.p", "R.n C.p b.p", "a.n C.n b.n g.t"], ["inv.out a.d", "b.d inv.in1"], record="b.d C.v", stop_s=5e-6)


def test_public_study_and_refusals(tmp_path):
    r = transient(oscillator(), tmp_path / "a")
    assert r["status"] == "complete" and validate_result(r) == [] and r["values"]["logic"]["levels"], r["diagnostics"]
    assert studies.operating_point(oscillator())["diagnostics"][0]["code"] == "MIXED_MODEL"
    m = oscillator()
    m["systems"][0]["nodes"][-1]["terminals"].append({"element": "a", "port": "d"})
    m["systems"][0]["nodes"][-2]["terminals"].pop()
    assert transient(m, tmp_path / "b")["diagnostics"][0]["code"] == "TWO_PINS"
    m = oscillator()
    del m["systems"][0]["elements"][1]["parameters"]["supply"]
    d = transient(m, tmp_path / "c")["diagnostics"][0]
    assert d["element_ref"]["field"] == "supply" and "family" in d["message"]
    m["systems"][0]["elements"][1]["parameters"] = {"supply": 5, "family": "atmega328p"}
    assert transient(m, tmp_path / "d")["status"] == "complete"


def test_no_damage_to_a_model_with_logic_and_circuit_ends_in_an_exception(tmp_path):
    for k, (path, bad, m) in enumerate(damaged(oscillator())):
        if k % 7 == 0:
            r = transient(m, tmp_path / str(k), progress=lambda _: False)
            assert validate_result(r) == [] and (r["status"] != "failed" or r["diagnostics"]), (path, bad)


@pytest.mark.parametrize("value, level", [(0.5, 0), (0.5000001, 1), (0.4999999, 0)])
def test_a_signal_exactly_at_the_threshold_is_not_above_it(value, level):
    """Without hysteresis there is nothing between the levels, so the level is known from the first instant."""
    m = model([part("s", "constant", value=value), part("a", "signal_to_logic"), part("c", "logic_to_signal"), part("k", "gain", gain=1), V(dc=1), part("R", "resistor", resistance=1)], ["V.p R.p", "V.n R.n g.t"], digital=["a.d c.d"], lines=[("s", "a.in"), ("c", "k")], record="k.out", stop_s=1e-3)
    t, (y,), _ = run_mixed(m)
    assert set(y[t > 0].tolist()) == {float(level)} and y[t == 0][-1] == level


def test_a_level_read_from_the_circuit_reaches_a_signal_without_a_gate_between():
    """A sine at a pin that only reads, and the signal of its level: 1 from the upper threshold to the lower one."""
    m = model([V(dc=2.5, shape="sine", amplitude=2.5, frequency=50), pin("P"), part("c", "logic_to_signal", high=3), part("k", "gain", gain=1)],
              ["V.p P.p", "V.n P.n g.t"], digital=["P.d c.d"], lines=[("c", "k")], record="V.v k.out", stop_s=0.04)
    t, (v, y), _ = run_mixed(m)
    late = t > 0.005
    assert (y[late & (v > HIGH + 1e-6)] == 3).all() and (y[late & (v < LOW - 1e-6)] == 0).all()
    w, down, up = 100 * math.pi, math.asin(0.4), math.asin(0.2)              # 1.5 V on the way down, 3 V on the way up
    assert flips(t[late], y[late]) == pytest.approx([(math.pi + down) / w, (2 * math.pi + up) / w, (3 * math.pi + down) / w], abs=1e-7)
