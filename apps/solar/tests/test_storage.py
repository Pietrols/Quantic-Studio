import pytest

from apps.solar.engine import simulate
from apps.solar.tests.test_design import Study, demo


def battery():
    return {
        "coupling": "AC",
        "strategy": "self_use",
        "capacity_kwh": 10,
        "initial_kwh": 1,
        "reserve_kwh": 0,
        "charge_kw": 2,
        "discharge_kw": 3,
        "charge_efficiency": 0.9,
        "discharge_efficiency": 0.8,
        "backup": True,
        "peak_kw": 1,
        "discharge_hours": [10],
    }


@pytest.mark.parametrize("coupling", ["AC", "DC"])
@pytest.mark.parametrize("strategy", ["self_use", "peak", "reserve", "schedule"])
def test_balance(coupling, strategy):
    settings = battery() | {"coupling": coupling, "strategy": strategy}
    r = simulate(Study.model_validate(demo() | {"battery": settings}))
    last = 1
    for row in r["intervals"]:
        p, s = row["kw"], row["storage"]
        assert last == pytest.approx(s["opening_kwh"])
        last = s["closing_kwh"]
        assert 0 <= last <= 10
        charge = p["charge_dc"] + p["charge_ac"]
        assert charge * p["discharge"] == 0
        assert p["grid_export"] * p["discharge"] == pytest.approx(0)
        assert last - s["opening_kwh"] == pytest.approx(
            charge - p["discharge"] - p["battery_loss"]
        )
        assert p["dc"] == pytest.approx(
            p["cable"] + p["conversion"] + p["clipping"] + p["ac"] + p["charge_dc"]
        )
        assert p["ac"] + p["grid_import"] + p["battery_to_meter"] == pytest.approx(
            sum(
                p[k]
                for k in (
                    "served",
                    "grid_export",
                    "transformer",
                    "outage_loss",
                    "auxiliary",
                    "curtailed",
                    "charge_ac",
                )
            )
        )
    assert r["totals_kwh"]["critical_unmet"] == 0


def test_no_backup_or_free_energy():
    data = demo() | {"battery": battery() | {"backup": False, "initial_kwh": 0}}
    r = simulate(Study.model_validate(data))
    assert r["intervals"][0]["kw"]["discharge"] == 0
    assert r["totals_kwh"]["critical_unmet"] == 3
    data["battery"]["initial_kwh"] = 11
    with pytest.raises(ValueError, match="capacity"):
        Study.model_validate(data)


def test_compare_with_and_without_storage():
    from apps.solar.reports import compare

    a = simulate(Study.model_validate(demo() | {"battery": battery()}))
    b = simulate(Study.model_validate(demo()))
    for left, right in ((a, b), (b, a)):
        assert b"charge_ac" in compare(left, right, "md")
        assert compare(left, right, "pdf").startswith(b"%PDF")
