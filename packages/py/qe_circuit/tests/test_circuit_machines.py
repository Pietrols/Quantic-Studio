"""Shafts, loads and machines (WP-6.33) against closed answers, the equivalent circuit and an independent integrator."""
import math

import numpy as np
import pytest
from circuit_models import mixed, run_mixed
from qe_circuit.base import REGISTRY
from qe_circuit.circuit.devices import numeric_slopes
from scipy.integrate import solve_ivp
from scipy.optimize import brentq
from test_circuit_mixed import G, V, part

DC = {"resistance": 0.5, "inductance": 5e-3, "constant": 0.8}
IM = {"stator_resistance": 0.4, "rotor_resistance": 0.35, "stator_leakage": 2e-3, "rotor_leakage": 2e-3, "magnetising": 60e-3, "pole_pairs": 2}
PM = {"resistance": 0.3, "inductance_d": 3e-3, "inductance_q": 5e-3, "flux": 0.1, "pole_pairs": 4}
W = 100 * math.pi


def machine(kind, **fields):
    cls = REGISTRY[kind]
    return cls("main/M", {k: s.default for k, s in cls.P.items()} | fields)


@pytest.mark.parametrize("kind, fields, v", [
    ("induction_machine", IM, [100, -30, -50, 120, 5, -3, 2, 7]), ("pm_machine", PM, [40, 10, -60, 200, 3, 8, 0.3]),
    ("dc_machine_wound", {"resistance": 1, "inductance": 0.01, "field_resistance": 100, "field_inductance": 5, "mutual": 1.2}, [200, 3, 180, 5, 90, 12, 1.5]), ("fan_load", {"rated_torque": 20, "rated_speed": 150, "breakaway": 1}, [100]), ("fan_load", {"rated_torque": 20, "rated_speed": 150}, [-70])])
def test_slopes_and_the_balance_of_power(kind, fields, v):
    m = machine(kind, **fields)
    m.prepare(27, 0.026, 0)
    i, g, q, c, *_ = m.load([float(x) for x in v], None, 0.0)
    n = len(v)
    gn, cn = numeric_slopes(m, [float(x) for x in v], h=1e-5)
    assert np.reshape(g, (n, n)) == pytest.approx(gn, abs=1e-5 * max(np.abs(gn).max(), 1e-9), rel=1e-5)
    if c is not None:
        assert np.reshape(c, (n, n)) == pytest.approx(cn, abs=1e-5 * max(np.abs(cn).max(), 1e-12), rel=1e-5)


def torque_and_power(kind, fields, v, copper):
    """Terminal power = copper loss + shaft power + change of the field energy, at any instant and any values."""
    m = machine(kind, **fields)
    i = m.law([float(x) for x in v])[0]
    w = v[3]
    electric = sum(a * b for a, b in zip(v[:3], i[:3], strict=True))
    shaft = -i[3] * w
    # Rows 4 on: what is left of each winding voltage drives its flux: power = current times that.
    field = sum(a * b for a, b in zip(v[4:4 + len(copper)], i[4:4 + len(copper)], strict=True))
    loss = sum(r * x * x for r, x in zip(copper, v[4:], strict=False))
    return electric, 1.5 * loss + shaft + 1.5 * field


def test_no_power_is_lost_inside_a_machine():
    for v in ([100, -30, -70, 120, 5, -3, 2, 7], [10, 60, -70, -50, 15, 9, -12, 1]):
        a, b = torque_and_power("induction_machine", IM, v, (0.4, 0.4, 0.35, 0.35))
        assert a == pytest.approx(b, rel=1e-12)
    a, b = torque_and_power("pm_machine", PM, [40, 10, -50, 200, 3, 8, 0.3], (0.3, 0.3))
    assert a == pytest.approx(b, rel=1e-12)


def test_dc_machine_runs_up_as_its_second_order_equation():
    j, k, r, h, u = 0.05, 0.8, 0.5, 5e-3, 120.0
    m = mixed([V(shape="pulse", high=u), part("M", "dc_machine", **DC), part("J", "inertia", inertia=j), G], [], ["V.p M.p", "V.n M.n g.t"], "J.shaft M.i", shafts=["M.shaft J.shaft"], stop_s=0.5, relative_tolerance=1e-6)
    t, (w, i), _ = run_mixed(m, start="given")
    s1, s2 = np.roots([h * j, r * j, k * k]).astype(complex)
    exact = u / k * (1 + (s2 * np.exp(s1 * t) - s1 * np.exp(s2 * t)) / (s1 - s2)).real
    assert np.abs(w - exact).max() < 0.05 and w[-1] == pytest.approx(150, rel=1e-3) and i.max() < u / r


def test_dc_machine_with_load_at_rest():
    """Rest: u = R i + k w and k i = B w + T."""
    m = mixed([V(dc=120), part("M", "dc_machine", **DC), part("B", "friction", coefficient=0.01), part("T", "load_torque", torque=8), part("s", "speed_sensor"), part("y", "gain", gain=1), G], [("s.out", "y")],
              ["V.p M.p", "V.n M.n g.t"], "s.out M.i", shafts=["M.shaft B.shaft T.shaft s.shaft"])
    _, (w, i), _ = run_mixed(m)
    want = np.linalg.solve([[0.8, 0.5], [-0.01, 0.8]], [120, 8])
    assert (w[-1], i[-1]) == pytest.approx(want, rel=1e-6)


def test_wound_machine_agrees_with_the_constant_field_when_its_field_is_settled():
    m = mixed([V(dc=200), part("M", "dc_machine_wound", resistance=1, inductance=0.01, field_resistance=100, field_inductance=5, mutual=1.2), part("T", "load_torque", torque=10), G], [],
              ["V.p M.p M.fp", "V.n M.n M.fn g.t"], "M.shaft M.i", shafts=["M.shaft T.shaft"])
    _, (w, i), _ = run_mixed(m)
    assert i[-1] == pytest.approx(10 / (1.2 * 2), rel=1e-6) and w[-1] == pytest.approx((200 - i[-1]) / 2.4, rel=1e-6)


def test_gearbox_and_elastic_shaft():
    """Two inertias on a spring swing with sqrt(K (1/J1 + 1/J2)); behind a gearbox of 5 an inertia counts 25 times."""
    m = mixed([part("J1", "inertia", inertia=0.1, initial_speed=10), part("S", "elastic_shaft", stiffness=400), part("J2", "inertia", inertia=0.3)], [], [], "J1.shaft J2.shaft",
              shafts=["J1.shaft S.one", "S.two J2.shaft"], stop_s=0.2, relative_tolerance=1e-6, method="trapezoidal")
    t, (a, b), _ = run_mixed(m, start="given")
    w = math.sqrt(400 * (1 / 0.1 + 1 / 0.3))
    assert np.abs(b - 2.5 * (1 - np.cos(w * t))).max() < 5e-3 and np.abs(0.1 * a + 0.3 * b - 1).max() < 1e-9
    m = mixed([part("T", "load_torque", torque=-2), part("J1", "inertia", inertia=0.1), part("X", "gearbox", ratio=0.2), part("J2", "inertia", inertia=0.02)], [], [], "J1.shaft J2.shaft",
              shafts=["T.shaft J1.shaft X.fast", "X.slow J2.shaft"], stop_s=1)
    t, (a, b), _ = run_mixed(m, start="given")
    assert a[-1] == pytest.approx(2 / (0.1 + 0.02 * 25), rel=1e-6) and b[-1] == pytest.approx(5 * a[-1], rel=1e-9)


def mains(volt, w=W, shift=0.0):
    """Three phase sources in a star; volt is the peak of a phase."""
    parts = [V(f"V{k}", shape="sine", amplitude=volt, frequency=w / (2 * math.pi), phase=math.pi / 2 + shift - n * 2 * math.pi / 3) for n, k in enumerate("abc")]
    return parts, ["Va.p M.a", "Vb.p M.b", "Vc.p M.c", "Va.n Vb.n Vc.n g.t"]


def test_induction_machine_against_an_independent_integrator_and_its_equivalent_circuit():
    """Run-up from rest at full voltage. The other program is SciPy on the five equations in flux linkages, a different choice of states."""
    parts, nodes = mains(325)
    m = mixed([*parts, part("M", "induction_machine", **IM), part("J", "inertia", inertia=0.1), part("F", "fan_load", rated_torque=30, rated_speed=150), G], [], nodes, "J.shaft M.i",
              shafts=["M.shaft J.shaft F.shaft"], stop_s=0.8, relative_tolerance=1e-6)
    t, (w, ia), _ = run_mixed(m, start="given")
    rs, rr, ls, lr, lm, p = 0.4, 0.35, 62e-3, 62e-3, 60e-3, 2
    d = ls * lr - lm * lm

    def f(t, y):
        psa, psb, pra, prb, speed = y
        sa, sb, ra, rb = (lr * psa - lm * pra) / d, (lr * psb - lm * prb) / d, (ls * pra - lm * psa) / d, (ls * prb - lm * psb) / d
        load = 30 * (speed / 150) * abs(speed / 150)
        return [325 * math.cos(W * t) - rs * sa, 325 * math.sin(W * t) - rs * sb, -rr * ra - p * speed * prb, -rr * rb + p * speed * pra, (1.5 * p * (psa * sb - psb * sa) - load) / 0.1]
    y = solve_ivp(f, (0, 0.8), [0] * 5, method="DOP853", rtol=1e-10, atol=1e-10, t_eval=t).y
    assert np.abs(w - y[4]).max() < 0.06 and np.abs(ia - (lr * y[0] - lm * y[2]) / d).max() < 0.12
    # Near its synchronous speed the torque is steep, so the speeds are compared.
    m = machine("induction_machine", **IM)
    settled = brentq(lambda s: m.steady_torque(325 / math.sqrt(2), 50, s) - 30 * (s / 150) ** 2, 145, 157)
    assert w[-1] == pytest.approx(settled, rel=4e-4) and y[4][-1] == pytest.approx(settled, rel=1e-6)


def test_permanent_magnet_machine_as_a_generator_and_as_a_motor():
    """Driven at constant speed into resistors: in the frame of the rotor all is constant and solved by hand as 2 by 2 equations."""
    speed, load = 100.0, 5.0
    we = 4 * speed
    m = mixed([part("w", "controlled_voltage"), part("c", "constant", value=1), part("M", "pm_machine", **PM), *[part(f"R{k}", "resistor", resistance=load) for k in "abc"], part("J", "inertia", inertia=1e6, initial_speed=speed), part("x", "resistor", resistance=1), G],
              [("c", "w.u")], ["w.p x.p", "w.n x.n g.t Ra.n Rb.n Rc.n", "M.a Ra.p", "M.b Rb.p", "M.c Rc.p"], "Ra.v", shafts=["M.shaft J.shaft"], stop_s=0.1, relative_tolerance=1e-6, max_step_s=1e-4)
    t, (va,), run = run_mixed(m, start="given")
    r = 0.3 + load
    d, q = np.linalg.solve([[r, -we * 5e-3], [we * 3e-3, r]], [0, -we * 0.1])
    assert va[t > 0.08].max() == pytest.approx(load * math.hypot(d, q), rel=2e-3)
    s = run.system
    z = run.z
    k = s.index["main/M"]
    assert (z[k["d"]], z[k["q"]]) == pytest.approx((d, q), rel=1e-4)


def test_angle_sensor_counts_turns():
    m = mixed([part("J", "inertia", inertia=1, initial_speed=5), part("s", "angle_sensor", initial=1), part("y", "gain", gain=1)], [("s.out", "y")], [], "s.out", shafts=["J.shaft s.shaft"], stop_s=2)
    t, (x,), _ = run_mixed(m, start="given")
    assert x == pytest.approx(1 + 5 * t, abs=1e-6)


def test_readings_of_a_shaft_have_the_units_of_a_shaft():
    """Speed and torque stand where voltage and current stand in a circuit; power is watt on both sides."""
    parts = [part("V", "voltage_source", dc=10), part("M", "dc_machine", resistance=1, inductance=1e-3, constant=0.1), part("J", "inertia", inertia=0.01), part("k", "elastic_shaft", stiffness=100, damping=0.1), part("f", "friction", coefficient=0.01), G]
    nodes, shafts = ["V.p M.p", "V.n M.n g.t"], ["M.shaft J.shaft k.one", "k.two f.shaft"]
    m = mixed(parts, [], nodes, "J.shaft J.v J.i J.power k.v k.i f.i M.v M.i M.shaft V.p", shafts=shafts, stop_s=0.01)
    from qe_circuit.circuit import studies
    units = [p.unit for p in studies.Bench(m, mixed=True).probes]
    assert units == ["rad/s", "rad/s", "N*m", "W", "rad/s", "N*m", "N*m", "V", "A", "rad/s", "V"]
    plain = {p.label: p.unit for p in studies.Bench(mixed(parts, [], nodes, shafts=shafts, stop_s=0.01), mixed=True).probes}
    assert plain["v(n_0)"] == "V" and plain["w(n_2)"] == plain["w(n_3)"] == "rad/s" and plain["i(V)"] == "A"


def test_the_file_of_a_run_says_radians_per_second(tmp_path):
    import json

    from qe_circuit.circuit import studies
    m = mixed([part("J", "inertia", inertia=0.01, initial_speed=3), part("f", "friction", coefficient=0.01)], [], [], shafts=["J.shaft f.shaft"], stop_s=0.1)
    r = studies.transient(m, tmp_path, start="given")
    assert r["status"] == "complete", r["diagnostics"]
    assert [(s["label"], s["unit"]) for s in json.loads((tmp_path / "waveforms.json").read_text())["signals"]] == [("w(n_0)", "rad/s")]


def test_torques_of_every_shaft_part_add_up_to_zero():
    """Torque into each part, read one by one: at every shaft their sum is zero, and torque times speed is the power."""
    from qe_circuit.circuit import studies
    parts = [part("u", "constant", value=5), part("T", "controlled_torque"), part("J", "inertia", inertia=0.02, initial_speed=10), part("f", "friction", coefficient=0.03), part("k", "elastic_shaft", stiffness=50, damping=0.2, initial_twist=0.01),
             part("J2", "inertia", inertia=0.05, initial_speed=7), part("fan", "fan_load", rated_torque=2, rated_speed=100), part("n", "gearbox", ratio=4), part("L", "load_torque", torque=1.5), part("J3", "inertia", inertia=0.1), part("w", "speed_sensor"), part("a", "angle_sensor")]
    near, far, slow = ["T", "J", "f", "k", "w", "a"], ["J2", "fan", "n"], ["L", "J3"]
    first = {"k": "one", "n": "fast"}
    one = {p: f"{p}.{first.get(p, 'shaft')}" for p in near + far}
    m = mixed(parts, [("u", "T.u")], [], " ".join(f"{p}.i {p}.power" for p in near + far + slow) + " J.shaft J2.shaft J3.shaft",
              shafts=[" ".join(one[p] for p in near), " ".join([*(one[p] for p in far), "k.two"]), " ".join(["n.slow", *(f"{p}.shaft" for p in slow)])], stop_s=0.5)
    b = studies.Bench(m, mixed=True)
    t, y = studies.run_rows(b, start="given")
    c = dict(zip([p.label for p in b.probes], y.T, strict=True))
    assert np.abs(sum(c[f"{p}.i"] for p in near)).max() < 1e-9 and np.abs(c["T.i"] + 5).max() < 1e-12
    assert np.abs(sum(c[f"{p}.i"] for p in far) - c["k.i"]).max() < 1e-9
    assert np.abs(sum(c[f"{p}.i"] for p in slow) - 4 * c["n.i"]).max() < 1e-9
    assert c["f.i"] == pytest.approx(0.03 * c["J.shaft"], rel=1e-12) and set(c["L.i"]) == {1.5} and not c["w.i"].any() and not c["a.i"].any()
    for p, w in [*((p, "J") for p in ("T", "J", "f")), ("J2", "J2"), ("fan", "J2"), ("L", "J3"), ("J3", "J3")]:
        assert c[f"{p}.power"] == pytest.approx(c[f"{p}.i"] * c[f"{w}.shaft"], rel=1e-9, abs=1e-9), p


def test_torques_of_a_small_swing():
    """Friction and inertia against a swing of torque: the readings of ac() are the same laws with j w for d/dt."""
    from qe_circuit.circuit import studies
    from qe_circuit.circuit.parts import Part
    m = mixed([V(dc=0, ac=1), part("M", "dc_machine", resistance=1, inductance=1e-3, constant=0.1), part("J", "inertia", inertia=0.01), part("f", "friction", coefficient=0.02), part("k", "elastic_shaft", stiffness=5, damping=0.1), part("J2", "inertia", inertia=0.02), G],
              [], ["V.p M.p", "V.n M.n g.t"], "J.shaft J.i f.i k.i J2.i M.i", shafts=["M.shaft J.shaft f.shaft k.one", "k.two J2.shaft"])
    r = studies.ac(m, [0.5, 3.0])
    assert r["status"] == "complete", r["diagnostics"]
    c = {x["label"]: np.array(x["real"]) + 1j * np.array(x["imaginary"]) for x in r["values"]["curves"]}
    jw = 2j * math.pi * np.array([0.5, 3.0])
    assert abs(c["J.i"] - jw * 0.01 * c["J.shaft"]).max() < 1e-12 and abs(c["f.i"] - 0.02 * c["J.shaft"]).max() < 1e-12
    assert abs(c["k.i"] - c["J2.i"]).max() < 1e-12 and abs(c["J.i"] + c["f.i"] + c["k.i"] - 0.1 * c["M.i"]).max() < 1e-12
    carry = [n for n, k in REGISTRY.items() if {"electrical", "rotational"} & set((getattr(k, "terminals", None) or {}).values())]
    assert [n for n in carry if getattr(REGISTRY[n], "current", None) is Part.current] == ["ground"]
