"""Linear circuits against exact answers (WP-6.22, 6.23)."""
import math

import numpy as np
import pytest
from circuit_models import circuit
from qe_circuit.circuit import studies
from qe_circuit.circuit.system import System
from qe_circuit.circuit.transient import Transient
from qe_circuit.compile import compile_model
from qe_core.simulation import validate_result

G = ("g", "ground", {})


def R(name, r, **more):
    return name, "resistor", {"resistance": r, **more}


def C(name, c, **more):
    return name, "capacitor", {"capacitance": c, **more}


def L(name, h, **more):
    return name, "inductor", {"inductance": h, **more}


def V(name="V", **p):
    return name, "voltage_source", p


def J(name="J", **p):
    return name, "current_source", p


def rest(parts, nodes, record, **k):
    r = studies.operating_point(circuit(parts, nodes, record), **k)
    assert r["status"] == "complete", r["diagnostics"]
    assert validate_result(r) == []
    return [p["value"] for p in r["values"]["points"]]


def fault(parts, nodes, **k):
    r = studies.operating_point(circuit(parts, nodes), **k)
    assert r["status"] == "failed" and validate_result(r) == []
    return r["diagnostics"][0]


def run(parts, nodes, record, *, start="rest", temperature=27.0, smooth=True, **solver):
    b = studies.Bench(circuit(parts, nodes, record, **solver), temperature)
    rows = []
    t = Transient(b.system, b.ir["solver"], lambda t, z, r, a=False: rows.append([t, *b.read(z, r, t, a)]), given_start=start == "given", smooth_start=smooth)
    assert t.run() == "complete"
    return np.array(rows).T, t


# ---- at rest ------------------------------------------------------------------------------------------------------------------------


def test_divider_currents_and_power():
    v, i, p, total = rest([V(dc=12), R("R1", 1000), R("R2", 3000), G], ["V.p R1.p", "R1.n R2.p", "V.n R2.n g.t"], "R2.v R1.i R2.power V.i")
    assert (v, i, p, total) == pytest.approx((9, 3e-3, 27e-3, -3e-3), rel=1e-12)


def test_wheatstone_bridge_with_a_current_source():
    # Mesh by hand with Cramer: nodes a (feed), b, c; bridge resistor 5.
    v = rest([J(dc=-1), R("R1", 1), R("R2", 2), R("R3", 3), R("R4", 4), R("R5", 5), G], ["J.p R1.p R2.p", "R1.n R3.p R5.p", "R2.n R4.p R5.n", "J.n R3.n R4.n g.t"], "J.p R3.p R4.p")
    g = np.array([[1 + 1 / 2, -1, -1 / 2], [-1, 1 + 1 / 3 + 1 / 5, -1 / 5], [-1 / 2, -1 / 5, 1 / 2 + 1 / 4 + 1 / 5]])
    assert v == pytest.approx(np.linalg.solve(g, [1, 0, 0]), rel=1e-12)


def test_controlled_sources():
    base = [V(dc=2), R("Rs", 10), G]
    wires = ["V.p Rs.p", "V.n Rs.n g.t"]
    for kind, fields, load, expected in (("vcvs", {"gain": 5}, 100, 10), ("vccs", {"transconductance": 0.1}, 100, -20)):
        got = rest([*base, ("X", kind, fields), R("RL", load)], [wires[0] + " X.cp", wires[1] + " X.cn X.n RL.n", "X.p RL.p"], "RL.v")
        assert got == pytest.approx([expected], rel=1e-12)
    for kind, fields, load, expected in (("ccvs", {"transresistance": 50}, 100, 10), ("cccs", {"gain": 3}, 100, -60)):
        got = rest([V(dc=2), R("Rs", 10), ("X", kind, fields), R("RL", load), G], ["V.p Rs.p", "Rs.n X.cp", "V.n X.cn X.n RL.n g.t", "X.p RL.p"], "RL.v")
        assert got == pytest.approx([expected], rel=1e-12)


def test_ideal_amplifier_and_transformer():
    parts = [V(dc=0.5), R("R1", 1000), R("R2", 10000), ("A", "ideal_opamp", {}), G]
    assert rest(parts, ["V.p R1.p", "R1.n R2.p A.n", "R2.n A.out", "V.n A.p g.t"], "A.out") == pytest.approx([-5], rel=1e-12)
    parts = [V(dc=10), ("T", "ideal_transformer", {"ratio": 4}), R("RL", 3), G]
    v, i = rest(parts, ["V.p T.p1", "V.n T.n1 T.n2 RL.n g.t", "T.p2 RL.p"], "RL.v V.i")
    assert (v, i) == pytest.approx((2.5, -2.5 / 3 / 4), rel=1e-12)


def test_resistance_follows_temperature():
    parts, nodes = [J(dc=-1e-3), R("R1", 1000, tc1=4e-3, tc2=1e-6), G], ["J.p R1.p", "J.n R1.n g.t"]
    assert rest(parts, nodes, "R1.v", temperature=77) == pytest.approx([1 * (1 + 0.2 + 2.5e-3)], rel=1e-12)


def test_working_shows_every_part_and_the_balance():
    r = studies.operating_point(circuit([V(dc=12), R("R1", 1000), G], ["V.p R1.p", "V.n R1.n g.t"]))
    rows = {w.get("element", w["title"]): w for w in r["working"]}
    assert rows["main/R1"]["substituted"] == "v = 12 V, R = 1000 ohm" and rows["main/R1"]["result"] == "i = 0.012 A" and "0 A" in rows["check"]["result"]


# ---- faults in plain words -----------------------------------------------------------------------------------------------------------------


def test_no_ground():
    d = fault([V(dc=1), R("R1", 1)], ["V.p R1.p", "V.n R1.n"])
    assert d["code"] == "NO_GROUND" and "add a ground" in d["message"]


def test_a_node_without_a_way_for_direct_current():
    d = fault([V(dc=1), C("C1", 1e-6), C("C2", 1e-6), G], ["V.p C1.p", "C1.n C2.p", "V.n C2.n g.t"])
    assert d["code"] == "FLOATING" and "n_1" in d["message"] and "C1, C2" in d["message"]
    d = fault([J(dc=1), C("C1", 1e-6), G], ["J.p C1.p", "J.n C1.n g.t"])
    assert d["code"] == "FLOATING" and "J" in d["message"]


def test_rings_of_voltage_sources():
    d = fault([V("V1", dc=1), V("V2", dc=2), R("R", 1), G], ["V1.p V2.p R.p", "V1.n V2.n R.n g.t"])
    assert d["code"] == "VOLTAGE_LOOP" and "V1, V2" in d["message"]
    d = fault([V("V1", dc=1), L("L1", 1e-3), R("R", 1), G], ["V1.p L1.p R.p", "V1.n L1.n R.n g.t"])
    assert d["code"] == "VOLTAGE_LOOP" and "coil is a wire" in d["message"]


def test_an_amplifier_without_feedback_is_named():
    d = fault([V(dc=1), ("A", "ideal_opamp", {}), R("R", 1), G], ["V.p A.p", "V.n A.n R.n g.t", "A.out R.p"])
    assert d["code"] == "SINGULAR" and "A" in d["message"] and "without feedback" in d["message"]


def test_parts_and_fields_that_are_wrong():
    assert fault([V(dc=1), R("R1", 0), G], ["V.p R1.p", "V.n R1.n g.t"])["code"] == "FIELD_VALUE"
    assert fault([V(shape="pulse", rise=1, width=1, period=1), R("R1", 1), G], ["V.p R1.p", "V.n R1.n g.t"])["element_ref"]["field"] == "period"
    r = studies.operating_point(circuit([V(dc=1), R("R1", 1), G], ["V.p R1.p", "V.n R1.n g.t"], "R1.q"))
    assert r["diagnostics"][0]["code"] == "MISSING_LINK" and "terminals" in r["diagnostics"][0]["message"]


# ---- over time ---------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["trapezoidal", "gear2"])
@pytest.mark.parametrize("rtol, allowed", [(1e-4, 4e-3), (1e-6, 2e-4)])
def test_rc_step(method, rtol, allowed):
    (t, v, i), _ = run([V(shape="pulse", high=10, delay=1e-3), R("R", 1000), C("C", 1e-6), G], ["V.p R.p", "R.n C.p", "V.n C.n g.t"], "C.v C.i", method=method, relative_tolerance=rtol, stop_s=6e-3)
    s = np.maximum(t - 1e-3, 0)
    assert np.abs(v - 10 * (1 - np.exp(-s / 1e-3))).max() < 10 * allowed
    assert t[np.argmax(v > 0)] - 1e-3 < 1e-4 and 1e-3 in t             # the edge itself is a point of the grid


@pytest.mark.parametrize("r", [20.0, 200.0, 2000.0])          # swings, critical, creeps
def test_rlc_step(r):
    h, c = 10e-3, 1e-6
    (t, v), run_ = run([V(shape="pulse", high=1), R("R", r), L("L", h), C("C", c), G], ["V.p R.p", "R.n L.p", "L.n C.p", "V.n C.n g.t"], "C.v", method="trapezoidal", stop_s=4e-3, relative_tolerance=1e-6)
    s1, s2 = np.roots([h * c, r * c, 1]).astype(complex)
    if abs(s1 - s2) < 1e-6 * abs(s1):
        exact = 1 - (1 - s1 * t) * np.exp(s1 * t)
    else:
        exact = 1 + (s2 * np.exp(s1 * t) - s1 * np.exp(s2 * t)) / (s1 - s2)
    assert np.abs(v - exact.real).max() < 3e-4


def test_order_of_both_methods_with_fixed_steps():
    """Half the step, a quarter of the error. The start is smooth, so no first step disturbs the count."""
    for method in ("trapezoidal", "gear2"):
        errors = []
        for h in (2e-5, 1e-5, 5e-6):
            (t, v), _ = run([V(shape="sine", amplitude=1, frequency=200), R("R", 1000), C("C", 1e-6), G], ["V.p R.p", "R.n C.p", "V.n C.n g.t"], "C.v", method=method, step_s=h, stop_s=5e-3)
            w, tau = 400 * math.pi, 1e-3
            exact = (np.sin(w * t) - w * tau * np.cos(w * t) + w * tau * np.exp(-t / tau)) / (1 + (w * tau) ** 2)
            errors.append(np.abs(v - exact).max())
        assert [math.log2(a / b) for a, b in zip(errors, errors[1:], strict=False)] == pytest.approx([2, 2], abs=0.25), method


def test_start_from_given_values():
    (t, v, i), _ = run([R("R", 100), C("C", 1e-6, initial=5), L("L", 1e-3, initial=0.02), R("R2", 50), G], ["R.p C.p", "L.p R2.p", "L.n R2.n R.n C.n g.t"], "C.v L.i",
                       start="given", method="trapezoidal", stop_s=5e-4, relative_tolerance=1e-6)
    assert v[0] == pytest.approx(5, rel=1e-6) and i[0] == pytest.approx(0.02, rel=1e-6)
    assert np.abs(v - 5 * np.exp(-t / 1e-4)).max() < 2e-4 and np.abs(i - 0.02 * np.exp(-t / 2e-5)).max() < 2e-6


def test_the_trapezoidal_rule_rings_and_what_cures_it():
    """The current of a coil stops rising at 1 ms, so its voltage must fall from 1 V to 0 at once.

    The bare rule keeps jumping between two values. A new start at the corner ends it, and so does gear2.
    """
    parts = [J(shape="table", points=[[0, 0], [1e-3, -1], [2e-3, -1]]), L("L", 1e-3), G]
    nodes = ["J.p L.p", "J.n L.n g.t"]
    def after(**k):
        (t, v), _ = run(parts, nodes, "L.v", stop_s=2e-3, step_s=3.1e-5, **k)
        return v[t > 1.1e-3]
    bare = after(method="trapezoidal", smooth=False)
    assert np.abs(bare) == pytest.approx(abs(bare[0]) * np.ones(len(bare)), rel=1e-6) and abs(bare[0]) > 0.5 and (np.sign(bare[1:]) != np.sign(bare[:-1])).all()
    assert np.abs(after(method="trapezoidal")).max() < 1e-9 and np.abs(after(method="gear2")).max() < 1e-9


def test_coupled_coils():
    """Open secondary: v2 = k sqrt(L2/L1) v1. Loaded and k = 1: an ideal transformer beside L1."""
    parts = [V(shape="sine", amplitude=10, frequency=1000), ("T", "coupled_inductors", {"inductance_1": 0.1, "inductance_2": 0.4, "coupling": 0.9}), R("RL", 1e9), R("Rp", 1e-3), G]
    (t, v1, v2), _ = run(parts, ["V.p Rp.p", "Rp.n T.p1", "V.n T.n1 T.n2 RL.n g.t", "T.p2 RL.p"], "T.p1 T.p2", method="trapezoidal", stop_s=2e-3)
    assert np.abs(v2 - 0.9 * 2 * v1)[5:].max() < 0.02


def test_a_jump_on_a_capacitor_without_resistance_is_refused(tmp_path):
    r = studies.transient(circuit([V(shape="pulse", high=1, delay=1e-3), C("C", 1e-6), R("R", 1), G], ["V.p C.p R.p", "V.n C.n R.n g.t"], method="trapezoidal", stop_s=2e-3), tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "STEP_TOO_SMALL" and "resistance to slow it" in r["diagnostics"][0]["message"]


def test_corners_are_never_stepped_over():
    (t, v), _ = run([V(shape="pulse", low=-1, high=2, delay=1e-4, rise=1e-6, fall=2e-6, width=3e-5, period=2e-4), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"], "R.v", method="gear2", stop_s=1e-3)
    for n in range(4):
        base = 1e-4 + n * 2e-4
        for edge, level in ((0, -1), (1e-6, 2), (3.1e-5, 2), (3.3e-5, -1)):
            k = np.argmin(np.abs(t - base - edge))
            assert abs(t[k] - base - edge) < 1e-15 and v[k] == pytest.approx(level, abs=1e-6)


# ---- frequency, noise, sweep ----------------------------------------------------------------------------------------------------------------------


def ac(parts, nodes, record, f):
    r = studies.ac(circuit(parts, nodes, record), f)
    assert r["status"] == "complete", r["diagnostics"]
    assert validate_result(r) == []
    return [np.array(c["real"]) + 1j * np.array(c["imaginary"]) for c in r["values"]["curves"]]


def test_resonance_against_the_formula():
    f = studies.frequencies(100, 1e5, 10)
    v, i = ac([V(ac=1), R("R", 50), L("L", 1e-3), C("C", 1e-6), G], ["V.p R.p", "R.n L.p", "L.n C.p", "V.n C.n g.t"], "C.v C.i", f)
    s = 2j * np.pi * np.array(f)
    exact = 1 / (1 + 50e-6 * s + 1e-9 * s**2)
    assert v == pytest.approx(exact, rel=1e-10) and i == pytest.approx(s * 1e-6 * exact, rel=1e-10)
    r = studies.ac(circuit([V(dc=1), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"]), [1])
    assert r["diagnostics"][0]["code"] == "NO_DRIVE"


def test_noise_of_an_rc_filter_is_kt_over_c():
    k = 1.380649e-23 * 300.15
    m = circuit([V(), R("R", 1e4), C("C", 1e-9), G], ["V.p R.p", "R.n C.p", "V.n C.n g.t"])
    r = studies.noise(m, "n_1", "V", studies.frequencies(1e-2, 1e9, 60))
    assert validate_result(r) == [] and r["values"]["curves"][0]["values"][0] == pytest.approx(math.sqrt(4 * k * 1e4), rel=1e-9)
    assert r["values"]["output_rms_v"] == pytest.approx(math.sqrt(k / 1e-9), rel=1e-4)
    assert r["values"]["shares"][0] == {"part": "R, thermal", "rms_v": r["values"]["output_rms_v"], "share": 1.0}


def test_sweep_of_a_source_of_a_field_and_of_a_parameter():
    parts, nodes = [V(dc=1), R("R1", "Rtop"), R("R2", 1000), G], ["V.p R1.p", "R1.n R2.p", "V.n R2.n g.t"]
    m = circuit(parts, nodes, "R2.v", parameters={"Rtop": 1000})
    for target, values, law in (("V.dc", [0, 1, 2], lambda x: x / 2), ("R2.resistance", [500, 1000, 3000], lambda x: x / (x + 1000)), ("Rtop", [100, 1e4], lambda x: 1000 / (1000 + x))):
        r = studies.dc_sweep(m, target, values)
        assert r["values"]["curves"][0]["values"] == pytest.approx([law(x) for x in values], rel=1e-12) and validate_result(r) == []
    for target, code in (("R9.resistance", "UNKNOWN_TARGET"), ("R1.size", "UNKNOWN_TARGET"), ("nothing", "UNKNOWN_TARGET")):
        assert studies.dc_sweep(m, target, [1])["diagnostics"][0]["code"] == code
    assert studies.dc_sweep(m, "R2.resistance", [-1, 0])["diagnostics"][0]["code"] == "FIELD_VALUE"


def test_large_network_uses_the_sparse_way():
    """A square net of 1 ohm: the resistance between neighbours far from the edge tends to 1/2 ohm."""
    n = 21
    parts, ends = [G, J(dc=-1)], {(a, b): [] for a in range(n) for b in range(n)}
    for a in range(n):
        for b in range(n):
            for k, (c, d) in enumerate(((a + 1, b), (a, b + 1))):
                if c < n and d < n:
                    parts.append(R(f"R{a}_{b}_{k}", 1))
                    ends[a, b].append(f"R{a}_{b}_{k}.p")
                    ends[c, d].append(f"R{a}_{b}_{k}.n")
    mid = n // 2
    ends[mid, mid] += ["J.p"]
    ends[mid, mid + 1] += ["J.n", "g.t"]
    v = rest(parts, [" ".join(e) for e in ends.values()], "J.v")
    assert v == pytest.approx([0.5], abs=0.005)


def test_the_equations_are_those_of_the_drawing():
    s = System(compile_model(circuit([V(dc=1), R("R1", 2), L("L1", 3), G], ["V.p R1.p", "R1.n L1.p", "V.n L1.n g.t"])))
    k = [s.unknowns.index(u) for u in (("v", "main/n_0"), ("v", "main/n_1"), ("i", "main/L1"), ("i", "main/V"))]
    assert s.G[np.ix_(k, k)].tolist() == [[0.5, -0.5, 0, 1], [-0.5, 0.5, 1, 0], [0, 1, 0, 0], [1, 0, 0, 0]] and s.C[k[2], k[2]] == -3
    assert s.name(k[2]) == "i(L1)"


def test_a_folder_with_a_run_is_not_replaced(tmp_path):
    m = circuit([V(dc=1), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"])
    assert studies.transient(m, tmp_path)["status"] == "complete"
    assert studies.transient(m, tmp_path)["diagnostics"][0]["code"] == "RESULT_EXISTS"


def test_a_power_reading_in_the_frequency_study_is_not_dropped_silently():
    parts, nodes = [V(ac=1), R("R", 1), G], ["V.p R.p", "V.n R.n g.t"]
    r = studies.ac(circuit(parts, nodes, "R.power R.v"), [1])
    assert r["status"] == "complete" and "R.power" in r["diagnostics"][0]["message"] and [c["label"] for c in r["values"]["curves"]] == ["R.v"]
    assert studies.ac(circuit(parts, nodes, "R.power"), [1])["diagnostics"][0]["code"] == "NO_READING"


def test_a_power_reading_at_one_frequency_is_refused_in_sweep_and_tolerance():
    """1 V of amplitude across 1 ohm gives 0.5 W on average, and the instant power has no part at that frequency. No number is right here."""
    parts, nodes = [V(ac=1), ("R", "resistor", {"resistance": 1.0, "tolerance": 0.05}), G], ["V.p R.p", "V.n R.n g.t"]
    m = circuit(parts, nodes, "R.power R.v")
    want = [{"signal": "R.v", "study": "ac", "frequency": 50}, {"signal": "R.power", "study": "ac", "frequency": 50}]
    for r in (studies.sweep(m, "R.resistance", [1, 2], want), studies.tolerance(m, want, runs=3)):
        assert r["status"] == "failed" and [d["code"] for d in r["diagnostics"]] == ["NO_READING"]
        assert "R.power" in r["diagnostics"][0]["message"] and r["diagnostics"][0]["element_ref"] == {"element_type": "elements", "element_id": "main/R", "field": "power"}
    assert studies.sweep(m, "R.resistance", [1, 2], want[:1])["status"] == "complete"


def test_readings_at_rest_belong_to_the_start_time(tmp_path):
    """A sine of 1 A and 1 Hz through 2 ohm, and the study begins at its top: 1 A, 2 V, 2 W, in every study that looks at the point of rest."""
    parts = [("J", "current_source", {"shape": "sine", "amplitude": 1.0, "frequency": 1.0, "ac": 1.0}), ("R", "resistor", {"resistance": 2.0, "tolerance": 0.01}), G]
    m = circuit(parts, ["J.n R.p", "J.p R.n g.t"], "J.i R.v R.power J.power", stop_s=1.0, max_step_s=1e-2)
    m["solver"]["start_s"] = 0.25
    want = [1.0, 2.0, 2.0, -2.0]
    assert [p["value"] for p in studies.operating_point(m)["values"]["points"]] == pytest.approx(want)
    assert [c["values"][0] for c in studies.dc_sweep(m, "R.resistance", [2.0])["values"]["curves"]] == pytest.approx(want)
    measures = [{"signal": s} for s in ("J.i", "R.v", "R.power", "J.power")]
    swept = studies.sweep(m, "R.resistance", [2.0], measures)
    assert [c["values"][0] for c in swept["values"]["curves"]] == pytest.approx(want)
    assert [r["nominal"] for r in studies.tolerance(m, measures, runs=2)["values"]["readings"]] == pytest.approx(want)
    for result in (swept, studies.dc_sweep(m, "R.resistance", [2.0]), studies.ac(circuit_without_power(m), [1.0])):
        text = " ".join(str(w) for w in result["working"])
        assert "v = 2 V" in text and "v = 0 V" not in text
        assert all("remainder 0 A" in w["result"] or float(w["result"].split()[-2]) < 1e-9 for w in result["working"] if w["title"] == "check" or "remainder" in w["result"])


def circuit_without_power(m):
    return m | {"record": [r for r in m["record"] if "power" not in str(r)]}


@pytest.mark.parametrize("ohm", [1e-9, 1e-6, 1e-3, 1.0])
def test_a_capacitor_starts_at_its_voltage_whatever_stands_beside_it(ohm):
    """v = 5 exp(-t / RC) from the first instant, also when the load is smaller than any resistance that a program could use as a helper."""
    tau = ohm * 1e-6
    (t, v), _ = run([C("C", 1e-6, initial=5), R("R", ohm), G], ["C.p R.p", "C.n R.n g.t"], "C.v", start="given", method="trapezoidal", stop_s=5 * tau, relative_tolerance=1e-6)
    assert v[0] == pytest.approx(5, rel=1e-12) and np.abs(v - 5 * np.exp(-t / tau)).max() < 1e-3


def test_capacitors_that_share_a_voltage_follow_the_one_that_has_a_value():
    """Two in parallel, a ring of three, and one across a source: what has no value of its own takes what the others give."""
    nodes = ["C1.p C2.p R.p", "C1.n C2.n R.n g.t"]
    (t, a, b), _ = run([C("C1", 1e-6), C("C2", 3e-6, initial=5), R("R", 1e3), G], nodes, "C1.v C2.v", start="given", method="trapezoidal", stop_s=4e-3, relative_tolerance=1e-6)
    assert a[0] == b[0] == pytest.approx(5, rel=1e-12) and a[-1] == pytest.approx(5 * math.exp(-1), rel=1e-4)
    (t, c), _ = run([V(dc=3), C("C1", 1e-6), C("C2", 1e-6, initial=1), R("R", 1e3), G], ["V.p C1.p", "C1.n C2.p R.p", "V.n C2.n R.n g.t"], "C1.v", start="given", method="trapezoidal", stop_s=1e-3)
    assert c[0] == pytest.approx(2, rel=1e-12)
    (t, e), _ = run([V(dc=2), ("E", "vcvs", {"gain": 2.0}), C("C1", 1e-6), R("R", 1e3), G], ["V.p E.cp", "E.p C1.p R.p", "V.n E.cn E.n C1.n R.n g.t"], "C1.v", start="given", method="trapezoidal", stop_s=1e-3)
    assert e[0] == pytest.approx(4, rel=1e-12)


@pytest.mark.parametrize("parts, nodes, name", [
    ([C("C1", 1e-6, initial=5), C("C2", 1e-6, initial=2), R("R", 1e3), G], ["C1.p C2.p R.p", "C1.n C2.n R.n g.t"], "C2"),
    ([V(dc=3), C("C1", 1e-6, initial=1), R("R", 1e3), G], ["V.p C1.p R.p", "V.n C1.n R.n g.t"], "C1")])
def test_start_values_that_contradict_each_other_are_refused(tmp_path, parts, nodes, name):
    r = studies.transient(circuit(parts, nodes, "C1.v", stop_s=1e-3), tmp_path, start="given")
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "START_CONTRADICTION" and r["diagnostics"][0]["element_ref"] == {"element_type": "elements", "element_id": f"main/{name}", "field": "initial"}


def test_a_controlled_source_in_a_ring_with_its_own_current_has_one_answer():
    """Ring V, H, sense of H: the source gives 1 V, H must give 1 V = 100 ohm times the ring current, so 10 mA flow."""
    parts, nodes = [V(dc=1), ("H", "ccvs", {"transresistance": 100.0}), G], ["V.p H.p", "H.n H.cp", "V.n H.cn g.t"]
    va, i = rest(parts, nodes, "H.p V.i")
    assert va == pytest.approx(1, rel=1e-12) and abs(i) == pytest.approx(0.01, rel=1e-12)
    d = fault([V(dc=1), ("E", "vcvs", {"gain": 2.0}), R("R", 1), G], ["V.p E.p E.cp R.p", "V.n E.n E.cn R.n g.t"])          # v = 2 v and v = 1: no answer
    assert d["code"] == "SINGULAR" and "E" in d["message"]


def test_a_node_that_only_controlled_currents_determine_has_one_answer():
    """g v = 1 mA with g = 1 mS gives 1 V, without any resistance. The same through a current mirror, and through the gate of a transistor."""
    va, = rest([J(dc=-1e-3), ("F", "vccs", {"transconductance": 1e-3}), G], ["J.p F.p F.cp", "J.n F.n F.cn g.t"], "J.p")
    assert va == pytest.approx(1, rel=1e-12)
    # Two nodes: each is the control of the other one, a gyrator. 1 mA into one gives 1 V at the other.
    a, b = rest([J(dc=-1e-3), ("X", "vccs", {"transconductance": 1e-3}), ("Y", "vccs", {"transconductance": -1e-3}), G], ["J.p X.p Y.cp", "X.cp Y.p", "J.n X.n X.cn Y.n Y.cn g.t"], "J.p Y.p")
    assert a == pytest.approx(0, abs=1e-12) and b == pytest.approx(1, rel=1e-12)
    # A loop that sets the gate so that the drain stands at 2 V: id = (5 - 2) / 1 k = K / 2 (vgs - 1)^2 with K = 6 mS / V: vgs = 2 V.
    parts = [V("VD", dc=5), V("VR", dc=2), R("R", 1e3), ("M", "mosfet", {"threshold": 1.0, "transconductance": 6e-3}), ("E", "vccs", {"transconductance": -1e-3}), G]
    d, g = rest(parts, ["VD.p R.p", "R.n M.d E.cp", "VR.p E.cn", "E.p M.g", "VD.n VR.n M.s M.b E.n g.t"], "M.d M.g")
    assert d == pytest.approx(2, rel=1e-6) and g == pytest.approx(2, rel=1e-6)


@pytest.mark.parametrize("more, nodes", [
    ([C("C1", 1e-6)], ["V.p F.cp", "F.p C1.p", "V.n F.cn F.n C1.n g.t"]),                                       # the control is elsewhere
    ([("M", "mosfet", {})], ["V.p F.cp M.d", "F.p M.g", "V.n F.cn F.n M.s M.b g.t"])])                          # a gate takes no current
def test_a_controlled_current_into_a_node_without_a_way_is_still_named(more, nodes):
    d = fault([V(dc=1), ("F", "vccs", {"transconductance": 1e-3}), *more, G], nodes)
    assert d["code"] == "FLOATING" and "F" in d["message"]
