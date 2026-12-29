from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from apps.solar.engine import dispatch, simulate, snapshot
from apps.solar.tests.test_design import Study, demo


def test_mine_balance_and_bridge():
    result = simulate(Study.model_validate(demo()))
    assert result["annual_ac_kwh"] is None
    for row in result["intervals"]:
        p = row["kw"]
        assert p["dc"] == pytest.approx(
            p["cable"] + p["conversion"] + p["clipping"] + p["ac"]
        )
        assert p["ac"] <= 5
        assert p["ac"] + p["grid_import"] == pytest.approx(
            sum(
                p[k]
                for k in (
                    "served",
                    "grid_export",
                    "transformer",
                    "outage_loss",
                    "auxiliary",
                    "curtailed",
                )
            )
        )
        assert p["served"] + p["unmet"] == p["demand"]
    assert result["totals_kwh"]["critical_unmet"] == 3
    assert result["totals_kwh"]["unmet"] == 4
    assert snapshot(result, 1, "T", "rev")["p_mw"] == 0.001
    assert snapshot(result, 0, "T", "rev")["p_mw"] < 0
    with pytest.raises(ValueError, match="unavailable"):
        snapshot(result, 2, "T", "rev")


def test_equipment_and_order():
    data = demo()
    result = simulate(Study.model_validate(data))
    data["design"]["strings"].reverse()
    assert simulate(Study.model_validate(data)) == result
    data["design"]["strings"][0]["rise_m"] = 0
    changed = simulate(Study.model_validate(data))
    assert result["run_id"] != changed["run_id"]
    assert result["basis"] == changed["basis"]
    assert result["totals_kwh"]["cable"] > changed["totals_kwh"]["cable"]


def test_export_and_outage():
    d = Study.model_validate(demo()).design
    d.limit_unit = "kVA"
    d.pf = 0.8
    assert dispatch(5, 2, 1, True, d)["grid_export"] == 0.8
    d.export_limit = 0
    assert dispatch(5, 2, 1, True, d)["grid_export"] == 0
    assert dispatch(5, 2, 1, False, d)["self_use"] == 0


def test_split_at_local_midnight():
    study = Study.model_validate(demo())
    study.resource.csv_text = study.resource.csv_text.splitlines()[0] + (
        "\n2024-02-29T21:30Z,2024-02-29T22:30Z,0,0,0,20,4,2,1"
    )
    months = simulate(study)["monthly_kwh"]
    assert [m["demand"] for m in months.values()] == [2, 2]


def test_full_local_year():
    study = Study.model_validate(demo())
    start = datetime(2023, 12, 31, 22, tzinfo=UTC)
    times = [(start + timedelta(hours=i)).isoformat() for i in range(8785)]
    study.resource.csv_text = (
        study.resource.csv_text.splitlines()[0]
        + "\n"
        + "\n".join(f"{a},{b},0,0,0,20,1,0,1" for a, b in pairwise(times))
    )
    result = simulate(study)
    assert result["annual_ac_kwh"] == 0
    assert result["totals_kwh"]["demand"] == 8784
    assert len(result["monthly_kwh"]) == 12


def test_mine_comparison():
    from apps.solar.reports import compare

    study = Study.model_validate(demo())
    a = simulate(study)
    assert a["peaks"] == {"grid_import": 0, "grid_export": 1}
    study.design.export_limit = 0
    b = simulate(study)
    assert b["peaks"]["grid_export"] is None
    assert b["totals_kwh"]["curtailed"] == pytest.approx(
        a["totals_kwh"]["curtailed"] + 2
    )
    assert b["totals_kwh"]["imports_avoided"] == pytest.approx(
        10 - b["totals_kwh"]["grid_import"]
    )
    assert b"export_limit" in compare(a, b, "md")
    assert compare(a, b, "pdf").startswith(b"%PDF")
    study.design.meter = "remote"
    with pytest.raises(ValueError, match="meter"):
        compare(a, simulate(study), "md")


def test_thermal_restart_and_refinement():
    import math

    from apps.solar.engine import thermal_mean

    mean, end = thermal_mean([40], [60], 20, 60)
    assert end[0] == pytest.approx(40 - 20 / math.e)
    assert mean[0] == pytest.approx(20 + 20 / math.e)
    first, state = thermal_mean([40], [30], 20, 60)
    last, final = thermal_mean([40], [30], state[0], 60)
    assert final[0] == pytest.approx(end[0])
    assert (first[0] + last[0]) / 2 == pytest.approx(mean[0])


def test_thermal_and_optical_inputs():
    data = demo()
    data["design"].update(transient=True, time_constant_s=0)
    with pytest.raises(ValueError, match="Transient"):
        Study.model_validate(data)
    data["design"].update(time_constant_s=300, beam_modifier=0, spectral_modifier=0.9)
    point = simulate(Study.model_validate(data))["intervals"][0]["strings"]["S1"]
    assert point["end_cell_c"] > point["cell_c"]
    assert point["effective_wm2"] == pytest.approx(
        (point["sky_wm2"] + point["ground_wm2"]) * 0.9 * 0.98
    )
