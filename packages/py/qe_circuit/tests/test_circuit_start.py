"""Starts from given values: they hold exactly, values that others determine follow, and contradictions are named."""
import math

import numpy as np
import pytest
from circuit_models import mixed, run_mixed
from qe_circuit.circuit import studies
from test_circuit_mixed import C, G, R, V, part


def first(m):
    """The first row of a run from given values."""
    t, y, _ = run_mixed(m, start="given")
    assert t[0] == 0
    return y[:, 0]


def test_inertias_on_one_shaft_and_behind_a_gear_follow_the_one_with_a_speed():
    """10 rad/s on the fast side of a gear 4:1 is 2.5 rad/s behind it. The kinetic energy then drains through the friction as one inertia."""
    parts = [part("J1", "inertia", inertia=0.1, initial_speed=10), part("J2", "inertia", inertia=0.3), part("g", "gearbox", ratio=4), part("J3", "inertia", inertia=1.6), part("f", "friction", coefficient=0.1)]
    m = mixed(parts, [], [], "J1.shaft J3.shaft", shafts=["J1.shaft J2.shaft g.fast f.shaft", "g.slow J3.shaft"], stop_s=5.0, relative_tolerance=1e-7)
    t, y, _ = run_mixed(m, start="given")
    assert y[:, 0] == pytest.approx([10, 2.5], rel=1e-12)
    assert np.abs(y[0] - 10 * np.exp(-t * 0.1 / (0.1 + 0.3 + 1.6 / 16))).max() < 1e-4


@pytest.mark.parametrize("speed, code", [(2.5, None), (3.0, "START_CONTRADICTION"), (0.0, "START_CONTRADICTION")])
def test_a_speed_that_the_gear_does_not_allow_is_refused(tmp_path, speed, code):
    parts = [part("J1", "inertia", inertia=0.1, initial_speed=10), part("g", "gearbox", ratio=4), part("J3", "inertia", inertia=1, initial_speed=speed)]
    r = studies.transient(mixed(parts, [], [], "J1.shaft", shafts=["J1.shaft g.fast", "g.slow J3.shaft"], stop_s=1), tmp_path, start="given")
    assert (r["status"] == "complete") == (code is None)
    if code:
        d = r["diagnostics"][0]
        assert d["code"] == code and d["element_ref"]["element_id"] == "main/J3" and d["element_ref"]["field"] == "initial_speed" and "rad/s" in d["message"]


def test_capacitors_on_both_sides_of_an_ideal_transformer():
    parts = [C("C1", 1e-6, initial=8), part("T", "ideal_transformer", ratio=4), C("C2", 1e-6), R("R1", 100), G]
    assert first(mixed(parts, [], ["C1.p T.p1 R1.p", "T.p2 C2.p", "C1.n T.n1 T.n2 C2.n R1.n g.t"], "C1.v C2.v", stop_s=1e-4)) == pytest.approx([8, 2], rel=1e-12)


def test_many_capacitors_in_a_ladder_of_rings():
    """Forty in parallel, one of them with a value: thirty-nine follow."""
    parts = [*(C(f"C{k}", 1e-6, **({"initial": 7} if k == 23 else {})) for k in range(40)), R("R1", 100), G]
    m = mixed(parts, [], [" ".join([*(f"C{k}.p" for k in range(40)), "R1.p"]), " ".join([*(f"C{k}.n" for k in range(40)), "R1.n g.t"])], "C0.v C39.v", stop_s=1e-4)
    assert first(m) == pytest.approx([7, 7], rel=1e-12)


def test_a_source_that_follows_a_signal_in_a_ring_with_its_own_current():
    """V gives 1 V, the controlled source must give the same: u = 100 i, so 10 mA flow. The loop goes through the signal side."""
    parts = [V(dc=1), part("E", "controlled_voltage"), part("s", "current_sensor"), part("k", "gain", gain=100), G]
    i, = first(mixed(parts, [("s.out", "k"), ("k", "E.u")], ["V.p E.p", "E.n s.p", "V.n s.n g.t"], "s.i", stop_s=1e-3))
    assert i == pytest.approx(0.01, rel=1e-9)


def test_a_current_that_a_controller_sets_by_its_own_voltage_needs_no_resistance(tmp_path):
    """i = 1 mA - 1 mS v into a capacitor: at rest 1 V. Without the controller the node has no way, and that is still said."""
    parts = [part("J", "controlled_current"), C("C1", 1e-6), part("s", "voltage_sensor"), part("k", "gain", gain=-1e-3), part("b", "constant", value=1e-3), part("a", "sum", signs="++"), G]
    wires = ["J.n C1.p s.p", "J.p C1.n s.n g.t"]
    t, y, _ = run_mixed(mixed(parts, [("s.out", "k"), ("k", "a.in1"), ("b", "a.in2"), ("a", "J.u")], wires, "C1.v", stop_s=1e-3))
    assert y[0] == pytest.approx(1, rel=1e-9)
    alone = [p for p in parts if p[0] not in ("k", "a", "s")]
    r = studies.transient(mixed(alone, [("b", "J.u")], ["J.n C1.p", "J.p C1.n g.t"], "C1.v", stop_s=1e-3), tmp_path)
    assert r["diagnostics"][0]["code"] == "FLOATING" and "C1" in r["diagnostics"][0]["message"]


def test_a_start_value_holds_beside_a_closed_switch():
    """A switch of 1 milliohm across a capacitor of 5 V: 5000 A flow from the first instant, and the voltage is not divided."""
    parts = [C("C1", 1e-6, initial=5), part("D", "ideal_diode", forward_voltage=0, on_resistance=1e-3), G]
    t, y, _ = run_mixed(mixed(parts, [], ["C1.p D.p", "C1.n D.n g.t"], "C1.v", stop_s=5e-9), start="given")
    assert y[0, 0] == pytest.approx(5, rel=1e-12) and y[0, -1] == pytest.approx(5 * math.exp(-5), rel=2e-2)


def test_messages_of_the_first_instant_name_speeds_and_voltages():
    """The equations of the start name their unknowns as the circuit does; a shaft is a speed there too."""
    from circuit_models import mixed
    from qe_circuit.circuit.start import Held
    from qe_circuit.circuit.studies import Bench
    m = mixed([("V", "voltage_source", {"dc": 1}), ("R", "resistor", {"resistance": 1}), ("g", "ground", {}), ("J", "inertia", {"inertia": 1.0, "initial_speed": 2.0}), ("f", "friction", {"coefficient": 1.0})], [], ["V.p R.p", "V.n R.n g.t"], shafts=["J.shaft f.shaft"])
    s = Bench(m, mixed=True).system
    wide = Held(s, [(next(p for p in s.parts if p.type == "inertia"), "shaft", "ground", 2.0, "initial_speed")])
    assert [wide.name(k) for k in range(s.size)] == [s.name(k) for k in range(s.size)] and {"v(n_0)", "w(n_2)"} <= {s.name(k) for k in range(s.size)}
    assert wide.name(s.size) == "i(J)" and "w(n_2)" in str(wide.explain_singular(np.zeros((wide.size, wide.size)) + np.diag([0.0 if s.name(k) == "w(n_2)" else 1.0 for k in range(s.size)] + [1.0])))


def loop(ki=50.0, r=1e3, c=1e-6, ref=2.0, x0=0.0, extra=(), lines=()):
    """An integrator steers the voltage of an RC circuit to a reference: v' = (ki x - v) / RC, x' = ref - v."""
    return mixed([part("ref", "constant", value=ref), part("e", "sum", signs="+-"), part("x", "integrator", initial=x0), part("k", "gain", gain=ki), part("E", "controlled_voltage"), R("R", r), C("C", c, initial=0.7), part("s", "voltage_sensor"), G, *extra],
                 [("ref", "e.in1"), ("s", "e.in2"), ("e", "x"), ("x", "k"), ("k", "E.u"), *lines], ["E.p R.p", "R.n C.p s.p", "E.n C.n s.n g.t"], "C.v x.out", stop_s=0.2)


def test_a_start_at_rest_is_the_equilibrium_of_controller_and_circuit():
    """At rest the input of the integrator is zero, so the voltage is the reference and the integrator has what that takes, whatever its initial value."""
    for x0 in (0.0, 0.3):
        t, (v, x), run = run_mixed(loop(x0=x0), start="rest")
        assert np.abs(v - 2.0).max() < 1e-8 and np.abs(x - 2.0 / 50).max() < 1e-9 and run.unsettled == []
        t, (v, x), _ = run_mixed(loop(x0=x0), start="given")
        assert v[0] == pytest.approx(0.7, abs=1e-9) and x[0] == x0 and v[-1] == pytest.approx(2.0, rel=1e-3)


def test_a_filter_and_a_proportional_loop_rest_together():
    """Statically v = k (ref - f), f = v: a first-order filter in the way changes nothing at rest."""
    m = mixed([part("ref", "constant", value=2), part("e", "sum", signs="+-"), part("k", "gain", gain=9), part("E", "controlled_voltage"), R("R", 1e3), C("C", 1e-6), part("s", "voltage_sensor"), part("f", "transfer_function", denominator=[0.01, 1]), G],
              [("ref", "e.in1"), ("s", "f"), ("f", "e.in2"), ("e", "k"), ("k", "E.u")], ["E.p R.p", "R.n C.p s.p", "E.n C.n s.n g.t"], "C.v f.out", stop_s=0.05)
    _, (v, f), _ = run_mixed(m, start="rest")
    assert np.abs(v - 1.8).max() < 1e-8 and np.abs(f - 1.8).max() < 1e-8


def test_a_state_without_a_rest_begins_from_its_own_value_and_is_named(tmp_path):
    """A meter that adds up for ever has no rest. It must not keep the loop beside it from its own."""
    m = loop(extra=[part("meter", "integrator", initial=5)], lines=[("s", "meter")])
    m["record"].append({"element": "meter", "port": "out", "label": "meter"})
    t, (v, x, total), run = run_mixed(m, start="rest")
    assert np.abs(v - 2.0).max() < 1e-8 and total == pytest.approx(5 + 2 * t, rel=1e-6) and [name.split(".")[0] for name in run.unsettled] == ["main/meter"]
    r = studies.transient(m, tmp_path / "a", start="auto")
    (note,) = [d for d in r["diagnostics"] if d["code"] == "STATE_WITHOUT_REST"]
    assert note["severity"] == "info" and "meter" in note["message"] and "k" not in note["message"].split(": ")[0].split()


@pytest.mark.parametrize("value, x0", [(1.0, 0.3), (0.0, 0.3), (-2.0, 0.0)])
def test_an_open_integrator_begins_from_its_own_value(value, x0):
    """Nothing says where an integrator with a constant input rests; with an input of zero every place would do."""
    m = mixed([part("u", "constant", value=value), part("x", "integrator", initial=x0), part("E", "controlled_voltage"), R("R", 1), C("C", 1e-6), G], [("u", "x"), ("x", "E.u")], ["E.p R.p", "R.n C.p", "E.n C.n g.t"], "x.out C.v", stop_s=0.1)
    t, (x, v), run = run_mixed(m, start="rest")
    assert x == pytest.approx(x0 + value * t, abs=1e-9) and v[0] == pytest.approx(x0, abs=1e-9) and len(run.unsettled) == 1


def test_a_reference_out_of_reach_leaves_the_start_as_given():
    """The limited integrator can give 1 V of the 2 V that are asked for, so there is no rest inside its limits."""
    m = loop(x0=0.01)
    next(e for e in m["systems"][0]["elements"] if e["id"] == "x")["parameters"] |= {"upper": 0.02}
    t, (v, x), run = run_mixed(m, start="rest")
    assert x[0] == pytest.approx(0.01) and v[0] == pytest.approx(0.5, abs=1e-6) and x[-1] == pytest.approx(0.02) and v[-1] == pytest.approx(1.0, rel=1e-3) and run.unsettled


def test_currents_of_the_first_instant_when_a_run_falls_back_to_given_values():
    """Control by a relay never rests, so its run begins as given; the capacitor then takes the current of the coil from the first instant on."""
    m = mixed([V(dc=10), part("S", "ideal_switch"), part("D", "ideal_diode"), part("L", "inductor", inductance=1e-3, initial=3.0), C("C", 1e-5, initial=5.0), R("R", 5), part("s", "voltage_sensor"), part("k", "gain", gain=-1), part("y", "relay", on_point=-4, off_point=-6), G],
              [("s.out", "k"), ("k", "y"), ("y", "S.gate")], ["V.p S.p", "S.n D.n L.p", "L.n C.p R.p s.p", "V.n D.p C.n R.n s.n g.t"], "C.i L.i R.i", stop_s=1e-4)
    for start in ("auto", "given"):
        b = studies.Bench(m, mixed=True)
        _, y = studies.run_rows(b, start=start)
        assert y[0] == pytest.approx([2.0, 3.0, 1.0], rel=1e-6)
