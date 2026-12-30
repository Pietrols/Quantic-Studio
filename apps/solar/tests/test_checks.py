"""What a real site gets wrong: rows too close, wrong time zones, cold mornings, empty batteries (review of 30 December 2026)."""

import math

import numpy as np
import pytest

from apps.solar.engine import simulate
from apps.solar.reports import compare, export
from apps.solar.resources import parse
from apps.solar.tests.test_design import Study, demo
from apps.solar.tests.test_optics import settings
from apps.solar.tests.test_storage import battery

HEADER = "start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c,demand_kw,critical_kw,grid"


def series(*rows):
    return HEADER + "\n" + "\n".join(rows)


def rows_of(pitch, **changes):
    data = demo()
    data["optics"] = (
        settings() | {"tracking": False, "bifaciality": 0, "pitch_m": pitch} | changes
    )
    return data


@pytest.mark.parametrize("bifaciality", [0, 0.7])
@pytest.mark.parametrize("pitch", [2.05, 3.0, 50.0])
def test_fixed_rows_shade_each_other_as_by_hand(pitch, bifaciality):
    """A row of depth c, tilted by b, throws its shadow on the next one. In the plane across the rows, with the sun at height h,
    the light passes over a width p sin(h), and a row takes c sin(b + h) of it. Shaded part: 1 - p sin(h) / (c sin(b + h))."""
    data = rows_of(pitch, bifaciality=bifaciality)
    data["resource"]["csv_text"] = series(
        "2024-06-21T07:00+02:00,2024-06-21T08:00+02:00,120,500,40,12,1,0,1"
    )
    for s in data["design"]["strings"]:
        s["tilt"] = 40
    seen = simulate(Study.model_validate(data))["intervals"][0]["strings"]["S1"]
    height, bearing = (
        math.radians(seen[k]) for k in ("sun_elevation_deg", "sun_azimuth_deg")
    )
    across = math.atan(math.tan(height) / math.cos(bearing))  # rows look north
    tilt = math.radians(40)
    shaded = max(0, 1 - pitch * math.sin(across) / (2 * math.sin(tilt + across)))
    assert seen["row_shade"] == pytest.approx(shaded, abs=1e-6)
    direct = 500 * (
        math.cos(tilt) * math.sin(height)
        + math.sin(tilt) * math.cos(height) * math.cos(bearing)
    )
    assert seen["beam_wm2"] == pytest.approx(direct * (1 - shaded), rel=1e-6)
    assert (shaded > 0.3) == (pitch < 3)


def test_closer_rows_never_give_more_energy():
    energy = [
        simulate(Study.model_validate(rows_of(p)))["totals_kwh"]["dc"]
        for p in (2.1, 3, 5, 50)
    ]
    assert energy == sorted(energy) and energy[0] < energy[-1]


def test_result_says_whether_rows_shade():
    plain = simulate(Study.model_validate(demo()))
    assert any(
        "Shading of one row by the next is not included" in n for n in plain["notices"]
    )
    # The demo has its rows 5 m apart.
    fits, other = (simulate(Study.model_validate(rows_of(p))) for p in (5, 8))
    assert not any("not included" in n or "stand" in n for n in fits["notices"])
    assert any(
        "stand 5 m apart" in n and "pitch for shading is 8 m" in n
        for n in other["notices"]
    )
    for report in (export(plain, "md"), compare(plain, other, "md")):
        assert b"Shading of one row by the next is not included" in report
    data = rows_of(5, height_m=0.2)
    with pytest.raises(ValueError, match="in the ground"):
        Study.model_validate(data)


@pytest.mark.parametrize(
    ("row", "word"),
    [
        (
            "2024-02-29T22:00+02:00,2024-02-29T23:00+02:00,420,300,180,22,5,2,1",
            "below the horizon",
        ),
        (
            "2024-02-29T19:00+02:00,2024-02-29T20:00+02:00,20,60,20,22,5,2,1",
            "DNI is 60",
        ),
        (
            "2024-02-29T12:00+02:00,2024-02-29T13:00+02:00,1000,9000,100,22,5,2,1",
            "DNI is 9000",
        ),
        (
            "2024-02-29T12:00+02:00,2024-02-29T13:00+02:00,9000,800,100,22,5,2,1",
            "GHI is 9000",
        ),
    ],
)
def test_impossible_light_is_refused(row, word):
    data = demo()
    data["resource"]["csv_text"] = series(row)
    with pytest.raises(ValueError, match="Impossible weather") as problem:
        simulate(Study.model_validate(data))
    assert word in str(problem.value) and "time zone" in str(problem.value)


def test_a_file_in_the_wrong_time_zone_is_found():
    """A clear day in Lusaka time, read as UTC: two hours late, so the last light falls after sunset."""

    def day(offset):
        lines = []
        for h in range(23):
            mu = max(0, math.sin((h + 0.5 - 6) / 12 * math.pi))
            beam = 800 if mu > 0 else 0
            lines.append(
                f"2024-03-21T{h:02d}:00{offset},2024-03-21T{h + 1:02d}:00{offset},{beam * mu + 100 * mu:.1f},{beam},{100 * mu:.1f},22,1,0,1"
            )
        return series(*lines)

    data = demo()
    data["resource"]["csv_text"] = day("+02:00")
    good = simulate(Study.model_validate(data))
    assert good["totals_kwh"]["ac"] > 0
    data["resource"]["csv_text"] = day("+00:00")
    with pytest.raises(ValueError, match="Impossible weather"):
        simulate(Study.model_validate(data))


def test_light_that_does_not_add_up_gives_a_notice():
    data = demo()
    data["resource"]["csv_text"] = series(
        "2024-02-29T12:00+02:00,2024-02-29T13:00+02:00,1000,0,100,25,1,0,1"
    )
    notes = simulate(Study.model_validate(data))["notices"]
    assert any(
        "GHI does not match" in n and "1000 against 100 W/m2" in n for n in notes
    )
    assert not any(
        "GHI does not match" in n
        for n in simulate(Study.model_validate(demo()))["notices"]
    )


def test_intervals_of_more_than_an_hour_are_refused():
    data = demo()
    data["resource"]["csv_text"] = series(
        "2024-02-29T00:00+02:00,2024-03-01T00:00+02:00,250,200,70,25,1,0,1"
    )
    with pytest.raises(ValueError, match="at most one hour"):
        parse(Study.model_validate(data).resource)


def test_cold_voltage_belongs_to_a_temperature():
    data = demo()  # designed for 5 degC, the data goes down to 22 degC
    assert not any("cold" in n for n in simulate(Study.model_validate(data))["notices"])
    data["design"]["cold_design_c"] = 23
    with pytest.raises(ValueError, match=r"falls to 22\.0 degC.*more voltage"):
        simulate(Study.model_validate(data))
    data["design"].update(cold_design_c=None, hot_design_c=30)
    notes = simulate(Study.model_validate(data))["notices"]
    assert any("cold voltages carry no temperature" in n for n in notes)
    assert any("hotter than the 30 degC" in n for n in notes)
    data["design"]["cold_design_c"] = 40
    with pytest.raises(ValueError, match="below the hot one"):
        Study.model_validate(data)


@pytest.mark.parametrize("coupling", ["AC", "DC"])
def test_an_empty_battery_forms_no_island(coupling):
    outage = "2024-02-29T12:00+02:00,2024-02-29T13:00+02:00,900,800,180,25,2,1,0"
    data = demo()
    data["resource"]["csv_text"] = series(outage)

    def supplied(**changes):
        data["battery"] = battery() | {"coupling": coupling} | changes
        run = simulate(Study.model_validate(data))
        return run["totals_kwh"], run["notices"], run["intervals"][0]["storage"]

    kwh, notes, state = supplied(initial_kwh=0)
    assert kwh["served"] == 0 and kwh["critical_unmet"] == 1
    assert kwh["outage_loss"] == pytest.approx(kwh["ac"])
    assert state["closing_kwh"] == 0
    assert any("empty in 1 h" in n for n in notes)
    kwh, notes, _ = supplied(initial_kwh=2)
    assert kwh["served"] == 2 and kwh["unmet"] == 0
    assert not any("empty" in n for n in notes)
    assert any("No power limit" in n for n in notes)
    # Less than the island needs, although not empty.
    kwh, _, _ = supplied(initial_kwh=2, island_min_kwh=2)
    assert kwh["served"] == 0
    # The island inverter carries 1.5 kW: 0.05 kW for the plant itself, the rest for the mine.
    kwh, notes, _ = supplied(initial_kwh=2, island_kw=1.5)
    assert kwh["served"] == pytest.approx(1.45) and kwh["unmet"] == pytest.approx(0.55)
    assert kwh["critical_unmet"] == 0
    assert not any("No power limit" in n for n in notes)


def test_island_never_draws_the_battery_below_its_least():
    data = demo()
    data["design"]["ac_kw"] = 0.5
    data["resource"]["csv_text"] = series(
        *(
            f"2024-02-29T{h}:00+02:00,2024-02-29T{h + 1}:00+02:00,0,0,0,25,3,1,0"
            for h in range(12, 16)
        )
    )
    data["battery"] = battery() | {"initial_kwh": 5, "island_min_kwh": 2}
    run = simulate(Study.model_validate(data))
    left = [row["storage"]["closing_kwh"] for row in run["intervals"]]
    assert min(left) == pytest.approx(2)
    # 3 kWh leave the battery, of which 80 % arrive.
    assert run["totals_kwh"]["served"] + run["totals_kwh"][
        "auxiliary"
    ] == pytest.approx(3 * 0.8)


def test_curves_that_start_at_200_can_run_a_day():
    data = demo()
    data["resource"]["csv_text"] = series(
        "2024-02-29T07:00+02:00,2024-02-29T08:00+02:00,100,0,100,20,1,0,1",
        "2024-02-29T08:00+02:00,2024-02-29T09:00+02:00,400,0,400,20,1,0,1",
    )
    for s in data["design"]["strings"]:
        s["tilt"] = 0
    # A module that holds its current up to 40 V: power = 40 V x current.
    data["iv"] = {
        "source": "Fictional",
        "voltages_v": [0, 40, 40.001],
        "curves": [[g, t, g / 100, g / 100, 0] for g in (200, 1000) for t in (0, 90)],
    }
    with pytest.raises(ValueError, match="below the lowest curve of 200"):
        simulate(Study.model_validate(data))
    energy = {}
    for rule in ("zero", "scale_current"):
        data["iv"]["below_lowest"] = rule
        run = simulate(Study.model_validate(data))
        energy[rule] = [i["kw"]["dc"] for i in run["intervals"]]
        assert any("In up to 1 of 2 intervals" in n for n in run["notices"])
    full = 2 * 10 * 40 * 400 * 0.98 / 100 / 1000
    assert energy["zero"] == pytest.approx([0, full])
    assert energy["scale_current"] == pytest.approx([full / 4, full])


def test_incidence_angle_loss_against_the_optics_written_out():
    """Snell, Fresnel and Bouguer for a glass cover, n = 1.526, 2 mm, 4 per metre (De Soto and others, 2006)."""

    def passing(angle):
        inside = math.asin(math.sin(angle) / 1.526)
        reflected = (
            (math.sin(inside - angle) / math.sin(inside + angle)) ** 2
            + (math.tan(inside - angle) / math.tan(inside + angle)) ** 2
        ) / 2
        return math.exp(-4 * 0.002 / math.cos(inside)) * (1 - reflected)

    data = demo()
    plain = simulate(Study.model_validate(data))
    data["design"]["iam"] = "physical"
    run = simulate(Study.model_validate(data))
    assert run["totals_kwh"]["dc"] < plain["totals_kwh"]["dc"]
    for row in run["intervals"]:
        s = row["strings"]["S1"]
        factor = passing(math.radians(s["incidence_deg"])) / passing(1e-6)
        light = s["beam_wm2"] * factor + s["sky_wm2"] + s["ground_wm2"]
        assert s["effective_wm2"] == pytest.approx(light * 0.98, rel=1e-6)
    data["design"]["beam_modifier"] = 0.95
    with pytest.raises(ValueError, match="replaces the constant beam modifier"):
        Study.model_validate(data)


def test_limits_leave_measured_like_days_alone():
    """Clear and cloudy days at three latitudes, from another clear-sky formula (Haurwitz), pass without a refusal."""
    rng = np.random.default_rng(4)
    for latitude in (-12.8, 0, 51):
        for month in (3, 6, 12):
            data = demo()
            data.update(latitude=latitude, longitude=0)
            lines = []
            for h in range(23):
                n = 30.4 * (month - 1) + 21
                tilt = math.radians(-23.44) * math.cos(2 * math.pi * (n + 10) / 365)
                mus = [
                    math.sin(math.radians(latitude)) * math.sin(tilt)
                    + math.cos(math.radians(latitude))
                    * math.cos(tilt)
                    * math.cos(math.radians(15 * (h + q / 10 - 12)))
                    for q in range(11)
                ]
                sky = float(
                    np.mean(
                        [1098 * m * math.exp(-0.057 / m) if m > 0 else 0 for m in mus]
                    )
                )
                cloud = rng.uniform(0, 1)
                ghi, dhi = sky * (1 - 0.75 * cloud), sky * (0.12 + 0.13 * cloud)
                mean = float(np.mean([max(m, 0) for m in mus]))
                dni = min(max(0, ghi - dhi) / mean, 1000) if mean > 0.02 else 0
                lines.append(
                    f"2024-{month:02d}-21T{h:02d}:00Z,2024-{month:02d}-21T{h + 1:02d}:00Z,{ghi:.1f},{dni:.1f},{dhi:.1f},15,1,0,1"
                )
            data["resource"]["csv_text"] = series(*lines)
            simulate(Study.model_validate(data))
