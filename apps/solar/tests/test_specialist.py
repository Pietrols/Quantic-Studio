import json

import pytest

from apps.solar.batch import batch
from apps.solar.engine import simulate
from apps.solar.specialist import Sizing
from apps.solar.tests.test_design import Study, demo


def island():
    return {
        "bus": "regulated_dc",
        "supply_efficiency": 1,
        "bus_voltage_v": 100,
        "bus_current_limit_a": 30,
        "pump": {
            "source": "Fictional fixed-head curve",
            "head_m": 20,
            "capacity_m3": 4,
            "opening_m3": 0,
            "withdrawal_m3h": 1,
            "curve_kw_m3h": [[0, 0], [1, 2], [2, 3]],
        },
    }


def test_tank():
    data = demo() | {"island": island()}
    r = simulate(Study.model_validate(data))
    a = r["analyses"]["standalone"]
    assert a["unmet_m3"] == 2
    assert a["pumped_m3"] == 2
    assert a["pump_kwh"] == 1
    assert a["unmet_kwh"] == 3
    assert a["closing_m3"] == 0
    data["island"]["pump"]["curve_kw_m3h"] = [[0, 0], [1, 0]]
    with pytest.raises(ValueError, match="increase"):
        Study.model_validate(data)


def test_preliminary():
    sizing = Sizing(monthly_demand_kwh=[100] * 12, monthly_specific_kwh_kwp=[50] * 12)
    assert sizing.estimate()["minimum_kwp_by_month"] == [2] * 12


def test_batch(tmp_path):
    a = demo()
    denied = demo()
    denied["resource"]["redistribute"] = False
    log = batch([a, {}, a, denied, a], tmp_path / "jobs", [2])
    assert [v["status"] for v in log] == [
        "complete",
        "failed",
        "cancelled",
        "failed",
        "complete",
    ]
    assert log[0]["run_id"] == log[4]["run_id"]
    assert not (tmp_path / "jobs/3").exists()
    r = json.loads((tmp_path / "jobs/4/report.json").read_bytes())
    assert r["inputs"]["design"] == Study.model_validate(a).design.model_dump()


def test_runtime_batch_cancel_and_continue(tmp_path, monkeypatch):
    import importlib

    module = importlib.import_module("apps.solar.batch")
    cancelled = set()
    actual = module.simulate
    calls = 0

    def simulated(study, progress):
        nonlocal calls
        calls += 1
        if calls == 1:
            cancelled.add(0)
            progress(1, 4)
        return actual(study, progress)

    monkeypatch.setattr(module, "simulate", simulated)
    folder = tmp_path / "jobs"
    log = batch([demo(), demo()], folder, should_cancel=cancelled.__contains__)
    assert [row["status"] for row in log] == ["cancelled", "complete"]
    assert not (folder / "0").exists()
    assert (folder / "1/report.pdf").exists()
    assert json.loads((folder / "manifest.json").read_text()) == log


def test_cancel_during_export_never_publishes_partial_results(tmp_path, monkeypatch):
    import importlib

    module = importlib.import_module("apps.solar.batch")
    cancelled = False
    actual = module.export

    def exported(*args):
        nonlocal cancelled
        cancelled = True
        return actual(*args)

    monkeypatch.setattr(module, "export", exported)
    folder = tmp_path / "jobs"
    log = batch([demo()], folder, should_cancel=lambda _: cancelled)
    assert log == [{"index": 0, "status": "cancelled"}]
    assert list(folder.iterdir()) == [folder / "manifest.json"]
