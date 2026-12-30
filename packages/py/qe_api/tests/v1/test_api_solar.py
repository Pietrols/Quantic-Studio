"""Solar projects over HTTP: real files, real worker processes, the shipped example (Phase 4)."""
import copy
import hashlib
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


def test_archive_of_a_run_is_calculated_again(client, solved):
    """Out of one project and into the check of another empty one, over HTTP and with a real worker. A changed number is named."""
    import base64
    import io
    from zipfile import ZipFile
    at = f"{BASE}/solar/studies/ground/runs/{solved}/export?format=archive"
    data = client.get(at).content
    assert data[:2] == b"PK" and client.get(at).headers["content-type"] == "application/zip"
    assert client.post("/api/v1/projects", json={"name": "elsewhere", "frequency_hz": 50}).status_code == 201
    def check(raw):
        started = client.post("/api/v1/projects/elsewhere/solar/replay", json={"data": base64.b64encode(raw).decode()})
        if started.status_code != 202:
            return started
        run_id = started.json()["run_id"]
        client.get(f"/api/v1/projects/elsewhere/runs/{run_id}/events")
        return client.get(f"/api/v1/projects/elsewhere/solar/replay/{run_id}").json()
    fine = check(data)
    assert fine["result"]["same"] and fine["envelope"]["limit_assessment"] == "passed" and fine["result"]["run_id"] == solved
    with ZipFile(io.BytesIO(data)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    result, manifest = json.loads(parts["result.json"]), json.loads(parts["manifest.json"])
    result["operation"]["bill"]["saving"] += 1000
    parts["result.json"] = json.dumps(result).encode()
    manifest["sha256"]["result.json"] = hashlib.sha256(parts["result.json"]).hexdigest()
    parts["manifest.json"] = json.dumps(manifest).encode()
    forged = io.BytesIO()
    with ZipFile(forged, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    found = check(forged.getvalue())
    assert not found["result"]["same"] and [d["path"] for d in found["result"]["differences"]] == ["operation.bill.saving"] and found["envelope"]["limit_assessment"] == "violated"
    assert check(b"nothing").json()["diagnostics"][0]["code"] == "ARCHIVE_REFUSED"
    assert client.get("/api/v1/projects/elsewhere").json()["documents"]["solar"]["data"]["designs"] == [] and client.get("/api/v1/projects/elsewhere/solar/replay/none").status_code == 404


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
    gone = client.get(f"{BASE}/solar/studies/ground/runs/{solved}/export?format=archive&allow_stale=true")
    assert gone.status_code == 409 and "inputs of this run are gone" in gone.json()["diagnostics"][0]["message"]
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


def test_new_parts_over_http(client):
    """Pump, power factor, uneven ground and rights of the weather go through the service, the stored result, the report and the network."""
    doc = document(client)
    value = copy.deepcopy(doc["data"])
    design = next(d for d in value["designs"] if d["id"] == "ground") | {"id": "hill", "name": "On a hill", "ground": [[-100.0, -100.0, 0.0], [200.0, -100.0, 24.0], [200.0, 200.0, 24.0], [-100.0, 200.0, 0.0]]}
    area = max(design["segments"], key=lambda s: len(s["polygon"]))
    conditions = copy.deepcopy(value["conditions"][0]) | {"id": "factor", "name": "Power factor"}
    conditions["delivery"] |= {"power_factor": 0.9, "reactive": "take", "grid_limit_kw": None}
    curve = [[0, 60, 0], [40, 55, 60], [80, 42, 74], [120, 18, 55]]
    pump = {"name": "Return water", "use": "fill", "tank_m3": 600, "first_percent": 60, "alarm_percent": 20, "flow_m3_h": [35] * 24, "month_factor": [1] * 12, "static_head_m": 25, "friction_head_m": 12, "rated_m3_h": 80, "curve": curve, "count": 1, "motor_efficiency_percent": 92, "speed": "variable", "own_drive": False}
    operation = copy.deepcopy(value["operations"][0]) | {"id": "pumps", "name": "With a pump", "pump": pump, "money": None}
    operation["demand"] |= {"weekday_kw": [90.0] * 24, "weekend_kw": None}  # less than the sun at noon, and nothing may be exported
    operation["grid"]["export_limit_kw"] = 0
    weather = client.get(f"{BASE}/solar/files/{value['studies'][0]['weather_id']}").json()
    lines = ["time,ghi,air_c"] + [f"2025-06-{d:02d}T{h:02d}:00,{weather['ghi'][(d + 150) * 24 + h]},{weather['air_c'][(d + 150) * 24 + h]}" for d in range(1, 9) for h in range(24)]
    assert weather["start_utc"] == "2024-12-31T22:00:00Z"  # local midnight, so index and local hour agree
    added = client.post(f"{BASE}/solar/files", json={"id": "bought", "name": "Bought", "kind": "weather", "text": "\n".join(lines), "time_zone": "Africa/Lusaka", "rights": "own_use"})
    assert added.status_code == 201 and added.json()["rights"] == "own_use", added.json()
    value["designs"].append(design)
    value["conditions"].append(conditions)
    value["operations"].append(operation)
    value["studies"].append({"id": "hill", "name": "Hill", "design_id": "hill", "conditions_id": "factor", "weather_id": "bought", "operation_id": "pumps"})
    assert client.put(f"{BASE}/documents/solar", json={"etag": doc["etag"], "data": value}).status_code == 200
    run_id = client.post(f"{BASE}/solar/runs", json={"study_id": "hill"}).json()["run_id"]
    client.get(f"{BASE}/runs/{run_id}/events")
    run = client.get(f"{BASE}/solar/studies/hill/runs/{run_id}").json()
    r = run["result"]
    assert r is not None, run["envelope"]
    heights = {m[8] for m in r["drawing"]["modules"] if m[0].startswith(area["id"] + "/")}
    assert max(heights) - min(heights) > 2  # 8 percent of slope over the field
    c, w = r["series"]["columns"], r["operation"]["water"]
    assert w["moved_m3"] == pytest.approx(sum(c["water_m3_h"]), rel=1e-3) and w["moved_m3"] - 35 * 192 + w["missing_m3"] - w["overflow_m3"] == pytest.approx(w["last_m3"] - w["first_m3"], abs=0.5)
    at = f"{BASE}/solar/studies/hill/runs/{run_id}/export?format="
    head = client.get(at + "csv").text.splitlines()[0].split(",")
    assert "light_level_ground_w_m2" not in head and "air_deg_c" not in head and "meter_kw" in head and "tank_m3" in head
    assert client.get(at + "archive").json()["diagnostics"][0]["code"] == "WEATHER_RIGHTS"
    text = client.get(at + "markdown").text
    for part in ("### Water", "For own use only", "0.9, take reactive power", "The ground is given by 4 points"):
        assert part in text
    terminal = client.get(BASE).json()["documents"]["network"]["data"]["terminals"][0]["id"]
    answer = client.post(f"{BASE}/solar/to-network", json={"study_id": "hill", "run_id": run_id, "terminal_id": terminal}).json()
    # Only what leaves the inverters carries reactive power: in most hours of this plant nobody takes all of the sun, and nothing may be exported.
    coupled, held_back = operation["battery"]["coupling"] == "dc", 0
    for k in [answer["interval"], *range(6, 192, 5)]:
        q = client.post(f"{BASE}/solar/to-network", json={"study_id": "hill", "run_id": run_id, "terminal_id": terminal, "moment": k}).json()["generator"]["q_mvar"]
        out = c["served_kw"][k] + c["exported_kw"][k] + c["dumped_kw"][k] - c["imported_kw"][k] - c["generated_kw"][k] if coupled else c["meter_kw"][k] - c["not_made_kw"][k] - c["no_voltage_kw"][k]
        way = c["inverter_kw"][k] / c["meter_kw"][k] if c["meter_kw"][k] > 0 else 1
        assert q == pytest.approx(-max(0, out) * way * math.sqrt(1 - 0.81) / 0.9 / 1000, abs=2e-5), k
        held_back += c["meter_kw"][k] > 0 and max(0, out) < 0.9 * c["meter_kw"][k]
    assert held_back > 3

    # A meter that reads 5 percent less than the study, on the same dates.
    meter = "\n".join(["time,kw"] + [f"2025-06-{1 + k // 24:02d}T{k % 24:02d}:00,{0.95 * max(0, x)}" for k, x in enumerate(c["meter_kw"])])
    assert r["series"]["start_utc"].startswith("2025-05-31T22:00:00")
    assert client.post(f"{BASE}/solar/files", json={"id": "mill-meter", "name": "Meter", "kind": "profile", "text": meter, "time_zone": "Africa/Lusaka"}).status_code == 201
    ask = {"study_id": "hill", "run_id": run_id, "profile_id": "mill-meter"}
    beside = client.post(f"{BASE}/solar/compare", json=ask).json()
    assert beside["same_dates"] and beside["difference_percent"] == pytest.approx(100 * (1 / 0.95 - 1), abs=0.01) and beside["hourly"]["hours_apart"] == 0
    assert client.post(f"{BASE}/solar/compare", json=ask | {"profile_id": "bought"}).status_code == 422
    now = document(client)
    assert client.put(f"{BASE}/documents/solar", json={"etag": now["etag"], "data": doc["data"]}).status_code == 200


def test_sketch_from_a_cad_file(client):
    text = "\n".join(["0", "SECTION", "2", "ENTITIES", "0", "LWPOLYLINE", "8", "ROOF", "70", "1", "10", "0", "20", "0", "10", "20", "20", "0", "10", "20", "20", "9", "0", "ENDSEC", "0", "EOF", ""])
    r = client.post("/api/v1/solar/sketch", json={"text": text}).json()
    assert r["shapes"] == [{"layer": "ROOF", "closed": True, "points": [[0, 0], [20, 0], [20, 9]]}] and not r["unit_known"]
    assert client.post("/api/v1/solar/sketch", json={"text": text, "unit_m": 0.3048}).json()["shapes"][0]["points"][1] == [6.096, 0]
    large = text.replace("0\nENDSEC", "0\nTEXT\n1\n" + "x" * 3_000_000 + "\n0\nENDSEC")  # real drawings are larger than the usual limit of 2 MB
    assert client.post("/api/v1/solar/sketch", json={"text": large}).status_code == 200
    refused = client.post("/api/v1/solar/sketch", json={"text": "no drawing\nat all"})
    assert refused.status_code == 422 and "DXF" in refused.json()["diagnostics"][0]["message"]
