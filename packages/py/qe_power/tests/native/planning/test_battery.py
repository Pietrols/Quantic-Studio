"""Battery sizing against hand arithmetic and a discharge that is counted minute by minute (WP-3.34)."""
import copy
import json
import math
from pathlib import Path

import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.planning.battery import hours_per_ampere, periods
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
EXAMPLE = json.loads(Path("examples/power_v1/battery.json").read_text())


def load(name="L", value=10, start=0, lasts=60, unit="A", any_time=False):
    return {"name": name, "value": value, "unit": unit, "start_min": start, "duration_min": lasts, "any_time": any_time}


def command(loads, **changes):
    # An invented cell of 100 Ah: K is 1 h at 30 min, 2 h at 60 min, 5 h at 240 min and 0.5 h at 1 min.
    curve = [{"minutes": t, "amperes": i} for t, i in ((1, 200), (30, 100), (60, 50), (240, 20))]
    return {"schema_version": "1.0.0", "study": "battery_sizing", "id": "b", "loads": loads, "v_max_v": 140, "v_min_v": 105, "charge_v_per_cell": 2.3, "cell_ah": 100, "curve_end_v": 1.75,
            "curve": curve, "temperature_factor": 1, "reserve_factor": 1, "ageing_factor": 1} | changes


def solve(order):
    result, notes = run_plant_study(PLANT, order)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {s["label"]: s["value"] for s in result["summary"]}


def test_one_constant_load_needs_its_current_times_k():
    _, facts = solve(command([load(value=30, lasts=60)]))
    assert facts["Capacity needed"] == pytest.approx(30 * 2)
    _, facts = solve(command([load(value=30, lasts=60)], temperature_factor=1.1, reserve_factor=1.2, ageing_factor=1.25))
    assert facts["Capacity needed"] == pytest.approx(60 * 1.1 * 1.2 * 1.25)


def test_two_steps_by_hand():
    """20 A for four hours, and 50 A more in the last half hour.

    Whole cycle: 20 A x K(240) + 50 A x K(30) = 100 + 50. The section before the peak needs less.
    """
    result, facts = solve(command([load("base", 20, 0, 240), load("peak", 50, 210, 30)]))
    assert facts["Capacity needed"] == pytest.approx(20 * 5 + 50 * 1)
    assert facts["Section that decides"] == "ends after 240 min"
    assert facts["Strings of the reference cell"] == 2 and facts["Installed"] == 200


def test_a_peak_at_the_start_can_decide_although_the_cycle_goes_on():
    """150 A for half an hour, then 1 A for 3.5 hours: the first section is the hard one."""
    result, facts = solve(command([load("peak", 149, 0, 30), load("base", 1, 0, 240)]))
    first = 150 * 1
    log = math.log(210 / 60) / math.log(240 / 60)
    whole = 150 * 5 - 149 * 100 / (50 * (20 / 50) ** log)
    assert facts["Capacity needed"] == pytest.approx(max(first, whole))
    sections = next(t for t in result["tables"] if t["title"] == "Sections")["rows"]
    assert [s["cells"][2] for s in sections] == [pytest.approx(first), pytest.approx(whole)]


def test_the_order_and_the_splitting_of_loads_change_nothing():
    whole = [load("a", 20, 0, 240), load("b", 50, 30, 60)]
    split = [load("b", 50, 30, 60), load("a1", 20, 0, 100), load("a2", 20, 100, 140)]
    assert solve(command(whole))[1]["Capacity needed"] == pytest.approx(solve(command(split))[1]["Capacity needed"])


def test_loads_at_any_moment_are_added_to_the_worst_section():
    fixed = solve(command([load("base", 20, 0, 240)]))[1]["Capacity needed"]
    more = solve(command([load("base", 20, 0, 240), load("pump", 10, 77, 30, any_time=True)]))[1]["Capacity needed"]
    assert more == pytest.approx(fixed + 10 * 1)
    assert solve(command([load("pump", 10, 0, 30, any_time=True)]))[1]["Capacity needed"] == pytest.approx(10)


def test_a_short_load_counts_as_a_minute_and_watts_at_the_lowest_voltage():
    assert solve(command([load("trip", 100, 0, 0.1)]))[1]["Capacity needed"] == pytest.approx(100 * 0.5)
    assert solve(command([load("lamp", 1050, 0, 60, unit="W")]))[1]["Capacity needed"] == pytest.approx(10 * 2)


def test_with_a_cell_that_loses_nothing_when_emptied_fast_only_the_charge_counts():
    """If the current is Ah / t for every t, K(t) = t and the worst section is the whole charge, counted minute by minute."""
    curve = [{"minutes": t, "amperes": 100 / (t / 60)} for t in (1, 10, 60, 480)]
    loads = [load("a", 12, 0, 300), load("b", 7, 40, 35), load("c", 80, 299, 1), load("d", 30, 100, 90)]
    charge = sum(row["value"] for minute in range(300) for row in loads if row["start_min"] <= minute < row["start_min"] + row["duration_min"]) / 60
    assert solve(command(loads, curve=curve))[1]["Capacity needed"] == pytest.approx(charge, rel=1e-9)


def test_cells_and_end_voltage():
    _, facts = solve(command([load()]))
    assert facts["Cells in series"] == 60 and facts["End voltage per cell"] == pytest.approx(1.75)  # 140 / 2.3 = 60.9
    result, notes = run_plant_study(PLANT, command([load()], v_min_v=110))
    assert result is None and "1.833 V" in notes[0].message  # the curve goes down too far for these loads


@pytest.mark.parametrize("change,word", [
    ({"loads": [load(lasts=500)]}, "500 min"), ({"curve": [{"minutes": 30, "amperes": 100}, {"minutes": 60, "amperes": 110}]}, "must fall"),
    ({"v_max_v": 106, "charge_v_per_cell": 200}, "one cell")])
def test_what_the_data_cannot_answer_is_refused(change, word):
    result, notes = run_plant_study(PLANT, command([load()]) | change)
    assert result is None and word in notes[0].message


def test_contract_rules_between_fields():
    order = command([load()])
    twice = copy.deepcopy(order)
    twice["curve"].append(twice["curve"][0])
    assert [d.code for d in validate_plant_command(twice, PLANT)] == ["DUPLICATE_POINT"]
    assert [d.code for d in validate_plant_command(order | {"v_min_v": 150}, PLANT)] == ["VOLTAGE_LIMITS"]


def test_periods_and_the_curve_itself():
    assert periods([(5, 0, 10), (3, 5, 10)]) == [(0, 5, 5), (5, 10, 8), (10, 15, 3)]
    order = command([])
    assert [hours_per_ampere(order, t) for t in (1, 30, 60, 240)] == pytest.approx([0.5, 1, 2, 5])
    assert hours_per_ampere(order, math.sqrt(30 * 60)) == pytest.approx(math.sqrt(2))  # halfway on a logarithmic scale


def test_the_example_says_which_section_decides():
    result, facts = solve(EXAMPLE)
    assert facts["Section that decides"] == "ends after 300 min"
    assert len(result["charts"][0]["series"][0]["x"]) == 2 * len(next(t for t in result["tables"] if t["title"] == "Load periods")["rows"])
