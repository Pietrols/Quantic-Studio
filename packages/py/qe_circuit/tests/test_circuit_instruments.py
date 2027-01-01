"""Instruments against closed formulas: what they show, and what they do to the circuit (WP-6.26)."""
import json
import math

import numpy as np
import pytest
from circuit_models import circuit
from qe_circuit.circuit import studies
from qe_circuit.circuit.instruments import INSTRUMENTS
from qe_circuit.circuit.netlist import read, write
from qe_circuit.meters import corners, rises, window
from qe_circuit.project import check_circuit, run_circuit
from qe_core.simulation import validate_result

SINE = {"shape": "sine", "amplitude": 10.0, "frequency": 50.0}


def show(model, folder, study="transient"):
    result = run_circuit(model, folder, study=study)
    assert not validate_result(result) and result["status"] == "complete", result["diagnostics"]
    json.dumps(result, allow_nan=False)
    return {i["element"].partition("/")[2]: i for i in result["values"]["instruments"]}


def rows(instrument, of=""):
    return {r["name"]: r["value"] for r in instrument["rows"] if r["of"] == of}


def divider(**meter):
    return circuit([("V1", "voltage_source", {"dc": 12.0}), ("R1", "resistor", {"resistance": 10e6}), ("R2", "resistor", {"resistance": 10e6}), ("M", "voltmeter", meter), ("G", "ground", {})],
                   ["V1.p R1.p", "R1.n R2.p M.p", "V1.n R2.n M.n G.t"], stop_s=0.1, max_step_s=1e-3)


def test_a_meter_of_ten_megohm_on_ten_megohm_reads_a_third(tmp_path):
    loaded = {"resistance": 10e6, "capacitance": 100e-12}
    assert rows(show(divider(**loaded), tmp_path, "operating_point")["M"])["Voltage"] == pytest.approx(4.0, rel=1e-12)
    assert rows(show(divider(**loaded, loading=False), tmp_path, "operating_point")["M"])["Voltage"] == pytest.approx(6.0, rel=1e-12)
    assert rows(show(divider(), tmp_path, "operating_point")["M"])["Voltage"] == pytest.approx(6.0, rel=1e-12)          # without fields it is ideal, as before
    over_time = show(divider(**loaded), tmp_path)["M"]
    assert over_time["state"] == "steady" and over_time["face"] == ["4 V"] and rows(over_time)["Peak to peak"] == 0


def test_an_ammeter_with_resistance_lowers_the_current_and_stands_in_a_ring(tmp_path):
    parts = [("V1", "voltage_source", {"dc": 1.0}), ("R1", "resistor", {"resistance": 9.0}), ("A", "ammeter", {"resistance": 1.0}), ("G", "ground", {})]
    nodes = ["V1.p R1.p", "R1.n A.p", "A.n V1.n G.t"]
    assert rows(show(circuit(parts, nodes), tmp_path, "operating_point")["A"])["Current"] == pytest.approx(0.1, rel=1e-12)
    parts[2][2]["loading"] = False
    assert rows(show(circuit(parts, nodes), tmp_path, "operating_point")["A"])["Current"] == pytest.approx(1 / 9, rel=1e-12)
    across = [parts[0], ("A", "ammeter", {}), parts[3]]
    joined = ["V1.p A.p", "V1.n A.n G.t"]
    assert [d.code for d in check_circuit(circuit(across, joined))[1] if d.severity == "error"] == ["VOLTAGE_LOOP"]
    assert rows(show(circuit([across[0], ("A", "ammeter", {"resistance": 0.037}), across[2]], joined), tmp_path, "operating_point")["A"])["Current"] == pytest.approx(1 / 0.037)


@pytest.mark.parametrize("phase", [0.0, 0.7, math.pi / 2])
def test_power_of_a_coil_with_resistance_does_not_depend_on_the_beginning(tmp_path, phase):
    """R = 10, L = 50 mH at 50 Hz. The current starts with a part that dies away in L / R = 5 ms; at rest it must not be in the reading."""
    m = circuit([("S", "signal_generator", {**SINE, "phase": phase, "resistance": 0.0}), ("W", "power_meter", {}), ("R1", "resistor", {"resistance": 10.0}), ("L1", "inductor", {"inductance": 0.05}), ("G", "ground", {})],
                ["S.p W.p W.vp", "W.n R1.p", "R1.n L1.p", "S.n L1.n W.vn G.t"], stop_s=0.3, max_step_s=5e-5)
    meter = show(m, tmp_path)["W"]
    z = complex(10, 2 * math.pi * 50 * 0.05)
    volts, amperes = 10 / math.sqrt(2), 10 / math.sqrt(2) / abs(z)
    found = rows(meter)
    assert meter["state"] == "repeats" and rows(meter, "voltage")["Frequency"] == pytest.approx(50, rel=1e-5)
    assert found["Apparent power"] == pytest.approx(volts * amperes, rel=2e-4)
    assert found["Active power"] == pytest.approx(amperes**2 * 10, rel=3e-4)
    assert found["Power factor"] == pytest.approx(10 / abs(z), rel=1e-4)
    assert abs(rows(meter, "current")["Mean"]) < 1e-5 * amperes


def test_the_power_factor_of_a_direct_part_beside_a_sine_is_not_a_cosine(tmp_path):
    """v = 3 + 10 sin on 10 ohm: P = (9 + 50) / 10, and the same for S, because a resistor has the factor 1."""
    m = circuit([("S", "signal_generator", {**SINE, "dc": 3.0, "resistance": 0.0}), ("W", "power_meter", {}), ("R1", "resistor", {"resistance": 10.0}), ("G", "ground", {})],
                ["S.p W.p W.vp", "W.n R1.p", "S.n R1.n W.vn G.t"], stop_s=0.1, max_step_s=5e-5)
    meter = show(m, tmp_path)["W"]
    assert rows(meter)["Active power"] == pytest.approx(5.9, rel=1e-4) and rows(meter)["Power factor"] == pytest.approx(1, abs=1e-12)
    assert rows(meter, "voltage")["Mean"] == pytest.approx(3, rel=1e-5) and rows(meter, "voltage")["Effective"] == pytest.approx(math.sqrt(59), rel=1e-4)


def test_the_oscilloscope_loads_every_channel_and_reads_against_com(tmp_path):
    parts = [("V1", "voltage_source", {"dc": 9.0}), ("R1", "resistor", {"resistance": 1e6}), ("R2", "resistor", {"resistance": 1e6}), ("O", "oscilloscope", {}), ("G", "ground", {})]
    m = circuit(parts, ["V1.p R1.p O.ch1", "R1.n R2.p O.ch2", "V1.n R2.n O.com G.t"])
    found = show(m, tmp_path, "operating_point")["O"]
    assert [rows(found, c)["Voltage"] for c in ("ch1", "ch2")] == pytest.approx([9.0, 9 * 0.5 / 1.5], rel=1e-12)
    lifted = circuit(parts, ["V1.p R1.p O.ch1", "R1.n R2.p O.com", "V1.n R2.n O.ch2 G.t"])          # com on the middle: ch2 reads minus the lower half
    parts[3][2]["loading"] = False
    lifted["systems"][0]["elements"][3]["parameters"]["loading"] = False
    assert rows(show(lifted, tmp_path, "operating_point")["O"], "ch2")["Voltage"] == pytest.approx(-4.5, rel=1e-12)


def test_the_generator_drops_voltage_at_its_output(tmp_path):
    def m(**f):
        return circuit([("S", "signal_generator", {"dc": 2.0, **f}), ("R1", "resistor", {"resistance": 50.0}), ("M", "voltmeter", {}), ("G", "ground", {})], ["S.p R1.p M.p", "S.n R1.n M.n G.t"])
    assert rows(show(m(), tmp_path, "operating_point")["M"])["Voltage"] == pytest.approx(1.0, rel=1e-12)
    assert rows(show(m(loading=False), tmp_path, "operating_point")["M"])["Voltage"] == pytest.approx(2.0, rel=1e-12)


def low_pass(plotter=None, source=None, **more):
    return circuit([("S", "signal_generator", source or {}), ("R1", "resistor", {"resistance": 10e3}), ("C1", "capacitor", {"capacitance": 10e-9}), ("B", "bode_plotter", plotter or {}), ("G", "ground", {})],
                   ["S.p R1.p B.in", "R1.n C1.p B.out", "S.n C1.n B.com G.t"], **more)


def test_the_corner_of_a_low_pass_without_and_with_the_load_of_the_plotter(tmp_path):
    ideal = show(low_pass({"loading": False}), tmp_path, "ac")["B"]
    assert len(ideal["corners"]) == 1 and ideal["corners"][0]["side"] == "upper"
    assert ideal["corners"][0]["frequency_hz"] == pytest.approx(1 / (2 * math.pi * 1e-4), rel=1e-4) and ideal["corners"][0]["phase_deg"] == pytest.approx(-45, abs=0.01)
    loaded = show(low_pass(), tmp_path, "ac")["B"]
    r, c = 1 / (1 / 10e3 + 1 / 1e6), 10e-9 + 14e-12
    assert loaded["corners"][0]["frequency_hz"] == pytest.approx(1 / (2 * math.pi * r * c), rel=1e-4) and rows(loaded)["Greatest size"] == pytest.approx(20 * math.log10(1 / 1.01), abs=1e-3)
    curve = loaded["curve"]
    k = 100
    w = 2 * math.pi * curve["frequency_hz"][k]
    h = 1 / 1.01 / (1 + 1j * w * r * c)
    assert curve["decibel"][k] == pytest.approx(20 * math.log10(abs(h)), abs=1e-9) and curve["phase_deg"][k] == pytest.approx(math.degrees(np.angle(h)), abs=1e-9)


def test_a_band_pass_has_two_corners_and_a_high_pass_the_lower_one(tmp_path):
    """Series R = 100, L = 10 mH, C = 1 uF, taken at R: the corners are R / 2L apart from the middle, f2 - f1 = R / (2 pi L)."""
    m = circuit([("S", "voltage_source", {"ac": 1.0}), ("L1", "inductor", {"inductance": 0.01}), ("C1", "capacitor", {"capacitance": 1e-6}), ("R1", "resistor", {"resistance": 100.0}), ("B", "bode_plotter", {"loading": False, "points_per_decade": 200}), ("G", "ground", {})],
                ["S.p L1.p B.in", "L1.n C1.p", "C1.n R1.p B.out", "S.n R1.n B.com G.t"])
    found = show(m, tmp_path, "ac")["B"]["corners"]
    assert [c["side"] for c in found] == ["lower", "upper"]
    assert found[1]["frequency_hz"] - found[0]["frequency_hz"] == pytest.approx(100 / (2 * math.pi * 0.01), rel=1e-3)
    assert [c["phase_deg"] for c in found] == pytest.approx([45, -45], abs=0.1)


def test_no_corner_is_given_when_the_greatest_value_lies_outside(tmp_path):
    late = show(low_pass({"start": 1e5, "stop": 1e7, "loading": False}), tmp_path, "ac")["B"]
    assert late["corners"] == [] and "wider range" in late["note"]
    f = np.geomspace(1, 1e3, 200)
    assert corners(f, -20 * np.log10(f), 0 * f, None)[2] == [] and corners(f, 0 * f, 0 * f, None)[2] == []


def test_the_plotter_says_which_source_gave_the_signal(tmp_path):
    chosen = run_circuit(low_pass(), tmp_path, study="ac")
    assert [d["code"] for d in chosen["diagnostics"]] == ["DRIVE_CHOSEN"] and "S gave" in chosen["diagnostics"][0]["message"]
    assert run_circuit(low_pass(source={"ac": 2.0}), tmp_path, study="ac")["diagnostics"] == []


@pytest.mark.parametrize("change, code, element", [
    ("none", "NO_INSTRUMENT", "test"), ("two sources", "NO_DRIVE", "main/B"), ("dead input", "NO_DRIVE", "main/B"), ("dead output", "NO_ANSWER", "main/B"), ("switch", "SWITCHED_MODEL", "main/Q"), ("range", "FIELD_VALUE", "main/B")])
def test_a_study_that_does_not_suit_is_refused_by_name(tmp_path, change, code, element):
    m = low_pass()
    s = m["systems"][0]
    if change == "none":
        s["elements"] = [e for e in s["elements"] if e["id"] != "B"]
        for n in s["nodes"]:
            n["terminals"] = [t for t in n["terminals"] if t["element"] != "B"]
    if change == "two sources":
        s["elements"].append({"id": "S2", "type": "signal_generator", "parameters": {}})
        for n, port in ((s["nodes"][1], "p"), (s["nodes"][2], "n")):
            n["terminals"].append({"element": "S2", "port": port})
    if change in ("dead input", "dead output"):
        port = change.split()[1]
        port = "in" if port == "input" else "out"
        for n in s["nodes"]:
            n["terminals"] = [t for t in n["terminals"] if (t["element"], t["port"]) != ("B", port)]
        s["nodes"][2]["terminals"].append({"element": "B", "port": port})
    if change == "switch":
        s["elements"].append({"id": "Q", "type": "ideal_diode", "parameters": {}})
        for n, port in ((s["nodes"][1], "p"), (s["nodes"][2], "n")):
            n["terminals"].append({"element": "Q", "port": port})
    if change == "range":
        s["elements"][3]["parameters"] = {"start": 100, "stop": 10}
    result = run_circuit(m, tmp_path, study="ac")
    assert result["status"] == "failed" and (result["diagnostics"][0]["code"], result["diagnostics"][0]["element_ref"]["element_id"]) == (code, element), result["diagnostics"]


def test_an_instrument_is_read_beside_a_list_of_signals_and_once(tmp_path):
    m = divider(resistance=10e6)
    m["record"] = [{"element": "M", "port": "v", "label": "reading"}]
    result = run_circuit(m, tmp_path)
    assert json.loads((tmp_path / "waveforms.json").read_text())["signals"] == [{"label": "reading", "source": "main/M.v", "unit": "V"}]
    assert result["values"]["instruments"][0]["face"] == ["4 V"]


def test_the_netlist_of_a_circuit_with_instruments_has_their_load(tmp_path):
    m = circuit([("V1", "voltage_source", {"dc": 12.0}), ("R1", "resistor", {"resistance": 10e6}), ("R2", "resistor", {"resistance": 10e6}), ("M", "voltmeter", {"resistance": 10e6, "capacitance": 1e-10}), ("O", "oscilloscope", {"channels": 1}), ("W", "power_meter", {}), ("G", "ground", {})],
                ["V1.p W.p W.vp", "W.n R1.p", "R1.n R2.p M.p O.ch1", "V1.n R2.n M.n O.com W.vn G.t"], stop_s=0.1, max_step_s=1e-3)
    text, notes = write(m)
    assert notes == []
    want = rows(show(m, tmp_path, "operating_point")["M"])["Voltage"]
    again = run_circuit(read(text).model, tmp_path, study="operating_point")["values"]["points"]
    assert want == pytest.approx(12 * (1 / 1.2) / (10 + 1 / 1.2), rel=1e-9)
    assert any(p["value"] == pytest.approx(want, rel=1e-9) for p in again)


# ---- the part of a run that counts ---------------------------------------------------------------------------------------------------------


def test_ripple_on_an_edge_counts_once():
    t = np.linspace(0, 1, 20001)
    y = np.sin(2 * np.pi * 10 * t) + 0.05 * np.sin(2 * np.pi * 1000 * t)
    assert len(rises(t, y, 0.0, 0.2)) == 9          # the first period begins at the level and does not come from below


def test_a_square_wave_with_jumps_is_cut_at_its_edges(tmp_path):
    """Rows double at a jump. 25 percent of 8 V: mean 2, effective 4, 8 from peak to peak."""
    m = circuit([("S", "signal_generator", {"shape": "pulse", "low": 0.0, "high": 8.0, "width": 0.25e-3, "period": 1e-3, "delay": 1e-4, "resistance": 0.0}), ("M", "voltmeter", {}), ("R1", "resistor", {"resistance": 1e3}), ("G", "ground", {})],
                ["S.p R1.p M.p", "S.n R1.n M.n G.t"], stop_s=10.3e-3, max_step_s=1e-4)
    found = show(m, tmp_path)["M"]
    assert found["state"] == "repeats"
    assert [rows(found)[k] for k in ("Mean", "Effective", "Peak to peak", "Frequency")] == pytest.approx([2, 4, 8, 1000], rel=1e-6)


def test_what_still_moves_is_said():
    t = np.linspace(0, 1, 2001)
    assert window(t, 1 - np.exp(-t))[0] == "moving" and window(t, 1 - np.exp(-t / 0.02))[0] == "steady"
    assert window(t, np.exp(t) * np.sin(2 * np.pi * 20 * t))[0] == "moving"
    assert window(t, np.sin(2 * np.pi * 1.5 * t))[3] is None          # one and a half periods are no proof
    assert window(np.array([2.0]), np.array([1.0])) == ("steady", 2.0, 2.0, None)


def test_the_catalogue_offers_usual_values_with_the_instruments():
    from qe_circuit.catalogue import catalogue
    found = {r["type"]: r for r in catalogue()}
    assert {r for r in INSTRUMENTS if found[r]["group"] == "Instruments"} == set(INSTRUMENTS)
    assert found["voltmeter"]["typical"] == {"resistance": 10e6, "capacitance": 100e-12} and found["resistor"].get("typical") is None
    assert found["signal_generator"]["group"] == "Instruments"


def test_the_resistances_inside_instruments_make_noise_like_any_resistor():
    """50 ohm of the generator, 100 ohm of the ammeter and 1 kilohm of the scope: the noise of the same circuit from plain resistors."""
    from qe_circuit.circuit import studies
    f = [10.0, 1e3]
    real = circuit([("S", "signal_generator", {"ac": 1.0}), ("A", "ammeter", {"resistance": 100.0}), ("O", "oscilloscope", {"channels": 1, "resistance": 1e3, "capacitance": 0.0}), ("G", "ground", {})], ["S.p A.p", "A.n O.ch1", "S.n O.com G.t"])
    plain = circuit([("S", "voltage_source", {"ac": 1.0}), ("R1", "resistor", {"resistance": 150.0}), ("R2", "resistor", {"resistance": 1e3}), ("G", "ground", {})], ["S.p R1.p", "R1.n R2.p", "S.n R2.n G.t"])
    a, b = studies.noise(real, "n_1", "S", f), studies.noise(plain, "n_1", "S", f)
    assert a["status"] == "complete" and a["values"]["curves"][0]["values"] == pytest.approx(b["values"]["curves"][0]["values"], rel=1e-9, abs=0)
    assert a["values"]["curves"][0]["values"][0] == pytest.approx(math.sqrt(4 * 1.380649e-23 * 300.15 * 150 * 1000 / 1150), rel=1e-9, abs=0)
    assert {s["part"].split()[0].rstrip(",:") for s in a["values"]["shares"]} >= {"S", "A", "O"}


@pytest.mark.parametrize("loading", [True, False])
def test_an_ideal_instrument_hides_no_shoot_through(loading, tmp_path):
    """Ammeter and power meter without an inner resistance are wires for the short of a bridge, and an ideal generator is its source; with a resistance the current has a limit."""
    from circuit_models import mixed
    for source, meter in (("voltage_source", "ammeter"), ("voltage_source", "power_meter"), ("signal_generator", "ammeter")):
        own = {"dc": 100} if source == "voltage_source" else {"dc": 100, "loading": loading, "resistance": 50.0}
        ohm = {"current_resistance" if meter == "power_meter" else "resistance": 0.5}
        m = mixed([("one", "constant", {"value": 1}), ("E", source, own), ("A", meter, {**ohm, "loading": loading}), ("S1", "ideal_switch", {}), ("S2", "ideal_switch", {}), ("g", "ground", {})],
                  [("one", "S1.gate S2.gate")], ["E.p A.p" + (" A.vp" if meter == "power_meter" else ""), "A.n S1.p", "S1.n S2.p", "E.n S2.n g.t" + (" A.vn" if meter == "power_meter" else "")], stop_s=1e-3)
        r = studies.transient(m, tmp_path / f"{source}-{meter}")
        assert (r["status"] == "complete") == loading, (source, meter, r["diagnostics"])
        assert loading or r["diagnostics"][-1]["code"] == "SHORTED_SOURCE"


def test_a_diode_that_blocks_a_generator_only_leaks(tmp_path):
    """2 kV behind 50 ohm at a diode that blocks: 2 microampere, at the start of a run too, and no coil anywhere."""
    from circuit_models import mixed
    m = mixed([("E", "signal_generator", {"dc": 2000}), ("D", "ideal_diode", {}), ("R", "resistor", {"resistance": 10}), ("g", "ground", {})], [], ["E.p D.n", "D.p R.p", "E.n R.n g.t"], "D.i", stop_s=1e-3)
    for start in ("auto", "given"):
        r = studies.transient(m, tmp_path / start, start=start)
        assert r["status"] == "complete", r["diagnostics"]
