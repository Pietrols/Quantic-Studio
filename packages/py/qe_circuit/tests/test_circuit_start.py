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
