"""The scheme of examples/power_protected and every number that docs/learning/protection-worked-example.md gives for it (WP-3.69)."""
import copy
import json
from pathlib import Path

import pytest
from qe_power.native.protection.anywhere import FaultPlace, amperes
from qe_power.native.study import run_plant_study

ROOT = Path("examples/power_protected")
PLANT, SCHEME = (json.loads((ROOT / f"{name}.json").read_text()) for name in ("network", "scheme"))
KINDS = ("three_phase", "phase_to_phase", "phase_to_earth", "two_phase_to_earth")
PLACES = [("F1", 5, None), ("F1", 50, None), ("F1", 95, None), ("F2", 50, None), ("F3", 5, None), ("F3", 95, None), ("F4", 50, None), *((name, None, None) for name in ("mill", "pumps", "main-A", "main-B", "lv-mcc")),
          ("T3", None, "hv"), ("T3", None, "lv"), ("T1", None, "lv"), ("T1", None, "hv"), ("T2", None, "lv")]


def fault(element, kind="three_phase", position=None, side=None):
    return {"id": f"{element}-{position or side}-{kind}", "name": f"{element} {position or side} {kind}", "element_id": element, "position_percent": position, "fault_type": kind, "fault_r_ohm": 0} | ({"side": side} if side else {})


def run(change=None, faults=None, scenario=None, case="max", network=PLANT):
    asked = copy.deepcopy(SCHEME) | {"case": case} | ({"faults": faults} if faults else {})
    if change:
        change(asked)
    result, notes = run_plant_study(network, asked, scenario)
    assert result, [n.message for n in notes]
    return result


def table(result, title):
    return [r["cells"] for r in next(t for t in result["tables"] if t["title"] == title)["rows"]]


def current(asked, end, case="max"):
    return amperes(FaultPlace(PLANT, {"voltage_pu": 1, "case": case}, asked, None).at()[1][end])


def first(result):
    return [{t["device_id"] for t in o["trips"] if t["order"] == 1} for o in result["relay_operations"]]


def margin(result):
    return table(result, "Verdict for each fault")[0][5]


def test_the_project_holds_the_same_scheme():
    studies = json.loads((ROOT / "studies.json").read_text())
    assert next(c for c in studies["commands"] if c["id"] == "scheme") == SCHEME
    assert PLANT == json.loads(Path("examples/power_v1/network.json").read_text())
    assert all(case["command_ids"] == ["load-flow", "scheme"] for case in studies["cases"])


@pytest.mark.parametrize("case", ["max", "min"])
@pytest.mark.parametrize("scenario", [None, "T1-out"])
def test_every_fault_is_cleared_by_the_right_devices(case, scenario):
    faults = [fault(element, kind, position, side) for element, position, side in PLACES for kind in KINDS if not (scenario and element == "T1")]
    result = run(None, faults, scenario, case)
    assert len(faults) == (60 if scenario else 68) and {o["verdict"] for o in result["relay_operations"]} == {"selective"}
    assert result["violations"] == []


def test_step_1_currents():
    mill, earth = fault("mill"), fault("mill", "phase_to_earth")
    result = run(None, [mill, earth])
    assert [o["fault_ka"] for o in result["relay_operations"]] == [pytest.approx(13.5, abs=0.05), pytest.approx(0.620, abs=0.001)]
    assert run(None, [mill], case="min")["relay_operations"][0]["fault_ka"] == pytest.approx(11.6, abs=0.05)
    assert current(mill, ("F1", "from"))[0] == pytest.approx(6959, abs=1) and current(fault("main-A"), ("T1", "hv"))[0] == pytest.approx(1280, abs=5)
    assert current(earth, ("F1", "from"))[1] == pytest.approx(318, abs=1) and current(fault("lv-mcc"), ("T3", "hv"))[0] == pytest.approx(1264, abs=1)
    assert current(fault("T1", "phase_to_phase", side="hv"), ("T1", "hv"), "min")[0] == pytest.approx(4546, abs=5)


def test_step_2_direction_alone_fails():
    def quick(asked):
        asked["differentials"] = [z for z in asked["differentials"] if z["element_id"] in ("T1", "T2")]
        for d in asked["devices"]:
            if d["id"].endswith("-far"):
                d["time_setting"] = d["earth"]["time_setting"] = 0.05

    result = run(quick, [fault("F1", position=50)])
    assert result["relay_operations"][0]["verdict"] == "not_selective" and {"F1-far", "F3-far"} <= first(result)[0]


def test_step_3_the_zone_of_a_transformer_sees_an_earth_fault_at_its_delta():
    result = run(None, [fault("T1", "phase_to_earth", side="lv")])
    assert first(result) == [{"T1-diff"}] and next(r for r in table(result, "What the differential zones measure") if r[1] == "T1 differential")[3] < 103


def test_steps_4_and_5_times():
    result = run(None, [fault("mill"), fault("mill", "phase_to_earth"), fault("F1", position=50)])
    mill, earth, cable = result["relay_operations"]
    assert next(t["relay_s"] for t in mill["trips"] if t["device_id"] == "F1-near") == pytest.approx(0.56, abs=0.005)
    assert next(t["relay_s"] for t in earth["trips"] if t["device_id"] == "F1-near") == pytest.approx(0.58, abs=0.005)
    assert table(result, "Verdict for each fault")[2][5] == pytest.approx(0.32)
    assert {t["device_id"] for t in cable["trips"] if t["order"] == 2} >= {"F1-far", "F3-far"}


def test_step_6_grade_for_the_day_when_something_is_out():
    def quicker(asked):
        for d in asked["devices"]:
            if d["id"] in ("T1-lv", "T2-lv"):
                d["time_setting"] = 0.25

    found = [margin(run(change, [fault("mill")], scenario)) for change in (quicker, None) for scenario in (None, "T1-out")]
    assert found == [pytest.approx(v, abs=0.005) for v in (0.40, 0.20, 0.40, 0.59)]


def test_step_7_the_small_transformer():
    result = run(None, [fault("lv-mcc"), fault("T3", "phase_to_earth", side="hv")])
    board, earth = result["relay_operations"]
    assert board["trips"][0]["relay_s"] == pytest.approx(0.08, abs=0.005) and board["cleared_s"] == pytest.approx(0.20, abs=0.005) and first(result)[1] == {"T3-earth"}
    assert next(r for r in table(result, "Currents that must pass") if r[1] == "T3 fuse")[4] == pytest.approx(0.15, abs=0.005)
    assert next(r for r in table(result, "Heat until the fault is cleared") if r[1] == "T3")[2:5:2] == [pytest.approx(0.3, abs=0.05), pytest.approx(3.92)]
    alone = run(lambda asked: asked.update(devices=[d for d in asked["devices"] if d["id"] != "T3-earth"]), [fault("T3", "phase_to_earth", side="hv")])
    assert alone["relay_operations"][0]["verdict"] == "not_selective" and first(alone) == [{"F3-near", "F4-near"}]
    assert next(t["relay_s"] for t in alone["relay_operations"][0]["trips"] if t["device_id"] == "T3-fuse") == pytest.approx(1.4, abs=0.05)


def test_step_8_heat():
    faults = [fault(element, kind, position, side) for element, position, side in PLACES for kind in KINDS]
    worst = {}
    for row in table(run(None, faults), "Heat until the fault is cleared"):
        worst[row[1]] = max(worst.get(row[1], (0, "")), (row[2], row[0]))
    cables = max(worst[f"F{n}"] for n in range(1, 5))
    assert cables[0] == pytest.approx(30, abs=0.5) and cables[1].startswith("mill")
    assert worst["T1"] == (pytest.approx(0.85, abs=0.005), "mill None phase_to_phase") and worst["T3"] == (pytest.approx(0.58, abs=0.005), "lv-mcc None phase_to_earth")


def test_step_9_the_gaps_are_named():
    result = run()
    assert "Pump board earth: nothing clears the fault if F4 near fails" in result["messages"]
    hanging = copy.deepcopy(PLANT)
    next(t for t in hanging["transformers_2w"] if t["id"] == "T1")["out_of_service"] = True
    result = run(None, [fault("mill")], network=hanging)
    assert result["relay_operations"][0]["verdict"] == "not_selective" and "F3-far" in first(result)[0]
