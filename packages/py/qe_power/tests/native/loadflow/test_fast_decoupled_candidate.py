import json
from pathlib import Path

import numpy as np
import pytest
from qe_power.native.core import prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.options import Options


@pytest.mark.parametrize("variant",["XB","BX"])
def test_native_fd_matches_nr_on_authored_radial(variant):
    model=json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    snapshot=prepare(model).value
    options=Options(1e-8,200)
    nr=solve_nr(snapshot,options)
    fd=solve_fd(snapshot,options,variant,0.1,0.1)
    assert fd.valid,nr.trace
    np.testing.assert_allclose(fd.voltage,nr.voltage,atol=1e-8,rtol=0)
