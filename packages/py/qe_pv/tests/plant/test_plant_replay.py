"""An archived run that is calculated again: the same is found the same, and nothing false gets through (Phase 4)."""
import copy
import hashlib
import io
import json
import random
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest
from qe_core.validation import validate
from qe_pv.adapters.pvlib.weather import average_days
from qe_pv.plant.replay import ReplayError, differences, pack, report, unpack
from qe_pv.plant.study import run
from test_plant_study import document
from test_plant_weather import AIR, GHI

ENVELOPE = {"run_id": "run-1", "input_hash": "x" * 64, "engine": "qe_pv.plant", "engine_version": "1"}


@pytest.fixture(scope="module")
def made():
    d = document()
    d["designs"].append(copy.deepcopy(d["designs"][0]) | {"id": "other"})  # what the study does not use stays at home
    d["site"]["underlay"] = None
    weather = average_days("Kitwe", "avg", d["site"], GHI, AIR, 12)
    files = {"avg": json.dumps(weather).encode()}
    from qe_core.solar import resolve
    result, _ = run(resolve(d, "S"), weather)
    result = json.loads(json.dumps(result))
    return d, files, result, pack(d, "S", files, result, ENVELOPE)


def again(found):
    return report(found["result"], run(found["design"], found["files"][found["weather_id"]], {})[0], found["manifest"])


def rebuilt(data, honest=True, add=(), packed=False, **change):
    """The same archive with some files changed by a function, and with hashes that fit again, as a forger would do it."""
    with ZipFile(io.BytesIO(data)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    for name, new in change.items():
        name = {"solar": "solar.json", "result": "result.json", "weather": "solar/avg.json", "manifest": "manifest.json"}[name]
        value = json.loads(parts[name])
        new(value)
        parts[name] = json.dumps(value).encode()
    parts |= dict(add)
    if honest:
        manifest = json.loads(parts["manifest.json"])
        manifest["sha256"] = {n: hashlib.sha256(b).hexdigest() for n, b in parts.items() if n != "manifest.json"}
        parts["manifest.json"] = json.dumps(manifest).encode()
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED if packed else ZIP_STORED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return out.getvalue()


def test_the_same_run_is_the_same(made):
    d, files, result, data = made
    found = unpack(data)
    with ZipFile(io.BytesIO(data)) as z:
        assert sorted(z.namelist()) == ["manifest.json", "result.json", "solar.json", "solar/avg.json"] and z.read("solar/avg.json") == files["avg"]
        assert [x["id"] for x in json.loads(z.read("solar.json"))["designs"]] == ["D"]
    r = again(found)
    assert r["same"] and r["count"] == 0 and r["energy_kwh"] == result["totals"]["energy_kwh"] and validate(r, "pv/solar-replay") == []


def test_a_forged_result_is_found_although_its_hashes_fit(made):
    def forge(result):
        result["totals"]["energy_kwh"] *= 1.02
        result["series"]["columns"]["meter_kw"][500] = 7.0
    r = again(unpack(rebuilt(made[3], result=forge)))
    assert not r["same"] and {"totals.energy_kwh", "series.columns.meter_kw.500"} == {x["path"] for x in r["differences"]} and r["count"] == 2 and validate(r, "pv/solar-replay") == []
    # Changed inputs beside the old result are found as well.
    r = again(unpack(rebuilt(made[3], solar=lambda p: p["designs"][0]["segments"][0].update(tilt_deg=16))))
    assert not r["same"] and r["count"] > 40 and len(r["differences"]) == 40
    # What JSON lets through, but no result can hold.
    r = again(unpack(rebuilt(made[3], result=lambda x: x["totals"].update(energy_kwh=float("nan"), yield_kwh_per_kw=10 ** 400))))
    assert not r["same"] and r["archived_energy_kwh"] is None and json.dumps(r, allow_nan=False)


def test_archives_that_are_refused(made):
    data = made[3]
    cases = [(b"no zip", "damaged"), (data[:-200], "damaged"), (rebuilt(data, honest=False, result=lambda r: r["totals"].update(energy_kwh=1)), "SHA-256"), (rebuilt(data, manifest=lambda m: m.update(format="quantic-solar-replay-v1")), "Unknown kind"),
             (rebuilt(data, add={"../evil.json": b"{}"}.items()), "unknown"), (rebuilt(data, add={"solar/a.json": b"{}", "solar/b.json": b"{}"}.items()), "unknown"), (rebuilt(data, add={"solar/a.json": b"{}"}.items()), "File a"),
             (rebuilt(data, solar=lambda p: p["studies"][0].update(weather_id="none")), "makes no sense"), (rebuilt(data, manifest=lambda m: m.update(study_id="T")), "one study"), (rebuilt(data, weather=lambda w: w["ghi"].__setitem__(5, 9e9)), "File avg")]
    for bad, says in cases:
        with pytest.raises(ReplayError, match=says):
            unpack(bad)


def test_any_damaged_byte_gives_a_reason_and_no_crash(made):
    """The packed content itself is damaged, not only the directory at the end (review of PR 102)."""
    rng = random.Random(4)
    small = rebuilt(made[3], packed=True, result=lambda r: r.pop("drawing"))
    refused = 0
    for _ in range(400):
        bad = bytearray(small)
        for _ in range(rng.choice([1, 3, 40])):
            bad[rng.randrange(len(bad))] = rng.randrange(256)
        try:
            unpack(bytes(bad))
        except ReplayError:
            refused += 1
    assert refused > 350


def test_true_and_false_are_no_numbers(made):
    """For Python True equals 1, so a list of them could pass for a list of powers (review of PR 102)."""
    assert differences([False, True], [0.0, 1.0]) == [("0", False, 0.0), ("1", True, 1.0)] and differences({"a": [[True]]}, {"a": [[1]]}) == [("a.0.0", True, 1)]
    r = again(unpack(rebuilt(made[3], result=lambda x: x["series"]["columns"].update(inverter_kw=[False if v == 0 else v for v in x["series"]["columns"]["inverter_kw"]]))))
    assert not r["same"] and r["count"] > 3000


def _spoil(value, rng):
    """One place anywhere in a JSON document gets another value, another type, or goes away."""
    spot = value
    while True:
        keys = list(spot) if isinstance(spot, dict) else range(min(len(spot), 40))
        key = rng.choice(list(keys))
        if isinstance(spot[key], (dict, list)) and spot[key] and rng.random() < 0.8:
            spot = spot[key]
            continue
        if isinstance(spot, dict) and rng.random() < 0.2:
            del spot[key]
        else:
            spot[key] = rng.choice([None, True, [], {}, [[]], "", "x", -1, 0, 1e300, float("nan"), float("inf"), 10 ** 400, [None], {"a": 1}])
        return


def test_archives_with_fitting_hashes_and_nonsense_inside(made):
    """A kind that is a list, a missing field, a number beyond all limits: a reason each time (review of PR 102)."""
    with pytest.raises(ReplayError, match="File avg"):
        unpack(rebuilt(made[3], weather=lambda w: w.update(kind=[])))
    rng, refused = random.Random(9), 0
    small = rebuilt(made[3], result=lambda r: [r.pop(k) for k in ("drawing", "series", "working")])
    for turn in range(900):
        part = rng.choice(["solar", "solar", "weather", "manifest"])
        try:
            found = unpack(rebuilt(small, **{part: lambda v: [_spoil(v, rng) for _ in range(rng.choice([1, 1, 3]))]}))
            json.dumps(found["design"], allow_nan=False)
        except ReplayError:
            refused += 1
        except Exception as exc:
            raise AssertionError(f"turn {turn}, {part}: {exc!r}") from exc
    assert refused > 300
    # The result is only compared, so nonsense in it is a difference and no reason to stop.
    d, _, result, _ = made
    old = {k: v for k, v in result.items() if k not in ("drawing", "series", "working")}
    for turn in range(400):
        bad = copy.deepcopy(old)
        for _ in range(rng.choice([1, 1, 4])):
            _spoil(bad, rng)
        try:
            text = report(bad, old, {"study_id": "S"} | ENVELOPE)
            plain = lambda x: json.dumps({k: v for k, v in x.items() if k != "engine_version"}, sort_keys=True)  # noqa: E731
            assert text["same"] == (plain(bad) == plain(old)), "a change that is not reported, or none that is"
            assert json.dumps(text, allow_nan=False) and validate(text, "pv/solar-replay") == []
        except Exception as exc:
            raise AssertionError(f"turn {turn}: {exc!r}") from exc


def test_size_and_rights(made, monkeypatch):
    from qe_pv.plant import replay
    monkeypatch.setitem(replay.LIMITS, "result.json", 1000)
    with pytest.raises(ReplayError, match="larger than"):
        unpack(made[3])
    d, files, result, _ = made
    own = {"avg": json.dumps(json.loads(files["avg"]) | {"rights": "own_use"}).encode()}
    with pytest.raises(ReplayError, match="own use only"):
        pack(d, "S", own, result, ENVELOPE)


def test_differences_by_hand():
    assert differences({"a": 1.0, "b": [1, 2]}, {"a": 1.0 + 1e-12, "b": [1, 2]}) == []
    assert differences({"a": 1, "b": [1, 2], "c": None}, {"a": 2, "b": [1], "d": 1}) == [("a", 1, 2), ("b.length", 2, 1), ("c", None, "missing"), ("d", "missing", 1)]
    assert differences({"a": True}, {"a": 1}) == [("a", True, 1)] and differences([{"x": "a"}], [{"x": "b"}]) == [("0.x", "a", "b")]
