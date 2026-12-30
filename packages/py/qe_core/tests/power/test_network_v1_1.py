"""Network 1.1.0 (CC-12): optional data for unbalanced faults; 1.0.0 stays exactly what it was."""
import copy
import json
import subprocess
from pathlib import Path

import pytest
from qe_core.power import validate_network_v1, windings
from qe_core.studies.shortcircuit import validate_shortcircuit_command
from qe_core.validation import contract_root


def old():
    return json.loads((Path(__file__).parent / "radial.json").read_text())


def new():
    return json.loads(Path("examples/power_v1/network.json").read_text())


def codes(doc):
    return {(d.code, d.element_ref["element_id"]) for d in validate_network_v1(doc)}


def test_archived_schema_is_the_released_one():
    released = subprocess.run(["git", "show", "7473bf8:contracts/power/network-v1.schema.json"], capture_output=True, check=True).stdout
    assert (contract_root() / "v1.0/power/network-v1.schema.json").read_bytes() == released


def test_old_network_is_valid_in_both_versions_but_new_fields_need_the_new_version():
    doc = old()
    assert validate_network_v1(doc) == []
    assert validate_network_v1(doc | {"schema_version": "1.1.0"}) == []
    doc["lines"][0]["x0_ohm_per_km"] = 1.2
    assert codes(doc) == {("SCHEMA_INVALID", "l1")}
    assert validate_network_v1(doc | {"schema_version": "1.1.0"}) == []
    assert validate_network_v1(doc | {"schema_version": "9.0.0"})


@pytest.mark.parametrize("change,code,ident", [
    (lambda d: d["transformers_2w"][0].update(neutral_lv={"earthing": "solid"}), "NEUTRAL_CONTRADICTION", "T1"),
    (lambda d: d["types"]["transformer_2w"][0].pop("vector_group"), "VECTOR_GROUP", "T1"),
    (lambda d: d["types"]["transformer_2w"][0].update(vector_group="star-delta"), "VECTOR_GROUP", "T1"),
    (lambda d: d["earthing_transformers"][0]["neutral"].update(r_ohm=0), "NEUTRAL_IMPEDANCE", "NEC-A"),
    (lambda d: d["earthing_transformers"][0].update(bus={"terminal": "nowhere"}), "UNKNOWN_TERMINAL", "NEC-A"),
    (lambda d: d["earthing_transformers"][0].update(neutral={"earthing": "solid", "r_ohm": 5}), "SCHEMA_INVALID", "NEC-A"),
    (lambda d: d["earthing_transformers"][0].update(neutral={"earthing": "impedance"}), "SCHEMA_INVALID", "NEC-A"),
    (lambda d: d["types"]["transformer_2w"][0].update(ur0_percent=12), "TRANSFORMER_DATA", "tx-20"),
])
def test_contradictions_are_named(change, code, ident):
    doc = new()
    assert validate_network_v1(doc) == []
    change(doc)
    assert (code, ident) in codes(doc)


def test_windings():
    assert windings("Dyn11") == ["D", "YN"]
    assert windings("YNyn0d5") == ["YN", "YN", "D"]
    assert windings("Dzn0") == ["D", "ZN"]
    for bad in ("dyn11", "Dyn", "Dyn11x"):
        with pytest.raises(ValueError):
            windings(bad)


def test_command_names_unknown_terminals_and_refuses_iec():
    command = json.loads(Path("examples/power_v1/shortcircuit.json").read_text())
    assert validate_shortcircuit_command(command, new()) == []
    wrong = copy.deepcopy(command) | {"terminal_ids": ["mill", "nowhere"]}
    assert [d.message for d in validate_shortcircuit_command(wrong, new())] == ["Unknown terminal nowhere"]
    assert validate_shortcircuit_command(command | {"method": "iec60909"})
