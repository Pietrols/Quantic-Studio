"""WP-3.17: public DC cases solved from network v1 through prepare(), against pandapower."""
import numpy as np
import pytest
from qe_power.adapters.pandapower.public_cases import MATPOWER_CASES, load_reference
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_dc


@pytest.mark.parametrize("name", MATPOWER_CASES)
def test_public_dc_reference(name):
    reference = load_reference(name, dc=True)
    outcome = prepare(reference.model)
    assert outcome.ok, outcome.diagnostics
    result = solve_dc(outcome.value)
    assert result.status == "solved", result.diagnostics
    np.testing.assert_allclose(np.rad2deg(list(result.angles_rad.values())), reference.va_degree, atol=1e-10, rtol=0)
    assert result.flows_mw.keys() == reference.flows.keys()
    for identifier, expected in reference.flows.items():
        assert result.flows_mw[identifier] == pytest.approx(expected["from_mw"], abs=1e-10, rel=0), identifier
