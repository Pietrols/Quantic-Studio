import json
from pathlib import Path

import numpy as np
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options


def test_gauss_seidel_matches_newton_on_authored_radial_case():
    network = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    snap = prepare(network).value
    options = Options(1e-8, 500)
    nr = solve_nr(snap,options)
    gs = solve_gs(snap,options,1.2)
    assert nr.valid and gs.valid
    np.testing.assert_allclose(gs.voltage,nr.voltage,rtol=0,atol=1e-8)
    assert gs.trace[-1]["max_mismatch_pu"]*snap.base_mva<=options.tolerance_mva


def test_exhausted_budget_is_not_a_valid_result():
    network = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    result = solve_gs(prepare(network).value,Options(1e-12,1),1.0)
    assert result.status == "not_converged"
    assert not result.valid and result.voltage is None


def test_series_capacitor_defeats_gauss_seidel_cleanly():
    """A capacitor compensating 80 % of the next line: Newton solves it, Gauss-Seidel must say it cannot."""
    network = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    network["lines"][0].update(r_ohm_per_km=0.02, x_ohm_per_km=-0.16)
    snapshot = prepare(network).value
    assert solve_nr(snapshot, Options(1e-8, 30)).valid
    result = solve_gs(snapshot, Options(1e-8, 2000), 1.47)
    assert not result.valid and result.voltage is None
    assert result.status in {"not_converged", "numerical_failure"}
