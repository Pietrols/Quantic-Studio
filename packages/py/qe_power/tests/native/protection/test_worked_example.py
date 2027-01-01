"""The scheme of examples/power_protected and every number that docs/learning/protection-worked-example.md gives for it (WP-3.69).

What should open is written here by hand, from the drawing and the purpose of each device. The program has to agree with it, not the other way round.
"""
import copy
import json
import math
from pathlib import Path

import pytest
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.protection.anywhere import FaultPlace, amperes
from qe_power.native.study import run_plant_study

ROOT = Path("examples/power_protected")
PLANT, SCHEME = (json.loads((ROOT / f"{name}.json").read_text()) for name in ("network", "scheme"))
MOTOR, FLOW = (json.loads(Path(f"examples/power_v1/{name}.json").read_text()) for name in ("motor-starting", "loadflow"))
KINDS = ("three_phase", "phase_to_phase", "phase_to_earth", "two_phase_to_earth")
ALL = [(case, scenario) for case in ("max", "min") for scenario in (None, "T1-out")]

# Place: element, position in percent, side. Then the devices that have to open first for the four kinds of fault in the order of KINDS.
MILL, PUMPS, FUSE, SMALL = {"F1-near", "F2-near"}, {"F3-near", "F4-near"}, {"T3-fuse"}, {"T3-relay"}
FIRST = {
    ("F1", 5, None): [{"F1-diff"}] * 4, ("F1", 50, None): [{"F1-diff"}] * 4, ("F1", 95, None): [{"F1-diff"}] * 4, ("F2", 50, None): [{"F2-diff"}] * 4,
    ("F3", 5, None): [{"F3-diff"}] * 4, ("F3", 95, None): [{"F3-diff"}] * 4, ("F4", 50, None): [{"F4-diff"}] * 4,
    ("mill", None, None): [MILL] * 4, ("pumps", None, None): [PUMPS] * 4, ("main-A", None, None): [{"main-A-diff"}] * 4, ("main-B", None, None): [{"main-B-diff"}] * 4,
    ("lv-mcc", None, None): [FUSE] * 4, ("T3", None, "lv"): [FUSE] * 4, ("T3", None, "hv"): [FUSE, FUSE, SMALL, FUSE],
    ("T1", None, "lv"): [{"T1-diff"}] * 4, ("T1", None, "hv"): [{"T1-diff", "T1-hv"}] * 4, ("T2", None, "lv"): [{"T2-diff"}] * 4,
}
# When one device fails, one of these has to open. Board zones have no second device for 620 A of an earth fault: see OPEN.
SECOND = {
    "F1": {"F1-near", "F1-far"}, "F2": {"F2-near", "F2-far"}, "F3": {"F3-near", "F3-far"}, "F4": {"F4-near", "F4-far"},
    "mill": {"T1-lv", "T1-hv", "T2-lv", "T2-hv", "F1-far-earth", "F2-far-earth"}, "pumps": {"T1-lv", "T1-hv", "T2-lv", "T2-hv", "F3-far-earth", "F4-far-earth"},
    "main-A": {"T1-lv", "T1-hv", "T2-lv", "T2-hv"}, "main-B": {"T2-lv", "T2-hv"}, "lv-mcc": {"T3-relay"}, "T3 lv": {"T3-relay"}, "T3 hv": {"T3-relay", "F3-near", "F4-near"}, "T1 lv": {"T1-hv"}, "T2 lv": {"T2-hv"},
}
# The known gap of this scheme, step 9 of the note: an earth fault at 11 kV between a transformer and the cables, with its zone dead.
OPEN = {None: {("main-A", None, None), ("main-B", None, None), ("T1", None, "lv"), ("T2", None, "lv")}, "T1-out": {("main-A", None, None), ("main-B", None, None), ("T2", None, "lv")}}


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


def opened(operation, order):
    return {t["device_id"] for t in operation["trips"] if t["order"] == order}


def first(result):
    return [opened(o, 1) for o in result["relay_operations"]]


def margin(result):
    return table(result, "Verdict for each fault")[0][5]


def settings(**changes):
    def change(asked):
        for d in asked["devices"]:
            d.update(changes.get(d["id"].replace("-", "_"), {}))
    return change


@pytest.fixture(scope="module", params=ALL, ids=lambda p: f"{p[0]} {p[1] or 'normal'}")
def everything(request):
    """(scenario, [(place, kind, operation)], result) for every place and kind of fault."""
    case, scenario = request.param
    asked = [(place, n) for place in FIRST if not (scenario and place[0] == "T1") for n in range(4)]
    result = run(None, [fault(element, KINDS[n], position, side) for (element, position, side), n in asked], scenario, case)
    return scenario, [(place, n, o) for (place, n), o in zip(asked, result["relay_operations"], strict=True)], result


def test_the_project_holds_the_same_scheme():
    studies = json.loads((ROOT / "studies.json").read_text())
    assert next(c for c in studies["commands"] if c["id"] == "scheme") == SCHEME
    assert PLANT == json.loads(Path("examples/power_v1/network.json").read_text())
    assert all(case["command_ids"] == ["load-flow", "scheme"] for case in studies["cases"])


def test_the_devices_that_should_open_do_and_nothing_else(everything):
    scenario, found, _ = everything
    assert len(found) == (60 if scenario else 68)
    for place, n, o in found:
        assert opened(o, 1) == FIRST[place][n], (place, KINDS[n])
        assert o["verdict"] == "selective" and o["cleared_s"] is not None


def test_margins_behind_them(everything):
    """A device that has to open anyway, such as the second end of a cable, needs no margin: the program gives none. Everywhere else 0.3 s."""
    scenario, found, result = everything
    for (place, n, o), row in zip(found, table(result, "Verdict for each fault"), strict=True):
        assert row[5] is None or row[5] >= 0.3, (place, KINDS[n])
        if place[0] in ("mill", "pumps") and n < 2:
            assert row[5] is not None, place  # the incomers stand behind the cables in every state


def test_the_relay_of_the_small_transformer_waits_for_its_fuse(everything):
    """Both stand at the same place, so the program gives no margin. Here it is by hand: the relay 1.6 s, the fuse its slow edge."""
    for place, n, o in everything[1]:
        if FIRST[place][n] == FUSE and place != ("T3", None, "hv"):
            assert {t["relay_s"] for t in o["trips"] if t["device_id"] == "T3-relay"} == {1.6} and 1.6 - o["cleared_s"] >= 0.3


def test_one_device_may_fail(everything):
    scenario, found, result = everything
    lost = {o["name"] for place, n, o in found if KINDS[n] == "phase_to_earth" and place in OPEN[scenario]}
    assert {m.split(":")[0] for m in result["messages"]} == lost and all("nothing clears the fault if" in m for m in result["messages"])
    for place, n, o in found:
        wanted = SECOND.get(place[0]) or SECOND.get(f"{place[0]} {place[2]}")
        if wanted and o["name"] not in lost:  # T1 hv has two devices that open first, each is the backup of the other
            assert opened(o, 2) & wanted, (place, KINDS[n])


def test_everything_survives_one_failure(everything):
    """The heat of every element, with any one of the first devices dead. Only the faults of the known gap have no end."""
    scenario, found, result = everything
    lost = {o["name"] for place, n, o in found if KINDS[n] == "phase_to_earth" and place in OPEN[scenario]}
    rows = table(result, "Heat until the fault is cleared")
    assert {r[1] for r in rows} == {"F1", "F2", "F3", "F4", "T1", "T2", "T3"}
    for name, element, planned, backup, can, _, survives, after in rows:
        assert survives == "yes" and planned <= can, (name, element)
        assert (after == "yes" and backup <= can) if name not in lost else after in ("yes", "not cleared"), (name, element)
    assert {v["kind"].split(":")[0] for v in result["violations"]} == lost and all("has no end" in v["kind"] for v in result["violations"])


def flows(out=(), coupler=False, starting=True):
    """({(element, side): (A, MW, Mvar)}, start current in A, run-up time in s) from the motor study and a load flow with the starting motor as a load."""
    network = copy.deepcopy(PLANT)
    for row in network["lines"] + network["transformers_2w"]:
        row["out_of_service"] = row["id"] in out
    network["switches"][0]["closed"] = coupler
    amps = seconds = None
    if starting:
        facts = {f["label"]: f["value"] for f in run_plant_study(network, MOTOR)[0]["summary"]}
        amps, seconds, volts = 1000 * facts["Current at standstill"], facts["Run-up time"], facts["Lowest voltage at the motor"]
        motor, = network["asynchronous_machines"]
        mva, r = math.sqrt(3) * volts * 11 * amps / 1000, motor["locked_rotor_rx"]
        network["asynchronous_machines"] = []
        network["loads"].append({"id": "start", "name": "start", "bus": {"terminal": "pumps"}, "model": "constant_power", "p_mw": mva * r / math.hypot(1, r), "q_mvar": mva / math.hypot(1, r)})
    result, _ = run_load_flow(network, FLOW | {"automatic_tap_adjustment": "off"})  # a tap changer is slower than a start
    if starting:
        assert next(t["vm_pu"] for t in result["terminals"] if t["terminal_id"] == "pumps") == pytest.approx(volts, abs=1e-4)  # both studies agree
    return {(b["element_id"], s["side"]): (1000 * s["i_ka"], s["p_mw"], s["q_mvar"]) for b in result["branches"] for s in b["sides"]}, amps, seconds


def test_step_1_currents():
    mill, earth = fault("mill"), fault("mill", "phase_to_earth")
    result = run(None, [mill, earth])
    assert [o["fault_ka"] for o in result["relay_operations"]] == [pytest.approx(13.5, abs=0.05), pytest.approx(0.620, abs=0.001)]
    assert run(None, [mill], case="min")["relay_operations"][0]["fault_ka"] == pytest.approx(11.6, abs=0.05)
    assert current(mill, ("F1", "from"))[0] == pytest.approx(6959, abs=1) and current(fault("main-A"), ("T1", "hv"))[0] == pytest.approx(1280, abs=5)
    assert current(earth, ("F1", "from"))[1] == pytest.approx(318, abs=1) and current(fault("lv-mcc"), ("T3", "hv"))[0] == pytest.approx(1264, abs=1)
    assert current(fault("T1", "phase_to_phase", side="hv"), ("T1", "hv"), "min")[0] == pytest.approx(4546, abs=5)
    assert flows(["F2"], starting=False)[0]["F1", "from"][0] == pytest.approx(497, abs=1)


@pytest.mark.parametrize("out,coupler,ends", [
    (("F4",), False, {("F3", "from"): 1323, ("F2", "from"): 744, ("F1", "to"): 490}), (("F3",), False, {("F4", "from"): 1327, ("F1", "from"): 750, ("F2", "to"): 495}),
    (("T1", "F1"), True, {("T2", "lv"): 1608, ("T2", "hv"): 268}), (("T2", "F2"), True, {("T1", "lv"): 1608, ("T1", "hv"): 268})])
def test_step_1_the_start_of_the_pumps(out, coupler, ends):
    """The note and the command hold what the motor study and the load flow say, and every row of the command covers it."""
    found, amps, seconds = flows(out, coupler)
    assert 1200 < amps < 1443 and seconds < (15.3 if coupler else 12.6)
    for (element, side), expected in ends.items():
        assert found[element, side][0] == pytest.approx(expected, abs=5)
        if side != "hv":
            row = max((m for m in SCHEME["must_pass"] if (m["element_id"], m["side"]) == (element, side)), key=lambda m: m["points"][0]["amperes"])
            point, = row["points"]
            assert point["amperes"] >= found[element, side][0] - 0.5 and point["seconds"] >= seconds
            p, q = found[element, side][1:]
            assert row["flows"] == ("in" if abs(math.degrees(math.atan2(q, p)) - 45) <= 90 else "out")


def test_step_1_nothing_healthy_is_above_a_pickup():
    """Every state with one cable or one transformer out, running and starting: no phase relay may even pick up in its direction."""
    pickup = {(d["element_id"], d["side"], "direction" in d): d["pickup_a"] for d in SCHEME["devices"] if d["curve"] and d["curve"] != "points"}
    for out, coupler in [((), False), *(((f"F{n}",), False) for n in range(1, 5)), *(((t, *more), True) for t in ("T1", "T2") for more in ((), ("F1",), ("F2",), ("F3",), ("F4",)))]:
        for starting in (False, True):
            found, _, _ = flows(out, coupler, starting)
            for (element, side, directional), limit in pickup.items():
                if (element, side) in found:
                    amps, p, q = found[element, side]
                    seen = not directional or abs(math.degrees(math.atan2(q, p)) - 45) <= 90
                    assert amps < limit / 1.19 or not seen, (out, starting, element, side, amps)


def test_step_2_direction_alone_fails():
    def quick(asked):
        asked["differentials"] = [z for z in asked["differentials"] if z["element_id"] in ("T1", "T2")]
        for d in asked["devices"]:
            if d["id"].endswith("-far"):
                d["time_setting"] = d["earth"]["time_setting"] = 0.05

    result = run(quick, [fault("F1", position=50)])
    assert result["relay_operations"][0]["verdict"] == "not_selective" and {"F1-far", "F3-far"} <= first(result)[0]


def test_step_3_zones():
    result = run(None, [fault("T1", "phase_to_earth", side="lv")])
    assert first(result) == [{"T1-diff"}] and next(r for r in table(result, "What the differential zones measure") if r[1] == "T1 differential")[3] < 103

    def plain(asked):
        for z in asked["differentials"]:
            z.pop("inrush_restraint", None)

    bare = run(plain)
    zone = next(z for z in SCHEME["differentials"] if z["id"] == "T1-diff")
    needed = zone["slope_1_percent"] / 100 * zone["corner_a"] + zone["slope_2_percent"] / 100 * (700 - zone["corner_a"])
    assert needed == 455 and {v["kind"] for v in bare["violations"] if "inrush" in v["kind"]} == {"T1 differential trips during T1 inrush", "T2 differential trips during T2 inrush"}
    assert [r[6] for r in table(run(), "Currents that must pass") if r[2] == "differential" and "inrush" in r[0]] == ["yes, by its restraint"] * 2


def test_steps_4_and_5_times():
    result = run(None, [fault("mill"), fault("mill", "phase_to_earth"), fault("F1", position=50), fault("pumps")])
    mill, earth, cable, pumps = result["relay_operations"]
    when = [{t["device_id"]: t["relay_s"] for t in o["trips"]} for o in (mill, earth, pumps)]
    assert when[0]["F1-near"] == pytest.approx(0.53, abs=0.005) and when[1]["F1-near"] == pytest.approx(0.58, abs=0.005) and when[2]["F3-near"] == pytest.approx(0.60, abs=0.005)
    assert current(fault("pumps"), ("F3", "from"))[0] == pytest.approx(6367, abs=1)
    assert table(result, "Verdict for each fault")[2][5] == pytest.approx(0.32) and opened(cable, 2) >= {"F1-far", "F3-far"}


def test_step_6_grade_for_the_day_when_something_is_out():
    def quicker(asked):
        for d in asked["devices"]:
            if d["id"] in ("T1-lv", "T2-lv", "T1-hv", "T2-hv"):
                d["time_setting"] = 0.25

    found = [margin(run(change, [fault("pumps", kind)], scenario)) for change in (quicker, None) for kind in KINDS[:2] for scenario in (None, "T1-out")]
    assert found == [pytest.approx(v, abs=0.005) for v in (0.39, 0.32, 0.38, 0.19, 0.39, 0.59, 0.38, 0.47)]
    both = fault("pumps", "phase_to_phase")
    assert current(both, ("T1", "hv"))[0] * 6 / current(both, ("T1", "lv"))[0] == pytest.approx(2 / math.sqrt(3), rel=0.01)


def test_step_7_the_small_transformer():
    result = run(None, [fault("lv-mcc"), fault("T3", "phase_to_earth", side="hv")])
    board, earth = result["relay_operations"]
    assert board["trips"][0]["relay_s"] == pytest.approx(0.08, abs=0.005) and board["cleared_s"] == pytest.approx(0.20, abs=0.005) and first(result)[1] == {"T3-relay"}
    assert next(r for r in table(result, "Currents that must pass") if r[1] == "T3 fuse")[5] == pytest.approx(0.15, abs=0.005)
    heat = next(r for r in table(result, "Heat until the fault is cleared") if r[1] == "T3")
    assert heat[2:5] == [pytest.approx(0.3, abs=0.05), pytest.approx(1.264 ** 2 * 1.66, rel=2e-3), pytest.approx(3.92)]

    def without(asked):
        asked["devices"] = [d for d in asked["devices"] if d["id"] != "T3-relay"]

    alone = run(without, [fault("T3", "phase_to_earth", side="hv"), fault("lv-mcc")])
    assert alone["relay_operations"][0]["verdict"] == "not_selective" and first(alone)[0] == {"F3-near", "F4-near"}
    assert next(t["relay_s"] for t in alone["relay_operations"][0]["trips"] if t["device_id"] == "T3-fuse") == pytest.approx(1.4, abs=0.05)
    assert "lv-mcc None three_phase: nothing clears the fault if T3 fuse fails" in alone["messages"]


def test_step_8_heat():
    """The table in the note holds the worst of all four states. The known gap has no heat and is left out there."""
    worst = {}
    for case, scenario in ALL:
        faults = [fault(element, kind, position, side) for element, position, side in FIRST for kind in KINDS if not (scenario and element == "T1")]
        for row in table(run(None, faults, scenario, case), "Heat until the fault is cleared"):
            for k in (2, 3):
                key = "cable" if row[1][0] == "F" else "T3" if row[1] == "T3" else "T1 or T2", k
                worst[key] = max(worst.get(key, 0), row[k] or 0)
    assert worst == {("cable", 2): pytest.approx(29, abs=0.5), ("cable", 3): pytest.approx(122, abs=0.5), ("T1 or T2", 2): pytest.approx(2.1, abs=0.05), ("T1 or T2", 3): pytest.approx(3.2, abs=0.05),
                     ("T3", 2): pytest.approx(0.67, abs=0.01), ("T3", 3): pytest.approx(2.65, abs=0.01)}


def test_step_9_the_gaps_are_named():
    result = run()
    assert result["messages"] == ["Board A earth: nothing clears the fault if Busbar A fails"]
    assert {v["kind"].split(":")[0] for v in result["violations"]} == {"Board A earth"}
    hanging = copy.deepcopy(PLANT)
    next(t for t in hanging["transformers_2w"] if t["id"] == "T1")["out_of_service"] = True
    result = run(None, [fault("mill")], network=hanging)
    assert result["relay_operations"][0]["verdict"] == "not_selective" and "F3-far" in first(result)[0]
