"""Solar projects over HTTP: real files, real worker processes, the shipped example (Phase 4)."""
import copy
import json
import math
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qe_api.app import create_app
from qe_api.v1 import solar as solar_api

EXAMPLE = Path("examples/solar_mine")
BASE = "/api/v1/projects/mine"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    root = tmp_path_factory.mktemp("projects")
    shutil.copytree(EXAMPLE, root / "mine")
    return TestClient(create_app(root), base_url="http://127.0.0.1")


@pytest.fixture(scope="module")
def solved(client):
    started = client.post(f"{BASE}/solar/runs", json={"study_id": "ground"})
    assert started.status_code == 202, started.json()
    run_id = started.json()["run_id"]
    lines = [json.loads(x[6:]) for x in client.get(f"{BASE}/runs/{run_id}/events").text.splitlines() if x.startswith("data: ")]
    assert lines[-1]["type"] == "finished" and lines[-1]["envelope"]["lifecycle"] == "completed", lines[-1]
    assert any(x["type"] == "progress" and 0 < x["done"] < 100 for x in lines)
    return run_id


def document(client):
    return client.get(BASE).json()["documents"]["solar"]


def test_result_is_stored_and_complete(client, solved):
    listed = client.get(f"{BASE}/solar/studies/ground/runs").json()["runs"]
    assert listed[0]["envelope"]["run_id"] == solved and listed[0]["freshness"] == "current" and listed[0]["totals"]["energy_kwh"] > 0
    run = client.get(f"{BASE}/solar/studies/ground/runs/{solved}").json()
    r = run["result"]
    assert run["freshness"] == "current" and len(r["series"]["columns"]["meter_kw"]) == 8760 and len(r["drawing"]["modules"]) == len(r["modules"]["light_left_percent"])
    assert r["operation"]["money"]["currency"] == "USD" and r["operation"]["energy"]["exported_kwh"] == 0
    assert client.get(f"{BASE}/solar/studies/trackers/runs").json()["runs"] == []
    assert client.get(f"{BASE}/solar/studies/none/runs").status_code == 404


def test_exports(client, solved):
    at = f"{BASE}/solar/studies/ground/runs/{solved}/export?format="
    text = client.get(at + "markdown").text
    for part in ("# Solar study: Rows on the ground", "## Where the energy goes", "## Strings against the limits", "### Bill", "## What this study leaves out", solved):
        assert part in text
    energy = client.get(f"{BASE}/solar/studies/ground/runs/{solved}").json()["result"]["totals"]["energy_kwh"]
    assert f"| Energy at the meter | {energy:,.0f} | kWh |" in text
    assert client.get(at + "pdf").content[:5] == b"%PDF-"
    table = client.get(at + "csv").text.splitlines()
    assert len(table) == 8761 and table[0].startswith("start_utc,light_level_ground_w_m2,light_modules_w_m2,air_deg_c,") and table[1].startswith("2024-12-31T22:00:00Z,")
    k = table[0].split(",").index("meter_kw")
    assert sum(float(x.split(",")[k]) for x in table[1:]) == pytest.approx(energy, rel=1e-4)
    svg = client.get(at + "svg").text
    assert svg.startswith("<svg") and "Transformer 800 kVA" in svg


def test_layout_drawing_has_every_module_in_its_place(client, solved):
    text = client.get(f"{BASE}/solar/studies/ground/runs/{solved}/export?format=dxf").text
    lines = text.splitlines()
    pairs = [(int(a), b) for a, b in zip(lines[::2], lines[1::2], strict=True)]
    assert pairs[-1] == (0, "EOF")
    shapes, here = [], None
    for code, value in pairs:
        if code == 0:
            if value == "POLYLINE":
                here = {"points": []}
                shapes.append(here)
            elif value == "VERTEX":
                here["points"].append([0, 0])
            elif value != "SEQEND":
                here = None
        elif here is not None:
            if code == 8:
                here["layer"] = value
            elif here["points"] and code in (10, 20):
                here["points"][-1][code // 10 - 1] = float(value)
    r = client.get(f"{BASE}/solar/studies/ground/runs/{solved}").json()["result"]
    modules = [s for s in shapes if s["layer"].startswith("MODULE")]
    assert len(modules) == len(r["drawing"]["modules"])
    for s in modules[:50]:
        p = s["points"]
        sides = [((p[i][0] - p[i - 1][0]) ** 2 + (p[i][1] - p[i - 1][1]) ** 2) ** 0.5 for i in range(4)]
        assert sorted(sides) == pytest.approx([1.134, 1.134, 2.278 * 0.9659258, 2.278 * 0.9659258], abs=2e-3)  # 15 degrees of tilt, seen from above
    assert {s["layer"] for s in shapes} >= {"AREA", "OBSTACLE", "STRING", "INVERTER", "METER"}
    assert [s for s in shapes if s["layer"] == "AREA"][0]["points"] == document(client)["data"]["designs"][0]["segments"][0]["polygon"]


def test_power_goes_into_the_network(client, solved):
    """The demand of the mill and the sun of the same hour, then a load flow with both."""
    answer = client.post(f"{BASE}/solar/to-network", json={"study_id": "ground", "run_id": solved, "terminal_id": "lv"}).json()
    g = answer["generator"]
    r = client.get(f"{BASE}/solar/studies/ground/runs/{solved}").json()["result"]
    c, k = r["series"]["columns"], answer["interval"]
    assert c["meter_kw"][k] == max(x for x, on in zip(c["meter_kw"], c["grid_on"], strict=True) if on) and g["p_mw"] == pytest.approx((c["meter_kw"][k] - c["not_made_kw"][k] + c["discharged_kw"][k] - c["charged_kw"][k]) / 1000, abs=1e-5) and answer["grid_on"]
    network = answer["network"]
    documents = client.get(BASE).json()["documents"]
    assert documents["network"]["data"]["static_generators"] == []  # nothing was saved yet
    assert client.put(f"{BASE}/documents/network", json={"etag": documents["network"]["etag"], "data": network}).status_code == 200
    started = client.post(f"{BASE}/runs", json={"case_id": "base-case", "command_id": "load-flow"}).json()
    client.get(f"{BASE}/runs/{started['run_id']}/events")
    flow = client.get(f"{BASE}/cases/base-case/runs/{started['run_id']}").json()["result"]
    assert flow["status"] == "converged"
    supply = next(s for s in flow["sources"] if s["node_id"] == "mv")
    assert 0 < supply["p_mw"] - (0.42 - g["p_mw"]) < 0.01  # the mill less the sun, and the losses of the transformer
    # Twice the same plant replaces itself.
    again = client.post(f"{BASE}/solar/to-network", json={"study_id": "ground", "run_id": solved, "terminal_id": "lv", "moment": "highest_import"}).json()
    assert len(again["network"]["static_generators"]) == 1 and again["demand_kw"] > 0
    assert client.post(f"{BASE}/solar/to-network", json={"study_id": "ground", "run_id": solved, "terminal_id": "none"}).status_code == 422


def test_series_over_http(client):
    started = client.post(f"{BASE}/solar/series", json={"study_id": "trackers", "parameter": "pitch_m", "values": [7, 5, 7]})
    assert started.status_code == 202, started.json()
    run_id = started.json()["run_id"]
    lines = [json.loads(x[6:]) for x in client.get(f"{BASE}/runs/{run_id}/events").text.splitlines() if x.startswith("data: ")]
    assert lines[-1]["envelope"]["lifecycle"] == "completed", lines[-1]
    result = client.get(f"{BASE}/solar/studies/trackers/series/{run_id}").json()["result"]
    assert [r["value"] for r in result["rows"]] == [5, 7] and result["currency"] == "USD"
    for row, kept in zip(result["rows"], result["working"], strict=True):
        assert kept["value"] == row["value"] and len(kept["steps"]) > 8 and all(x["source"]["citation"] for x in kept["steps"])
        assert kept["bill"]["before"]["total"] - kept["bill"]["after"]["total"] == pytest.approx(row["saving"])
    assert client.get(f"{BASE}/solar/studies/trackers/runs").json()["runs"] == []  # a series is not a result of the study
    assert client.post(f"{BASE}/solar/series", json={"study_id": "trackers", "parameter": "pitch_m", "values": [5]}).status_code == 422
    assert client.get(f"{BASE}/solar/studies/trackers/series/none").status_code == 404


@pytest.mark.parametrize(("parameter", "values", "named"), [("dc_ac_ratio", [0, 1], "0 is"), ("pitch_m", [5, -3, 0], "-3, 0"), ("tilt_deg", [10, 91], "91"), ("azimuth_deg", [0, 1e9], "1e+09"), ("tilt_deg", [10, float("nan")], "nan")])
def test_series_values_outside_the_field_are_named_before_the_run(client, parameter, values, named):
    refused = client.post(f"{BASE}/solar/series", content=json.dumps({"study_id": "ground", "parameter": parameter, "values": values}), headers={"content-type": "application/json"})
    assert refused.status_code == 422, refused.text
    found = refused.json()["diagnostics"][0]
    assert found["code"] == "VALUE_RANGE" and named in found["message"] and parameter in found["element_ref"]["field"] and found["element_ref"]["element_id"] == "ground"


def test_preview_and_problems(client):
    data = document(client)["data"]
    answer = client.post(f"{BASE}/solar/preview", json={"data": data, "design_id": "trackers"}).json()
    assert answer["drawing"]["module_count"] > 300 and answer["drawing"]["zones"][0]["strings"] > 0
    wrong = copy.deepcopy(data)
    wrong["designs"][0]["segments"][0]["row_spacing"] = {"mode": "pitch", "pitch_m": 2}
    answer = client.post(f"{BASE}/solar/preview", json={"data": wrong, "design_id": "ground"}).json()
    assert answer["drawing"] is None and answer["diagnostics"][0]["element_ref"]["element_id"] == "field"


def test_two_limits_and_an_aged_plant_keep_one_story(client):
    """A limit in the conditions, a smaller one for export, and the tenth year: every hour must still add up, and no generator is negative."""
    documents = document(client)
    data = copy.deepcopy(documents["data"])
    data["conditions"][0] |= {"year": 10, "yearly_loss_percent": 2}
    data["conditions"][0]["delivery"] |= {"grid_limit_kw": 250}
    data["operations"][0]["grid"] |= {"export_limit_kw": 30}
    data["operations"][0]["demand"] |= {"weekday_kw": [20] * 24, "weekend_kw": None}
    data["operations"][0]["battery"] = data["operations"][0]["generator"] = None
    etag = client.put(f"{BASE}/documents/solar", json={"etag": documents["etag"], "data": data}).json()["etag"]
    run_id = client.post(f"{BASE}/solar/runs", json={"study_id": "ground"}).json()["run_id"]
    client.get(f"{BASE}/runs/{run_id}/events")
    r = client.get(f"{BASE}/solar/studies/ground/runs/{run_id}").json()["result"]
    c = r["series"]["columns"]
    for sun, imported, served, exported, not_made, lost in zip(*(c[k] for k in ("meter_kw", "imported_kw", "served_kw", "exported_kw", "not_made_kw", "no_voltage_kw")), strict=True):
        assert max(sun, 0) + imported == pytest.approx(served + exported + not_made + lost, abs=0.005)
    assert max(c["meter_kw"]) == 250 and r["operation"]["energy"]["sun_kwh"] == pytest.approx(sum(max(x, 0) for x in c["meter_kw"]), rel=1e-4)
    assert r["operation"]["years"][0]["sun_kwh"] > r["operation"]["energy"]["sun_kwh"]  # the money starts with a new plant
    answer = client.post(f"{BASE}/solar/to-network", json={"study_id": "ground", "run_id": run_id, "terminal_id": "lv"}).json()
    assert answer["generator"]["p_mw"] == pytest.approx(0.050, abs=1e-4)  # 20 kW used and 30 kW sent out
    assert client.put(f"{BASE}/documents/solar", json={"etag": etag, "data": documents["data"]}).status_code == 200


def test_stored_calculation_can_be_followed(client, solved):
    """Equation, numbers, source: worked out here from what the API gives, without the engine."""
    r = client.get(f"{BASE}/solar/studies/ground/runs/{solved}").json()["result"]
    steps = {x["equation"].split(" = ")[0]: x for x in r["working"]}
    assert {"DNI", "G_direct", "G", "G_cell", "T_cell", "I", "P_string", "P_cable", "P_ac", "P_meter"} <= set(steps)
    v = lambda name: {k: x["value"] for k, x in steps[name]["substitutions"].items()}  # noqa: E731
    n = v("DNI")
    assert (n["GHI"] - n["DHI"]) / math.sin(math.radians(n["h"])) == pytest.approx(steps["DNI"]["result"]["value"])
    n = v("I")
    i = steps["I"]["result"]["value"]
    assert n["I_light"] - n["I_dark"] * math.expm1((n["V"] + i * n["Rs"]) / n["a"]) - (n["V"] + i * n["Rs"]) / n["Rsh"] == pytest.approx(i, abs=1e-6)
    n = v("P_meter")
    assert n.pop("P_ac") - sum(n.values()) == pytest.approx(max(r["series"]["columns"]["meter_kw"]), abs=2e-3)
    assert all(x["source"]["citation"] and x["source"]["locator"] for x in r["working"])
    assert "## How it was calculated" in client.get(f"{BASE}/solar/studies/ground/runs/{solved}/export?format=markdown").text


def freshness(client, run_id):
    return next(r["freshness"] for r in client.get(f"{BASE}/solar/studies/ground/runs").json()["runs"] if r["envelope"]["run_id"] == run_id)


def test_change_makes_results_old(client, solved):
    documents = document(client)
    data = copy.deepcopy(documents["data"])
    data["studies"][0]["name"] = "Another name"
    etag = client.put(f"{BASE}/documents/solar", json={"etag": documents["etag"], "data": data}).json()["etag"]
    assert freshness(client, solved) == "current"
    data["designs"][0]["segments"][0]["tilt_deg"] = 16
    etag = client.put(f"{BASE}/documents/solar", json={"etag": etag, "data": data}).json()["etag"]
    assert freshness(client, solved) == "stale"
    refused = client.get(f"{BASE}/solar/studies/ground/runs/{solved}/export?format=pdf")
    assert refused.status_code == 409 and refused.json()["diagnostics"][0]["code"] == "STALE_RESULT"
    # The report of an old result names the place and the weather of that run, not those of today.
    before = documents["data"]["site"]
    data["site"] = data["site"] | {"name": "Moved away", "latitude_deg": -11.5, "design_temperatures": {"cold_cell_c": -9, "hot_cell_c": 81}}
    etag = client.put(f"{BASE}/documents/solar", json={"etag": etag, "data": data}).json()["etag"]
    old = client.get(f"{BASE}/solar/studies/ground/runs/{solved}/export?format=markdown&allow_stale=true").text
    assert "historical" in old and "Moved away" not in old and "-11.5" not in old and "hottest cell 81" not in old
    assert f"Site: {before['name']}, latitude {before['latitude_deg']:.4f}" in old and f"Coldest cell {before['design_temperatures']['cold_cell_c']:g} degC" in old
    assert client.put(f"{BASE}/documents/solar", json={"etag": etag, "data": documents["data"]}).status_code == 200


def test_files(client, monkeypatch):
    rows = "\n".join(f"2025-{m:02d}-{d:02d}T{h:02d}:00,{40 + h}" for m, days in zip(range(1, 13), (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), strict=True) for d in range(1, days + 1) for h in range(24))
    added = client.post(f"{BASE}/solar/files", json={"id": "meter", "name": "Meter of the mill", "kind": "profile", "text": "time,kw\n" + rows, "time_zone": "Africa/Lusaka"})
    assert added.status_code == 201 and added.json()["days"] == 365 and added.json()["highest_kw"] == 63
    assert client.post(f"{BASE}/solar/files", json={"id": "meter", "name": "x", "kind": "profile", "text": "time,kw\n" + rows}).status_code == 409
    assert client.post(f"{BASE}/solar/files", json={"id": "../x", "name": "x", "kind": "profile", "text": "time,kw\n" + rows}).status_code == 422
    bad = client.post(f"{BASE}/solar/files", json={"id": "bad", "name": "x", "kind": "weather", "text": "nothing"})
    assert bad.status_code == 422 and bad.json()["diagnostics"][0]["code"] == "FILE_REFUSED"
    dot = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M8AAAMBAQAY3Y2wAAAAAElFTkSuQmCC"
    assert client.post(f"{BASE}/solar/files", json={"id": "photo", "name": "Plan", "kind": "picture", "text": f"1.5|data:image/png;base64,{dot}"}).json()["aspect"] == 1.5
    assert client.post(f"{BASE}/solar/files", json={"id": "photo2", "name": "Plan", "kind": "picture", "text": "1|data:text/html;base64,AAAA"}).status_code == 422
    assert client.post(f"{BASE}/solar/files/photo/remove").json() == {"removed": "photo"}
    assert client.post(f"{BASE}/solar/files/average-days/remove").status_code == 409
    codes = {d["code"] for d in client.post(f"{BASE}/solar/files/average-days/check", json={"data": document(client)["data"]}).json()["diagnostics"]}
    assert codes == {"WEATHER_AVERAGE", "WEATHER_WIND"}
    elsewhere = copy.deepcopy(document(client)["data"])
    elsewhere["site"] |= {"longitude_deg": -150}
    assert client.post(f"{BASE}/solar/files/average-days/check", json={"data": elsewhere}).json()["diagnostics"][0]["severity"] == "error"


def test_pvgis_is_asked_for_the_place_only(client, monkeypatch):
    asked = []

    def answer(url):
        asked.append(url)
        hours = [{"time(UTC)": f"2010{m:02d}{d:02d}:{h:02d}00", "T2m": 20, "G(h)": 0.0, "Gd(h)": 0.0, "WS10m": 1} for m, days in zip(range(1, 13), (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), strict=True) for d in range(1, days + 1) for h in range(24)]
        return json.dumps({"inputs": {"location": {"latitude": -12.5, "longitude": 28.2, "elevation": 1250}}, "outputs": {"tmy_hourly": hours}})

    monkeypatch.setattr(solar_api, "fetch", answer)
    added = client.post(f"{BASE}/solar/pvgis", json={"id": "pvgis", "name": "PVGIS", "latitude_deg": -12.5, "longitude_deg": 28.2})
    assert added.status_code == 201 and added.json()["nature"] == "typical_year"
    assert re.fullmatch(r"https://re\.jrc\.ec\.europa\.eu/api/v5_3/tmy\?lat=-12\.5&lon=28\.2&outputformat=json", asked[0])

    def gone(url):
        raise OSError("no route")

    monkeypatch.setattr(solar_api, "fetch", gone)
    failed = client.post(f"{BASE}/solar/pvgis", json={"id": "again", "name": "PVGIS", "latitude_deg": -12.5, "longitude_deg": 28.2})
    assert failed.status_code == 502 and "Download the file" in failed.json()["diagnostics"][0]["message"]


def test_equipment(client):
    found = client.get("/api/v1/solar/equipment/modules?words=canadian+320").json()
    assert found["total"] > 0
    m = client.get(f"/api/v1/solar/equipment/modules/{found['rows'][0]['name']}").json()
    assert m["value"]["p_mpp_w"] > 0 and m["notes"]
    assert client.get("/api/v1/solar/equipment/inverters/none").status_code == 404
    assert client.post("/api/v1/solar/equipment-file", json={"kind": "pan", "text": "nothing"}).status_code == 422


def test_unknown_weather_is_refused_before_the_run(client):
    documents = document(client)
    data = copy.deepcopy(documents["data"])
    data["studies"][1]["weather_id"] = "gone"
    etag = client.put(f"{BASE}/documents/solar", json={"etag": documents["etag"], "data": data}).json()["etag"]
    refused = client.post(f"{BASE}/solar/runs", json={"study_id": "trackers"})
    assert refused.status_code == 422 and refused.json()["diagnostics"][0]["code"] == "UNKNOWN_FILE"
    assert client.put(f"{BASE}/documents/solar", json={"etag": etag, "data": documents["data"]}).status_code == 200


@pytest.mark.parametrize("zone", ["Africa/NotAZone", "Africa", "../etc/passwd"])
def test_unknown_time_zone_is_named_and_never_ends_the_program(tmp_path, zone):
    """Finding of the review of PR 103: such a name passed the check, then the preview gave HTTP 500 and a study died in its worker."""
    shutil.copytree(EXAMPLE, tmp_path / "mine")
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1", raise_server_exceptions=False) as client:
        documents = document(client)
        data = copy.deepcopy(documents["data"])
        data["site"]["time_zone"] = zone
        project = {"data": data}
        answers = [client.put(f"{BASE}/documents/solar", json={"etag": documents["etag"], "data": data}),
                   client.post(f"{BASE}/solar/preview", json=project | {"design_id": "ground"}), client.post(f"{BASE}/solar/files/average-days/check", json=project)]
        # A project that was stored before this rule existed, or was changed by hand.
        stored = tmp_path / "mine" / "solar.json"
        stored.write_text(json.dumps(json.loads(stored.read_text(encoding="utf-8")) | {"site": data["site"]}), encoding="utf-8")
        assert document(client)["data"]["site"]["time_zone"] == zone  # it still opens, so that the name can be corrected
        answers += [client.post(f"{BASE}/solar/runs", json={"study_id": "ground"}), client.post(f"{BASE}/solar/series", json={"study_id": "ground", "parameter": "tilt_deg", "values": [10, 20]})]
        for answer in answers:
            assert answer.status_code < 500, answer.text
            found = [d for d in answer.json()["diagnostics"] if d["code"] == "UNKNOWN_TIME_ZONE"]
            assert found and found[0]["severity"] == "error" and zone in found[0]["message"], answer.json()
            assert found[0]["element_ref"]["element_id"] == "site" and "time_zone" in json.dumps(found[0]["element_ref"])
        table = client.post(f"{BASE}/solar/files", json={"id": "meter", "name": "Meter", "kind": "profile", "text": "time,kw\n2025-01-01T00:00,1\n2025-01-01T01:00,2", "time_zone": zone})
        assert table.status_code == 422 and "Unknown time zone" in table.json()["diagnostics"][0]["message"]


def test_new_projects_have_an_empty_solar_part(client):
    client.post("/api/v1/projects", json={"name": "fresh", "frequency_hz": 50})
    value = client.get("/api/v1/projects/fresh").json()["documents"]["solar"]
    assert value["etag"] == "" and value["data"]["designs"] == []
    assert client.put("/api/v1/projects/fresh/documents/solar", json={"etag": "", "data": value["data"]}).status_code == 200
