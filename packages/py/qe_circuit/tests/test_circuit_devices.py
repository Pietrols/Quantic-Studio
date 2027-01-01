"""Nonlinear parts (WP-6.24) against closed answers, slopes by differences and an independent integrator."""
import math

import numpy as np
import pytest
from circuit_models import circuit
from qe_circuit.base import REGISTRY
from qe_circuit.circuit import studies
from qe_circuit.circuit.devices import numeric_slopes
from qe_core.simulation import validate_result
from scipy.integrate import solve_ivp
from scipy.special import lambertw
from test_circuit_linear import C, G, J, R, V, rest, run

VT = 1.380649e-23 * 300.15 / 1.602176634e-19


def device(kind, temperature=27.0, **fields):
    cls = REGISTRY[kind]
    d = cls("main/X", {k: s.default for k, s in cls.P.items()} | fields)
    d.prepare(temperature, VT, 1e-12)
    return d


CASES = [
    ("diode", {"junction_capacitance": 1e-11, "transit_time": 1e-8, "breakdown_voltage": 5}, [(0.6, 0), (0.45, 0), (-3, 0), (-5.1, 0), (1.2, 0.5)]),
    ("zener", {"voltage": 5.1, "junction_capacitance": 1e-11}, [(0.6, 0), (-5.1, 0), (-5.3, 0.1)]),
    ("bjt", {"forward_early": 50, "reverse_early": 20, "forward_knee": 0.01, "reverse_knee": 0.02, "leakage_be": 1e-14, "leakage_bc": 1e-13, "be_capacitance": 1e-11, "bc_capacitance": 5e-12, "forward_transit": 1e-9, "reverse_transit": 1e-8},
     [(5, 0.7, 0), (0.1, 0.75, 0), (0, 0.6, 2), (-1, 0, 0.3)]),
    ("bjt", {"polarity": "pnp", "forward_early": 50, "bc_capacitance": 5e-12, "be_capacitance": 1e-12}, [(-5, -0.7, 0), (-0.1, -0.75, 0)]),
    ("mosfet", {"modulation": 0.02, "body_factor": 0.4, "transconductance": 1e-4, "width": 10, "cgs": 1e-12, "cgd": 2e-13, "cgb": 1e-13, "cbd": 1e-12, "cbs": 2e-12},
     [(5, 3, 0, 0), (0.5, 3, 0, 0), (5, 3, 1, 0), (0, 3, 2, -1), (3, 0.5, 0, 0), (1, 2, 0, 0.4)]),
    ("mosfet", {"polarity": "p", "threshold": -1, "modulation": 0.02, "body_factor": 0.4, "transconductance": 1e-4}, [(-5, -3, 0, 0), (-0.5, -3, 0, 0), (0, -3, -2, 1)]),
    ("opamp", {}, [(1e-3, 0, 0, 5), (0, 1e-5, 3, -2), (0, 0, 15, 15.01), (0, 0, -15, -15.01), (0.5, 0, 0, 0)]),
]


@pytest.mark.parametrize("kind, fields, points", CASES)
def test_slopes_agree_with_differences_and_currents_add_up(kind, fields, points):
    d = device(kind, **fields)
    for v in points:
        i, g, q, c, _, limited = d.load([float(x) for x in v], None, 0.0)
        n = len(v)
        gn, cn = numeric_slopes(d, [float(x) for x in v])
        assert not limited
        assert np.reshape(g, (n, n)) == pytest.approx(gn, abs=1e-6 * max(np.abs(gn).max(), 1e-12), rel=1e-4), v
        if q is not None:
            assert np.reshape(c, (n, n)) == pytest.approx(cn, abs=1e-5 * max(np.abs(cn).max(), 1e-20), rel=1e-3), v
        if kind != "opamp":
            assert abs(sum(i)) <= 1e-12 * max(map(abs, i)) and (q is None or abs(sum(q)) <= 1e-9 * max(map(abs, q)))


# ---- at rest ----------------------------------------------------------------------------------------------------------------------------


def test_a_diode_with_a_resistor_against_the_closed_answer():
    """(E - v)/R = Is (exp(v/Vt) - 1) has an answer with the function W of Lambert."""
    for e, r in ((5, 1000), (0.4, 1e5), (-5, 1000), (1000, 1)):
        v, i = rest([V(dc=e), R("R", r), ("D", "diode", {}), G], ["V.p R.p", "R.n D.p", "V.n D.n g.t"], "D.v D.i")
        x = 1e-14 * r / VT
        if e < 100:
            exact = float(e + 1e-14 * r - VT * lambertw(x * math.exp((e + 1e-14 * r) / VT)).real) if e < 15 else None
            assert v == pytest.approx(exact, abs=2e-7)      # the small conductance beside the junction, 1e-12 S, is the difference
        assert (e - v) / r == pytest.approx(i, rel=1e-6, abs=1e-13)


def test_zener_goes_through_the_point_of_its_data_sheet():
    v = rest([J(dc=5e-3), ("Z", "zener", {"voltage": 5.1, "test_current": 5e-3, "dynamic_resistance": 17}), G], ["J.p Z.p", "J.n Z.n g.t"], "Z.v")[0]
    w = rest([J(dc=5.05e-3), ("Z", "zener", {"voltage": 5.1, "test_current": 5e-3, "dynamic_resistance": 17}), G], ["J.p Z.p", "J.n Z.n g.t"], "Z.v")[0]
    assert v == pytest.approx(-5.1, abs=1e-6) and (v - w) / 5e-5 == pytest.approx(17, rel=0.01)


def test_transistor_at_rest_with_its_gain():
    """Base current through RB: ib from the junction, ic = beta ib. The junction is solved by bisection here, on its own."""
    beta, rb, rc = 150, 1e6, 2200
    vb, vc, ib, ic = rest([V(dc=12), R("RB", rb), R("RC", rc), ("Q", "bjt", {"forward_beta": beta, "saturation_current": 1e-15}), G],
                          ["V.p RB.p RC.p", "RB.n Q.b", "RC.n Q.c", "V.n Q.e g.t"], "Q.b Q.c RB.i RC.i")
    low, high = 0.0, 1.0
    for _ in range(80):
        mid = (low + high) / 2
        low, high = (mid, high) if (12 - mid) / rb > 1e-15 / beta * math.expm1(mid / VT) else (low, mid)
    assert vb == pytest.approx(low, abs=1e-6) and ic / ib == pytest.approx(beta, rel=1e-5) and vc == pytest.approx(12 - rc * ic, rel=1e-9)


def test_pnp_mirrors_npn_and_p_channel_mirrors_n_channel():
    for kind, a, b, gate in (("bjt", {}, {"polarity": "pnp"}, "b"), ("mosfet", {"threshold": 1, "transconductance": 1e-3}, {"polarity": "p", "threshold": -1, "transconductance": 1e-3}, "g")):
        found = []
        for fields, sign in ((a, 1), (b, -1)):
            ends = ("c", "b", "e") if kind == "bjt" else ("d", "g", "s")
            body = " X.b" if kind == "mosfet" else ""
            found.append(sign * np.array(rest([V(dc=sign * 10), R("R1", 1e5), R("R2", 3e4), R("RD", 1000), ("X", kind, fields), R("RS", 200), G],
                                              ["V.p R1.p RD.p", f"R1.n R2.p X.{gate}", f"RD.n X.{ends[0]}", f"X.{ends[2]} RS.p{body}", "R2.n RS.n V.n g.t"], "RD.v RS.v R2.v")))
        assert found[0] == pytest.approx(found[1], rel=1e-9)


def test_mosfet_regions_by_the_square_law():
    k = 2e-3
    for vg, vd in ((3, 10), (3, 1), (0.5, 5)):
        i = rest([V("VG", dc=vg), V("VD", dc=vd), ("M", "mosfet", {"threshold": 1, "transconductance": k, "modulation": 0.01}), G], ["VG.p M.g", "VD.p M.d", "VG.n VD.n M.s M.b g.t"], "VD.i")[0]
        over = max(vg - 1, 0)
        want = k * ((over * vd - vd**2 / 2) if vd < over else over**2 / 2) * (1 + 0.01 * vd)
        assert -i == pytest.approx(want, rel=1e-6, abs=2e-11)


def test_heat_moves_the_diode_by_about_two_millivolts_per_degree():
    v = [rest([J(dc=-1e-3), ("D", "diode", {}), G], ["J.p D.p", "J.n D.n g.t"], "D.v", temperature=t)[0] for t in (27, 28)]
    # From the law itself: dv/dT = (v - Eg - 3 Vt) / T.
    assert v[1] - v[0] == pytest.approx((v[0] - 1.11 - 3 * VT) / 300.15, rel=0.01)


def test_two_stable_states_are_reached_from_their_own_side():
    """A trigger circuit: with the input rising it changes at the upper threshold, falling at the lower one."""
    parts = [V("VI"), ("A", "opamp", {"low": -10, "high": 10, "gain": 1e4}), R("R1", 1000), R("R2", 3000), G]
    nodes = ["VI.p A.n", "A.p R1.p R2.p", "R2.n A.out", "R1.n VI.n g.t"]
    up = np.linspace(-5, 5, 201)
    m = circuit(parts, nodes, "A.out")
    a = studies.dc_sweep(m, "VI.dc", up)["values"]["curves"][0]["values"]
    b = studies.dc_sweep(m, "VI.dc", up[::-1])["values"]["curves"][0]["values"][::-1]
    a, b = np.array(a), np.array(b)
    assert up[np.argmax(a < 0)] == pytest.approx(2.5, abs=0.06) and up[np.argmax(b < 0)] == pytest.approx(-2.5, abs=0.06)


def test_hard_starts_are_found():
    """Chains of junctions, a bridge without a load resistor to ground, a multivibrator at rest, 1 kV on a junction."""
    chain = [V(dc=100)] + [(f"D{k}", "diode", {"saturation_current": 1e-16}) for k in range(12)] + [R("R", 10), G]
    wires = ["V.p D0.p"] + [f"D{k}.n D{k + 1}.p" for k in range(11)] + ["D11.n R.p", "V.n R.n g.t"]
    v = rest(chain, wires, "R.v")[0]
    assert 100 - v == pytest.approx(12 * VT * math.log(v / 10 / 1e-16), rel=1e-6)
    latch = [V(dc=5)] + [part for s in "ab" for part in (R(f"RC{s}", 1000), R(f"RB{s}", 1e4), (f"Q{s}", "bjt", {}))] + [G]
    nodes = ["V.p RCa.p RCb.p", "RCa.n Qa.c RBb.p", "RCb.n Qb.c RBa.p", "RBa.n Qa.b", "RBb.n Qb.b", "V.n Qa.e Qb.e g.t"]
    a, b = rest(latch, nodes, "Qa.c Qb.c")
    assert min(a, b) > 0 and max(a, b) < 5


def test_the_region_of_each_part_is_named():
    r = studies.operating_point(circuit([V(dc=5), R("RB", 1e4), R("RC", 1e4), ("Q", "bjt", {}), G], ["V.p RB.p RC.p", "RB.n Q.b", "RC.n Q.c", "V.n Q.e g.t"]))
    assert validate_result(r) == [] and r["values"]["devices"]["Q"]["region"] == "saturated" and r["values"]["devices"]["Q"]["vce_v"] < 0.2
    assert any("Gummel" in f for f in r["fidelity"])


# ---- over time and frequency --------------------------------------------------------------------------------------------------------------------


def test_rectifier_against_an_independent_integrator():
    """The same circuit as one equation, dv/dt = (id(vs - v) - v/R) / C, solved by SciPy at a far smaller tolerance."""
    r, c, w = 1000.0, 10e-6, 100 * math.pi
    (t, v), run_ = run([V(shape="sine", amplitude=10, frequency=50), R("Rs", 5), ("D", "diode", {}), R("R", r), C("C", c), G], ["V.p Rs.p", "Rs.n D.p", "D.n R.p C.p", "V.n R.n C.n g.t"], "C.v",
                       method="trapezoidal", stop_s=0.05, relative_tolerance=1e-5)

    def current(u):      # Rs and the diode in series: i = Is (exp((u - i Rs)/Vt) - 1), closed form
        x = 1e-14 * 5 / VT
        arg = (u + 5e-14) / VT + math.log(x)
        big = arg - math.log(max(arg, 1)) if arg > 100 else lambertw(math.exp(arg)).real
        if arg > 100:
            for _ in range(20):
                big -= (big + math.log(big) - arg) / (1 + 1 / big)
        return VT / 5 * big - 1e-14
    exact = solve_ivp(lambda t, y: [(current(10 * math.sin(w * t) - y[0]) - y[0] / r) / c], (0, 0.05), [0.0], method="LSODA", rtol=1e-9, atol=1e-10, max_step=2e-5, t_eval=t)
    assert np.abs(v - exact.y[0]).max() < 3e-3
    assert run_.rejected < run_.steps


def test_amplifier_limits():
    parts = [V(shape="pulse", low=0, high=1, delay=1e-6), ("A", "opamp", {"slew_rate": 1e6, "bandwidth": 10e6, "high": 12, "low": -12}), R("R1", 1000), R("R2", 4000), G]
    nodes = ["V.p A.p", "A.n R1.p R2.p", "R2.n A.out", "R1.n V.n g.t"]
    (t, v), _ = run(parts, nodes, "A.out", method="trapezoidal", stop_s=2e-5)
    slope = np.diff(v) / np.maximum(np.diff(t), 1e-15)
    assert v[-1] == pytest.approx(5, rel=1e-3) and slope[(t[1:] > 2e-6) & (t[1:] < 4e-6)] == pytest.approx(1e6, rel=0.02)
    # Gain 1 + R2/R1 = 5, so the bandwidth is 10 MHz / 5.
    m = circuit([V(ac=1), *parts[1:]], nodes, "A.out")
    r = studies.ac(m, [10, 2e6])["values"]["curves"][0]
    assert math.hypot(r["real"][0], r["imaginary"][0]) == pytest.approx(5, rel=1e-3) and math.hypot(r["real"][1], r["imaginary"][1]) == pytest.approx(5 / math.sqrt(2), rel=0.02)
    v = rest([V(dc=5), *parts[1:]], nodes, "A.out")[0]
    assert v == pytest.approx(12 * 5000 / 5075, abs=0.03)       # the output resistance of 75 ohm and the 5 kohm of the feedback divide the limit


def test_gain_of_a_transistor_stage():
    """Small signal: vo/vi = -gm (RC || ro), with gm = Ic/Vt and ro = VA/Ic up to the terms of the model."""
    parts = [V("VC", dc=10), V("VB", dc=0.65, ac=1), R("RC", 5000), ("Q", "bjt", {"saturation_current": 1e-14, "forward_early": 100}), G]
    nodes = ["VC.p RC.p", "RC.n Q.c", "VB.p Q.b", "VC.n VB.n Q.e g.t"]
    r = studies.ac(circuit(parts, nodes, "Q.c"), [1000])["values"]["curves"][0]
    o = studies.operating_point(circuit(parts, nodes))["values"]["devices"]["Q"]
    ro = (100 - 0.65 + o["vce_v"]) / o["ic_a"]
    assert r["real"][0] == pytest.approx(-o["ic_a"] / VT / (1 / 5000 + 1 / ro), rel=1e-3)
    # The same gain from two points of rest.
    v = studies.dc_sweep(circuit(parts, nodes, "Q.c"), "VB.dc", [0.65 - 1e-6, 0.65 + 1e-6])["values"]["curves"][0]["values"]
    assert (v[1] - v[0]) / 2e-6 == pytest.approx(r["real"][0], rel=1e-4)


def test_shot_noise_of_a_diode():
    """At rest with current I: S = 2 q I across rd = N Vt / I, here with a current source that adds nothing."""
    r = studies.noise(circuit([J(dc=-1e-3), ("D", "diode", {}), G], ["J.p D.p", "J.n D.n g.t"]), "n_0", "J", [1.0])
    assert r["values"]["curves"][0]["values"][0] == pytest.approx(math.sqrt(2 * 1.602176634e-19 * 1e-3) * VT / 1e-3, rel=1e-6, abs=0)


def test_harmonics():
    """A square wave has 4/(n pi) at odd n. A clipped sine has the closed form of its angles."""
    m = circuit([V(shape="pulse", low=-1, high=1, width=0.5e-3, period=1e-3, rise=0, fall=0), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"], "R.v", stop_s=3e-3)
    r = studies.fourier(m, 1000, count=7)
    assert r["status"] == "complete" and validate_result(r) == []
    s = r["values"]["signals"][0]
    assert s["amplitudes"] == pytest.approx([4 / (n * math.pi) if n % 2 else 0 for n in range(1, 8)], abs=1e-9) and s["phases_deg"][0] == pytest.approx(0, abs=1e-6)
    assert s["thd"] == pytest.approx(math.sqrt(1 / 9 + 1 / 25 + 1 / 49), rel=1e-9)
    clean = studies.fourier(circuit([V(shape="sine", amplitude=1, frequency=1000), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"], "R.v", stop_s=3e-3), 1000)
    assert clean["values"]["signals"][0]["thd"] < 1e-4
    assert studies.fourier(m, 100)["diagnostics"][0]["code"] == "SHORT_RUN"


def test_tolerance_study_of_a_divider():
    m = circuit([V(dc=10), R("R1", 1000, tolerance=0.05), R("R2", 1000, tolerance=0.05), G], ["V.p R1.p", "R1.n R2.p", "V.n R2.n g.t"], "R2.v")
    want = [{"signal": "R2.v"}]
    r = studies.tolerance(m, want, runs=2000, seed=7, limits=[(4.9, 5.1)])
    s = r["values"]["readings"][0]
    assert validate_result(r) == [] and s["corner_low"] == pytest.approx(4.75) and s["corner_high"] == pytest.approx(5.25)
    # v = 5 + 2.5 (x2 - x1) nearly, each x even in +-5 %: spread 2.5 * 0.05 * sqrt(2/3); the share within 0.1 of a triangle of half width 0.25.
    assert s["standard_deviation"] == pytest.approx(2.5 * 0.05 * math.sqrt(2 / 3), rel=0.05) and s["yield"] == pytest.approx(1 - 0.6**2, abs=0.03)
    assert studies.tolerance(m, want, runs=20, seed=7)["values"]["readings"][0]["values"] == s["values"][:20]
    assert studies.tolerance(circuit([V(dc=10), R("R1", 1), G], ["V.p R1.p", "V.n R1.n g.t"]), want)["diagnostics"][0]["code"] == "NO_TOLERANCE"


# ---- circuits that move by themselves ----------------------------------------------------------------------------------------------------------


def period(t, v, level):
    up = np.flatnonzero((v[:-1] < level) & (v[1:] >= level))
    cross = t[up] + (level - v[up]) / (v[up + 1] - v[up]) * (t[up + 1] - t[up])
    return np.diff(cross)


def test_two_transistors_that_take_turns():
    """Astable multivibrator. A side that turns off starts at Vsat - (Vcc - Vbe,on) and rises toward Vcc until the ring gains 1, at ic = Vt / RC:
    T = 2 RB C ln((2 Vcc - Vbe,on - Vsat) / (Vcc - Vbe,start))."""
    parts, nodes = [V(dc=5), G], ["V.p RCa.p RCb.p RBa.p RBb.p", "V.n Qa.e Qb.e g.t"]
    for s, o in ("ab", "ba"):
        parts += [R(f"RC{s}", 1000), R(f"RB{s}", 47e3), C(f"C{s}", 1e-8, initial=0.5 if s == "a" else 0.0), (f"Q{s}", "bjt", {"forward_beta": 100, "be_capacitance": 1e-11, "bc_capacitance": 5e-12, "forward_transit": 1e-9})]
        nodes += [f"RC{s}.n Q{s}.c C{o}.p", f"RB{s}.n Q{s}.b C{s}.n"]
    (t, v, b), run_ = run(parts, nodes, "Qa.c Qa.b", start="given", method="trapezoidal", stop_s=4e-3)
    found = period(t, v, 2.5)[2:]
    on, begin, sat = VT * math.log(5e-3 / 1e-16), VT * math.log(VT / 1000 / 1e-16), 0.03
    assert found == pytest.approx(np.full(len(found), 2 * 47e3 * 1e-8 * math.log((10 - on - sat) / (5 - begin))), rel=0.03) and b.min() < -3.5


def test_amplifier_as_a_clock():
    """Relaxation oscillator: T = 2 R C ln((1 + b) / (1 - b)), b = 1/2."""
    parts = [("A", "opamp", {"low": -10, "high": 10, "slew_rate": 1e8, "bandwidth": 1e8, "output_resistance": 1}), R("R", 1e4), C("C", 1e-8, initial=1), R("R1", 1e4), R("R2", 1e4), G]
    (t, v), _ = run(parts, ["A.out R.p R1.p", "R.n C.p A.n", "R1.n R2.p A.p", "C.n R2.n g.t"], "C.v", start="given", method="trapezoidal", stop_s=2e-3)
    found = period(t, v, 0)[1:]
    assert found == pytest.approx(np.full(len(found), 2e-4 * math.log(3)), rel=0.02) and v.max() == pytest.approx(5, rel=0.02)


def test_a_ring_of_inverters():
    parts, nodes = [V(dc=3), G], []
    top, base = ["V.p"], ["V.n", "g.t"]
    for k in range(3):
        parts += [(f"N{k}", "mosfet", {"threshold": 0.7, "transconductance": 1e-3}), (f"P{k}", "mosfet", {"polarity": "p", "threshold": -0.7, "transconductance": 1e-3}), C(f"C{k}", 1e-12, initial=3.0 if k == 0 else 0.0)]
        top += [f"P{k}.s", f"P{k}.b"]
        base += [f"N{k}.s", f"N{k}.b", f"C{k}.n"]
        nodes.append(f"N{k}.d P{k}.d C{k}.p N{(k + 1) % 3}.g P{(k + 1) % 3}.g")
    (t, v), run_ = run(parts, [*nodes, " ".join(top), " ".join(base)], "C0.v", start="given", method="gear2", stop_s=5e-8)
    found = period(t, v, 1.5)[2:]
    assert len(found) >= 3 and np.ptp(found) < 0.01 * found[0] and 2.8 < v.max() < 3.01 and -0.01 < v.min() < 0.2


# ---- found by review -----------------------------------------------------------------------------------------------------------------------------


def test_power_counts_every_terminal_and_adds_up_to_zero():
    parts = [V("VC", dc=5), V("VB", dc=0.7), ("Q", "bjt", {"base_resistance": 50, "emitter_resistance": 0.5}), R("RC", 1000),
             ("M", "mosfet", {"threshold": 0.5, "transconductance": 1e-3, "drain_resistance": 10}), R("RD", 500), ("D", "diode", {"series_resistance": 3}), G]
    nodes = ["VC.p RC.p RD.p M.g", "RC.n Q.c", "VB.p Q.b", "RD.n M.d", "M.s M.b D.p", "VC.n VB.n Q.e D.n g.t"]
    names = [p[0] for p in parts if p[0] != "g"]
    r = studies.operating_point(circuit(parts, nodes, " ".join(f"{n}.power" for n in names) + " Q.c RC.i VB.i"))
    v = {p["label"]: p["value"] for p in r["values"]["points"]}
    assert v["Q.power"] == pytest.approx(v["Q.c"] * v["RC.i"] + 0.7 * -v["VB.i"], rel=1e-6) and v["Q.power"] > 0 and v["M.power"] > 0
    assert sum(v[f"{n}.power"] for n in names) == pytest.approx(0, abs=1e-9 * abs(v["VC.power"]))


def test_power_over_time_keeps_the_books():
    """What the source gives is what resistor and diode burn plus what the capacitor stores."""
    (t, vs, d, r, c, v), _ = run([V(shape="sine", amplitude=5, frequency=1000), ("D", "diode", {"junction_capacitance": 1e-11}), R("R", 1000), C("C", 1e-7), G], ["V.p D.p", "D.n R.p C.p", "V.n R.n C.n g.t"],
                                 "V.power D.power R.power C.power C.v", method="trapezoidal", stop_s=2e-3, relative_tolerance=1e-6)
    energy = [np.trapezoid(x, t) for x in (vs, d, r, c)]
    assert energy[3] == pytest.approx(0.5e-7 * v[-1] ** 2, abs=0.02 * 0.5e-7 * v.max() ** 2) and sum(energy) == pytest.approx(0, abs=0.005 * abs(energy[0]))


def test_mobility_follows_only_a_given_exponent():
    got = [rest([V("VG", dc=3), V("VD", dc=10), ("M", "mosfet", {"threshold": 1, "transconductance": 1e-3, **k}), G], ["VG.p M.g", "VD.p M.d", "VG.n VD.n M.s M.b g.t"], "VD.i", temperature=127)[0] for k in ({}, {"mobility_exponent": 2})]
    assert got[0] == pytest.approx(-2e-3, rel=1e-4) and got[1] / got[0] == pytest.approx((300.15 / 400.15) ** 2, rel=1e-4)


def test_sweeps_and_tolerance_studies_show_their_calculation():
    m = circuit([V(shape="sine", amplitude=1, frequency=1000, dc=10, ac=1), R("R1", 1000, tolerance=0.05), R("R2", 1000, tolerance=0.05), C("C", 1e-7), G], ["V.p R1.p", "R1.n R2.p C.p", "V.n R2.n C.n g.t"], "R2.v", stop_s=2e-3)
    wants = [{"signal": "R2.v"}, {"signal": "R2.v", "study": "ac", "frequency": 1000}, {"signal": "R2.v", "study": "transient", "take": "max"}]
    r = studies.sweep(m, "R2.resistance", [500, 1000, 2000], wants)
    text = " ".join(f"{w['title']} {w['equation']} {w['substituted']} {w['result']}" for w in r["working"])
    assert validate_result(r) == [] and "R2.resistance = 500: R2.v at rest" in text and "R2.resistance = 2000" in text and "R2.resistance = 1000:" not in text and "w = 2 pi 1000" in text and "reading = max of R2.v" in text
    r = studies.tolerance(m, wants[:1], runs=50, limits=[(4.9, 5.1)])
    text = " ".join(f"{w['title']} {w['equation']} {w['substituted']} {w['result']}" for w in r["working"])
    assert validate_result(r) == [] and "nominal values" in text and "mean = sum(y) / n" in text and "R1 -5 %, R2 +5 % 5.25" in text and "of 50" in text


def test_a_transistor_makes_the_same_noise_from_either_side():
    """Drain and source are the same thing with other names. With them exchanged the noise, the region and the size of the current stay."""
    def study(d, s, body, fields):
        m = circuit([("VG", "voltage_source", {"dc": 2, "ac": 1}), ("V", "voltage_source", {"dc": 1}), ("R", "resistor", {"resistance": 1e4}), ("M", "mosfet", {"threshold": 0.7, "transconductance": 1e-4, **fields}), ("g", "ground", {})],
                    ["VG.p M.g", "V.p R.p", f"R.n M.{d}", f"VG.n V.n M.{s} {body} g.t"], "R.i")
        n = studies.noise(m, "n_2", "VG", [1e3, 1e4])
        assert n["status"] == "complete", n["diagnostics"]
        point = studies.operating_point(m)["values"]["devices"]["M"]
        return next(x["share"] for x in n["values"]["shares"] if x["part"].startswith("M")), n["values"]["output_rms_v"], point
    for fields in ({}, {"body_factor": 0.4, "surface_potential": 0.65}, {"threshold": 0.1}):
        (one, all_one, a), (two, all_two, b) = study("d", "s", "M.b", fields), study("s", "d", "M.b", fields)
        assert one > 0.01 and one == pytest.approx(two, rel=1e-6) and all_one == pytest.approx(all_two, rel=1e-6)
        assert a["id_a"] == pytest.approx(-b["id_a"], rel=1e-6) and b["region"] == a["region"] + ", drain and source reversed" and a["threshold_v"] == pytest.approx(b["threshold_v"])


@pytest.mark.parametrize("polarity", ["n", "p"])
@pytest.mark.parametrize("end", ["d", "s"])
def test_shot_noise_of_the_body_diode_of_a_mosfet(polarity, end):
    """Channel off, 1 mA through one body diode: the same noise as a diode, 2 q I across rd = Vt / I."""
    way = 1 if polarity == "n" else -1
    other = "s" if end == "d" else "d"
    m = circuit([J(dc=1e-3 * way), ("M", "mosfet", {"polarity": polarity, "threshold": way * 1.0}), ("R", "resistor", {"resistance": 1e9}), G], [f"J.p M.{end}", "J.n M.b M.g g.t R.n", f"M.{other} R.p"])
    r = studies.noise(m, "n_0", "J", [1.0, 10.0])
    assert r["values"]["curves"][0]["values"][0] == pytest.approx(math.sqrt(2 * 1.602176634e-19 * 1e-3) * VT / 1e-3, rel=1e-5, abs=0)
    assert any(s["part"].startswith("M") and s["share"] > 0.99 for s in r["values"]["shares"]), r["values"]["shares"]


def densities(m, name):
    """{kind: A^2/Hz} of one part at rest, straight from its model."""
    b = studies.Bench(m)
    now = studies.Now(b.system, b.rest()[0])
    part = next(p for p in b.system.parts if p.path == f"main/{name}")
    return {row[4]: row[2] for row in part.noise(now.of(part))}


def test_the_helping_conductance_of_the_solver_makes_no_noise():
    """A diode at -1 V carries Is = 1e-14 A. The conductance beside it, 1e-12 S, is a tool of the search and no part of a diode."""
    two_q = 2 * 1.602176634e-19
    m = circuit([V(dc=-1), ("D", "diode", {}), G], ["V.p D.p", "V.n D.n g.t"])
    assert densities(m, "D")["shot"] == pytest.approx(two_q * 1e-14, rel=1e-3, abs=0)
    off = circuit([V(dc=5), ("Q", "bjt", {"saturation_current": 1e-14, "reverse_beta": 2.0}), G], ["V.p Q.c", "V.n Q.b Q.e g.t"])
    assert densities(off, "Q") == {"shot, collector": pytest.approx(two_q * 1.5e-14, rel=1e-3, abs=0), "shot, base": pytest.approx(two_q * 0.5e-14, rel=1e-3, abs=0)}


@pytest.mark.parametrize("vds", [1e-6, 0.3, 0.9, 1.5, 4.0])
def test_channel_noise_is_that_of_the_charge_in_the_channel(vds):
    """S = 4 k T mu |Q| / L^2 (Mandal and Sarpeshkar 2017, equation 1). The charge is added up here along the channel of the square law:
    dQ / (W Cox) = (vov - v) dx and I dx = mu W Cox (vov - v) dv, so S = 4 k T integral g^2 dv / integral g dv with g = K (vov - v)."""
    m = circuit([("VG", "voltage_source", {"dc": 2.0}), V(dc=vds), ("M", "mosfet", {"threshold": 0.5, "transconductance": 1e-3}), G], ["VG.p M.g", "V.p M.d", "VG.n V.n M.s M.b g.t"])
    v = np.linspace(0, min(vds, 1.5), 20001)
    g = 1e-3 * (1.5 - v)
    assert densities(m, "M")["thermal, channel"] == pytest.approx(4 * 1.380649e-23 * 300.15 * np.trapezoid(g * g, v) / np.trapezoid(g, v), rel=1e-6, abs=0)


@pytest.mark.parametrize("kind, fields, nodes", [
    ("diode", {"series_resistance": 2.0}, ["V.p D.p", "V.n D.n g.t"]),
    ("bjt", {"base_resistance": 5.0, "collector_resistance": 1.0, "emitter_resistance": 1.0}, ["V.p D.c", "V.n D.b D.e g.t"]),
    ("mosfet", {"threshold": -1.0, "drain_resistance": 1.0, "source_resistance": 2.0}, ["V.p D.d", "V.n D.g D.s D.b g.t"])])
def test_thermal_noise_follows_the_temperature_of_the_part(kind, fields, nodes):
    """A part at twice the absolute temperature makes twice the noise in every resistance. The channel too, because K' does not move here."""
    def at(offset):
        return densities(circuit([V(dc=-1e-9 if kind != "mosfet" else 1e-9), ("D", kind, {**fields, "temperature_offset": offset}), G], nodes), "D")
    cold, hot = at(0.0), at(300.15)
    thermal = [k for k in cold if k.startswith("thermal")]
    assert thermal and [hot[k] / cold[k] for k in thermal] == pytest.approx([2.0] * len(thermal), rel=1e-6)


def test_reading_noise_and_current_use_one_threshold_with_the_body_forward():
    """phi = 0.6, gamma = 0.5, vbs = 0.4: the channel opens at 0.9032 V. Just below it there is no current, no noise and the region says off."""
    def at(gate):
        m = circuit([("VD", "voltage_source", {"dc": 1}), ("VG", "voltage_source", {"dc": gate}), ("VB", "voltage_source", {"dc": 0.4}), ("M", "mosfet", {"body_factor": 0.5, "surface_potential": 0.6, "threshold": 1, "transconductance": 1e-3}), G],
                    ["VD.p M.d", "VG.p M.g", "VB.p M.b", "VD.n VG.n VB.n M.s g.t"])
        return studies.operating_point(m)["values"]["devices"]["M"], densities(m, "M")["thermal, channel"]
    edge = 1 + 0.5 * (math.sqrt(0.6) / (1 + 0.4 / 1.2) - math.sqrt(0.6))
    off, quiet = at(0.87)
    on, loud = at(1.0)
    assert off["threshold_v"] == on["threshold_v"] == pytest.approx(edge, rel=1e-12) and off["gm_s"] == 0 and quiet == 0 and "off" in off["region"]
    assert on["id_a"] == pytest.approx(0.5e-3 * (1 - edge) ** 2, rel=1e-3) and loud == pytest.approx(4 * 1.380649e-23 * 300.15 * 2 / 3 * 1e-3 * (1 - edge), rel=1e-6, abs=0)
