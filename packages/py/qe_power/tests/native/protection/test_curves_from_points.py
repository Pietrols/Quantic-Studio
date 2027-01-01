"""Fuses and breakers from data sheet points, and currents that must pass (WP-3.68). All numbers are made up for the tests, no device has them."""
import json
from pathlib import Path

import pytest
from qe_core.studies.plant import time_on, validate_plant_command, validate_study_result
from qe_power.native.protection.curves import operating_time
from qe_power.native.study import run_plant_study
from test_relay_operation import command, fault, radial, relay, solve

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())


def line(*pairs):
    return [{"amperes": a, "seconds": s} for a, s in pairs]


MELTS, CLEARS = line((400, 100), (1000, 2), (4000, 0.02)), line((480, 130), (1000, 4), (4000, 0.05))


def fuse(name, element, side, melts=MELTS, clears=CLEARS, **more):
    return relay(name, element, side) | {"curve": "points", "pickup_a": None, "time_setting": None, "points": melts, "clearing_points": clears, "breaker_s": 0} | more


def test_interpolation_by_hand():
    """Half way between 1000 and 4000 A on a logarithmic scale is 2000 A; half way between 2 and 0.02 s is 0.2 s."""
    assert time_on(MELTS, 2000) == pytest.approx(0.2)
    assert [time_on(MELTS, p["amperes"]) for p in MELTS] == pytest.approx([p["seconds"] for p in MELTS])
    assert time_on(MELTS, 399.9) is None and time_on(MELTS, 9000) == 0.02


def test_points_taken_from_a_formula_act_like_the_formula():
    formula = [relay("A", "ab", "from", 300, 0.3), relay("B", "bc", "from", 200, 0.1)]

    def sampled(d):
        currents = [d["pickup_a"] * 1.02 * 1.03 ** n for n in range(150)]
        return d | {"curve": "points", "pickup_a": None, "time_setting": None, "points": line(*((i, operating_time(d, i)) for i in currents))}

    faults = [fault("bc", 20, name="x"), fault("ab", 60, "phase_to_phase", name="y"), fault("cd", 90, name="z")]
    one, two = (solve(radial(), devices, faults, [("B", "A", "c")]) for devices in (formula, [sampled(d) for d in formula]))
    for a, b in zip(one["relay_operations"], two["relay_operations"], strict=True):
        assert a["verdict"] == b["verdict"] and [(t["device_id"], t["order"]) for t in a["trips"]] == [(t["device_id"], t["order"]) for t in b["trips"]]
        assert [t["relay_s"] for t in a["trips"]] == pytest.approx([t["relay_s"] for t in b["trips"]], rel=1e-3)
    grades = [next(t for t in r["tables"] if t["title"] == "Grading")["rows"][0]["cells"][3:6] for r in (one, two)]
    assert grades[0] == pytest.approx(grades[1], rel=1e-3)


def seen(network, devices, asked):
    """Current in A that the study shows for each device."""
    rows = next(t for t in solve(network, devices, [asked])["tables"] if t["title"] == "Order of tripping")["rows"]
    return {r["cells"][2]: r["cells"][4] for r in rows}


def test_a_fuse_in_front_of_a_relay_and_the_other_way_round():
    """Margins by hand. The fuse is near: it must have cleared. The fuse is far: it must not even begin to melt."""
    far = fault("cd", 90, ohm=2.0)
    near_fuse = [relay("R", "bc", "from", 300, 0.3), fuse("F", "cd", "from")]
    amps = seen(radial(), near_fuse, far)["F"]
    assert 1000 < amps < 4000
    curve = relay("R", "bc", "from", 300, 0.3)
    row = next(t for t in solve(radial(), near_fuse, [], [("F", "R", "d")])["tables"] if t["title"] == "Grading")["rows"][0]["cells"]
    at_d = next(t for t in solve(radial(), near_fuse, [], [("F", "R", "d")])["tables"] if t["title"] == "Operating times")["rows"]
    i = at_d[0]["cells"][3]
    assert row[3] == pytest.approx(time_on(CLEARS, i)) and row[4] == pytest.approx(operating_time(curve, i)) and row[5] == pytest.approx(operating_time(curve, i) - time_on(CLEARS, i))
    far_fuse = [fuse("F", "bc", "from"), relay("R", "cd", "from", 300, 0.05)]
    row = next(t for t in solve(radial(), far_fuse, [], [("R", "F", "d")])["tables"] if t["title"] == "Grading")["rows"][0]["cells"]
    assert row[3] == pytest.approx(operating_time(far_fuse[1], i)) and row[4] == pytest.approx(time_on(MELTS, i))

    first, = solve(radial(), near_fuse, [far])["relay_operations"]
    trip = next(t for t in first["trips"] if t["device_id"] == "F")
    assert trip["relay_s"] == pytest.approx(time_on(MELTS, amps)) and trip["open_s"] == first["cleared_s"] == pytest.approx(time_on(CLEARS, amps))


def test_the_gap_between_both_edges_counts_as_not_safe():
    """Between 400 and 480 A the fuse may melt and may not clear."""
    result = solve(radial(), [fuse("F", "cd", "from"), relay("R", "bc", "from", 420, 0.3)], [], [("F", "R", "d")])
    assert "backup alone operates" in next(t for t in result["tables"] if t["title"] == "Grading")["rows"][0]["cells"][-1]


def test_currents_that_must_pass():
    """A motor draws 600 A for 5 s at 0.4 kV. At the 11 kV side of T3 that is 600 x 0.4 / 11 A."""
    start = {"name": "Motor start", "element_id": "T3", "side": "lv", "points": line((600, 5), (4000, 0.1))}
    low, high = 600 * 0.4 / 11, 4000 * 0.4 / 11
    slow = relay("slow", "T3", "hv") | {"curve": "definite_time", "pickup_a": 15, "time_setting": 6}
    fast = slow | {"id": "fast", "name": "fast", "time_setting": 4}
    blind = slow | {"id": "blind", "name": "blind", "pickup_a": 1.01 * high, "time_setting": 0.01}
    asked = command([slow, fast, blind, relay("elsewhere", "F1", "from", 1, 0.01)], []) | {"must_pass": [start]}
    result, notes = run_plant_study(PLANT, asked)
    assert result, [n.message for n in notes]
    assert validate_study_result(result) == []
    rows = [r["cells"] for r in next(t for t in result["tables"] if t["title"] == "Currents that must pass")["rows"]]
    assert [(r[1], pytest.approx(r[2]), r[4], r[5]) for r in rows] == [("slow", low, 6, "yes"), ("slow", high, 6, "yes"), ("fast", low, 4, "no"), ("fast", high, 4, "yes"), ("blind", low, None, "yes"), ("blind", high, None, "yes")]
    assert [v["kind"] for v in result["violations"]] == ["fast trips during Motor start"]
    mark = next(s for s in result["charts"][0]["series"] if s["name"] == "Motor start")
    assert mark["points"] and len(mark["x"]) == 2


def test_a_directional_relay_is_not_accused_on_a_guess():
    """A far relay looks back into its cable. The load flows against it, but the command does not say so."""
    far = relay("far", "F3", "to") | {"curve": "definite_time", "pickup_a": 600, "time_setting": 0.35, "direction": {"looks": "forward", "angle_degree": 45}}
    asked = command([far], []) | {"must_pass": [{"name": "start", "element_id": "F3", "side": "from", "points": line((700, 6), (500, 60))}]}
    result, _ = run_plant_study(PLANT, asked)
    assert [r["cells"][-1] for r in result["tables"][0]["rows"]] == ["only from the other side", "yes"] and result["violations"] == []


def test_band_in_the_chart_and_a_note_beyond_the_data():
    result = solve(radial(), [fuse("F", "ab", "from")], [fault("ab", 5)])
    assert [s["name"] for s in result["charts"][0]["series"]] == ["F", "F, cleared"]
    assert any("beyond the last point" in m for m in result["messages"])
    assert result["relay_operations"][0]["fault_ka"] * 1000 > MELTS[-1]["amperes"]


def test_a_fuse_in_the_earth_element():
    earth = {"curve": "points", "pickup_a": None, "time_setting": None, "instantaneous_a": None, "points": line((20, 1), (200, 0.1))}
    row, = solve(radial(), [relay("R", "bc", "from", 1e5, 1) | {"earth": earth}], [fault("bc", 50, "phase_to_earth")])["relay_operations"]
    assert [(t["stage"], t["relay_s"]) for t in row["trips"]] == [("earth", 0.1)]


@pytest.mark.parametrize("change,code", [
    ({"points": None}, "CURVE_POINTS"), ({"pickup_a": 100}, "CURVE_POINTS"), ({"points": line((400, 1), (300, 0.5))}, "CURVE_POINTS"), ({"points": line((400, 1), (600, 2))}, "CURVE_POINTS"),
    ({"clearing_points": line((400, 50), (4000, 0.01))}, "CURVE_POINTS"), ({"clearing_points": line((300, 200), (4000, 1))}, "CURVE_POINTS"), ({"curve": "iec_very_inverse"}, "CURVE_POINTS"),
    ({"points": line((400, 1))}, "SCHEMA_INVALID"), ({"curve": None}, "CURVE_POINTS")])
def test_wrong_points_are_named(change, code):
    assert [d.code for d in validate_plant_command(command([fuse("F", "ab", "from") | change], [fault("ab", 50)]), radial())][0] == code


def test_wrong_places_of_a_passing_current_are_named():
    bad = [{"name": "M", "element_id": "nowhere", "side": "lv", "points": line((1, 1))}, {"name": "M", "element_id": "ab", "side": "lv", "points": line((1, 1))}]
    assert [d.code for d in validate_plant_command(command([relay("R", "ab", "from")], []) | {"must_pass": bad}, radial())] == ["UNKNOWN_ELEMENT", "UNKNOWN_SIDE"]
