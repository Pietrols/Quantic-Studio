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
