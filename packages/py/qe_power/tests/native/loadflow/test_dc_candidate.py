"""Hand-derived radial flow and island failure cases."""
import json
from pathlib import Path

import pytest
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_dc


def model():
    return json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())


def test_radial_dc_flow_from_kcl():
    snap = prepare(model()).value
    result = solve_dc(snap)
    assert result.status == "solved"
    assert result.flows_mw["l1"] == pytest.approx(1.0)
    assert result.flows_mw["l2"] == pytest.approx(1.0)
    # Base impedance is 11^2 / 100 ohm. Angle change = Ppu * Xpu.
    step = (1/100) * .2/(11**2/100)
    assert result.angles_rad["t2"] == pytest.approx(-step)
    assert result.angles_rad["t3"] == pytest.approx(-2*step)


def test_island_no_reference_does_not_invent_angle():
    net = model()
    net["lines"][1]["out_of_service"] = True
    result = solve_dc(prepare(net).value)
    assert result.status == "partial"
    assert result.angles_rad["t3"] is None
    assert result.diagnostics
