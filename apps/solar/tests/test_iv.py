import pytest

from apps.solar.engine import simulate
from apps.solar.iv import IV, interpolate
from apps.solar.tests.test_design import Study, demo


def test_iv_analytic_maximum_and_interpolation():
    model = IV(
        source="Fictional triangle",
        voltages_v=[0, 80],
        curves=[[100, 20, 10, 0], [100, 30, 8, 0], [200, 20, 20, 0], [200, 30, 16, 0]],
    )
    p, v, i = interpolate(model, [150, 0], [25, 100])
    assert p == pytest.approx([270, 0])
    assert v == pytest.approx([40, 0])
    assert i == pytest.approx([6.75, 0])
    with pytest.raises(ValueError, match="outside"):
        interpolate(model, [50], [25])
    with pytest.raises(ValueError, match="complete"):
        IV.model_validate(model.model_dump() | {"curves": model.curves[:-1]})


def test_iv_study_with_independent_trackers():
    d = demo()
    # Fixed broad teaching grid; no extrapolation used.
    d["iv"] = {
        "source": "Fictional exercise",
        "voltages_v": [0, 40, 50],
        "curves": [
            [1, 0, 8, 8, 0],
            [1, 90, 8, 8, 0],
            [1500, 0, 8, 8, 0],
            [1500, 90, 8, 8, 0],
        ],
    }
    study = Study.model_validate(d)
    r = simulate(study)
    for row in r["intervals"]:
        assert row["strings"]["S1"]["operating_vmp_v"] == pytest.approx(40)
        assert row["strings"]["S1"]["dc_w"] == pytest.approx(3200)
