"""One study with one value changed several times (Phase 4, series)."""
import copy

import pytest
from qe_core.solar import resolve
from qe_core.validation import validate
from qe_pv.adapters.pvlib.weather import average_days
from qe_pv.plant.series import changed, run_series
from qe_pv.plant.study import run
from test_plant_study import document
from test_plant_weather import AIR, GHI


@pytest.fixture(scope="module")
def weather():
    return average_days("Kitwe", "avg", document()["site"], GHI, AIR, 12)


def test_a_row_is_the_study_itself(weather):
    design = resolve(document(), "S")
    before = copy.deepcopy(design)
    result, _ = run_series(design, weather, {}, "tilt_deg", [5, 15, 40])
    assert design == before
    assert [p.to_dict() for p in validate(result, "pv/solar-series")] == []
    alone, _ = run(design, weather)  # its tilt is 15
    row = result["rows"][1]
    assert row["energy_kwh"] == pytest.approx(alone["totals"]["energy_kwh"]) and row["saving"] == pytest.approx(alone["operation"]["bill"]["saving"])
    # What the energy and the saving rest on is kept for each value, and it is that of the study itself.
    trace = result["working"][1]
    assert [t["value"] for t in result["working"]] == [5, 15, 40] and trace["steps"] == alone["working"] and trace["bill"]["before"]["total"] - trace["bill"]["after"]["total"] == pytest.approx(row["saving"])
    # Kitwe lies near the equator: a steep tilt catches less.
    assert result["rows"][2]["yield_kwh_per_kw"] < row["yield_kwh_per_kw"]


def test_a_value_that_breaks_a_limit_is_no_candidate(weather):
    """Three strings on one input pass the short-circuit limit of 40 A. The values with fewer inverters must say so and give no energy."""
    d = document(operation=None, inverter={"i_sc_max_a": 40, "i_dc_max_a": None}, zone={"inverter_count": None})
    result, _ = run_series(resolve(d, "S"), weather, {}, "dc_ac_ratio", [0.9, 1.0, 1.3, 1.6, 2.0])
    broken = [r for r in result["rows"] if r["problem"]]
    assert broken and len(broken) < 5 and all("short circuit" in r["problem"] and r["energy_kwh"] is None and r["saving"] is None for r in broken)
    assert {t["value"] for t in result["working"]} == {r["value"] for r in result["rows"] if not r["problem"]}
    for r in result["rows"]:
        d["designs"][0]["zones"][0]["dc_ac_ratio"] = r["value"]
        assert bool(r["problem"]) == any(n["severity"] == "error" for n in run(resolve(d, "S"), weather)[1])
    d["designs"][0]["zones"][0]["modules_per_string"] = 25  # too long in the cold for every value
    nothing, notes = run_series(resolve(d, "S"), weather, {}, "dc_ac_ratio", [1.0, 1.3])
    assert nothing is None and "can destroy the inverter" in notes[0]["message"]


def test_closer_rows_hold_more_and_yield_less(weather):
    result, _ = run_series(resolve(document(operation=None), "S"), weather, {}, "pitch_m", [3, 5, 6, 9])
    low, *rows = result["rows"]
    assert "do not fit" in low["problem"] and low["energy_kwh"] is None
    assert [r["modules"] for r in rows] == sorted((r["modules"] for r in rows), reverse=True) and rows[0]["modules"] > rows[2]["modules"]
    assert [r["shade_percent"] for r in rows] == sorted((r["shade_percent"] for r in rows), reverse=True)
    assert [t["value"] for t in result["working"]] == [5, 6, 9] and result["working"][0]["bill"] is None
    assert result["currency"] is None and rows[0]["saving"] is None


def test_what_concerns_nothing_is_refused(weather):
    roof = document({"racking": "flush", "tilt_deg": 10, "row_spacing": {"mode": "pitch", "gap_m": 0.02}}, operation=None)
    assert changed(resolve(roof, "S"), "tilt_deg", 5) is None
    result, problems = run_series(resolve(roof, "S"), weather, {}, "tilt_deg", [5, 10])
    assert result is None and problems[0]["code"] == "NOTHING_TO_CHANGE"
    result, problems = run_series(resolve(document(operation=None), "S"), weather, {}, "pitch_m", [1, 2])
    assert result is None and "None of the values" in problems[0]["message"]
