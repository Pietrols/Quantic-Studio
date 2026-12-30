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


def test_hourly_mine_against_independent_equations():
    """Synthetic flat plane, diffuse only. One midday outage a day.

    Source equations as in the CC-5 test suite. A relative 1e-10 allowance
    covers binary summation of the repeated hourly profile, not field accuracy.
    """
    study = Study.model_validate(demo())
    for string in study.design.strings:
        string.tilt = 0
    start = datetime(2022, 12, 31, 22, tzinfo=UTC)
    times = [(start + timedelta(hours=i)).isoformat() for i in range(8761)]
    records = []
    for i, (a, b) in enumerate(pairwise(times)):
        diffuse = 1000 if 6 <= i % 24 < 18 else 0
        # Declared synthetic: no sky gives 1000 W/m2 at six in the morning. The sum by hand needs a flat day.
        records.append(
            f"{a},{b},{diffuse},0,{diffuse},20,2,1,{int(i % 24 != 12)},synthetic"
        )
    study.resource.csv_text = (
        study.resource.csv_text.splitlines()[0]
        + ",quality\n"
        + "\n".join(records)
    )
    result = simulate(study)
    assert "more light than the sun can give" in result["notices"][0]
    totals = result["totals_kwh"]
    cell = 20 + (45 - 20) * 1000 / 800
    watts = 4000 * 0.98 * (1 - 0.004 * (cell - 25))
    current = watts / 400
    wire = current**2 * 2 * (24 + 18) * 0.004
    clipped = (2 * watts - wire) * 0.96 / 1000 - 5
    assert clipped > 0
    assert totals["clipping"] == pytest.approx(clipped * 12 * 365, rel=1e-10)
    assert result["annual_ac_kwh"] == pytest.approx(5 * 12 * 365)
    assert totals["grid_export"] == pytest.approx(11 * 365)
    assert totals["grid_import"] == pytest.approx(2.05 * 12 * 365)
    assert totals["critical_unmet"] == 365
    assert totals["curtailed"] == pytest.approx((5 * 0.985 - 2 - 0.05 - 1) * 11 * 365)
    assert sum(m["served"] for m in result["monthly_kwh"].values()) == 23 * 365 * 2


def test_ac_feeder_and_energised_transformer():
    d = Study.model_validate(demo()).design
    d.ac_route_m = 100
    d.ac_ohm_per_m = 0.01
    d.ac_line_voltage_v = 400
    d.transformer_idle_kw = 0.1
    d.pf = 1
    p = dispatch(4, 2, 1, True, d)
    # P=4000 W, balanced 400 V line-to-line, R=1 ohm per phase.
    assert p["ac_cable"] == pytest.approx(0.1)
    assert p["transformer"] == pytest.approx(3.9 * d.transformer_loss)
    assert p["transformer_idle"] == 0.1
    assert dispatch(0, 0, 0, True, d)["grid_import"] == pytest.approx(
        d.auxiliary_kw + 0.1
    )
    assert dispatch(4, 2, 1, False, d)["transformer_idle"] == 0
    data = demo()
    data["design"] = d.model_dump()
    simulate(Study.model_validate(data))


def test_quality_flags_survive_reports_and_irregular_intervals():
    import csv
    import io

    from apps.solar.reports import export

    study = Study.model_validate(demo())
    study.resource.csv_text = (
        study.resource.csv_text.splitlines()[0]
        + ",quality\n"
        + (
            "2024-02-29T21:30Z,2024-02-29T22:15Z,0,0,0,20,4,2,1,estimated\n"
            "2024-02-29T22:15Z,2024-02-29T22:30Z,0,0,0,20,4,2,1,measured"
        )
    )
    report = simulate(study)
    assert report["provenance"]["quality_hours"] == {
        "estimated": 0.75,
        "measured": 0.25,
    }
    assert [m["demand"] for m in report["monthly_kwh"].values()] == [2, 2]
    assert report["annual_ac_kwh"] is None
    exported = list(csv.DictReader(io.StringIO(export(report, "csv").decode())))
    assert [r["quality"] for r in exported] == ["estimated", "measured"]
    assert "estimated: 0.75" in export(report, "md").decode()


def test_typed_handoff_binds_interval_and_network_labels():
    run = simulate(Study.model_validate(demo()))
    handoff = snapshot(run, 1, "T", "rev")
    assert handoff["status"] == "preview_only"
    assert handoff["network_verified"] is False
    assert handoff["grid_available"] is True
    assert handoff["power_unit"] == "MW"
    assert handoff["q_mvar"] is None
    assert handoff["representation"] == "net_meter_injection"
    assert handoff["duration_hours"] == 1
    assert handoff["preview_id"] == snapshot(run, 1, "T", "rev")["preview_id"]
    assert handoff["preview_id"] != snapshot(run, 1, "T", "new")["preview_id"]
    assert handoff["preview_id"] != snapshot(run, 0, "T", "rev")["preview_id"]
    with pytest.raises(ValueError, match="label"):
        snapshot(run, 1, " T", "rev")
