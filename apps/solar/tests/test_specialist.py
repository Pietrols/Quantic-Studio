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
