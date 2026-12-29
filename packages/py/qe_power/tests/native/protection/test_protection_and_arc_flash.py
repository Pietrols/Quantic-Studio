"""Relay curves, grading and arc flash against hand calculations (WP-3.25)."""
import copy
import json
import math
import random
from pathlib import Path

import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.fault import run_short_circuit
from qe_power.native.protection import smallest_margin
from qe_power.native.protection.curves import operating_time
from qe_power.native.protection.through import ThroughFault
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())


def device(name="R", element="F1", side="from", curve="iec_standard_inverse", pickup=400, setting=0.1, fast=None, breaker=0.06):
    return {"id": name, "name": name, "element_id": element, "side": side, "curve": curve, "pickup_a": pickup, "time_setting": setting, "instantaneous_a": fast, "breaker_s": breaker}


def solve(command, network=PLANT):
    result, notes = run_plant_study(network, command)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result


# Worked with a calculator at ten times the setting; the IEEE dial of 7 gives the bare equation.
@pytest.mark.parametrize("curve,setting,seconds", [
    ("iec_standard_inverse", 1, 2.9706), ("iec_very_inverse", 1, 1.5), ("iec_extremely_inverse", 1, 0.80808), ("iec_long_time", 1, 13.3333),
    ("ieee_moderately_inverse", 7, 1.20677), ("ieee_very_inverse", 7, 0.68908), ("ieee_extremely_inverse", 7, 0.40655), ("definite_time", 0.4, 0.4)])
def test_operating_time_at_ten_times_the_setting(curve, setting, seconds):
    assert operating_time(device(curve=curve, setting=setting), 4000) == pytest.approx(seconds, rel=2e-5)
    assert operating_time(device(curve=curve, setting=setting), 400) is None
    assert operating_time(device(curve=curve, setting=setting, fast=3000), 4000) == 0


def test_currents_everywhere_agree_with_the_fault_engine():
    """At the fault itself the fault engine lists the same contributions; behind a transformer the ratio decides."""
    faults = ThroughFault(PLANT, {"case": "max", "voltage_pu": 1.0}, None)
    command = {"schema_version": "1.0.0", "id": "sc", "method": "classical_no_load", "fault_type": "three_phase", "case": "max", "voltage_pu": 1.0, "terminal_ids": None}
    for row in run_short_circuit(PLANT, command)[0]["faults"]:
        total, through = faults.at(row["terminal_id"])
        assert total == pytest.approx(row["ik_ka"], rel=1e-12)
        for part in row["contributions"]:
            assert through[part["element_id"], part["side"]] == pytest.approx(part["currents"]["i_a"]["magnitude"], rel=1e-9)
    _, through = faults.at("lv-mcc")
    assert through["T3", "hv"] * 11 == pytest.approx(through["T3", "lv"] * 0.4, rel=0.06)  # rated voltages differ a little from nominal
    assert through["T3", "lv"] == pytest.approx(faults.at("lv-mcc")[0], rel=1e-9)


def protection(devices, pairs, margin=0.3):
    return {"schema_version": "1.0.0", "study": "protection", "id": "p", "case": "max", "voltage_pu": 1.0, "devices": devices,
            "pairs": [{"primary_id": a, "backup_id": b, "fault_terminal_id": t} for a, b, t in pairs], "margin_s": margin}


def test_grading_of_a_feeder_and_its_transformer():
    feeder, infeed = device("feeder", "T3", "hv", pickup=120, setting=0.05), device("infeed", "T1", "lv", pickup=1500, setting=0.3)
    result = solve(protection([feeder, infeed], [("feeder", "infeed", "pumps")]))
    row = result["tables"][0]["rows"][0]["cells"]
    faults = ThroughFault(PLANT, {"case": "max", "voltage_pu": 1.0}, None).at("pumps")[1]
    assert row[4] == pytest.approx(0.3 * 0.14 / ((faults["T1", "lv"] * 1000 / 1500) ** 0.02 - 1), rel=1e-9)


def test_curves_that_cross_below_the_fault_current_are_found():
    """Extremely inverse behind definite time: 0.4 s apart at the top, the wrong way round lower down."""
    primary, backup = device("a", pickup=100, setting=0.9, curve="definite_time"), device("b", pickup=100, setting=1, curve="iec_extremely_inverse")
    fine = smallest_margin(primary, backup, 700, 700)
    crossed = smallest_margin(primary, backup, 2000, 2000)
    assert fine[0] == pytest.approx(80 / 48 - 0.9, rel=1e-9) and crossed[0] == pytest.approx(80 / 399 - 0.9, rel=1e-9)
    sensitive = device("c", pickup=50, setting=1)
    assert smallest_margin(primary, sensitive, 700, 700)[0] == -math.inf  # the backup trips where the primary does not


def test_a_backup_that_picks_up_just_before_the_primary_is_found():
    """Settings 1.3 % apart (review of PR #89). The band is far narrower than any grid of trial currents needs to be."""
    primary = device("p", pickup=1015, setting=0.05)
    for pickup in (1002, 1014.9, 1014.9999):
        margin, start, end = smallest_margin(primary, device("b", pickup=pickup, setting=0.4), 10000, 10000)
        assert margin == -math.inf and (start, end) == pytest.approx((pickup, 1015), rel=1e-12)
    assert smallest_margin(primary, device("b", pickup=1015.0001, setting=0.4), 10000, 10000)[0] > 0.3


def test_a_narrow_instantaneous_band_is_found():
    """Between 9990 and 9995 A the backup trips at once while the primary still waits 0.3 s."""
    primary = device("p", pickup=100, setting=0.3, curve="definite_time", fast=9995)
    backup = device("b", pickup=100, setting=1.0, curve="definite_time", fast=9990)
    margin, start, _ = smallest_margin(primary, backup, 10000, 10000)
    assert margin == pytest.approx(-0.3) and 9990 <= start < 9995


def test_a_setting_met_exactly_by_the_fault_current_counts():
    """An instantaneous element operates at its setting, so the calculated fault itself is part of the search."""
    primary, backup = device("p", pickup=100, setting=0.3, curve="definite_time"), device("b", pickup=100, setting=1.0, curve="definite_time", fast=5000)
    assert smallest_margin(primary, backup, 5000, 5000)[0] == pytest.approx(-0.3)
    assert smallest_margin(primary, backup, 4999, 4999)[0] == pytest.approx(0.7)


def test_the_search_is_never_beaten_by_a_dense_scan():
    """200 random pairs with different current shares, each against 20,000 currents placed without knowledge of the settings."""
    draw = random.Random(89)
    curves = ["iec_standard_inverse", "iec_very_inverse", "iec_extremely_inverse", "iec_long_time", "ieee_moderately_inverse", "ieee_very_inverse", "ieee_extremely_inverse", "definite_time"]
    kinds = set()
    for _ in range(200):
        pair = []
        for name in "pb":
            pickup = draw.uniform(50, 2000)
            pair.append(device(name, curve=draw.choice(curves), pickup=pickup, setting=draw.uniform(0.05, 3), fast=draw.choice([None, pickup * draw.uniform(1, 12)])))
        through = draw.uniform(500, 20000), draw.uniform(500, 20000)
        found, scanned = smallest_margin(*pair, *through), None
        for k in range(1, 20001):
            first, second = operating_time(pair[0], k / 20000 * through[0]), operating_time(pair[1], k / 20000 * through[1])
            if second is not None:
                margin = -math.inf if first is None else second - first
                scanned = margin if scanned is None else min(scanned, margin)
        if scanned is None:
            continue
        assert found[0] <= scanned + 1e-9
        kinds.add(math.isinf(found[0]))
        # The reported current really gives the reported margin.
        if math.isfinite(found[0]):
            share = found[1] / through[0]
            assert operating_time(pair[1], share * through[1]) - operating_time(pair[0], share * through[0]) == pytest.approx(found[0], rel=1e-6, abs=1e-6)
    assert kinds == {True, False}


def test_verdicts():
    line = device("line", "F3", "from", pickup=300, setting=0.05)
    good, short, blind = (device(n, "T1", "lv", pickup=p, setting=s) for n, p, s in (("good", 1500, 0.4), ("short", 1500, 0.05), ("blind", 90000, 0.1)))
    result = solve(protection([line, good, short, blind], [("line", b, "pumps") for b in ("good", "short", "blind")]))
    assert [r["cells"][-1] for r in result["tables"][0]["rows"]] == ["graded", "margin too short", "blind does not operate"]
    assert [v["element_id"] for v in result["violations"]] == ["T1", "T1"] and result["limits_checked"]
    assert len(result["charts"][0]["series"]) == 4


@pytest.mark.parametrize("change,code", [({"element_id": "nowhere"}, "UNKNOWN_ELEMENT"), ({"side": "hv"}, "UNKNOWN_SIDE"), ({"instantaneous_a": 10}, "INSTANTANEOUS")])
def test_wrong_device_data_is_named(change, code):
    assert [d.code for d in validate_plant_command(protection([device() | change], []), PLANT)] == [code]


def test_the_review_case_is_not_called_graded():
    """The same through the whole study: both relays in one feeder, 1.3 % apart."""
    primary, backup = device("p", "F3", "from", pickup=1015, setting=0.05), device("b", "F3", "from", pickup=1002, setting=0.4)
    result = solve(protection([primary, backup], [("p", "b", "pumps")]))
    row = result["tables"][0]["rows"][0]["cells"]
    assert row[5] > 0.3  # graded at the fault current, which is why it looked right
    assert row[-1] == "backup alone operates from 1002 to 1015 A in the primary" and len(result["violations"]) == 1


def arc(places, method="ieee1584_2002", devices=(), **changes):
    base = {"terminal_id": "main-A", "equipment": "switchgear", "earthing": "unearthed_or_resistance", "gap_mm": 150, "working_distance_mm": 900, "device_id": None, "clearing_s": 0.3}
    return {"schema_version": "1.0.0", "study": "arc_flash", "id": "a", "case": "max", "voltage_pu": 1.0, "method": method, "devices": list(devices),
            "locations": [base | p for p in places], "boundary_j_cm2": 5, "limit_j_cm2": None} | changes


def energy(result, k=0):
    row = result["tables"][0]["rows"][k]["cells"]
    return dict(zip(("terminal", "kv", "bolted", "arc", "time", "distance", "energy", "calories", "boundary", "remark"), row, strict=True))


def test_medium_voltage_arc_by_hand():
    row = energy(solve(arc([{}])))
    current = 1.00930 * row["bolted"] ** 0.983  # 10^0.00402
    per_unit = 10 ** (-0.555 + 0.0011 * 150) * current ** 1.081
    assert row["arc"] == pytest.approx(current, rel=1e-5)
    assert row["energy"] == pytest.approx(4.184 * per_unit * 1.5 * (610 / 900) ** 0.973, rel=2e-5)
    assert row["calories"] == pytest.approx(row["energy"] / 4.184)
    # At the boundary distance the same arc gives exactly the boundary energy.
    assert energy(solve(arc([{"working_distance_mm": row["boundary"]}])))["energy"] == pytest.approx(5, rel=1e-9)


def test_low_voltage_arc_by_hand():
    """0.4 kV panel, 25 mm gap: the arc is about half of the bolted fault."""
    row = energy(solve(arc([{"terminal_id": "lv-mcc", "equipment": "mcc_panel", "earthing": "earthed", "gap_mm": 25, "working_distance_mm": 455}])))
    lg = math.log10(row["bolted"])
    lg_arc = -0.097 + 0.03864 + 0.01315 + lg * (0.662 + 0.22352 - 0.076)
    assert row["arc"] == pytest.approx(10 ** lg_arc, rel=1e-6) and 0.4 < row["arc"] / row["bolted"] < 0.6
    per_unit = 10 ** (-0.555 - 0.113 + 1.081 * lg_arc + 0.0275)
    assert row["energy"] == pytest.approx(4.184 * 1.5 * per_unit * 1.5 * (610 / 455) ** 1.641, rel=1e-6)


def test_the_weaker_arc_can_be_the_worse_one():
    """An extremely inverse relay is much slower at 85 % of the current, so that arc releases more energy."""
    relay = device("r", "T1", "lv", curve="iec_extremely_inverse", pickup=3000, setting=0.1, breaker=0)
    result = solve(arc([{"device_id": "r", "clearing_s": None}], devices=[relay]))
    full, weak = (r["cells"] for r in result["tables"][1]["rows"])
    assert weak[2] == pytest.approx(0.85 * full[2]) and weak[4] > full[4] and weak[5] > full[5]
    assert energy(result)["energy"] == weak[5]
    through = ThroughFault(PLANT, {"case": "max", "voltage_pu": 1.0}, None).at("main-A")
    seen = through[1]["T1", "lv"] * 1000 * full[2] / through[0]
    assert full[3] == pytest.approx(seen) and full[4] == pytest.approx(0.1 * 80 / ((seen / 3000) ** 2 - 1))


def test_an_arc_that_is_never_cleared_has_no_energy_and_fails():
    result = solve(arc([{"device_id": "r", "clearing_s": None}], devices=[device("r", "T1", "lv", pickup=50000)]))
    assert energy(result)["energy"] is None and energy(result)["remark"] == "not cleared"
    assert "not cleared by r" in result["violations"][0]["kind"]


def test_lee_by_hand_and_its_limit():
    result = solve(arc([{"terminal_id": "grid-66", "gap_mm": 600, "working_distance_mm": 1500}], method="lee", limit_j_cm2=40))
    row = energy(result)
    assert row["energy"] == pytest.approx(2.142e6 * 66 * row["bolted"] * 0.3 / 1500 ** 2, rel=1e-12)
    assert result["violations"][0]["kind"] == "incident energy" and not result["messages"]


@pytest.mark.parametrize("place,word", [({"terminal_id": "grid-66"}, "66 kV is outside"), ({"gap_mm": 300}, "outside 13 to 152 mm"), ({"equipment": "mcc_panel"}, "choose switchgear")])
def test_outside_the_tested_range_is_refused(place, word):
    result, notes = run_plant_study(PLANT, arc([place]))
    assert result is None and word in notes[0].message


def test_the_superseded_edition_is_said_in_every_result():
    assert "replaced in 2018" in solve(arc([{}]))["messages"][0]


def test_time_comes_from_a_device_or_a_number_not_both():
    assert [d.code for d in validate_plant_command(arc([{"device_id": "r"}], devices=[device("r")]), PLANT)] == ["ARCING_TIME"]
    assert [d.code for d in validate_plant_command(arc([{"clearing_s": None}]), PLANT)] == ["ARCING_TIME"]


def test_a_relay_needs_a_cycle_even_when_it_trips_at_once():
    trip = device("trip", "T3", "hv", pickup=50, setting=0.1, fast=100, breaker=0.05)
    result = solve(arc([{"terminal_id": "lv-mcc", "device_id": "trip", "clearing_s": None}], devices=[trip]))
    assert result["tables"][0]["rows"][0]["cells"][4] == pytest.approx(0.02 + 0.05)  # 50 Hz
    slow = copy.deepcopy(PLANT)
    slow["grids"][0]["frequency_hz"] = 60
    result = solve(arc([{"terminal_id": "lv-mcc", "device_id": "trip", "clearing_s": None}], devices=[trip]), slow)
    assert result["tables"][0]["rows"][0]["cells"][4] == pytest.approx(1 / 60 + 0.05)


def test_a_device_that_leaves_other_sources_feeding_the_arc_is_named():
    """The transformer feeds nearly all of the low-voltage fault, but only a part of the one at the main busbar."""
    whole, part = device("whole", "T3", "lv", pickup=3000), device("part", "T1", "lv", pickup=1500)
    result = solve(arc([{"terminal_id": "lv-mcc", "device_id": "whole", "clearing_s": None}, {"terminal_id": "main-A", "device_id": "part", "clearing_s": None}], devices=[whole, part]))
    named = [m for m in result["messages"] if "carries only" in m]
    assert len(named) == 1 and named[0].startswith("main-A: part")
    faults = ThroughFault(PLANT, {"case": "max", "voltage_pu": 1.0}, None)
    total, through = faults.at("main-A")
    assert f"{100 * through['T1', 'lv'] / total:.0f} %" in named[0]
