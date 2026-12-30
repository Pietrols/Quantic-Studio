"""Published sun position case and a full synthetic year against equations written out here."""
import copy
import csv
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from qe_core.pv_contracts import validate_pv_result, validate_pv_weather
from qe_pv.adapters.pvlib import run_yield_study

ROOT = Path(__file__).resolve().parents[4]
YEAR = ROOT / "tests/fixtures/pv/synthetic_year_2023.csv"
FILES = [{"path": path, "role": role, "sha256": "0" * 64}
         for path, role in (("solar.json", "model"), ("yield.json", "request"), ("weather.json", "data"))]


def example():
    return [json.loads((ROOT / "examples/pv/fixed_tilt" / name).read_bytes())
            for name in ("solar.json", "yield.json", "weather.json")]


def stamp(time):
    return time.isoformat().replace("+00:00", "Z")


def schedule(request, weather, start, step_s, rows):
    """Put authored rows of (ghi, dni, dhi, temperature) on a UTC grid."""
    axis = {"kind": "utc", "unit": "s", "origin": stamp(start)}
    request["execution"].update(time_axis=axis, step_size_s=step_s, stop_time_s=step_s * len(rows))
    weather["time_axis"] = axis
    step = timedelta(seconds=step_s)
    weather["samples"] = [{
        "time": stamp(start + k * step), "end_time": stamp(start + (k + 1) * step),
        "values": {name: {"value": value, "status": "valid", "diagnostics": []}
                   for name, value in zip(("ghi", "dni", "dhi", "temp"), row, strict=True)}}
        for k, row in enumerate(rows)]


def test_published_spa_example_through_the_study():
    """NREL/TP-560-34302 (2008) Appendix A.5, pp. A-15 and A-16, Table A5.1.

    12:30:30 at UTC-7 is the midpoint of the one-minute interval from 19:30 UTC.
    The surface is rotated 10 degrees east of south, so its azimuth is 170 degrees.
    """
    site, request, weather = example()
    site.update(latitude_deg=39.742476, longitude_deg=-105.1786, elevation_m=1830.14, albedo=0)
    site["arrays"][0].update(tilt_deg=30, azimuth_deg=170)
    # 0.5667 degrees is the refraction constant of the SPA report's own example code.
    request["solar_position"].update(pressure_pa=82000, air_temperature_c=11, delta_t_s=67,
                                     atmospheric_refraction_deg=0.5667)
    schedule(request, weather, datetime(2003, 10, 17, 19, 30, tzinfo=UTC), 60, [(0, 1000, 0, 11)])
    result, diagnostics = run_yield_study(site, request, weather, input_files=FILES)
    assert diagnostics == []
    values = {k: v["value"] for k, v in result["execution"]["series"]["samples"][0]["values"].items()}
    assert values["array.sun_zenith_deg"] == pytest.approx(50.11162, abs=5e-6)
    assert values["array.sun_azimuth_deg"] == pytest.approx(194.34024, abs=5e-6)
    # Printed incidence angle 25.18700 degrees; half a unit in the last digit is 4e-5 W/m2 here.
    assert values["array.poa_beam_w_m2"] == pytest.approx(1000 * math.cos(math.radians(25.187)), abs=5e-5)


@pytest.fixture(scope="module")
def year():
    site, request, weather = example()
    site["arrays"][0].update(tilt_deg=15, azimuth_deg=0)
    site["losses"] += [
        {"loss_id": "wiring", "name": "Hypothetical wiring", "stage": "dc", "fraction": 0.02},
        {"loss_id": "transformer", "name": "Hypothetical transformer", "stage": "ac", "fraction": 0.015}]
    template = next(s for s in request["execution"]["signals"] if s["signal_id"] == "array.dc_net_w")
    request["execution"]["signals"] += [
        {**template, "signal_id": f"array.loss.{name}", "name": f"array.loss.{name}"} for name in ("wiring", "transformer")]
    with YEAR.open(newline="") as stream:
        table = [[int(v) for v in row] for row in csv.reader(line for line in stream if line[0].isdigit())]
    schedule(request, weather, datetime(2023, 1, 1, tzinfo=UTC), 3600, table)
    request["weather"]["sha256"] = FILES[2]["sha256"]
    result, diagnostics = run_yield_study(site, request, weather, input_files=FILES)
    assert diagnostics == []
    return site, request, result, np.array(table, dtype=float)


def column(result, name):
    return np.array([row["values"][name]["value"] for row in result["execution"]["series"]["samples"]])


def test_full_year_matches_the_equations(year):
    """Every hour recomputed from the documented equations, without calling pvlib.

    Beam and isotropic transposition, Ross NOCT temperature, PVWatts v5 DC and
    inverter (Dobos, NREL/TP-6A20-62641), then losses in their declared order.
    Sun angles are taken from the result; the published case above checks those.
    """
    _, _, result, table = year
    ghi, dni, dhi, air = table.T
    zenith, azimuth = (np.radians(column(result, f"array.sun_{k}_deg")) for k in ("zenith", "azimuth"))
    tilt = np.radians(15)
    cos_incidence = np.cos(zenith) * np.cos(tilt) + np.sin(zenith) * np.sin(tilt) * np.cos(azimuth)
    beam = np.where(zenith < np.pi / 2, dni * np.maximum(cos_incidence, 0), 0)
    poa = beam + dhi * (1 + np.cos(tilt)) / 2 + ghi * 0.2 * (1 - np.cos(tilt)) / 2
    cell = air + (45 - 20) / 800 * poa
    dc = 1500 * poa * 0.99 / 1000 * (1 - 0.004 * (cell - 25)) * 0.98
    ratio = dc / 1000
    with np.errstate(divide="ignore", invalid="ignore"):
        efficiency = 0.9 / 0.95 * (-0.0162 * ratio - 0.0059 / ratio + 0.9858)
        ac = np.where(dc > 0, np.clip(efficiency * dc, 0, 900), 0) * 0.985
    np.testing.assert_allclose(column(result, "site.ac_power_w"), ac, atol=1e-9, rtol=1e-12)
    assert result["annual"]["ac_energy_wh"] == pytest.approx(math.fsum(ac), rel=1e-12)
    clipped = column(result, "array.ac_gross_w") == 900
    assert 0 < clipped.sum() < 8760 and (ac == 0).sum() > 4000


def test_full_year_accounting_and_contract(year):
    site, request, result, _ = year
    assert validate_pv_result(result, request=request, site=site) == []
    assert result["coverage"]["valid_intervals"] == 8760
    assert len(result["monthly"]) == 12 and all(m["complete"] for m in result["monthly"])
    assert math.fsum(m["ac_energy_wh"] for m in result["monthly"]) == pytest.approx(result["annual"]["ac_energy_wh"], rel=1e-12)
    # Every declared loss closes the chain from gross to net.
    dc_gap = column(result, "array.dc_gross_w") - column(result, "array.dc_net_w")
    ac_gap = column(result, "array.ac_gross_w") - column(result, "array.ac_net_w")
    np.testing.assert_allclose(column(result, "array.loss.wiring"), dc_gap, atol=1e-9)
    np.testing.assert_allclose(column(result, "array.loss.transformer"), ac_gap, atol=1e-9)


@pytest.mark.parametrize("change,code", [
    (lambda r: r.update(time="2024-01-01T02:00:00+02:00"), "SCHEMA_INVALID"),
    (lambda r: r["values"]["ghi"].update(value=-1), "PV_IRRADIANCE"),
    (lambda r: r["values"]["ghi"].update(value=float("nan")), "NONFINITE"),
])
def test_bad_weather_is_named_and_never_run(change, code):
    site, request, weather = example()
    weather = copy.deepcopy(weather)
    change(weather["samples"][0])
    problems = validate_pv_weather(weather, request=request, site=site)
    assert problems and any(p.code == code for p in problems), problems
    assert run_yield_study(site, request, weather, input_files=FILES)[0] is None
