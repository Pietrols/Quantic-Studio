"""Independent limiting cases and interval accounting, not library-generated oracles."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from qe_core.pv_contracts import validate_pv_result
from qe_pv.adapters.pvlib import array_output, run_yield_study

ROOT = Path(__file__).resolve().parents[4]
FIXTURE = ROOT / "examples/pv/fixed_tilt"


def fixture():
    files = []
    values = []
    for name, role in (("solar.json", "model"), ("yield.json", "request"), ("weather.json", "data")):
        raw = (FIXTURE / name).read_bytes()
        files.append({"path": name, "role": role, "sha256": hashlib.sha256(raw).hexdigest()})
        values.append(json.loads(raw))
    return (*values, files)


def test_horizontal_diffuse_and_ordered_losses():
    site, *_ = fixture()
    # Pure diffuse on a horizontal panel: no beam/ground, POA equals DHI.
    out = array_output(site["arrays"][0], site["modules"][0], site["inverters"][0],
                       site, {"ghi": 100, "dni": 0, "dhi": 100, "temperature": 20}, 60, 180)
    assert out["poa_global_w_m2"] == pytest.approx(100)
    assert out["loss.soiling"] == pytest.approx(1)
    assert out["poa_effective_w_m2"] == pytest.approx(99)
    # Ross NOCT definition: T=20+(45-20)*100/800=23.125 C.
    assert out["cell_temperature_c"] == pytest.approx(23.125)
    assert out["dc_gross_w"] == pytest.approx(1500*0.099*(1-0.004*(23.125-25)))


def test_dark_hours_produce_zero_power():
    site, *_ = fixture()
    out = array_output(site["arrays"][0], site["modules"][0], site["inverters"][0],
                       site, {"ghi": 0, "dni": 0, "dhi": 0, "temperature": 20}, 100, 180)
    assert out["dc_net_w"] == out["ac_net_w"] == 0


def test_inverter_clipping_is_at_explicit_ac_rating():
    site, *_ = fixture()
    out = array_output(site["arrays"][0], site["modules"][0], site["inverters"][0],
                       site, {"ghi": 1500, "dni": 1500, "dhi": 0, "temperature": 20}, 0, 180)
    assert out["dc_net_w"] > 1000
    assert out["ac_net_w"] == pytest.approx(900)
    assert out["inverter_loss_w"] == pytest.approx(out["dc_net_w"]-900)


def test_result_validates_and_energy_is_not_annualized():
    site, request, weather, files = fixture()
    result, diagnostics = run_yield_study(site, request, weather, input_files=files)
    assert diagnostics == []
    assert validate_pv_result(result, request=request, site=site) == []
    assert result["annual"] is None
    samples = result["execution"]["series"]["samples"]
    assert result["period"]["ac_energy_wh"] == pytest.approx(sum(s["values"]["site.ac_power_w"]["value"] for s in samples))
    assert result["coverage"]["valid_intervals"] == 2


def test_gap_stops_without_fabricating_energy():
    site, request, weather, files = fixture()
    weather = copy.deepcopy(weather)
    weather["samples"].pop()
    result, diagnostics = run_yield_study(site, request, weather, input_files=files)
    assert diagnostics[0]["code"] == "PV_WEATHER_GAP"
    assert result["execution"]["status"] == "partial"
    assert result["coverage"]["missing_intervals"] == 1
    assert result["annual"] is None
    assert validate_pv_result(result, request=request, site=site) == []


def test_complete_leap_calendar_year_reports_energy_without_extrapolation():
    from datetime import datetime, timedelta, timezone
    site, request, weather, files = fixture()
    # Original all-dark daily scenario exercises complete UTC leap-year accounting.
    # This is a coverage oracle, not a realistic climate or hourly yield benchmark.
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    dt = timedelta(days=1)
    request["execution"]["step_size_s"] = 86400
    request["execution"]["stop_time_s"] = 366*86400
    sample = weather["samples"][0]
    weather["samples"] = []
    for i in range(366):
        row = copy.deepcopy(sample)
        row["time"] = (start+i*dt).isoformat().replace("+00:00","Z")
        row["end_time"] = (start+(i+1)*dt).isoformat().replace("+00:00","Z")
        for key in ("ghi","dni","dhi"):
            row["values"][key]["value"] = 0
        weather["samples"].append(row)
    digest = hashlib.sha256(json.dumps(weather,sort_keys=True).encode()).hexdigest()
    request["weather"]["sha256"] = digest
    files[2]["sha256"] = digest
    result, diagnostics = run_yield_study(site,request,weather,input_files=files)
    assert diagnostics == []
    assert result["coverage"]["valid_intervals"] == 366
    assert result["annual"]["ac_energy_wh"] == 0
    assert len(result["monthly"]) == 12
    assert validate_pv_result(result,request=request,site=site) == []
