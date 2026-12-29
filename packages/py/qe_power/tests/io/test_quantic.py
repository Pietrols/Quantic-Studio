"""Old and present Quantic network files through the same door as foreign ones (WP-3.6, WP-3.61)."""
import json
from pathlib import Path

import numpy as np
import pytest
from qe_core.power import validate_network_v1
from qe_power.io import import_network
from qe_power.native.loadflow.register import run_load_flow

EXAMPLES = Path(__file__).resolve().parents[5] / "examples"
OLD = sorted(p for p in EXAMPLES.rglob("*.json") if "out" not in p.parts and "buses" in json.loads(p.read_text()))
COMMAND = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
           "automatic_shunt_adjustment": False, "load_voltage_dependency": False, "distributed_slack": "none", "tolerance_mva": 1e-9}


@pytest.mark.parametrize("path", OLD, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_old_example_opens(path):
    outcome = import_network(path.name, path.read_text(), 60)
    assert outcome.value is not None and not validate_network_v1(outcome.value)
    assert outcome.value["grids"][0]["frequency_hz"] == 60 and any("no frequency; 60 Hz" in d.message for d in outcome.diagnostics)


def test_the_old_fourteen_bus_example_gives_the_same_voltages_as_before():
    """The reference is the old engine on the old file."""
    from qe_power.adapters.pandapower import solve

    folder = EXAMPLES / "fourteen_bus"
    before = solve(json.loads((folder / "network.json").read_text()), json.loads((folder / "loadflow-request.json").read_text())).value
    result, _ = run_load_flow(import_network("network.json", (folder / "network.json").read_text()).value, COMMAND)
    old, new = {b["bus_id"]: b["vm_pu"] for b in before["bus_results"]}, {t["terminal_id"]: t["vm_pu"] for t in result["terminals"]}
    assert old.keys() == new.keys() and np.allclose([new[k] for k in old], list(old.values()), atol=1e-6)


def test_a_present_network_comes_back_unchanged():
    text = (EXAMPLES / "power_v1" / "network.json").read_text()
    outcome = import_network("network.json", text)
    assert outcome.value == json.loads(text) and outcome.diagnostics == []


@pytest.mark.parametrize("text,words", [("{", "not a JSON file"), ("[1]", "one JSON object"), ('{"a": 1}', "neither a network"), ('{"buses": []}', "not a valid network"), ('{"terminals": []}', "not a valid network")])
def test_other_files_are_refused(text, words):
    outcome = import_network("x.json", text)
    assert outcome.value is None and words in outcome.diagnostics[0].message
