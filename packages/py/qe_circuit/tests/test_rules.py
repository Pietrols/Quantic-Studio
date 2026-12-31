"""Rules for a drawing, and its bill of materials: for each rule a drawing that breaks it and one that does not (WP-6.25)."""
import csv
import io

import pytest
from qe_circuit.project import bill_of_materials, check_circuit, refusals
from qe_circuit.rules import bill_csv, engineering


def circuit(elements, nets, kind="electrical", lines=()):
    """elements: {id: (type, fields)}; nets: ["R1.p V1.p", ...]"""
    return {"schema_version": "1.0.0", "model_id": "m", "name": "m", "root_system": "main", "solver": {"method": "trapezoidal", "stop_s": 1e-3}, "systems": [{
        "id": "main", "elements": [{"id": k, "type": t, "parameters": dict(p)} for k, (t, p) in elements.items()],
        "lines": [{"id": f"l{k}", "from": dict(zip(("element", "port"), a.split("."), strict=True)), "to": [dict(zip(("element", "port"), b.split("."), strict=True))]} for k, (a, b) in enumerate(lines)],
        "nodes": [{"id": f"n{k}", "kind": kind if isinstance(net, str) else net[0], "terminals": [dict(zip(("element", "port"), e.split("."), strict=True)) for e in (net if isinstance(net, str) else net[1]).split()]} for k, net in enumerate(nets)]}]}


SOURCE, LOAD, GROUND = ("voltage_source", {"dc": 5}), ("resistor", {"resistance": 1e3}), ("ground", {})
GOOD = circuit({"V1": SOURCE, "R1": LOAD, "G": GROUND}, ["V1.p R1.p", "V1.n R1.n G.t"])


def codes(model):
    return [(d.code, d.severity, d.element_ref["element_id"], d.element_ref["field"]) for d in check_circuit(model)[1]]


def test_a_sound_circuit_has_nothing_to_say():
    assert codes(GOOD) == [] and refusals(GOOD) == []


def test_open_ends_are_warnings_and_stop_no_run():
    m = circuit({"V1": SOURCE, "R1": LOAD, "R2": LOAD, "G": GROUND, "G2": GROUND}, ["V1.p R1.p R2.p", "V1.n R1.n G.t"])
    assert sorted(codes(m)) == [("OPEN_TERMINAL", "warning", "main/G2", "t"), ("OPEN_TERMINAL", "warning", "main/R2", "n")] and refusals(m) == []


def test_both_ends_on_one_net():
    m = circuit({"V1": SOURCE, "R1": LOAD, "R2": LOAD, "G": GROUND}, ["V1.p R1.p R2.p R2.n", "V1.n R1.n G.t"])
    assert codes(m) == [("BOTH_ENDS_JOINED", "warning", "main/R2", "p")]


@pytest.mark.parametrize("model, code", [
    (circuit({"V1": SOURCE, "R1": LOAD}, ["V1.p R1.p", "V1.n R1.n"]), "NO_GROUND"),
    (circuit({"V1": SOURCE, "V2": SOURCE, "G": GROUND}, ["V1.p V2.p", "V1.n V2.n G.t"]), "VOLTAGE_LOOP"),
    (circuit({"V1": SOURCE, "C1": ("capacitor", {"capacitance": 1e-6}), "C2": ("capacitor", {"capacitance": 1e-6}), "G": GROUND}, ["V1.p C1.p", "C1.n C2.p", "V1.n C2.n G.t"]), "FLOATING")])
def test_what_has_no_answer_is_refused_before_the_run(model, code):
    assert [d.code for d in refusals(model)] == [code]


def test_a_switched_circuit_begins_from_its_values_so_a_net_behind_a_switch_is_no_fault():
    m = circuit({"V1": SOURCE, "S1": ("ideal_switch", {}), "C1": ("capacitor", {"capacitance": 1e-6}), "G": GROUND, "gate": ("step", {})}, ["V1.p S1.p", "S1.n C1.p", "V1.n C1.n G.t"], lines=[("gate.out", "S1.gate")])
    assert codes(m) == []


def test_outputs_against_each_other_and_inputs_without_a_level():
    parts = {"a": ("logic_constant", {}), "b": ("not_gate", {}), "c": ("not_gate", {}), "look": ("logic_probe", {})}
    m = circuit(parts, ["a.out b.in1 c.in1", "b.out c.out look.in"], "digital")
    assert codes(m) == [("OUTPUTS_JOINED", "warning", "main/c", "out")]
    open_drain = circuit(parts | {"b": ("not_gate", {"output": "open_drain"}), "c": ("not_gate", {"output": "open_drain"}), "up": ("pull_up", {})}, ["a.out b.in1 c.in1", "b.out c.out look.in up.out"], "digital")
    assert codes(open_drain) == []
    alone = circuit(parts, ["a.out b.in1", "b.out look.in"], "digital")
    assert codes(alone) == [("OPEN_INPUT", "warning", "main/c", "in1")]
    # Set and reset of a flip-flop have a level when nobody uses them; the free output is normal.
    flip = circuit({"clk": ("logic_clock", {"frequency": 1000}), "d": ("logic_constant", {}), "F": ("d_flip_flop", {}), "look": ("logic_probe", {})}, ["clk.out F.clk", "d.out F.d", "F.q look.in"], "digital")
    assert codes(flip) == []


def test_equal_parts_are_one_line_in_the_order_of_their_numbers():
    parts = {"V1": SOURCE, "R10": LOAD, "R2": LOAD, "R1": ("resistor", {"resistance": 4700, "tolerance": 0.01}), "R3": ("resistor", {"resistance": 1e3, "tolerance": 0.01}), "C1": ("capacitor", {"capacitance": 2.2e-9, "initial": 1}), "G": GROUND, "A": ("ammeter", {})}
    m = circuit(parts, ["V1.p R10.p R2.p R1.p R3.p C1.p", "V1.n R10.n R2.n R1.n R3.n C1.n A.p", "A.n G.t"])
    rows = [(r["quantity"], r["names"], r["value"], r["tolerance"]) for r in bill_of_materials(m)]
    assert rows == [(1, ["C1"], "2.2 nF", 0), (1, ["R1"], "4.7 k\u03a9", 0.01), (2, ["R2", "R10"], "1 k\u03a9", 0), (1, ["R3"], "1 k\u03a9", 0.01), (1, ["V1"], "5 V", 0)]
    table = list(csv.reader(io.StringIO(bill_csv(bill_of_materials(m)))))
    assert table[3] == ["2", "R2 R10", "Resistor", "1 k\u03a9", "", "", ""] and table[2][4] == "1 %"


def test_a_name_is_text_in_a_spreadsheet_and_a_program_is_not_printed():
    m = circuit({"V1": SOURCE, "Q1": ("bjt", {}), "G": GROUND}, ["V1.p Q1.c Q1.b", "V1.n Q1.e G.t"])
    m["systems"][0]["elements"][1]["name"] = "=HYPERLINK(1)"
    assert "'=HYPERLINK(1)" in bill_csv(bill_of_materials(m))
    m = circuit({"T": ("serial_terminal", {"text": "x" * 500}), "p": ("logic_probe", {})}, ["T.tx p.in T.rx"], "digital")
    assert "500 characters, in the model" in bill_csv(bill_of_materials(m))


@pytest.mark.parametrize("value, unit, text", [(4700, "ohm", "4.7 k\u03a9"), (1e-7, "farad", "100 nF"), (0.1, "ohm", "100 m\u03a9"), (1e6, "ohm", "1 M\u03a9"), (999.99999, "ohm", "1 k\u03a9"), (0, "volt", "0 V"), (-0.0033, "volt", "-3.3 mV"),
                                               (1e-20, "farad", "1e-20 F"), (12, "N*m", "12 N*m"), (2.5e-3, "N*m", "0.0025 N*m"), (1e12, "hertz", "1000 GHz")])
def test_values_are_written_with_the_prefix_of_their_size(value, unit, text):
    assert engineering(value, unit) == text
