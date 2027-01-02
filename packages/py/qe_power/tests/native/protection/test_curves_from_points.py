"""Fuses and breakers from data sheet points, and currents that must pass (WP-3.68). All numbers are made up for the tests, no device has them."""
import json
from pathlib import Path

import pytest
from qe_core.studies.plant import time_on, validate_plant_command, validate_study_result
from qe_power.native.protection.curves import operating_time
from qe_power.native.study import run_plant_study
from test_direction_and_zones import transformer_network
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


def at_current(amperes, devices, pairs=()):
    """A fault at the far end whose current through the first device is the one asked for."""
    low, high = 0.5, 200.0
    for _ in range(50):
        ohm = (low * high) ** 0.5
        place = fault("cd", 90, ohm=ohm)
        now = seen(radial(), [relay("probe", "cd", "from", 1, 0.05)], place)["probe"]
        low, high = (ohm, high) if now > amperes else (low, ohm)
    return solve(radial(), devices, [place], list(pairs))


def test_nothing_clears_in_the_gap_between_both_edges():
    """At 448 A the fuse melts, and its slow edge only starts at 480 A. No time may be invented for it (ChatGPT, review of PR 129)."""
    result = at_current(448, [fuse("F", "cd", "from")])
    asked, = result["relay_operations"]
    trip, = asked["trips"]
    assert trip["open_s"] is None and trip["relay_s"] == pytest.approx(time_on(MELTS, 448), rel=1e-3)
    assert asked["cleared_s"] is None and asked["verdict"] == "not_cleared"
    assert any(m.startswith("Not verified: ") and "F acts" in m for m in result["messages"]) and not result["limits_checked"]
    assert validate_study_result(result) == []


@pytest.mark.parametrize("amperes,acts,clears", [(399, False, False), (401, True, False), (479, True, False), (481, True, True)])
def test_both_sides_of_both_edges(amperes, acts, clears):
    asked, = at_current(amperes, [fuse("F", "cd", "from")])["relay_operations"]
    assert bool(asked["trips"]) == acts and (asked["cleared_s"] is not None) == clears


def test_a_relay_behind_clears_what_the_fuse_may_leave():
    result = at_current(448, [fuse("F", "cd", "from"), relay("R", "bc", "from", 300, 200, "definite_time")])
    asked, = result["relay_operations"]
    opened = {t["device_id"]: t["open_s"] for t in asked["trips"] if t["order"] == 1}
    assert opened["F"] is None and asked["cleared_s"] == opened["R"] and asked["verdict"] != "selective"


def test_grading_says_that_clearing_is_not_assured():
    """Load of 448 A at the far end cannot be asked for directly, so the fuse is moved: at the fault at d it is in its gap."""
    i = next(t for t in solve(radial(), [fuse("F", "cd", "from"), relay("R", "bc", "from", 300, 0.3)], [], [("F", "R", "d")])["tables"] if t["title"] == "Operating times")["rows"][0]["cells"][3]
    gap = fuse("F", "cd", "from", line((0.9 * i, 5), (4 * i, 0.1)), line((1.1 * i, 9), (4 * i, 0.2)))
    result = solve(radial(), [gap, relay("R", "bc", "from", 300, 0.3)], [], [("F", "R", "d")])
    cells = next(t for t in result["tables"] if t["title"] == "Grading")["rows"][0]["cells"]
    assert cells[3] is None and cells[5] is None and "nothing assures that it clears" in cells[-1]
    assert any("clearing is not assured" in v["kind"] for v in result["violations"])
    assert validate_study_result(result) == []


def test_a_relay_of_zero_seconds_next_to_a_fuse():
    """Zero is a time, not a missing one (ChatGPT, review of PR 129: KeyError clearing_points)."""
    instant = relay("R", "bc", "from", 300, 0.3) | {"instantaneous_a": 500}
    result = solve(radial(), [fuse("F", "cd", "from"), instant], [fault("cd", 50)], [("F", "R", "d")])
    row = next(t for t in result["tables"] if t["title"] == "Grading")["rows"][0]["cells"]
    assert row[4] == 0 and row[5] == pytest.approx(-row[3])
    both = next(t for t in result["tables"] if t["title"] == "Operating times")["rows"]
    assert [r["cells"][-1] for r in both if "R" in r["cells"]] == [pytest.approx(instant["breaker_s"])]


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
    assert [(r[1], r[2], pytest.approx(r[3]), r[5], r[6]) for r in rows] == [(name, "phase", amps, acts, passes) for name, amps, acts, passes in (("slow", low, 6, "yes"), ("slow", high, 6, "yes"), ("fast", low, 4, "no"), ("fast", high, 4, "yes"), ("blind", low, None, "yes"), ("blind", high, None, "yes"))]
    assert result["limits_checked"]
    assert [v["kind"] for v in result["violations"]] == ["fast trips during Motor start"]
    mark = next(s for s in result["charts"][0]["series"] if s["name"] == "Motor start")
    assert mark["points"] and len(mark["x"]) == 2


LOOKS = {"looks": "forward", "angle_degree": 45}


def passes(devices, load, zones=()):
    """(what the table says, kinds of the violations, whether everything was checked, messages)"""
    asked = command(devices, []) | {"must_pass": [{"name": "start", "element_id": "F3", "side": "from", "points": line((700, 6))} | load], **({"differentials": list(zones)} if zones else {})}
    result, notes = run_plant_study(PLANT, asked)
    assert result, [n.message for n in notes]
    assert validate_study_result(result) == []
    return [r["cells"][-1] for t in result["tables"] if t["title"] == "Currents that must pass" for r in t["rows"]], [v["kind"] for v in result["violations"]], result["limits_checked"], result["messages"]


@pytest.mark.parametrize("side,looks,flows,answer", [
    ("from", "forward", "in", "no"), ("from", "forward", "out", "yes, flows the other way"), ("from", "reverse", "in", "yes, flows the other way"), ("from", "reverse", "out", "no"),
    ("to", "forward", "in", "yes, flows the other way"), ("to", "forward", "out", "no"), ("to", "reverse", "in", "no"), ("to", "reverse", "out", "yes, flows the other way")])
def test_a_directional_relay_and_the_direction_of_the_load(side, looks, flows, answer):
    """What flows into the cable at its from side comes out at its to side. Forward looks into the cable. ChatGPT, review of PR 129: the same side was taken for forward."""
    d = relay("R", "F3", side) | {"curve": "definite_time", "pickup_a": 600, "time_setting": 0.35, "direction": LOOKS | {"looks": looks}}
    rows, kinds, checked, _ = passes([d], {"flows": flows})
    assert rows == [answer] and kinds == (["R trips during start"] if answer == "no" else []) and checked


def test_what_the_command_does_not_say_stays_open():
    """Neither accused nor cleared: direction, earth element, distance and differential zone."""
    d = relay("R", "F3", "from") | {"curve": "definite_time", "pickup_a": 600, "time_setting": 0.35, "direction": LOOKS}
    rows, kinds, checked, messages = passes([d], {})
    assert rows == ["open"] and kinds == [] and not checked and messages[0] == "Not verified: R during start, no direction of flow is given"
    assert passes([d | {"pickup_a": 800}], {})[:3] == (["yes"], [], True)  # a current below the setting needs no direction
    earth = relay("E", "F3", "from") | {"curve": None, "pickup_a": None, "time_setting": None, "earth": {"curve": "definite_time", "pickup_a": 20, "time_setting": 0.3, "instantaneous_a": None}}
    assert passes([earth], {})[:3] == (["open"], [], False)
    assert passes([earth], {"residual_a": 19})[:3] == (["yes"], [], True)
    assert passes([earth], {"residual_a": 21})[:3] == (["no"], ["E trips during start"], True)
    assert passes([earth | {"earth": earth["earth"] | {"direction": LOOKS | {"polarised_by": "residual_voltage"}}}], {"residual_a": 21, "flows": "in"})[:3] == (["open"], [], False)


def test_the_inrush_of_a_transformer_and_its_differential_zone():
    """1400 A at one side only. By hand: difference 1400 A, bias 700 A, needed 0.25 x 700 = 175 A (ChatGPT, review of PR 130)."""
    zone = {"id": "Z", "name": "Z", "element_id": "T1", "pickup_a": 50, "slope_1_percent": 25, "corner_a": 2000, "slope_2_percent": 60, "time_s": 0.03, "breaker_s": 0.06}
    inrush = {"element_id": "T1", "side": "hv", "points": line((1400, 0.1))}
    assert passes([], inrush, [zone])[:3] == (["open"], [], False)
    assert passes([], inrush | {"other_side": "same_power"}, [zone])[:3] == (["yes"], [], True)
    assert passes([], inrush | {"other_side": "nothing"}, [zone])[:3] == (["no"], ["Z trips during start"], True)
    assert passes([], inrush | {"other_side": "nothing"}, [zone | {"time_s": 0.2}])[:3] == (["yes"], [], True)
    assert passes([], inrush | {"other_side": "nothing"}, [zone | {"inrush_restraint": True}])[:3] == (["yes, by its restraint"], [], True)
    far = relay("L", "T1", "lv") | {"curve": "definite_time", "pickup_a": 1, "time_setting": 0.001}
    assert passes([far], inrush | {"other_side": "nothing"}, [])[0] == []  # nothing flows there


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


def test_the_earth_chart_keeps_nothing_of_the_phase_element():
    """A fuse with a slow edge and an earth element of points without one: the earth chart shows no slow edge (Codex, review of PR 129)."""
    earth = {"curve": "points", "pickup_a": None, "time_setting": None, "instantaneous_a": None, "points": line((20, 1), (200, 0.1))}
    charts = solve(radial(), [fuse("F", "ab", "from") | {"earth": earth}], [fault("ab", 50, "phase_to_earth")])["charts"]
    phase, = [c for c in charts if c["title"] == "Time-current curves"]
    ground, = [c for c in charts if c["title"] == "Time-current curves of the earth elements"]
    assert [s["name"] for s in phase["series"]] == ["F", "F, cleared"]
    assert [s["name"] for s in ground["series"]] == ["F"]
    assert ground["series"][0]["x"][0] == pytest.approx(20)


@pytest.mark.parametrize("side,answer", [("lv", "no"), ("hv", "open")])
def test_a_residual_current_stays_at_its_winding_also_at_equal_voltages(side, answer):
    """An 11/11 kV Dyn11 transformer: a residual current on the star side is not seen at the delta side, although the ratio is 1 (Codex, review of PR 129)."""
    network = transformer_network("Dyn11")
    network["terminals"][0]["nominal_kv"] = 11
    network["types"]["transformer_2w"][0] |= {"vn_hv_kv": 11}
    earth = relay("E", "T", side) | {"curve": None, "pickup_a": None, "time_setting": None, "earth": {"curve": "definite_time", "pickup_a": 20, "time_setting": 0.3, "instantaneous_a": None}}
    asked = command([earth], []) | {"must_pass": [{"name": "start", "element_id": "T", "side": "lv", "points": line((100, 6)), "residual_a": 30}]}
    result, notes = run_plant_study(network, asked)
    assert result, [n.message for n in notes]
    assert validate_study_result(result) == []
    rows = [r["cells"] for t in result["tables"] if t["title"] == "Currents that must pass" for r in t["rows"]]
    assert [r[-1] for r in rows] == [answer]
    assert result["limits_checked"] == (answer != "open")
    if answer == "open":
        assert "Not verified: E during start, its residual current at the other winding is not known" in result["messages"]
