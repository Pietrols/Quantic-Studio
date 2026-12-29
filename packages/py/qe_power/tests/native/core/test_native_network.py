import json
from pathlib import Path

import numpy as np
from qe_power.native.core import build_ybus, prepare


def radial():
    return json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())


def test_stamp_from_direct_analytical_impedance():
    model = radial()
    outcome = prepare(model)
    assert outcome.ok
    ybus = build_ybus(outcome.value).toarray()
    y = (11 ** 2 / 100) / complex(.1, .2)
    np.testing.assert_allclose(ybus, y * np.array([[1, -1, 0], [-1, 2, -1], [0, -1, 1]]), atol=1e-12, rtol=0)


def test_switch_merges_without_mutating_model():
    model = radial()
    model["switches"] = [{"id":"test", "name":"test", "from":{"terminal":"t1"}, "to":{"terminal":"t2"}, "kind":"coupler", "closed":True}]
    assert len(prepare(model).value.node_ids) == 2
    model["switches"][0]["closed"] = False
    assert len(prepare(model).value.node_ids) == 3
