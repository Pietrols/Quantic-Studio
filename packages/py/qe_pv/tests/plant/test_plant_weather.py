"""Weather files: every source marks time differently, and the sun shows whether the import got it right (Phase 4, weather)."""
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from plant_cases import plant
from qe_core.solar import validate_solar_file
from qe_pv.adapters.pvlib.library import FileProblem
from qe_pv.adapters.pvlib.reference import DATA, height
from qe_pv.adapters.pvlib.weather import average_days, read_weather
from qe_pv.plant.weather import WeatherError, arrays, check

SITE = plant()["site"] | {"time_zone": "Africa/Lusaka"}
GHI, AIR = [165, 150, 170, 175, 175, 160, 170, 190, 200, 210, 185, 170], [21, 21, 21, 20, 17, 14, 14, 17, 21, 24, 23, 21]


def codes(document, site):
    return {c for c, *_ in check(arrays(document, site), document, site)}


def sky(marks, site, clear=0.75):
    """A made-up clear year: light in step with the sun at the given instants."""
    up = np.sin(np.radians(np.maximum(0, height(marks, site["latitude_deg"], site["longitude_deg"]))))
    return 1000 * clear * up ** 1.15


def epw(site, offset_hours):
    """EPW lines as the EnergyPlus manual orders them: hour 24 ends at midnight."""
    first = datetime(2025, 1, 1, tzinfo=UTC) - timedelta(hours=offset_hours)
    ghi = sky([first + timedelta(hours=k + 0.5) for k in range(8760)], site)
    head = [f"LOCATION,Kitwe,-,ZMB,made up,675620,{site['latitude_deg']},{site['longitude_deg']},{offset_hours},{site['altitude_m']}"] + ["DESIGN CONDITIONS,0", "TYPICAL/EXTREME PERIODS,0", "GROUND TEMPERATURES,0", "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0", "COMMENTS 1,", "COMMENTS 2,", "DATA PERIODS,1,1,Data,Sunday, 1/ 1,12/31"]
    rows = []
    for k in range(8760):
        d = datetime(1999, 1, 1) + timedelta(hours=k)
        # year, month, day, hour, minute, flags, dry bulb, dew point, humidity, pressure, 2 x extra, infrared, GHI, DNI, DHI, 4 x light, wind direction, wind speed, 13 others
        rows.append(f"{d.year},{d.month},{d.day},{d.hour + 1},60,?9,{20 + d.hour / 10},10,50,88000,0,0,300,{ghi[k]:.1f},0,{0.2 * ghi[k]:.1f},0,0,0,0,180,2.5,5,5,20,77777,9,999999999,0,0.1,0,88,0,0,0")
    return "\n".join(head + rows) + "\n", ghi


def test_epw_keeps_local_hours():
    text, ghi = epw(SITE, 2.0)
    d = read_weather("Kitwe", text, "kitwe")
    assert validate_solar_file(d) == []
    assert d["start_utc"] == "2024-12-31T22:00:00Z" and len(d["ghi"]) == 8760
    assert d["ghi"] == pytest.approx(ghi, abs=0.06) and d["air_c"][5] == 20.5 and d["wind_ms"][0] == 2.5
    assert codes(d, SITE) == set()


def test_wrong_time_zone_is_noticed():
    d = read_weather("Kitwe", epw(SITE, 2.0)[0], "kitwe")
    late = d | {"start_utc": "2024-12-31T23:00:00Z"}
    notes = check(arrays(late, SITE), late, SITE)
    text = next(t for c, _, t in notes if c == "WEATHER_TIME")
    assert int(text.split("moved by ")[1].split()[0]) == pytest.approx(-60, abs=4)
    with pytest.raises(WeatherError, match="more light than the sun can give"):
        far = d | {"start_utc": "2024-12-31T14:00:00Z"}
        check(arrays(far, SITE), far, SITE)
    assert "WEATHER_PLACE" in codes(d | {"latitude_deg": -15.4}, SITE)


@pytest.mark.parametrize("name", ["703165TY.csv", "723170TYA.CSV"])
def test_real_tmy3_fits_the_sun(name):
    """Two files of the National Renewable Energy Laboratory that pvlib carries for its own tests."""
    d = read_weather(name, (DATA / name).read_text(), "tmy3")
    assert validate_solar_file(d) == [] and len(d["ghi"]) == 8760 and d["nature"] == "typical_year"
    site = SITE | {"latitude_deg": d["latitude_deg"], "longitude_deg": d["longitude_deg"], "altitude_m": d["altitude_m"], "time_zone": "Etc/GMT+9" if "703165" in name else "Etc/GMT+5"}
    assert codes(d, site) == set()
    raw = [line.split(",") for line in (DATA / name).read_text().splitlines()]
    column = raw[1].index("GHI (W/m^2)")
    assert sum(d["ghi"]) == pytest.approx(sum(float(r[column]) for r in raw[2:8762]))


@pytest.mark.parametrize("form", ["csv", "json"])
def test_pvgis_picture_becomes_the_middle(form):
    """PVGIS gives the light at one instant, here 11 minutes after each hour, in UTC."""
    minutes = 0.1833 * 60
    marks = [datetime(2025, 1, 1, tzinfo=UTC) + timedelta(hours=k) for k in range(8760)]
    ghi = sky([m + timedelta(minutes=minutes) for m in marks], SITE)
    if form == "csv":
        text = f"Latitude (decimal degrees): {SITE['latitude_deg']}\r\nLongitude (decimal degrees): {SITE['longitude_deg']}\r\nElevation (m): 1250.0\r\nIrradiance Time Offset (h): 0.1833\r\nmonth,year\r\n" + "".join(f"{m},2010\r\n" for m in range(1, 13))
        text += "time(UTC),T2m,RH,G(h),Gb(n),Gd(h),IR(h),WS10m,WD10m,SP\r\n" + "".join(f"{m:2010%m%d:%H%M},21.5,60,{g:.2f},0,{g / 5:.2f},300,1.5,90,88000\r\n" for m, g in zip(marks, ghi, strict=True)) + "\r\nT2m: 2-m air temperature (degree Celsius)\r\n"
    else:
        import json

        text = json.dumps({"inputs": {"location": {"latitude": SITE["latitude_deg"], "longitude": SITE["longitude_deg"], "elevation": 1250.0, "irradiance time offset": 0.1833}},
                           "outputs": {"tmy_hourly": [{"time(UTC)": f"{m:2010%m%d:%H%M}", "T2m": 21.5, "RH": 60, "G(h)": g, "Gb(n)": 0, "Gd(h)": g / 5, "IR(h)": 300, "WS10m": 1.5, "WD10m": 90, "SP": 88000} for m, g in zip(marks, ghi, strict=True)]}})
    d = read_weather("PVGIS", text, "pvgis")
    assert validate_solar_file(d) == [] and len(d["ghi"]) == 8760
    assert datetime.fromisoformat(d["start_utc"].replace("Z", "+00:00")) + timedelta(minutes=30) == datetime(2025, 1, 1, tzinfo=UTC) + timedelta(minutes=minutes)
    assert codes(d, SITE) == set()


def test_plain_table():
    text = "time;ghi;air_c\n2025-06-01T12:00;800,5;20\n2025-06-01T12:15;790;20\n2025-06-01T12:30;780;21\n"
    d = read_weather("mine", text, "mine", {"time_zone": "Africa/Lusaka", "mark": "end"})
    assert d["start_utc"] == "2025-06-01T09:45:00Z" and d["step_minutes"] == 15 and d["ghi"] == [800.5, 790, 780] and d["dhi"] is None
    assert {"WEATHER_SPLIT", "WEATHER_WIND"} <= codes(d, SITE)


@pytest.mark.parametrize(("text", "word"), [("time,ghi,air_c\n2025-01-01T10:00,1,2\n2025-01-01T11:00,1,2\n2025-01-01T13:00,1,2\n", "Gap"), ("time,ghi,air_c\n2025-01-01T10:00,1,2\n2025-01-01T10:07,1,2\n", "7 minutes"), ("a,b\n1,2\n", "must name the columns"),
                                            ("time,ghi,air_c\n2025-01-01T10:00,x,2\n", "Line 2"), ("time,ghi,air_c\n2025-01-01T10:00,nan,2\n2025-01-01T11:00,3,2\n", "no number"), ("hello", "not a table")])
def test_bad_tables_say_what_is_wrong(text, word):
    with pytest.raises(FileProblem, match=word):
        read_weather("bad", text, "bad")


def test_average_days_keep_the_monthly_sums():
    d = average_days("Kitwe", "avg", SITE, GHI, AIR, 12)
    assert validate_solar_file(d) == [] and codes(d, SITE) == {"WEATHER_AVERAGE", "WEATHER_WIND"}
    a = arrays(d, SITE)
    month = np.array([t.astimezone(a["zone"]).month for t in a["start"]])
    assert [a["ghi"][month == m].sum() / 1000 for m in range(1, 13)] == pytest.approx(GHI, abs=0.01)
    assert [a["air_c"][month == m].mean() for m in range(1, 13)] == pytest.approx(AIR, abs=0.01)
    with pytest.raises(FileProblem, match="edge of the air"):
        average_days("Kitwe", "avg", SITE, [600] * 12, AIR, 12)


def test_minutes_are_joined_and_broken_files_are_refused():
    d = average_days("Kitwe", "avg", SITE, GHI, AIR, 12)
    fine = d | {"step_minutes": 5, "ghi": [float(k % 3) for k in range(36)], "dhi": None, "air_c": [20.0] * 36, "wind_ms": None}
    a = arrays(fine, SITE)
    assert len(a["ghi"]) == 12 and np.all(a["ghi"] == 1) and a["hours"][0] == 0.25
    assert [p.code for p in validate_solar_file(d | {"air_c": [1.0]})] == ["LENGTH_MISMATCH"]
    # One leap year of hours passes, one hour more does not, and neither do two years (review of PR 103).
    for n, codes_ in ((8784, []), (8785, ["INPUT_LIMIT"]), (17520, ["INPUT_LIMIT"])):
        long = d | {"step_minutes": 60, "ghi": [1.0] * n, "dhi": None, "air_c": [20.0] * n, "wind_ms": None}
        assert [p.code for p in validate_solar_file(long)] == codes_
    assert [p.code for p in validate_solar_file(d | {"ghi": [1.0, "x"]})][0] == "VALUE_RANGE"
