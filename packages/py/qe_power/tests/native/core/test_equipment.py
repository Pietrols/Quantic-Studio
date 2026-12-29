"""Hand calculations and refusals for equipment data (WP-3.1)."""
import cmath
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_power.native.core import build_ybus, prepare
from qe_power.native.core.equipment import nameplate_impedance, star_legs


def base():
    model = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    model["lines"], model["scenarios"] = [], []
    model["terminals"][0]["nominal_kv"] = 33
    return model


def unit(**fields):
    return {"id": "t", "name": "t", "hv": {"terminal": "t1"}, "lv": {"terminal": "t2"}, "model": "direct", "sn_mva": 10,
            "vn_hv_kv": 33, "vn_lv_kv": 11, "r_pu": 0.01, "x_pu": 0.08} | fields


def test_nameplate_impedance_by_hand():
    """uk 5 %, Pcu 30 kW on 1 MVA: r = 0.03, z = 0.05, so x = 0.04 (a 3-4-5 triangle)."""
    z = nameplate_impedance({"sn_mva": 1, "uk_percent": 5, "pcu_kw": 30})
    assert z.real == pytest.approx(0.03, abs=1e-15) and z.imag == pytest.approx(0.04, abs=1e-15)


@pytest.mark.parametrize("side,position", [("hv", 2), ("hv", -2), ("lv", 2), ("lv", -2)])
def test_tapped_phase_shifting_stamp_by_hand(side, position):
    """Ideal transformer equations written out: impedance constant on the untapped winding."""
    model = base()
    model["transformers_2w"] = [unit(tap_side=side, tap_neutral=0, tap_step_percent=2.5, tap_position=position, vector_group="Dyn1")]
    y = build_ybus(prepare(model).value).toarray()[:2, :2]
    f = 1 + 0.025 * position
    z = complex(0.01, 0.08) * 100 / 10
    turn = cmath.exp(1j * math.pi / 6)
    if side == "hv":  # impedance on the LV side of ratio f:1
        expected = np.array([[1 / f**2, -1 / (f * turn.conjugate())], [-1 / (f * turn), 1]]) / z
    else:  # impedance on the HV side of ratio 1:f
        expected = np.array([[1, -1 / (f * turn.conjugate())], [-1 / (f * turn), 1 / f**2]]) / z
    np.testing.assert_allclose(y, expected, atol=1e-12, rtol=0)


def test_star_legs_restore_the_pair_impedances():
    pairs = complex(0.01, 0.12), complex(0.02, 0.2), complex(0.015, 0.06)
    h, low, t = star_legs(pairs)
    np.testing.assert_allclose([h + low, h + t, low + t], pairs, atol=1e-15)


def test_series_reactor_and_motor():
    model = base()
    model["terminals"][0]["nominal_kv"] = 11
    model["series_reactors"] = [{"id": "x", "name": "x", "from": {"terminal": "t1"}, "to": {"terminal": "t2"}, "r_ohm": 0, "x_ohm": 0.121}]
    model["asynchronous_machines"] = [{"id": "m", "name": "m", "bus": {"terminal": "t2"}, "p_mw": 2, "q_mvar": 1}]
    snapshot = prepare(model).value
    # 0.121 ohm on 11^2/100 = 1.21 ohm is 0.1 pu.
    assert build_ybus(snapshot)[0, 1] == pytest.approx(1 / 0.1j * -1)
    assert (snapshot.p[1], snapshot.q[1]) == (-0.02, -0.01)


@pytest.mark.parametrize("change,text", [
    ({"uk_percent": 8, "pcu_kw": 60}, "either r_pu and x_pu, or uk_percent and pcu_kw"),
    ({"tap_position": 1}, "tap_step_percent"),
    ({"tap_step_percent": 1, "tap_side": "hv", "tap_neutral": 0, "tap_max": 2, "tap_position": 3}, "outside"),
    ({"vector_group": "Dyn5", "phase_shift_degree": 30}, "disagrees"),
    ({"vector_group": "Dyn13"}, "clock"),
    ({"r_pu": 0, "x_pu": 0}, "Zero series impedance"),
])
def test_bad_transformer_data_is_named(change, text):
    model = base()
    model["transformers_2w"] = [unit(**change)]
    outcome = prepare(model)
    assert not outcome.ok
    assert outcome.diagnostics[0].element_ref["element_id"] == "t" and text in outcome.diagnostics[0].message


def test_resistance_above_the_test_impedance_is_refused():
    with pytest.raises(ValueError, match="pcu_kw"):
        nameplate_impedance({"sn_mva": 1, "uk_percent": 1, "pcu_kw": 20})
