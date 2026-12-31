"""A study from the document to the result file, and what it refuses (Phase 4)."""
import copy
import json

import numpy as np
import pytest
from plant_cases import EAST_WEST, TRACKER, plant, wall
from qe_core.solar import resolve, validate_solar
from qe_core.validation import validate
from qe_pv.adapters.pvlib.weather import average_days
from qe_pv.plant.study import preview, run
from test_plant_operation import BASE, BATTERY, GENERATOR, TARIFF
from test_plant_weather import AIR, GHI

MONEY = {"capital": 200000, "yearly_maintenance": 2000, "replacements": [{"name": "Inverters", "year": 12, "cost": 15000}], "years": 20, "discount_percent": 8, "tariff_growth_percent": 3, "cost_growth_percent": 3}
OUTAGE = {"import_limit_kw": None, "export_limit_kw": 50, "outages": [{"days": [1, 3], "from_h": 8, "to_h": 16, "months": list(range(1, 13))}]}
OPERATION = BASE | {"name": "Mill", "demand": BASE["demand"] | {"weekday_kw": [80.0] * 24}, "grid": OUTAGE, "battery": BATTERY | {"capacity_kwh": 300, "reserve_percent": 40}, "generator": GENERATOR, "tariff": TARIFF, "money": MONEY, "uncertainty": [{"name": "Weather", "sigma_percent": 5}]}


def document(*segments, operation=OPERATION, **more):
    d = plant(*segments, **more)
    site = d["site"] | {"name": "Test", "time_zone": "Africa/Lusaka", "underlay": None}
    for m in (*d["modules"], *d["inverters"]):
        m["source"] = "Made up for tests"
    for s in d["segments"]:
        s["name"] = s["id"]
    for k in d["keepouts"]:
        k["name"] = k["id"]
    for z in d["zones"]:
        z["name"] = z["id"]
    operation = copy.deepcopy(operation)
    if operation:
        operation["demand"] = operation["demand"]
    return {"schema_version": "1.0.0", "site": site, "modules": d["modules"], "inverters": d["inverters"], "designs": [{"id": "D", "name": "Design", "segments": d["segments"], "keepouts": d["keepouts"], "zones": d["zones"], "meter_at": [30, -5], "terminal_id": None}],
            "conditions": [d["conditions"] | {"id": "C", "name": "Usual"}], "operations": [operation] if operation else [], "studies": [{"id": "S", "name": "Study", "design_id": "D", "conditions_id": "C", "weather_id": "avg", "operation_id": "O" if operation else None}]}


@pytest.fixture(scope="module")
def weather():
    return average_days("Kitwe", "avg", document()["site"], GHI, AIR, 12)


@pytest.mark.parametrize("segments,walls", [([{}], [wall(20, 15, 5, 5, 4)]), ([EAST_WEST | {"id": "A"}, TRACKER | {"id": "B", "polygon": [[80, 0], [140, 0], [140, 40], [80, 40]], "tilt_deg": 0}], [])])
def test_result_meets_its_contract(weather, segments, walls):
    d = document(*segments, keepouts=walls)
    if len(segments) > 1:
        d["designs"][0]["zones"] = [d["designs"][0]["zones"][0] | {"id": f"Z{s}", "segment_ids": [s]} for s in "AB"]
    assert validate_solar(d, {"weather": {"avg"}, "profile": set(), "picture": set()}) == []
    seen = []
    result, notes = run(resolve(d, "S"), weather, progress=lambda part, text: seen.append(part))
    assert result is not None, notes
    assert [p.to_dict() for p in validate(result, "pv/solar-result")] == []
    json.dumps(result, allow_nan=False)
    assert seen == sorted(seen) and seen[-1] == 1
    t = result["totals"]
    assert t["complete_year"] and t["ghi_kwh_m2"] == pytest.approx(sum(GHI), abs=0.1)
    # The tables tell one story: months, inverters, series and the last line of the losses.
    assert sum(m["energy_kwh"] for m in result["months"]) == pytest.approx(t["energy_kwh"])
    assert sum(np.array(result["series"]["columns"]["meter_kw"])) == pytest.approx(t["energy_kwh"], rel=1e-5)
    last = result["losses"][-1]
    assert last["before"] - last["lost"] == pytest.approx(t["energy_kwh"])
    assert sum(i["energy_kwh"] for i in result["inverters"]) == pytest.approx(next(x for x in result["losses"] if x["id"] == "ac_wires")["before"])
    assert sum(a["wired"] for a in result["areas"]) == result["plant"]["modules"] == sum(s["modules"] for s in result["strings"])
    assert next(m for m in result["material"] if m["item"] == "Module")["quantity"] == result["plant"]["modules"]
    cables = sum(m["quantity"] for m in result["material"] if m["item"] == "String cable")
    assert cables == pytest.approx(sum(s["cable_m"] for s in result["strings"]), abs=1)
    e = result["operation"]["energy"]
    assert e["sun_kwh"] + e["imported_kwh"] + e["generated_kwh"] + e["discharged_kwh"] == pytest.approx(e["served_kwh"] + e["exported_kwh"] + e["charged_kwh"] + e["not_made_kwh"] + e["no_voltage_kwh"] + e["dumped_kwh"], rel=1e-9)
    assert result["operation"]["years"][0]["sun_kwh"] == pytest.approx(e["sun_kwh"])
    # Old modules reach the power limit less often, so at most the energy of the limit comes back.
    limit = next(x for x in result["losses"] if x["id"] == "clipping")["percent"] / 100
    assert 0.995 ** 19 < result["operation"]["years"][19]["sun_kwh"] / e["sun_kwh"] < 0.995 ** 19 / (1 - limit)


def test_best_plane_and_shares_of_the_light(weather):
    d = document(operation=None)
    result, _ = run(resolve(d, "S"), weather)
    best = result["best_plane"]
    assert 14 <= best["tilt_deg"] <= 24 and min(best["azimuth_deg"], 360 - best["azimuth_deg"]) < 15  # Kitwe lies 12.8 degrees south of the equator
    assert result["areas"][0]["orientation_percent"] == pytest.approx(100 * result["areas"][0]["light_kwh_m2"] / best["light_kwh_m2"], abs=0.01)
    assert 97 < result["areas"][0]["orientation_percent"] <= 100
    left = result["modules"]["light_left_percent"]
    # The first row stands free, the rows behind it lose some light.
    rows = [int(m[0].split("/")[1]) for m in result["drawing"]["modules"]]
    assert np.mean([x for x, r in zip(left, rows, strict=True) if r == 0]) != np.mean([x for x, r in zip(left, rows, strict=True) if r == 3])
    assert max(left) <= 100 and result["operation"] is None


def test_best_plane_far_from_the_equator():
    """June at 60 degrees south, and a year at 60 north: the answer against every whole degree of tilt, by the engine's own plane but another search."""
    from qe_pv.adapters.pvlib import models
    from qe_pv.plant.results import summary
    from qe_pv.plant.simulate import Plant, simulate
    from qe_pv.plant.weather import arrays
    for latitude, months in ((-60, range(5, 7)), (60, range(12))):
        d = document(operation=None, site={"latitude_deg": latitude, "horizon": []})
        w = arrays(average_days("Far", "avg", d["site"], [max(4, 60 + 55 * np.cos((m - (0 if latitude < 0 else 6)) / 6 * np.pi)) for m in range(12)], AIR, 8), d["site"])
        keep = [i for i, t in enumerate(w["start"]) if t.month - 1 in months]
        w = {k: [v[i] for i in keep] if k == "start" else np.asarray(v)[keep] if isinstance(v, np.ndarray) else v for k, v in w.items()}
        plant_ = Plant(resolve(d, "S"))
        r = simulate(plant_, w)
        best = summary(plant_, r, w, False)[0]["best_plane"]
        def light(tilt, azimuth, r=r):
            p = models.plane_light(float(tilt), float(azimuth), r["sun"], r["light"], r["albedo"], "perez")
            return float(np.sum(p["direct"] + p["ring"] + p["sky"] + p["ground"])) / 1000
        by_hand = max((light(t, a), t) for t in range(91) for a in ((0, 10, 350) if latitude < 0 else (170, 180, 190)))
        assert best["light_kwh_m2"] >= by_hand[0] * 0.9995
        assert latitude > 0 or best["tilt_deg"] > 55


SHORT = {"schema_version": "1.0.0", "kind": "weather", "id": "avg", "name": "Short", "source": "Made up", "nature": "measured", "latitude_deg": None, "longitude_deg": None, "altitude_m": None, "start_utc": "2025-03-01T09:00:00Z", "dhi": None, "wind_ms": None, "notes": []}


@pytest.mark.parametrize(("step", "count", "minutes", "left"), [(5, 2, None, 0), (1, 14, None, 0), (10, 1, None, 0), (5, 3, 15, 0), (5, 4, 15, 5), (1, 44, 30, 14), (10, 5, 40, 10), (15, 1, 15, 0), (60, 2, 120, 0)])
def test_very_short_weather(step, count, minutes, left):
    """Data finer than a quarter of an hour is averaged. Too little of it is refused with the reason, and a rest is named, never lost in silence."""
    from qe_core.solar import validate_solar_file
    from qe_pv.plant.series import run_series
    from qe_pv.plant.weather import WeatherError, thin
    w = SHORT | {"step_minutes": step, "ghi": [700.0] * count, "air_c": [25.0] * count}
    assert validate_solar_file(w) == []
    for result, notes in (run(resolve(document(), "S"), w), run_series(resolve(document(), "S"), w, {}, "tilt_deg", [10, 20])):
        if minutes is None:
            assert result is None and notes[0]["code"] == "WEATHER_REFUSED" and f"covers {step * count} minutes" in notes[0]["message"] and notes[0]["element_ref"]["field"] == "ghi"
            continue
        assert result is not None, notes
        assert ("WEATHER_TAIL" in {n["code"] for n in notes}) == (left > 0) and (not left or f"last {left} minutes" in next(n["message"] for n in notes if n["code"] == "WEATHER_TAIL"))
        assert result.get("totals", {"hours": minutes / 60})["hours"] == pytest.approx(minutes / 60)
    if minutes is None:
        with pytest.raises(WeatherError, match="At least"):
            thin(w)
    else:
        kept = thin(w)
        assert len(kept["ghi"]) * kept["step_minutes"] == minutes and any("left out" in n for n in kept["notes"]) == (left > 0) and validate_solar_file(kept) == []


def test_weather_without_light_is_refused(weather):
    """Six hours of one night, and a day whose light is zero everywhere: a reason that names the weather, for a study and for a series."""
    from qe_pv.plant.series import run_series
    night = [k for k, x in enumerate(weather["ghi"][:24]) if x == 0][:4]
    for dark in (weather | {k: weather[k][night[0]:night[0] + 4] if weather[k] else None for k in ("ghi", "dhi", "air_c", "wind_ms")}, weather | {"ghi": [0.0] * len(weather["ghi"]), "dhi": None}):
        for result, notes in (run(resolve(document(), "S"), dark), run_series(resolve(document(), "S"), dark, {}, "tilt_deg", [10, 20])):
            assert result is None and notes[0]["code"] == "WEATHER_REFUSED" and "no light" in notes[0]["message"] and notes[0]["element_ref"]["field"] == "ghi"


def test_part_of_a_year_gives_no_yearly_statement(weather):
    d = document()
    n = 24 * 40
    short = weather | {k: weather[k][:n] for k in ("ghi", "dhi", "air_c")}
    result, notes = run(resolve(d, "S"), short)
    assert not result["totals"]["complete_year"] and result["operation"]["years"] is None and result["operation"]["exceedance"] is None
    assert {"PART_OF_A_YEAR", "NO_LIFETIME"} <= {x["code"] for x in notes}


def test_dangerous_strings_are_named(weather):
    long = document(zone={"modules_per_string": 23}, operation=None)
    _, notes = preview(resolve(long, "S"))
    bad = next(x for x in notes if x["code"] == "STRING_TOO_LONG")
    assert bad["severity"] == "error" and "At most 20 modules" in bad["message"]
    short = document(zone={"modules_per_string": 12}, operation=None)
    assert "STRING_TOO_SHORT" in {x["code"] for x in preview(resolve(short, "S"))[1]}
    many = document(zone={"modules_per_string": 20, "inverter_count": 1}, inverter={"i_dc_max_a": 30, "i_sc_max_a": 40}, operation=None)
    assert {"INPUT_CURRENT", "SHORT_CIRCUIT_CURRENT"} <= {x["code"] for x in preview(resolve(many, "S"))[1]}


def test_the_followed_string_has_light(weather):
    """The first area looks away from the sun at a steep tilt: at the highest power its strings lie almost dark. The steps follow the other area."""
    dark, bright = {"id": "A", "tilt_deg": 85, "azimuth_deg": 180}, {"id": "B", "polygon": [[80, 0], [140, 0], [140, 40], [80, 40]]}
    d = document(dark, bright, operation=None, site={"albedo": [0.0] * 12})
    d["designs"][0]["zones"] = [d["designs"][0]["zones"][0] | {"id": f"Z{s}", "segment_ids": [s]} for s in "AB"]
    result, notes = run(resolve(d, "S"), weather | {"dhi": [0.0] * len(weather["ghi"])})
    assert result is not None, notes
    string = next(x for x in result["working"] if x["equation"].startswith("I = I_light"))
    assert string["substitutions"]["G_string"]["value"] > 500


def test_a_curve_that_does_not_belong_to_its_data(weather):
    from qe_pv.adapters.pvlib.models import fit_diode
    d = document(operation=None)
    d["modules"][0]["diode"] = fit_diode(d["modules"][0])[0]
    assert "MODULE_CURVE" not in {n["code"] for n in preview(resolve(d, "S"))[1]}
    d["modules"][0]["gamma_pmpp_percent_per_k"] = -0.5
    note = next(n for n in preview(resolve(d, "S"))[1] if n["code"] == "MODULE_CURVE")
    assert note["severity"] == "warning" and "gives 545 W, 49.9 V open and -0.3" in note["message"] and "-0.50 %/K" in note["message"]


def test_preview_without_weather():
    drawing, notes = preview(resolve(document(operation=None), "S"))
    assert drawing["module_count"] == 500 and drawing["dc_kw"] == pytest.approx(500 * 0.54549)
    assert len(drawing["modules"][0]) == len(drawing["module_columns"])
    empty = document({"polygon": [[0, 0], [1, 0], [1, 1]]}, operation=None)
    nothing, problems = preview(resolve(empty, "S"))
    assert nothing["module_count"] == 0 and nothing["strings"] == [] and problems[0]["element_ref"]["element_id"] == "Z"
    high = preview(resolve(document(operation=None, inverter={"v_mpp_min_v": 900}), "S"))
    assert high[0]["module_count"] == 500 and high[0]["strings"] == [] and "No string fits" in high[1][0]["message"]
    bare = document(operation=None)
    bare["designs"][0]["zones"] = []
    assert preview(resolve(bare, "S"))[0]["module_count"] == 500


PUMP = {"name": "P", "use": "fill", "tank_m3": 100, "first_percent": 50, "alarm_percent": 20, "flow_m3_h": [5] * 24, "month_factor": [1] * 12, "static_head_m": 20, "friction_head_m": 5, "rated_m3_h": 30, "curve": [[0, 45, 0], [20, 40, 60], [40, 20, 60]], "count": 1, "motor_efficiency_percent": 90, "speed": "variable", "own_drive": True}


def _two_networks(d):
    d["inverters"].append(d["inverters"][0] | {"id": "DC", "output": "dc"})
    d["designs"][0]["segments"].append(d["designs"][0]["segments"][0] | {"id": "B"})
    d["designs"][0]["zones"].append(d["designs"][0]["zones"][0] | {"id": "Y", "segment_ids": ["B"], "inverter_id": "DC"})


def test_a_pump_alone_needs_no_grid(weather):
    """No grid, no battery: only the pump runs, straight from the sun. A pump that must run beyond its curve is refused with its field."""
    d = document(operation=OPERATION | {"grid": None, "battery": None, "generator": None, "pump": PUMP, "money": None, "tariff": None})
    assert validate_solar(d, None) == []
    result, _ = run(resolve(d, "S"), weather)
    o = result["operation"]
    assert o["water"]["moved_m3"] > 0 and o["water"]["before"]["moved_m3"] == 0 and o["energy"]["served_kwh"] == 0
    assert o["energy"]["pump_direct_kwh"] == pytest.approx(o["water"]["pump_kwh"]) and o["energy"]["sun_kwh"] == pytest.approx(o["energy"]["pump_direct_kwh"] + o["energy"]["no_voltage_kwh"])
    assert [p.to_dict() for p in validate(result, "pv/solar-result")] == []
    d["operations"][0]["pump"] = PUMP | {"static_head_m": 1, "friction_head_m": 0.1}
    refused, notes = run(resolve(d, "S"), weather)
    assert refused is None and notes[0]["element_ref"]["field"] == "pump.curve" and "end of its curve" in notes[0]["message"]


def test_all_extras_together_can_be_followed(weather):
    """The stored calculation repeats the engine step by step, and stops the study when it does not. So it must hold with every extra switched on."""
    d = document({"extra_dust_percent": 4}, keepouts=[wall(20, 15, 5, 5, 4)], operation=OPERATION | {"pump": PUMP | {"own_drive": False}})
    d["designs"][0]["ground"] = [[0, 0, 0], [60, 0, 5], [60, 40, 5], [0, 40, 1]]
    d["designs"][0]["zones"][0]["optimizer"] = {"efficiency_percent": 98}
    c = d["conditions"][0]
    c["heat"]["capacity_kj_per_m2k"], c["yearly_spread_percent"], c["year"] = 12, 0.3, 8
    c["delivery"] |= {"power_factor": 0.95, "grid_limit_kva": 180, "reactive": "give"}
    d["inverters"][0]["s_ac_max_kva"] = 100
    assert validate_solar(d, None) == []
    result, notes = run(resolve(d, "S"), weather)
    assert result is not None, notes
    assert [p.to_dict() for p in validate(result, "pv/solar-result")] == []
    assert any(x["equation"].startswith("T_mean") for x in result["working"]) and max(result["series"]["columns"]["meter_kw"]) <= 171 + 1e-6
    assert result["losses"][-1]["before"] - result["losses"][-1]["lost"] == pytest.approx(result["totals"]["energy_kwh"])


@pytest.mark.parametrize(("site", "critical", "own", "expected"), [(0, 50, True, None), (0, 50, False, None), (0, 0, False, None), (20, 0, False, None), (20, 50, False, "share")])
def test_shares_without_a_site_or_a_critical_part(weather, site, critical, own, expected):
    """A plant that only drives a pump has no critical demand, so there is no share of it: nothing, and neither an error nor a number."""
    o = OPERATION | {"pump": PUMP | {"own_drive": own}, "money": None, "demand": OPERATION["demand"] | {"weekday_kw": [float(site)] * 24, "critical_percent": critical}}
    result, notes = run(resolve(document(operation=o), "S"), weather)
    assert result is not None, notes
    share = result["operation"]["shares"]["critical_covered_percent"]
    assert share is None if expected is None else 0 <= share <= 100
    covered = result["operation"]["shares"]["covered_percent"]
    assert covered is None or 0 <= covered <= 100
    assert result["operation"]["water"]["moved_m3"] > 0 and [p.to_dict() for p in validate(result, "pv/solar-result")] == []


def test_a_direct_current_plant(weather):
    d = document(operation=None, inverter={"output": "dc", "v_ac_v": 750})
    refused, notes = run(resolve(d, "S"), weather)
    assert refused is None and notes[0]["code"] == "NOT_SUPPORTED"
    d["conditions"][0]["delivery"]["transformer"] = None
    result, _ = run(resolve(d, "S"), weather)
    cable = [m for m in result["material"] if "to the network" in m["item"]]
    assert cable and cable[0]["detail"].endswith("each of 2 conductors") and cable[0]["quantity"] == pytest.approx(2 * sum(i["ac_cable_m"] for i in result["inverters"]), abs=1)


def test_a_corner_that_is_given_twice_changes_nothing():
    """Many programs close a ring by repeating the first corner (review of PR 103)."""
    once, twice = document(keepouts=[wall(20, 15, 5, 5, 4)]), document(keepouts=[wall(20, 15, 5, 5, 4)])
    for row in (*twice["designs"][0]["segments"], *twice["designs"][0]["keepouts"]):
        row["polygon"] = [row["polygon"][0], *row["polygon"], row["polygon"][0]]
    assert validate_solar(twice) == [] and resolve(twice, "S") == resolve(once, "S")
    drawn, _ = preview(resolve(twice, "S"))
    assert drawn == preview(resolve(once, "S"))[0] and drawn["module_count"] > 50


@pytest.mark.parametrize(("change", "code"), [
    (lambda d: d["designs"][0]["segments"][0].update(polygon=[[0, 0], [10, 0], [0, 0]]), "POLYGON"), (lambda d: d["designs"][0]["keepouts"].append(wall(5, 5, 2, 2, 3) | {"name": "W", "polygon": [[1, 1], [1, 1], [1, 1]]}), "POLYGON"),
    (lambda d: d["designs"][0]["segments"][0].update(module_id="X"), "UNKNOWN_REFERENCE"), (lambda d: d["designs"][0]["segments"][0]["row_spacing"].pop("pitch_m"), "MISSING_FIELD"), (lambda d: d["modules"][0].update(v_mpp_v=60), "EQUIPMENT_DATA"),
    (lambda d: d["inverters"][0].update(v_mpp_max_v=1200), "EQUIPMENT_DATA"), (lambda d: d["studies"][0].update(weather_id="none"), "UNKNOWN_FILE"), (lambda d: d["designs"].append(copy.deepcopy(d["designs"][0])), "DUPLICATE_ID"),
    (lambda d: d["designs"][0]["zones"].append(d["designs"][0]["zones"][0] | {"id": "Y"}), "DOUBLE_OWNER"), (lambda d: d["operations"][0].update(grid=None, generator=None, battery=d["operations"][0]["battery"] | {"forms_island": False}), "NO_VOLTAGE"),
    (lambda d: d["operations"][0].update(tariff=None), "MISSING_FIELD"), (lambda d: d["site"].update(latitude_deg=120), "SCHEMA_INVALID"), (lambda d: d["inverters"][0]["efficiency"][0].update(points=[[50, 90], [51, 99]]), "EQUIPMENT_DATA"),
    (lambda d: d["operations"][0]["battery"].update(use="export_peak"), "MISSING_FIELD"), (lambda d: d["operations"][0].update(pump=PUMP | {"curve": [[0, 30, 0], [10, 35, 50]]}), "PUMP_CURVE"), (lambda d: d["operations"][0].update(pump=PUMP | {"static_head_m": 70}), "PUMP_CURVE"),
    (lambda d: d["inverters"][0].update(output="dc", s_ac_max_kva=100), "EQUIPMENT_DATA"), (_two_networks, "MIXED_OUTPUT")])
def test_documents_that_make_no_sense(change, code):
    d = document()
    change(d)
    found = validate_solar(d, {"weather": {"avg"}, "profile": set(), "picture": set()})
    assert found and code in {p.code for p in found} | ({"SCHEMA_INVALID"} if code == "SCHEMA_INVALID" else set())
    assert all(p.element_ref for p in found)
