"""The same netlists in ngspice and here (WP-6.24). The answers of ngspice are stored; data/make_ngspice_reference.py made them."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_circuit.circuit import studies
from qe_circuit.circuit.netlist import read

REFERENCE = json.loads((Path(__file__).parent / "data/ngspice-reference.json").read_text(encoding="utf-8"))


def model(case, extra=""):
    found = read("reference\n" + case["netlist"] + extra + ".end\n")
    assert found.notes == []
    return found.model


@pytest.mark.parametrize("name", REFERENCE["rest"])
def test_rest(name):
    case = REFERENCE["rest"][name]
    r = studies.operating_point(model(case), temperature=case["temperature"])
    assert r["status"] == "complete", r["diagnostics"]
    v = {p["label"]: p["value"] for p in r["values"]["points"]}
    assert {n: v[f"v({n})"] for n in case["v"]} == pytest.approx(case["v"], rel=2e-5, abs=2e-5)


@pytest.mark.parametrize("name", REFERENCE["ac"])
def test_frequency(name):
    case = REFERENCE["ac"][name]
    r = studies.ac(model(case), case["frequency"])
    c = next(c for c in r["values"]["curves"] if c["label"] == f"v({case['node']})")
    ours, theirs = (np.array(x["real"]) + 1j * np.array(x["imaginary"]) for x in (c, case))
    assert np.abs(ours - theirs).max() < 1e-3 * np.abs(theirs).max()


def test_noise():
    case = REFERENCE["noise"]
    r = studies.noise(model(case), case["node"], case["source"], case["frequency"])
    assert r["values"]["curves"][0]["values"] == pytest.approx(case["density"], rel=2e-3)


@pytest.mark.parametrize("name", REFERENCE["time"])
def test_time(name):
    case = REFERENCE["time"][name]
    b = studies.Bench(model(case, f".tran {case['step']} {case['stop']} 0 {case['stop'] / 200}\n"))
    solver = {**b.ir["solver"], "relative_tolerance": 1e-6}
    t, y = studies.run_rows(b, solver)
    k = [p.label for p in b.probes].index(f"v({case['node']})")
    ours, theirs = np.interp(case["t"], t, y[:, k]), np.array(case["v"])
    assert np.abs(ours - theirs).max() < 0.005 * np.ptp(theirs) and math.isfinite(ours.sum())
