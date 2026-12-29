import numpy as np
import pytest

from apps.solar.engine import simulate
from apps.solar.optics import Obstacle, bypass_power, obstructed
from apps.solar.tests.test_design import Study, demo


def settings():
    return {
        "corrected_weather": False,
        "horizon": [],
        "obstacles": [],
        "height_m": 2,
        "pitch_m": 5,
        "chord_m": 2,
        "regular_level_rows": True,
        "tracking": True,
        "axis_azimuth": 0,
        "stop_deg": 12,
        "backtrack": True,
        "bifaciality": 0.7,
        "shade_model": "series",
        "substrings": 3,
        "optimiser_efficiency": 0.96,
    }


def test_shadow_crossing_and_bypass():
    obj = Obstacle(east_m=2, south_m=0, width_m=1, depth_m=2, height_m=3)
    # Rise and run to the near edge are both 2 m.
    assert obstructed(
        0, 1, 1, np.array([90.0, 90.0, 270.0]), np.array([44.0, 46.0, 44.0]), [obj]
    ).tolist() == [True, False, False]
    groups = np.array([[1.0], [1.0], [0.2], [0.2]])
    assert bypass_power(groups)[0] == 0.5
    assert np.mean(
        [bypass_power(pair) for pair in np.split(groups, 2)]
    ) == pytest.approx(0.6)
    assert (
        np.mean([bypass_power(pair) for pair in np.split(groups[[0, 2, 1, 3]], 2)])
        == 0.5
    )


def test_tracking_and_rear():
    d = demo()
    d["optics"] = settings()
    r = simulate(Study.model_validate(d))
    assert max(
        abs(row["strings"]["S1"]["tracker_deg"]) for row in r["intervals"]
    ) == pytest.approx(12)
    assert r["intervals"][0]["strings"]["S1"]["rear_effective_wm2"] > 0
    d["optics"]["bifaciality"] = 0
    assert (
        simulate(Study.model_validate(d))["intervals"][0]["strings"]["S1"][
            "rear_effective_wm2"
        ]
        == 0
    )
    d["optics"]["regular_level_rows"] = False
    with pytest.raises(ValueError, match="Regular"):
        Study.model_validate(d)


def test_horizon():
    d = demo()
    d["optics"] = settings() | {
        "tracking": False,
        "bifaciality": 0,
        "horizon": [[0, 90], [180, 90]],
    }
    assert (
        simulate(Study.model_validate(d))["intervals"][0]["strings"]["S1"]["beam_wm2"]
        == 0
    )
    d["optics"]["corrected_weather"] = True
    with pytest.raises(ValueError, match="already"):
        Study.model_validate(d)
