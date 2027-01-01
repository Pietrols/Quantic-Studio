"""SPICE netlists and the part library (WP-6.27)."""
import json
import math
import time

import numpy as np
import pytest
from circuit_models import brief, circuit, damaged
from qe_circuit.base import REGISTRY
from qe_circuit.circuit import studies
from qe_circuit.circuit.netlist import read, write
from qe_circuit.circuit.stock import BUILT_IN, Library
from qe_circuit.circuit.transient import Transient
from qe_circuit.errors import CircuitError
from qe_circuit.waveforms import WaveformReader
from qe_core.simulation import validate_result

AMP = """Common emitter stage
* bias by a divider
VCC vcc 0 DC 12
VIN in 0 DC 0 AC 1 SIN(0 10m 1k)
RS in a 600
C1 a b 10u
R1 vcc b 47k
R2 b 0
+ 10k          ; lower half
RC vcc c 4.7K
RE e 0 1k
CE e 0 100uF
Q1 c b e QX
.model QX NPN (IS=1e-14 BF=200 VAF=100 CJC=3p TF=0.4n XTF=2)
.op
.ac dec 10 10 10Meg
.tran 10u 4m
.probe v(c)
.end
this line is behind the end
"""


def points(model, **k):
    r = studies.operating_point(model, **k)
    assert r["status"] == "complete", r["diagnostics"]
    return {p["label"]: p["value"] for p in r["values"]["points"]}


def test_a_whole_netlist():
    n = read(AMP, "amp")
    assert [s["study"] for s in n.studies] == ["operating_point", "ac", "transient"] and n.model["name"] == "Common emitter stage"
    assert sorted(text for _, text in n.notes) == [".probe is not read", "model QX: XTF have no counterpart here and are left out"]
    v = points(n.model)
    # By hand with vbe = 0.65 V and base current: Vb about 12 * 10/57 = 2.1 V, Ve = Vb - 0.65.
    assert v["v(b)"] == pytest.approx(2.05, abs=0.05) and v["v(e)"] == pytest.approx(v["v(b)"] - 0.65, abs=0.03) and v["v(c)"] == pytest.approx(12 - 4.7 * v["v(e)"], abs=0.1)
    r = studies.ac(n.model, [1000])
    gain = next(c for c in r["values"]["curves"] if c["label"] == "v(c)")["decibel"][0]
    assert 38 < gain < 46


@pytest.mark.parametrize("text, value", [("1k", 1e3), ("2.2Meg", 2.2e6), ("10uF", 1e-5), ("3m", 3e-3), ("1e-3", 1e-3), ("5", 5), ("4.7kohm", 4700), ("1mil", 25.4e-6), ("{2*r}", 2e3), ("{r + 1k}", 2e3), (".5n", 5e-10)])
def test_numbers(text, value):
    m = read(f"t\n.param r=1k\nR1 1 0 {text}\n").model
    assert m["systems"][0]["elements"][0]["parameters"]["resistance"] == pytest.approx(value, rel=1e-12)


def test_coefficients_of_a_resistor_keep_their_names():
    for text, want in (("TC2=1u", {"tc2": 1e-6}), ("TC1=1m", {"tc1": 1e-3}), ("TC1=1m TC2=2u", {"tc1": 1e-3, "tc2": 2e-6}), ("TC2=2u TC1=1m", {"tc1": 1e-3, "tc2": 2e-6}), ("TC=1m,2u", {"tc1": 1e-3, "tc2": 2e-6}), ("TC=1m", {"tc1": 1e-3})):
        n = read(f"t\nR1 1 0 1k {text}\n")
        assert n.model["systems"][0]["elements"][0]["parameters"] == {"resistance": 1000.0, **want} and n.notes == [], text


def test_subcircuits_become_subsystems():
    n = read("""t
.subckt divider top mid bottom
R1 top mid 1k
R2 mid bottom 1k
.ends
V1 1 0 8
X1 1 2 0 divider
X2 2 3 0 divider
""")
    v = points(n.model)
    # X2 loads the first divider with 2k: 8 * (1k || 2k) / (1k + 1k || 2k)
    assert v["v(2)"] == pytest.approx(3.2) and v["v(3)"] == pytest.approx(1.6)


def test_currents_of_sources_that_are_read_twice():
    n = read("t\nI1 0 1 2m\nVS 1 2 0\nR1 2 0 1k\nF1 0 3 VS 10\nR3 3 0 100\nH1 4 0 VS 500\nR4 4 0 1k\nE1 5 0 2 0 3\nR5 5 0 1\nG1 0 6 2 0 1m\nR6 6 0 1k\n")
    v = points(n.model)
    assert [v[f"v({k})"] for k in (2, 3, 4, 5, 6)] == pytest.approx([2, 2, 1, 6, 2])


def test_coupled_coils_and_waveforms():
    n = read("t\nV1 1 0 PULSE(0 5 1u 0 0 10u 20u)\nR0 1 2 1\nL1 2 0 1m IC=2m\nL2 3 0 4m\nK1 L1 L2 0.98\nR1 3 0 1k\nV2 4 0 PWL(0 0 1m 1)\nR2 4 0 1\n.tran 0.1u 100u uic\n")
    k = next(e for e in n.model["systems"][0]["elements"] if e["id"] == "K1")
    assert k["type"] == "coupled_inductors" and k["parameters"] == {"inductance_1": 1e-3, "inductance_2": 4e-3, "coupling": 0.98, "initial_1": 2e-3}
    v = next(e for e in n.model["systems"][0]["elements"] if e["id"] == "V1")["parameters"]
    assert v["rise"] == pytest.approx(1e-7) and any("as SPICE does" in t for _, t in n.notes) and n.studies[0]["start"] == "given"


@pytest.mark.parametrize("card, part", [
    ("J1 1 2 3 JX", "begin with J"), ("D1 1 0 NONE", "no .model NONE"), ("R1 1 0 abc", "not a number"), ("R1 1 0", "a value"), ("X1 1 2 nothing", "no .subckt"),
    ("E1 1 0 VALUE={V(2)}", "expressions"), ("V1 1 0 SFFM(1 2 3)", "SFFM"), (".model M NMOS (LEVEL=3)", "level 1"), (".subckt a 1 2", "no .ends"), ("K1 L1 L2 1", "no coil L1"), ("R1 1 0 1\nR1 2 0 1", "exists twice"),
    ("F1 1 0 VX 2", "no voltage source VX"), (".dc V1 0 5 0", "does not lead"), (".model M NMOS (VTO=1)", "KP is missing"), ("M1 1 2 0 0 M W=1u\n.model M NMOS (KP=1m)", "W and L"),
])
def test_what_is_not_read_is_named_with_its_line(card, part):
    with pytest.raises(CircuitError) as e:
        read("title\n" + card + "\n")
    assert part in e.value.message and e.value.message.startswith("Line ")


def test_there_and_back_gives_the_same_circuit():
    text = """t
V1 1 0 DC 5 AC 2 45
R1 1 2 1k TC=1m,2u
D1 2 3 DX 2
.model DX D (IS=1e-12 N=1.5 RS=2 CJO=1p BV=30)
Q1 1 3 4 QP
.model QP NPN (BF=50)
R2 4 0 100
M1 1 4 5 0 MX W=20u L=2u
.model MX NMOS (VTO=0.2 KP=1m LAMBDA=0.01 CGSO=1n)
R3 5 0 10k
F1 6 0 VS 3
VS 5 7 0
R4 7 0 5k
R5 6 0 1k
L1 6 8 1m
L2 8 0 2m
K1 L1 L2 0.5
I1 0 6 SIN(1m 2m 1k 0 0 90)
C1 6 0 1n
"""
    first = read(text).model
    again, notes = write(first)
    assert notes == []
    second = read(again).model
    a, b = points(first), points(second)
    shared = [k for k in a if k in b and k.startswith("v(")]
    assert len(shared) >= 7 and [a[k] for k in shared] == pytest.approx([b[k] for k in shared], rel=1e-9, abs=1e-12)
    x, y = (studies.ac(m, [1e4, 1e6])["values"]["curves"] for m in (first, second))
    y = {c["label"]: c for c in y}
    assert all(c["real"] == pytest.approx(y[c["label"]]["real"], rel=1e-9, abs=1e-12) for c in x if c["label"] in shared)
    model = read("t\nR1 1 0 1\n").model
    model["systems"][0]["elements"].append({"id": "A", "type": "opamp", "parameters": {}})
    text, notes = write(model)
    assert "MISSING: A" in text and "not complete" in notes[0][1]


def test_library_needs_source_and_rights(tmp_path):
    lib = Library()
    for b in BUILT_IN:
        assert "Not the data of a real part" in lib.entries[b["name"]]["source"]
    notes = lib.add_cards(".model DUSER D (IS=2n N=1.9 KF=1)\n.model QUSER PNP (BF=80)", source="data sheet, page 3", rights="for the owner of this library")
    assert notes[0][1].startswith("model DUSER: KF") and lib.entries["duser"]["parameters"] == {"saturation_current": 2e-9, "emission": 1.9}
    lib.save(tmp_path / "own.json")
    again = Library.load(tmp_path / "own.json")
    assert set(again.entries) == set(lib.entries) and len(json.loads((tmp_path / "own.json").read_text())["parts"]) == 2
    assert again.element("quser", "Q7", area=2)["parameters"] == {"forward_beta": 80, "polarity": "pnp", "area": 2}
    for entry, field in (({"name": "A", "type": "diode", "rights": "x"}, "source"), ({"name": "A", "type": "diode", "source": "x"}, "rights"), ({"name": "A", "type": "gain", "source": "x", "rights": "y"}, "type"),
                         ({"name": "A", "type": "diode", "source": "x", "rights": "y", "parameters": {"saturation_current": -1}}, "saturation_current")):
        with pytest.raises(CircuitError) as e:
            lib.add(entry)
        assert e.value.field == field


# ---- damaged input ----------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("stop, study", [("10", studies.transient), ("99999999999999999999m", studies.transient), ("10", studies.fourier)])
def test_a_run_that_cannot_finish_does_not_start(tmp_path, stop, study):
    m = read(f"t\nV1 1 0 10\nR1 1 2 1k\nR2 2 0 2k\n.tran 1u {stop}\n").model
    begin = time.monotonic()
    r = study(m, tmp_path) if study is studies.transient else study(m, 50)
    d = r["diagnostics"][0]
    assert time.monotonic() - begin < 1 and r["status"] == "failed" and validate_result(r) == []
    assert d["code"] == "RUN_TOO_LONG" and all(word in d["message"] for word in ("cannot reach its end", "1e-06 s", "at most 5000000"))


@pytest.mark.parametrize("solver", [{"step_s": 1e-7, "stop_s": 10}, {"max_step_s": 0.1, "stop_s": 10, "max_steps": 50}, {"stop_s": 1e6}])
def test_the_same_for_models_with_other_solver_fields(tmp_path, solver):
    """The last one has no step at all: forty points per period of the 50 Hz source are what makes it long."""
    m = circuit([("V", "voltage_source", {"shape": "sine", "amplitude": 1}), ("R", "resistor", {"resistance": 1}), ("g", "ground", {})], ["V.p R.p", "V.n R.n g.t"], **solver)
    begin = time.monotonic()
    r = studies.transient(m, tmp_path)
    assert time.monotonic() - begin < 1 and r["diagnostics"][0]["code"] == "RUN_TOO_LONG"


SMALL = {**read("t\nV1 1 0 SIN(0 5 50) AC 1\nR1 1 2 1k TC1=1m\nD1 2 3 DX\n.model DX D (IS=1n CJO=1p BV=50)\nQ1 1 3 4 QX\n.model QX NPN (BF=90)\nR2 4 0 100\nC1 3 0 1u IC=1\nM1 1 4 0 0 MX\n.model MX NMOS (VTO=1 KP=1m)\n.tran 1m 40m\n").model}


@pytest.mark.parametrize("study", ["operating_point", "dc_sweep", "ac", "noise", "transient", "fourier", "sweep", "tolerance"])
def test_no_damage_to_a_circuit_ends_in_an_exception(tmp_path, study):
    calls = {"operating_point": lambda m, k: studies.operating_point(m), "dc_sweep": lambda m, k: studies.dc_sweep(m, "V1.dc", [0, 1]), "ac": lambda m, k: studies.ac(m, [10.0, 1e4]),
             "noise": lambda m, k: studies.noise(m, "4", "V1", [10.0, 1e4]), "transient": lambda m, k: studies.transient(m, tmp_path / str(k), progress=brief(1)),
             "fourier": lambda m, k: studies.fourier(m, 50.0), "sweep": lambda m, k: studies.sweep(m, "R1.resistance", [1e3], [{"signal": "v(4)"}]),
             "tolerance": lambda m, k: studies.tolerance(m, [{"signal": "v(4)"}], runs=2)}
    every = {"transient": 1, "operating_point": 1, "fourier": 40}.get(study, 7)       # the dear studies see a part of the documents, always the same
    for k, (path, bad, copy) in enumerate(damaged(SMALL)):
        if k % every:
            continue
        try:
            r = calls[study](copy, k)
        except Exception as exc:
            raise AssertionError(f"{path} = {bad!r}: {type(exc).__name__}: {exc}") from exc
        assert validate_result(r) == [], (path, bad)
        assert r["status"] != "failed" or r["diagnostics"], (path, bad)


def test_values_beyond_all_numbers_and_too_many_pulses(tmp_path):
    big = json.loads(json.dumps(SMALL))
    next(e for e in big["systems"][0]["elements"] if e["id"] == "C1")["parameters"]["capacitance"] = 1e308
    d = studies.ac(big, [10.0, 1e4])["diagnostics"][0]
    assert d["code"] == "NOT_FINITE" and "v(3)" in d["message"]
    begin = time.monotonic()
    r = studies.transient(read("t\nV1 1 0 PULSE(0 1 0 1n 1n 5n 20n)\nR1 1 0 1\n.tran 1 10\n").model, tmp_path)
    assert time.monotonic() - begin < 1 and r["diagnostics"][0]["code"] == "RUN_TOO_LONG" and "period" in r["diagnostics"][0]["message"]


def test_a_run_at_the_limit_starts_and_a_stopped_run_is_partial(tmp_path):
    m = read("t\nV1 1 0 10\nR1 1 2 1k\nR2 2 0 2k\n.tran 0.1 0.7 0 0.1\n").model
    m["solver"]["max_steps"] = 7                                  # 0.7 / 0.1 is 6.999999999999999 in a computer
    # It starts, and then needs a few short steps more at the beginning, which nobody can know before.
    assert studies.transient(m, tmp_path / "a")["diagnostics"][0]["code"] == "STEP_LIMIT"
    m["solver"]["max_steps"] = 40
    assert studies.transient(m, tmp_path / "d")["status"] == "complete"
    m["solver"]["max_steps"] = 6
    assert studies.transient(m, tmp_path / "b")["diagnostics"][0]["code"] == "RUN_TOO_LONG"
    m["solver"] |= {"max_steps": 1000, "stop_s": 7, "max_step_s": 0.01}
    r = studies.transient(m, tmp_path / "c", progress=brief(2))
    assert r["status"] == "partial" and r["diagnostics"][0]["code"] == "RUN_STOPPED" and 0 < r["reached_s"] < 7 and validate_result(r) == []


def test_lengths_and_frequencies_beyond_every_use_are_named(tmp_path):
    parts = [("V1", "voltage_source", {"shape": "sine", "amplitude": 1, "frequency": 1.7e308}), ("R1", "resistor", {"resistance": 1e3}), ("C1", "capacitor", {"capacitance": 1e-6}), ("g", "ground", {})]
    nodes = ["V1.p R1.p", "R1.n C1.p", "V1.n C1.n g.t"]
    assert studies.transient(circuit(parts, nodes, "C1.v", stop_s=1e-3), tmp_path / "a")["diagnostics"][0]["element_ref"]["field"] == "frequency"
    parts[0] = ("V1", "voltage_source", {"dc": 1})
    assert studies.transient(circuit(parts, nodes, "C1.v", stop_s=1e300, max_step_s=1e300), tmp_path / "b")["diagnostics"][0]["code"] == "RUN_TOO_LONG"


@pytest.mark.parametrize("stop", [5e-324, 1e-323, 1e-300])
def test_a_run_too_short_to_be_divided_is_named(tmp_path, stop):
    m = circuit([("V1", "voltage_source", {"dc": 10}), ("R1", "resistor", {"resistance": 1e3}), ("R2", "resistor", {"resistance": 2e3}), ("g", "ground", {})], ["V1.p R1.p", "R1.n R2.p", "V1.n R2.n g.t"], "R2.v", stop_s=stop)
    r = studies.transient(m, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["code"] == "RUN_TOO_SHORT" and validate_result(r) == []


BASE = {"operating_point": {}, "dc_sweep": {"target": "V1.dc", "values": [0, 1]}, "ac": {"frequencies_hz": [10.0, 1e4]}, "noise": {"output": "4", "source": "V1", "frequencies_hz": [10.0, 1e4]}, "transient": {"folder": None, "start": "rest", "name": "w"},
        "fourier": {"frequency": 1e4, "signal": None, "count": 9, "start": "rest"}, "sweep": {"target": "R1.resistance", "values": [1e3], "wants": [{"signal": "v(4)"}]},
        "tolerance": {"wants": [{"signal": "v(4)"}], "runs": 2, "seed": 1, "distribution": "uniform"}}


@pytest.mark.parametrize("study", BASE)
def test_options_of_the_wrong_kind_are_named_and_never_crash(tmp_path, study):
    """Every option of every study with 22 values that do not belong there gives a valid result: an answer or a named fault."""
    m = json.loads(json.dumps(SMALL))
    m["solver"]["stop_s"] = 1e-4
    base = {**BASE[study], "temperature": 27.0}
    wrong = (None, math.inf, -math.inf, math.nan, 2 + 0j, "x", "", [], {}, True, -1, 0, 2.5, 5e-324, 1e308, 10**400, [1, 2], [2, 1], [math.nan], ["a"], [1e308], object())
    for name in base:
        for k, bad in enumerate(wrong):
            fields = {**base, name: bad}
            if study == "transient" and name != "folder":
                fields["folder"] = tmp_path / f"{name}{k}"
            elif isinstance(fields.get("folder"), str):
                continue
            r = getattr(studies, study)(m, **fields)
            assert validate_result(r) == [] and (r["status"] != "failed" or r["diagnostics"]), (name, bad)
            json.dumps(r, allow_nan=False)


LOOSE = circuit([("V1", "voltage_source", {"dc": 10}), ("R1", "resistor", {"resistance": 1e3, "tolerance": 0.05}), ("R2", "resistor", {"resistance": 2e3, "tolerance": 0.05}), ("g", "ground", {})], ["V1.p R1.p", "R1.n R2.p", "V1.n R2.n g.t"], "R2.v", stop_s=1e-3)


@pytest.mark.parametrize("options, field", [
    ({"seed": -1}, "seed"), ({"seed": 2.5}, "seed"), ({"seed": None}, "seed"), ({"seed": 2**60}, "seed"), ({"runs": 0}, "runs"), ({"distribution": "triangle"}, "distribution"),
    *(({"limits": bad}, "limits") for bad in ([1], [[7, 3]], [[7, 7]], [], [[1, 2], [3, 4]], [[1]], [[1, 2, 3]], [[math.nan, 1]], [[0, math.inf]], [["a", "b"]], [[None, 1]], [None], ["ab"], "ab", 5, {}, {"R2.v": [1, 2]}, [[True, 2]], [[2 + 0j, 3]], object(), [[10**400, 3]]))])
def test_a_wrong_option_of_a_tolerance_study_is_named(options, field):
    """The parts have real tolerances, so every option is used. A reversed or halved interval is never counted as a result."""
    r = studies.tolerance(LOOSE, [{"signal": "R2.v"}], **{"runs": 2, **options})
    assert r["status"] == "failed" and r["diagnostics"][0]["element_ref"]["field"] == field and validate_result(r) == []


def test_right_options_of_a_tolerance_study_keep_their_result():
    """On paper: 10 V times 2 / 3 is 6.667 V, and 5 % of both resistors moves it by at most 0.22 V."""
    def share(limits, **options):
        r = studies.tolerance(LOOSE, [{"signal": "R2.v"}], runs=40, limits=limits, **options)
        assert r["status"] == "complete" and validate_result(r) == [], r["diagnostics"]
        return r["values"]["readings"][0]
    assert share([[0, 10]])["yield"] == share(((0, 10),))["yield"] == share(np.array([[0, 10]]))["yield"] == 1 and share([(0, 1)])["yield"] == 0
    middle = share([(6.6667, 10)], seed=3)
    assert 0 < middle["yield"] < 1 and middle == share([(6.6667, 10)], seed=3) and middle["values"] != share([(6.6667, 10)], seed=0)["values"]
    assert "yield" not in share(None)


@pytest.mark.parametrize("field", ["signal", "study", "take", "start", "frequency", "label"])
def test_a_measure_with_a_field_of_the_wrong_kind_is_named(field):
    for bad in (None, math.nan, "x", [], {}, True, -1, 1e308, [1], object()):
        want = {"signal": "v(4)", "study": "ac" if field == "frequency" else "transient" if field != "study" else "rest", field: bad}
        for w in (want, {"signal": "v(4)", field: bad}):
            r = studies.sweep(SMALL | {"solver": SMALL["solver"] | {"stop_s": 1e-4}}, "R1.resistance", [1e3], [w])
            assert validate_result(r) == [], (field, bad)
            json.dumps(r, allow_nan=False)


def test_harmonics_are_never_taken_from_the_few_points_of_a_coarse_fixed_step():
    """A sine of 1 kHz read once per period is 0 at every reading. The study makes the fixed step short enough instead."""
    parts = [("V1", "voltage_source", {"shape": "sine", "amplitude": 2, "frequency": 1000}), ("R1", "resistor", {"resistance": 1e3}), ("g", "ground", {})]
    for step in (1e-3, 2.5e-4, 1e-7):
        m = circuit(parts, ["V1.p R1.p", "V1.n R1.n g.t"], "R1.v", stop_s=3e-3, step_s=step)
        r = studies.fourier(m, 1000.0)
        assert r["status"] == "complete" and r["values"]["signals"][0]["amplitudes"][0] == pytest.approx(2, rel=1e-3) and r["values"]["signals"][0]["thd"] < 1e-3


@pytest.mark.parametrize("kind", ["diode", "zener", "bjt", "mosfet"])
def test_a_device_colder_than_its_law_allows_is_named(kind):
    """The study is warm enough, the device alone is not: at absolute zero, below it, so cold that its current is no number any more, and too hot."""
    ports = {"bjt": "D.c R.p D.b", "mosfet": "D.d R.p D.g"}.get(kind, "D.p R.p")
    low = {"bjt": "D.e", "mosfet": "D.s D.b"}.get(kind, "D.n")
    for offset in (-300.15, -1e3, -300.149, -299, 1e300):
        m = circuit([("V", "voltage_source", {"dc": 1}), ("R", "resistor", {"resistance": 1e3}), ("D", kind, {"temperature_offset": offset, **({"voltage": 5.0} if kind == "zener" else {})}), ("g", "ground", {})], ["V.p R.n", ports, f"V.n {low} g.t"], "R.v")
        r = studies.operating_point(m)
        assert r["status"] == "failed" and r["diagnostics"][0]["element_ref"] == {"element_type": "elements", "element_id": "main/D", "field": "temperature_offset"}, (offset, r["diagnostics"])


def test_the_terminal_starts_a_netlist_as_its_tran_line_says(tmp_path):
    """5 V in 1 uF over 1 kohm: after one millisecond 5 / e is left. At rest there is nothing to discharge."""
    from qe_circuit.__main__ import main
    from qe_circuit.waveforms import WaveformReader
    file = tmp_path / "rc.cir"

    def last(name, *more):
        assert main(["study", str(file), "--study", "tran", "--out", str(tmp_path / name), *more]) == 0
        return WaveformReader(tmp_path / name / "waveforms").read()[-1, 1]
    file.write_text("discharge\nC1 a 0 1u IC=5\nR1 a 0 1k\n.tran 10u 1m UIC\n.print tran v(a)\n.end\n", encoding="utf-8")
    assert last("uic") == pytest.approx(5 / math.e, rel=1e-3) and last("rest", "--rest-start") == pytest.approx(0, abs=1e-6)
    file.write_text(file.read_text().replace(" UIC", ""), encoding="utf-8")
    assert last("plain") == pytest.approx(0, abs=1e-6) and last("given", "--given-start") == pytest.approx(5 / math.e, rel=1e-3)


@pytest.mark.parametrize("method", ["trapezoidal", "gear2"])
@pytest.mark.parametrize("start", ["rest", "given"])
@pytest.mark.parametrize("step", [{}, {"step_s": 5e-6}])
def test_recorded_currents_add_up_to_zero_at_every_node_and_instant(tmp_path, method, start, step):
    """The charging currents of a capacitor, a diode and a transistor come from the formula that solved the step. Else they would miss the others by several percent, and just after a jump by all."""
    parts = [("V", "voltage_source", {"shape": "pulse", "low": 0, "high": 3, "delay": 1e-4, "rise": 0, "fall": 0, "width": 2e-4, "period": 4e-4}), ("R", "resistor", {"resistance": 1e3}), ("C", "capacitor", {"capacitance": 2e-8, "initial": 0.5}),
             ("D", "diode", {"junction_capacitance": 5e-9, "transit_time": 1e-6}), ("Q", "bjt", {"be_capacitance": 1e-9, "bc_capacitance": 1e-9, "forward_transit": 1e-7}), ("L", "inductor", {"inductance": 1e-3}), ("RL", "resistor", {"resistance": 500}), ("RB", "resistor", {"resistance": 1e4}), ("g", "ground", {})]
    m = circuit(parts, ["V.p R.p RL.p RB.p", "R.n C.p D.p", "RB.n Q.b", "RL.n L.p", "L.n Q.c", "V.n C.n D.n Q.e g.t"], "R.i C.i D.i Q.i L.i RL.i V.i", stop_s=1e-3, method=method, **step)
    r = studies.transient(m, tmp_path, start=start)
    assert r["status"] == "complete", r["diagnostics"]
    t, ir, ic, id_, iq, il, irl, _ = WaveformReader(tmp_path / "waveforms").read().T
    size = max(abs(x).max() for x in (ir, ic, id_, iq))
    assert abs(ic).max() > 0.2 * abs(ir).max() and len(t) > 100
    for name, wrong in {"capacitor and diode": ir - ic - id_, "collector": irl - iq, "coil": il - irl}.items():
        assert abs(wrong).max() < 1e-6 * size, (name, t[abs(wrong).argmax()], abs(wrong).max() / size)


def test_one_step_by_hand():
    """1 V, 1 ohm and 1 F at 0.5 V, one trapezoidal step of 0.5 s: v1 = 0.7 V, so 0.3 A flow through both parts, and not (0.7 - 0.5) / 0.5 = 0.4 A."""
    m = circuit([("V", "voltage_source", {"dc": 1}), ("R", "resistor", {"resistance": 1}), ("C", "capacitor", {"capacitance": 1, "initial": 0.5}), ("g", "ground", {})], ["V.p R.p", "R.n C.p", "V.n C.n g.t"], "C.v C.i R.i", stop_s=1, step_s=0.5)
    b, rows = studies.Bench(m, 27.0), []
    Transient(b.system, b.ir["solver"], lambda t, z, r, a=False: rows.append([t, *b.read(z, r, t, a)]), given_start=True, smooth_start=False).run()
    assert rows[0] == pytest.approx([0, 0.5, 0.5, 0.5]) and rows[1] == pytest.approx([0.5, 0.7, 0.3, 0.3])


def test_a_netlist_as_a_model_says_what_the_model_cannot_hold(tmp_path, capsys):
    """A temperature belongs to a study and not to a model."""
    from qe_circuit.__main__ import main
    (tmp_path / "hot.cir").write_text("hot\nV1 1 0 1\nR1 1 0 1k TC1=1m\n.temp 127\n.op\n.end\n", encoding="utf-8")
    assert main(["netlist", str(tmp_path / "hot.cir"), str(tmp_path / "hot.json")]) == 0
    text = capsys.readouterr().err
    assert "127" in text and "--temperature" in text
    (tmp_path / "rc.cir").write_text("rc\nC1 a 0 1u IC=5\nR1 a 0 1k\n.tran 10u 1m UIC\n.end\n", encoding="utf-8")
    assert main(["netlist", str(tmp_path / "rc.cir"), str(tmp_path / "rc.json")]) == 0 and "--given-start" in capsys.readouterr().err
    (tmp_path / "cold.cir").write_text("plain\nV1 1 0 1\nR1 1 0 1k\n.op\n.end\n", encoding="utf-8")
    assert main(["netlist", str(tmp_path / "cold.cir"), str(tmp_path / "cold.json")]) == 0 and capsys.readouterr().err == ""


def test_a_netlist_gives_every_part_and_node_a_name_of_its_own():
    """R1, r1 and 1 are the same name for SPICE, and a node called gnd would be ground."""
    parts = [("V", "voltage_source", {"dc": 0.6}), *((n, "resistor", {"resistance": v}) for n, v in (("R1", 1e3), ("r1", 2e3), ("1", 3e3), ("R1_2", 4e3))), ("D", "diode", {}), ("d", "diode", {}), ("F", "cccs", {"gain": 2}), ("F_sense", "voltage_source", {"dc": 0}), ("g", "ground", {})]
    nodes = ["V.p R1.p r1.p 1.p R1_2.p D.p d.p", "R1.n r1.n 1.n R1_2.n D.n d.n F_sense.p", "F_sense.n F.cp", "F.cn F.p F.n V.n g.t"]
    m = circuit(parts, nodes, "V.i")
    m["systems"][0]["nodes"][1]["id"], m["systems"][0]["nodes"][2]["id"] = "GND", "gnd"
    text, notes = write(m)
    first = [line.split()[0].lower() for line in text.splitlines()[2:] if line[0] not in "*.+"]
    assert len(first) == len(set(first)) == 10 and any("R1_2_2" in n or "R1_3" in n for _, n in notes)
    back = read(text).model
    back["record"] = [{"element": "V", "port": "i"}]
    now, then = (studies.operating_point(x)["values"]["points"][0]["value"] for x in (back, m))
    assert now == pytest.approx(then, rel=1e-6) and abs(then) > 1e-3


@pytest.mark.parametrize("initial", [{"initial_1": 0.02, "initial_2": -0.01}, {"initial_2": -0.01}, {}])
def test_the_first_currents_of_coupled_coils_go_there_and_back(initial):
    """The energy in the coils at the start: L1 i1^2 / 2 + L2 i2^2 / 2 + M i1 i2. Without the currents nothing would discharge."""
    fields = {"inductance_1": 1e-3, "inductance_2": 4e-3, "coupling": 0.5, **initial}
    m = circuit([("K1", "coupled_inductors", fields), ("R1", "resistor", {"resistance": 1}), ("R2", "resistor", {"resistance": 1}), ("g", "ground", {})],
                ["K1.p1 R1.p", "K1.p2 R2.p", "K1.n1 K1.n2 R1.n R2.n g.t"], "R1.i R2.i", stop_s=1e-3, max_step_s=1e-5)
    text, notes = write(m)
    back = next(e for e in read(text).model["systems"][0]["elements"] if e["type"] == "coupled_inductors")
    assert notes == [] and back["parameters"] == fields


NEEDED = {"resistor": {"resistance": 10.0}, "capacitor": {"capacitance": 1e-6}, "inductor": {"inductance": 1e-3}, "coupled_inductors": {"inductance_1": 1e-3, "inductance_2": 4e-3}, "diode": {}, "bjt": {}, "mosfet": {}}
SHAPED = {"sine": {"amplitude": 2.0, "frequency": 1e3}, "pulse": {"high": 5.0, "rise": 1e-5, "fall": 1e-5, "width": 1e-4, "period": 1e-3}, "table": {"points": [[0.0, 0.0], [1e-3, 1.0]]}, "constant": {"dc": 1.0}}
FIELDS = [(kind, field) for kind in NEEDED for field in REGISTRY[kind].P if field not in NEEDED[kind]]


def exported(kind, fields):
    """(fields that come back, notes) of one part with a wire from every terminal to a resistor."""
    ports = list(REGISTRY[kind].terminals)
    parts = [("X1", kind, fields), ("g", "ground", {}), *((f"R{k}", "resistor", {"resistance": 1.0}) for k in range(len(ports)))]
    text, notes = write(circuit(parts, [*(f"X1.{p} R{k}.p" for k, p in enumerate(ports)), " ".join(["g.t", *(f"R{k}.n" for k in range(len(ports)))])], stop_s=1e-3, max_step_s=1e-6))
    back = next(e for e in read(text).model["systems"][0]["elements"] if e["type"] == kind and not e["id"].lower().startswith(("r0", "r1", "r2", "r3")))
    return {k: s.default for k, s in REGISTRY[kind].P.items()} | back["parameters"], notes


@pytest.mark.parametrize("kind, field", FIELDS)
def test_no_field_of_a_part_is_lost_without_a_note(kind, field):
    spec = REGISTRY[kind].P[field]
    if spec.kind == "choice":
        value = next(c for c in spec.choices if c != spec.default)
    else:
        value = 0.25 if not isinstance(spec.default, float) or not math.isfinite(spec.default) or spec.default == 0 else spec.default * 0.75
    back, notes = exported(kind, NEEDED[kind] | {field: value})
    same = back[field] == value if isinstance(value, str) else back[field] == pytest.approx(value, rel=1e-12)
    assert same or any(field in text for _, text in notes), f"{kind}.{field} = {value} came back as {back[field]}, notes: {notes}"


@pytest.mark.parametrize("kind", ["voltage_source", "current_source"])
@pytest.mark.parametrize("shape, field, value", [*((s, f, v) for s, more in SHAPED.items() for f, v in more.items()), ("sine", "dc", 1.0), ("sine", "phase", 0.5), ("sine", "delay", 1e-4), ("sine", "damping", 10.0),
                                                 ("pulse", "low", -1.0), ("pulse", "delay", 1e-4), ("pulse", "rise", 0.0), ("pulse", "fall", 0.0), ("pulse", "width", 0.0), ("pulse", "period", math.inf), ("constant", "ac", 2.0), ("constant", "ac_phase", 0.5)])
def test_no_field_of_a_source_is_lost_without_a_note(kind, shape, field, value):
    extra = {"ac": 1.0} if field == "ac_phase" else {}
    given = {"shape": shape, **SHAPED[shape], **extra, field: value}
    if value == math.inf:
        del given[field]
    back, notes = exported(kind, given)
    same = back[field] == value if isinstance(value, list) or value == math.inf else back[field] == pytest.approx(value, rel=1e-12)
    assert back["shape"] == shape and (same or any(field in text for _, text in notes)), f"{field} = {value} came back as {back[field]}, notes: {notes}"


def rest_of(netlist):
    """{label: value} at rest of an imported netlist; the model must pass the check of its form."""
    r = studies.operating_point(netlist.model)
    assert r["status"] == "complete", r["diagnostics"]
    return {p["label"]: p["value"] for p in r["values"]["points"]}


def test_names_that_differ_only_in_signs_stay_different():
    n = read("t\nV1 a+ 0 1\nR1 a+ a/ 1000\nR2 a/ 0 1000\nR+1 a_ a+ 1k\nR/1 a_ 0 3k\n")
    found = rest_of(n)
    assert found["v(a_)"] == pytest.approx(0.75) and sorted(found.values())[-3:] == pytest.approx([0.5, 0.75, 1.0])          # a name that needs no change keeps it
    assert len({e["id"].lower() for e in n.model["systems"][0]["elements"]}) == 6 and sum("is called" in t for _, t in n.notes) == 3


def test_the_source_of_a_sweep_is_found_in_any_writing():
    n = read("t\nVin+ 1 0 1\nVin- 2 0 1\nR1 1 2 1\nR2 2 0 1\n.dc VIN- 0 1 1\n")
    target = n.studies[0]["target"]
    assert target.rpartition(".")[0] == next(e["id"] for e in n.model["systems"][0]["elements"] if e["id"].startswith("Vin") and any(t["element"] == e["id"] for k in n.model["systems"][0]["nodes"] if k["id"] == "2" for t in k["terminals"]))
    assert studies.dc_sweep(n.model, target, n.studies[0]["values"])["status"] == "complete"
    with pytest.raises(CircuitError, match="no source VX"):
        read("t\nV1 1 0 1\nR1 1 0 1\n.dc VX 0 1 1\n")


def test_a_node_of_the_user_is_not_joined_with_an_inner_one():
    """The reading of a current needs a node of its own inside. A node with the name it used to have is another one."""
    found = rest_of(read("t\nV1 1 0 1\nR1 1 0 1\nF1 0 2 V1 1\nR2 2 0 1\nV9 v1-f1 0 7\nR9 v1-f1 0 1\n"))
    assert found["v(1)"] == pytest.approx(1) and found["v(v1-f1)"] == pytest.approx(7) and abs(found["v(2)"]) == pytest.approx(1)


def test_subcircuits_and_their_ports_keep_their_names_apart():
    n = read("t\nV1 1 0 1\nX1 1 2 half+\nX2 1 3 half/\nR1 2 0 1meg\nR2 3 0 1meg\n.subckt half+ a+ a/\nR1 a+ a/ 1meg\n.ends\n.subckt half/ a+ a/\nR1 a+ a/ 3meg\n.ends\n")
    found = rest_of(n)
    assert found["v(2)"] == pytest.approx(0.5) and found["v(3)"] == pytest.approx(0.25)


@pytest.mark.parametrize("cards, part", [
    (".subckt main 1\nR1 1 0 1\n.ends", "main"), (".subckt a 1\nR1 1 0 1\n.ends\n.subckt A 1\nR1 1 0 2\n.ends", "exists twice"), (".subckt a 1 1\nR1 1 0 1\n.ends", "twice"), (".subckt a 0 1\nR1 1 0 1\n.ends", "ground")])
def test_names_that_cannot_be_kept_apart_are_refused(cards, part):
    with pytest.raises(CircuitError) as e:
        read("t\nV1 1 0 1\n" + cards + "\n")
    assert part in e.value.message


def test_a_part_called_ground_is_not_the_ground():
    assert rest_of(read("t\nV1 1 0 1\nground 2 0 1 0 1\nR1 2 0 1\n"))["v(2)"] == pytest.approx(-1)


@pytest.mark.parametrize("first, second", [("a+", "b"), ("b", "a+"), ("a+", "a/"), ("z", "a")])
def test_the_nodes_of_a_subcircuit_are_joined_in_the_order_of_its_line(first, second):
    """A diode inside: 1 V the right way round drives about 0.7 V across it, the wrong way round leaves the resistor without current."""
    found = rest_of(read(f"t\nV1 1 0 1\nX1 1 2 pair\nR1 2 0 1k\n.subckt pair {first} {second}\nD1 {first} {second} DX\n.ends\n.model DX D (IS=1e-14)\n"))
    assert 0.3 < found["v(2)"] < 0.5


def test_parameters_of_a_subcircuit_stay_inside():
    """A name that the subcircuit gives a value of its own means that value there and the outer one outside; other names come from outside."""
    found = rest_of(read("t\n.param r=1k s=3k\nV1 1 0 1\nR1 1 2 r\nR2 2 0 {r}\nX1 1 3 half\nR3 3 0 {s}\n.subckt half a b\n.param r=2k\nR1 a b {s-r}\n.model D1 D (IS={r*1e-17})\n.ends\nR4 1 0 r\n"))
    assert found["v(2)"] == pytest.approx(0.5) and found["v(3)"] == pytest.approx(0.75)
    n = read("t\n.param r=1k\nV1 1 0 1\nX1 1 0 half\n.subckt half a b\n.param r=2k\nR1 a b r\n.ends\nR4 1 0 r\n.param q={r}\nR5 1 0 q\n")
    value = {(s["id"], e["id"]): e["parameters"].get("resistance") for s in n.model["systems"] for e in s["elements"]}
    assert value["half", "R1"] == 2000 and value["main", "R4"] == value["main", "R5"] == 1000


def test_a_node_may_have_the_name_of_an_inner_one_or_of_an_open_end():
    found = rest_of(read("t\nV1 d1.a 0 1\nd1 d1.a 2 DX\nR1 2 0 1k\n.model DX D (RS=100)\n"))
    other = rest_of(read("t\nV1 x 0 1\nd1 x 2 DX\nR1 2 0 1k\n.model DX D (RS=100)\n"))
    assert found["v(d1.a)"] == pytest.approx(1) and found["v(2)"] == pytest.approx(other["v(2)"], rel=1e-9)
    # An open end is a node of its own, also when somebody uses the name that it gets.
    m = circuit([("V", "voltage_source", {"dc": 5}), ("R1", "resistor", {"resistance": 1e3}), ("R2", "resistor", {"resistance": 1e3}), ("g", "ground", {})], ["V.p R1.p", "V.n g.t R2.n"])
    m["systems"][0]["nodes"].append({"id": "R1.n", "kind": "electrical", "terminals": [{"element": "R2", "port": "p"}]})
    r = studies.operating_point(m)
    values = {p["label"]: p["value"] for p in r["values"]["points"]}
    assert values["v(R1.n)"] == pytest.approx(0, abs=1e-12) and sorted(values.values())[-2:] == pytest.approx([5, 5])


def test_a_netlist_that_is_too_long_is_refused_and_not_cut():
    with pytest.raises(CircuitError) as e:
        read("t\nV1 1 0 1\nR1 1 0 1\n" + "*\n" * 200_000 + "R2 1 0 1\n")
    assert "200004 lines" in e.value.message and e.value.message.startswith("Line 200001")


@pytest.mark.parametrize("card, lost", [
    ("E1 2 0 1 0 2 9", "9"), ("G1 2 0 1 0 2 9", "9"), ("F1 2 0 V1 2 9", "9"), ("H1 2 0 V1 2 9", "9"), ("X1 1 2 half q=3", "Q=3"), ("L1 2 0 1\nL2 2 0 1\nK1 L1 L2 0.5 9", "9"),
    ("V2 2 0 PULSE(0 1 0 1u 1u 1u 1m 5)", "until the end"), ("V2 2 0 SIN(0 1 1k 0 0 90 7)", "SIN"), ("R9 2 0 1 9", "9"), ("M1 1 2 0 0 MX W=1 L=1 AD=3", "AD=3")])
def test_what_stands_behind_the_values_of_a_card_is_never_dropped_silently(card, lost):
    n = read(f"t\nV1 1 0 1\nR1 1 2 1\n{card}\n.model MX NMOS (KP=1m)\n.subckt half a b\nR1 a b 1\n.ends\n")
    assert any(lost in text for _, text in n.notes), n.notes
