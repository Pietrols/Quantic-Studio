import itertools
from datetime import UTC, datetime, timedelta

import pytest

from apps.solar.engine import simulate
from apps.solar.tests.test_design import Study, demo


def assumptions():
    return {
        "life": {
            "years": 2,
            "degradation": 0.1,
            "dispersion": 0.01,
            "seed": 1,
            "module_replacement_year": 0,
            "maintenance_hours": [],
        },
        "uncertainty": {
            "horizon": "annual",
            "source": "Equal-weight teaching scenarios",
            "joint_samples": [[x / 10, 0, 0, 0] for x in range(-5, 5)],
        },
        "tariff": {
            "currency": "ZMW",
            "import_rate": 1,
            "peak_rate": 2,
            "peak_hours": [10],
            "export_credit": 0.5,
            "monthly_per_kw": 3,
            "capital": 100,
            "annual_maintenance": 5,
            "discount_rate": 0.1,
            "replacement_cost": 15,
            "replacement_year": 2,
        },
    }


def test_partial_billing():
    data = demo() | assumptions()
    with pytest.raises(ValueError, match="annual"):
        simulate(Study.model_validate(data))
    data.pop("life")
    data.pop("uncertainty")
    result = simulate(Study.model_validate(data))
    bill = result["analyses"]["bill"]
    assert bill["before"] == 5 * 2 + 2 + 3 + 5 * 3
    assert bill["after"] == pytest.approx(result["totals_kwh"]["grid_import"] * 5 - 1)


def test_projection_and_quantiles():
    study = Study.model_validate(demo() | assumptions())
    start = datetime(2022, 12, 31, 22, tzinfo=UTC)
    times = [(start + timedelta(hours=i)).isoformat() for i in range(8761)]
    light = [200 if 8 <= i % 24 < 16 else 0 for i in range(8760)]
    study.resource.csv_text = (
        study.resource.csv_text.splitlines()[0]
        + "\n"
        + "\n".join(
            f"{a},{b},{g},0,{g},20,5,2,1"
            for (a, b), g in zip(itertools.pairwise(times), light, strict=True)
        )
    )
    r = simulate(study)
    a = r["analyses"]
    assert a == simulate(study)["analyses"]
    assert a["uncertainty"]["p90_kwh"] == pytest.approx(0.6 * r["annual_ac_kwh"])
    assert a["uncertainty"]["p50_kwh"] == r["annual_ac_kwh"]
    first, last = a["projection"]["years"]
    assert first["ac_kwh"] == pytest.approx(r["annual_ac_kwh"])
    assert first["ac_kwh"] > last["ac_kwh"]
    assert first["cash"] == pytest.approx(a["bill"]["savings"] - 5)
    assert last["npv"] == pytest.approx(
        -100 + first["cash"] / 1.1 + last["cash"] / 1.21
    )
