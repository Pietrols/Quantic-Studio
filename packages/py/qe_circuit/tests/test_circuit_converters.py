"""Converters (WP-6.31): the switched circuit against the balance of volt-seconds and charge, and the averaged one against the switched one."""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from circuit_models import mixed, run_mixed
from qe_circuit.circuit import converters, studies
from qe_circuit.errors import CircuitError
from test_circuit_mixed import G, V, mean, part


def converter(kind, outside, lines, nodes, record, averaged=False, fields=None, **solver):
    m = mixed([part("X", "subsystem", **(fields or {})), *outside, G], lines, nodes, record, **solver)
    next(e for e in m["systems"][0]["elements"] if e["id"] == "X")["system"] = "conv"
    m["systems"].append(converters.system(kind, averaged, "conv"))
    return m


def chopper(kind, vin, duty, load, averaged=False, fields=None, **solver):
    return converter(kind, [V(dc=vin), part("d", "constant", value=duty), part("R", "resistor", resistance=load)], [("d", "X.duty")], ["V.p X.in", "V.n X.com R.n g.t", "X.out R.p"],
                     "R.v V.i", averaged, fields, **solver)


@pytest.mark.parametrize("kind, ratio", [("buck", lambda d: d), ("boost", lambda d: 1 / (1 - d)), ("buck_boost", lambda d: -d / (1 - d))])
def test_step_converters_in_continuous_conduction(kind, ratio):
    """24 V, duty 0.4, 5 ohm. The load voltage follows from 0 volt-seconds at the coil in a period, the source current from the power."""
    want = 24 * ratio(0.4)
    ideal = {"Ron": 1e-6}
    t, (v, i), run = run_mixed(chopper(kind, 24, 0.4, 5, fields=ideal, stop_s=1e-2), start="given")
    assert mean(t, v, 9.894e-3, 9.994e-3) == pytest.approx(want, rel=2e-3)
    assert -mean(t, i, 9.894e-3, 9.994e-3) == pytest.approx(want ** 2 / 5 / 24, rel=4e-3)
    t, (v, i), mean_run = run_mixed(chopper(kind, 24, 0.4, 5, True, stop_s=0.02))
    assert v[-1] == pytest.approx(want, rel=1e-6) and -i[-1] == pytest.approx(want ** 2 / 5 / 24, rel=1e-6)
    assert mean_run.steps < run.steps / 10


def test_averaged_model_follows_the_start_of_the_switched_one():
    f = {"Ron": 1e-6, "C": 2e-5}
    t, (v, _), _ = run_mixed(chopper("buck", 24, 0.5, 2, fields=f, stop_s=1.5e-3), start="given")
    s, (w, _), _ = run_mixed(chopper("buck", 24, 0.5, 2, True, fields={"C": 2e-5}, stop_s=1.5e-3, relative_tolerance=1e-6), start="given")
    # Compared as means over whole periods, which is what the averaged model speaks about. A pulse at the beginning of its period acts
    # (1 - duty) / 2 of a period earlier than one spread over it.
    for k in range(3, 70, 7):
        a, b = k / 5e4, (k + 1) / 5e4
        assert mean(t, v, a, b) == pytest.approx(np.interp((a + b) / 2 + 0.25 / 5e4, s, w), abs=0.1)


def test_discontinuous_current():
    """At light load the ratio rises above the duty: D^2 / (D^2 + 2 L f I / Vin). The averaged model says that it does not hold there."""
    load = 100.0
    t, (v, _), _ = run_mixed(chopper("buck", 24, 0.4, load, fields={"Ron": 1e-6, "C": 1e-5}, stop_s=6e-3), start="given")
    got = mean(t, v, 5.9e-3, 6e-3)
    assert got / 24 == pytest.approx(converters.discontinuous_buck_ratio(0.4, 24, 1e-4, 5e4, got / load), rel=3e-3) and got > 1.5 * 0.4 * 24


def test_warning_of_the_averaged_model(tmp_path):
    codes = [d["code"] for d in studies.transient(chopper("buck", 24, 0.4, 100, True, stop_s=1e-3), tmp_path / "a")["diagnostics"]]
    assert codes == ["AVERAGE_NOT_VALID"]
    found = studies.transient(chopper("buck", 24, 0.4, 5, True, stop_s=1e-3), tmp_path / "b")
    assert found["status"] == "complete" and not found["diagnostics"]


def test_largest_coil_for_discontinuous_boost():
    """At the edge the coil current just touches zero: with this coil it does, with one 10 % larger it does not."""
    vout, power, f = 60.0, 90.0, 4e4
    size = converters.largest_discontinuous_boost_inductance(vout, f, power / vout, 0.3, 0.7)
    for grown, least in ((1.0, 0.05), (1.1, 0.0)):
        m = converter("boost", [V(dc=vout * 0.3), part("d", "constant", value=0.7), part("I", "current_source", dc=power / vout), part("R", "resistor", resistance=1e6), part("A", "ammeter")], [("d", "X.duty")],
                      ["V.p A.p", "A.n X.in", "V.n X.com I.n R.n g.t", "X.out I.p R.p"], "A.i R.v", fields={"L": size * grown, "f": f, "Ron": 1e-6, "C": 2e-3}, stop_s=1e-3, relative_tolerance=1e-5)
        inner = next(e for e in m["systems"][1]["elements"] if e["id"] == "C")
        inner["parameters"]["initial"] = vout
        next(e for e in m["systems"][1]["elements"] if e["id"] == "L")["parameters"]["initial"] = 0.0 if grown == 1 else 0.9
        t, (i, v), _ = run_mixed(m, start="given")
        low = i[t > 6e-4].min()
        assert (abs(low) < least) if grown == 1 else low > 0.1, low


def three_phase(kind, modulation, averaged=False, **solver):
    """400 V, 50 Hz references, star of 10 ohm and 20 mH."""
    outside = [V("P", dc=200), V("N", dc=200), *[part(f"r{k}", "sine", amplitude=modulation, frequency=2 * math.pi * 50, phase=-n * 2 * math.pi / 3) for n, k in enumerate("abc")],
               *[part(f"R{k}", "resistor", resistance=10) for k in "abc"], *[part(f"L{k}", "inductor", inductance=20e-3) for k in "abc"]]
    return converter(kind, outside, [(f"r{k}", f"X.ref_{k}") for k in "abc"], ["P.p X.plus", "P.n N.p g.t", "N.n X.minus", *[f"X.{k} R{k}.p" for k in "abc"], *[f"R{k}.n L{k}.p" for k in "abc"], "La.n Lb.n Lc.n"],
                     "Ra.i", averaged, {"f": 2.5e3}, **solver)


def amplitude(t, y, frequency, start, end):
    """Fourier coefficient of a curve of straight pieces, exact between its points."""
    s = (t >= start) & (t <= end)
    t, y = np.append(t[s], end), np.append(y[s], np.interp(end, t, y))
    g = np.linspace(start, end, 400001)
    e = np.interp(g, t, y) * np.exp(-2j * math.pi * frequency * g)
    return 2 * abs(np.trapezoid(e, g)) / (end - start)


@pytest.mark.parametrize("kind, modulation", [("inverter_sine", 0.8), ("inverter_space_vector", 1.1)])
def test_three_phase_inverter(kind, modulation):
    """Fundamental of the phase current: modulation times half the direct voltage over the impedance, also above 1 with space vectors."""
    want = modulation * 200 / abs(10 + 2j * math.pi * 50 * 20e-3)
    m = three_phase(kind, modulation, stop_s=0.06)
    t, (i,), run = run_mixed(m, start="given")
    assert amplitude(t, i, 50, 0.04, 0.06) == pytest.approx(want, rel=1e-2)
    m = three_phase(kind, modulation, True, stop_s=0.06, relative_tolerance=1e-6)
    t, (i,), fast = run_mixed(m, start="given")
    assert amplitude(t, i, 50, 0.04, 0.06) == pytest.approx(want, rel=1e-3) and fast.steps < run.steps / 4


def test_sine_modulation_clips_where_space_vectors_do_not():
    assert converters.space_vector_reach() == pytest.approx(1.1547, abs=1e-4)
    m = three_phase("inverter_sine", 1.1, True, stop_s=0.06)
    t, (i,), _ = run_mixed(m, start="given")
    assert amplitude(t, i, 50, 0.04, 0.06) < 0.985 * 1.1 * 200 / abs(10 + 2j * math.pi)


def test_h_bridge_has_three_levels_and_twice_the_frequency():
    def m(averaged):
        return converter("h_bridge", [V(dc=100), part("d", "constant", value=-0.3), part("R", "resistor", resistance=10), part("L", "inductor", inductance=5e-3)], [("d", "X.reference")],
                         ["V.p X.plus", "V.n X.minus g.t", "X.a L.p", "L.n R.p", "R.n X.b"], "R.i L.p R.n", averaged, {"Ron": 1e-6}, stop_s=5e-3)
    t, (i, a, b), run = run_mixed(m(False), start="given")
    assert mean(t, i, 4e-3, 5e-3) == pytest.approx(-3, rel=5e-3)
    out = a - b
    assert set(np.round(out[t > 1e-4] / 100, 3)) <= {-1.0, 0.0} and len([c for c in run.changes if 4e-3 < c.t <= 5e-3 and c.path.endswith("a_up")]) == 20
    _, (i, _, _), _ = run_mixed(m(True))
    assert i[-1] == pytest.approx(-3, rel=1e-6)


def rectifier(kind, phases, averaged=False, fields=None, inductance=0.5, load=20.0, **solver):
    outside = [part("L", "inductor", inductance=inductance), part("R", "resistor", resistance=load)]
    nodes = ["X.plus L.p", "L.n R.p"]
    if averaged:
        return converter(kind, outside, [], [*nodes, "R.n X.minus g.t"], "R.v", True, fields, **solver)
    if phases == 1:
        outside += [V(shape="sine", amplitude=325, frequency=50)]
        nodes += ["V.p X.a", "V.n X.b g.t", "R.n X.minus"]
    else:
        # Phase a leads so that the voltage from a to b is zero at t = 0.
        outside += [V(f"V{k}", shape="sine", amplitude=325, frequency=50, phase=-math.pi / 6 - n * 2 * math.pi / 3) for n, k in enumerate("abc")]
        nodes += [f"V{k}.p X.{k}" for k in "abc"] + ["Va.n Vb.n Vc.n g.t", "R.n X.minus"]
    return converter(kind, outside, [], nodes, "R.v", False, fields, **solver)


@pytest.mark.parametrize("kind, phases, angle", [("diode_bridge", 1, None), ("thyristor_bridge", 1, 0.9), ("diode_bridge_three_phase", 3, None), ("thyristor_bridge_three_phase", 3, 0.7), ("thyristor_bridge_three_phase", 3, 0.0)])
def test_rectifiers(kind, phases, angle):
    """Mean voltage 2/pi Vpeak cos(angle), or 3/pi of the peak between lines, at a smooth current."""
    peak = 325 if phases == 1 else 325 * math.sqrt(3)
    want = (2 if phases == 1 else 3) / math.pi * peak * math.cos(angle or 0)
    fields = {} if angle is None else {"angle": angle}
    t, (v,), _ = run_mixed(rectifier(kind, phases, fields={**fields, "Ron": 1e-5}, stop_s=0.36, relative_tolerance=1e-5), start="given")
    assert mean(t, v, 0.34, 0.36) == pytest.approx(want, rel=1.5e-3)
    t, (v,), _ = run_mixed(rectifier(kind, phases, True, {**fields, "Vpeak": peak, "Ron": 1e-7}, stop_s=0.36), start="rest")
    assert v[-1] == pytest.approx(want, rel=1e-6)


@pytest.mark.parametrize("kind, phases", [("thyristor_bridge", 1), ("thyristor_bridge_three_phase", 3)])
@pytest.mark.parametrize("degrees", [0, 60, 119, 121, 150, 170])
def test_a_bridge_fires_at_every_angle(kind, phases, degrees):
    """Above 90 degrees the bridge gives power back: a battery drives the current and the mean voltage is negative."""
    peak = 325 if phases == 1 else 325 * math.sqrt(3)
    want = (2 if phases == 1 else 3) / math.pi * peak * math.cos(math.radians(degrees))
    m = rectifier(kind, phases, fields={"angle": math.radians(degrees), "Ron": 1e-5}, inductance=0.2, load=10.0, stop_s=0.2, relative_tolerance=1e-5)
    main = m["systems"][0]
    main["elements"].append({"id": "E", "type": "voltage_source", "parameters": {"dc": 100 - want}})          # with 10 ohm: 10 A at every angle
    node = next(n for n in main["nodes"] if {"element": "R", "port": "n"} in n["terminals"])
    node["terminals"].remove({"element": "R", "port": "n"})
    node["terminals"].append({"element": "E", "port": "p"})
    main["nodes"].append({"id": "battery", "kind": "electrical", "terminals": [{"element": "R", "port": "n"}, {"element": "E", "port": "n"}]})
    m["record"] = [{"element": "R", "port": "i", "label": "i"}]
    t, (i,), _ = run_mixed(m, start="given")
    assert i[t > 0.18].min() > 0 and mean(t, i, 0.18, 0.2) == pytest.approx(10, abs=0.1)


def test_overlap_of_the_three_phase_bridge():
    """Coils of 2 mH in the supply: the mean falls by 6 f L I, which the averaged bridge holds as a resistance."""
    m = rectifier("diode_bridge_three_phase", 3, fields={"Ron": 1e-5}, load=10.0, inductance=0.2, stop_s=0.2, relative_tolerance=1e-5)
    main = m["systems"][0]
    for k in "abc":
        main["elements"].append({"id": f"S{k}", "type": "inductor", "parameters": {"inductance": 2e-3}})
        node = next(n for n in main["nodes"] if {"element": f"V{k}", "port": "p"} in n["terminals"])
        node["terminals"] = [{"element": f"V{k}", "port": "p"}, {"element": f"S{k}", "port": "p"}]
        main["nodes"].append({"id": f"s{k}", "kind": "electrical", "terminals": [{"element": f"S{k}", "port": "n"}, {"element": "X", "port": k}]})
    t, (v,), _ = run_mixed(m, start="given")
    peak = 325 * math.sqrt(3)
    want = 3 / math.pi * peak / (1 + 6 * 50 * 2e-3 / 10)
    assert mean(t, v, 0.18, 0.2) == pytest.approx(want, rel=2e-3)
    t, (v,), _ = run_mixed(rectifier("diode_bridge_three_phase", 3, True, {"Vpeak": peak, "Ls": 2e-3, "Ron": 1e-7}, load=10.0, inductance=0.2, stop_s=0.2))
    assert v[-1] == pytest.approx(want, rel=1e-6)


def test_unknown_converter():
    with pytest.raises(CircuitError, match="buck"):
        converters.system("bucket")


def test_a_controller_around_a_converter():
    """A PI controller holds the voltage of the averaged converter, and the same controller holds that of the switched one."""
    def m(averaged):
        return converter("buck", [V(dc=24), part("r", "constant", value=9), part("s", "voltage_sensor"), part("c", "pid", gain=0.01, integral_time=5e-4, lower=0, upper=0.95), part("R", "resistor", resistance=3)],
                         [("r", "c.setpoint"), ("s", "c.measurement"), ("c", "X.duty")], ["V.p X.in", "V.n X.com R.n g.t s.n", "X.out R.p s.p"], "R.v", averaged, {"C": 1e-4}, stop_s=0.016)
    for averaged in (True, False):
        t, (v,), _ = run_mixed(m(averaged), start="given")
        assert mean(t, v, 0.015, 0.016) == pytest.approx(9, rel=2e-3)


EXAMPLES = Path(__file__).resolve().parents[4] / "examples" / "circuit"


@pytest.mark.parametrize("name, readings", [("dc-drive", ["J.shaft: overshoot", "controller.out"]), ("regulated-buck-converter", ["R.v"])])
def test_examples_run_from_the_command_line(name, readings, tmp_path):
    """In a fresh process: the catalogue must hold every part without help from other imports."""
    done = subprocess.run([sys.executable, "-m", "qe_circuit", "run", str(EXAMPLES / f"{name}.json"), "--out", str(tmp_path / "out"), "--step", "J.shaft=100"], capture_output=True, text=True, timeout=200)
    assert done.returncode == 0, done.stderr
    assert all(r in done.stdout for r in readings), done.stdout


def test_losses_and_converters_from_the_command_line(tmp_path, capsys):
    from qe_circuit.__main__ import main
    assert main(["converter"]) == 0 and "buck_boost" in capsys.readouterr().out
    assert main(["converter", "boost", "--averaged", "--name", "up"]) == 0 and json.loads(capsys.readouterr().out)["id"] == "up"
    assert main(["converter", "bucket"]) == 2
    (tmp_path / "cool.json").write_text(json.dumps({"X/S": {"stages": [[0.5, 0.01]], "limit": 125}}), encoding="utf-8")
    call = ["study", str(EXAMPLES / "regulated-buck-converter.json"), "--study", "losses", "--cooling", str(tmp_path / "cool.json")]
    assert main([*call, "--out", str(tmp_path / "a")]) == 2
    assert main([*call, "--window", "1e-3", "1.2e-3", "--out", str(tmp_path / "b")]) == 0
    out = capsys.readouterr()
    assert "X/S: total = " in out.out and "sink: largest" in out.out and "NO_ENERGY_TABLE" in out.err


@pytest.mark.parametrize("carrier", ["triangle", "sawtooth"])
@pytest.mark.parametrize("begin", [0.0, 0.25e-4, 0.5e-4, 0.75e-4])
@pytest.mark.parametrize("a, b, c", [(1, 0, -1), (-1, 1, 0), (1.5, -2, 0.5), (0, 0, 0)])
def test_gates_are_right_from_the_first_instant(carrier, begin, a, b, c):
    """Of each pair exactly one gate is on, also where a reference is at its limit or meets the carrier just at the start. The share of time follows the duty."""
    signals = [part(k, "constant", value=v) for k, v in zip("abc", (a, b, c), strict=True)]
    m = mixed([*signals, part("m", "pwm_three_phase", frequency=1e4, carrier=carrier), V(dc=1), part("R", "resistor", resistance=1), G], [(k, f"m.{k}") for k in "abc"], ["V.p R.p", "V.n R.n g.t"],
              " ".join(f"m.{k}_{e}" for k in "abc" for e in ("up", "low")), start_s=begin, stop_s=begin + 2e-4)
    t, y, _ = run_mixed(m)
    assert all((y[2 * k] + y[2 * k + 1] == 1).all() for k in range(3))
    for k, v in enumerate((a, b, c)):
        assert np.trapezoid(y[2 * k], t) / 2e-4 == pytest.approx(min(max((1 + v) / 2, 0), 1), abs=1e-6)


@pytest.mark.parametrize("carrier, begin, first", [("sawtooth", 0.5e-4, 0), ("triangle", 0.25e-4, 1), ("triangle", 0.75e-4, 0)])
def test_a_duty_that_meets_the_carrier_at_the_start(carrier, begin, first):
    m = mixed([part("d", "constant", value=0.5), part("m", "pwm", frequency=1e4, carrier=carrier), V(dc=1), part("R", "resistor", resistance=1), G], [("d", "m.duty")], ["V.p R.p", "V.n R.n g.t"], "m.gate m.inverse", start_s=begin, stop_s=begin + 1e-4)
    t, (gate, inverse), _ = run_mixed(m)
    soon = t > begin + 1e-12               # the instant itself is known to the rounding of the time only
    assert gate[soon][0] == first and (gate + inverse == 1).all() and np.trapezoid(gate, t) / 1e-4 == pytest.approx(0.5, abs=1e-6)
