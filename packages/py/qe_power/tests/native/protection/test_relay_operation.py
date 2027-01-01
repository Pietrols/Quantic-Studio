"""Order of tripping for faults anywhere, against hand work, the fault engine and an integration in small steps (WP-3.64)."""
import copy
import json
import math
import random
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.core.equipment import with_tolerance
from qe_power.native.fault import PHASES, run_short_circuit
from qe_power.native.protection.anywhere import FaultPlace, amperes, with_relay_switches
from qe_power.native.protection.curves import operating_time
from qe_power.native.study import run_plant_study

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
KINDS = ("three_phase", "phase_to_phase", "phase_to_earth", "two_phase_to_earth")


def relay(name, element, side, pickup=400, setting=0.1, curve="iec_standard_inverse", fast=None, breaker=0.06, earth=None):
    return {"id": name, "name": name, "element_id": element, "side": side, "curve": curve, "pickup_a": pickup, "time_setting": setting, "instantaneous_a": fast, "breaker_s": breaker} | (
        {"earth": {"curve": curve, "pickup_a": earth[0], "time_setting": earth[1], "instantaneous_a": None}} if earth else {})


def fault(element, position=None, kind="three_phase", ohm=0, name="f"):
    return {"id": name, "name": name, "element_id": element, "position_percent": position, "fault_type": kind, "fault_r_ohm": ohm}


def command(devices, faults, pairs=(), margin=0.3, case="max"):
    return {"schema_version": "1.0.0", "study": "protection", "id": "p", "case": case, "voltage_pu": 1.0, "devices": devices, "faults": faults, "margin_s": margin,
            "pairs": [{"primary_id": a, "backup_id": b, "fault_terminal_id": t} for a, b, t in pairs]}


def solve(network, *args, **more):
    asked = command(*args, **more)
    result, notes = run_plant_study(network, asked)
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result


def radial(lines=3, grids=("a",), ring=False):
    """Terminals a, b, c, d at 11 kV in a row; every line has 0.2 + j0.4 ohm. With ring the last one leads back to a."""
    names = "abcdefgh"[:lines + 1]
    net = copy.deepcopy(PLANT)
    for key, value in net.items():
        if isinstance(value, list) and key not in ("grids",):
            net[key] = []
    grid = PLANT["terminals"][0]["grid_id"]
    net["terminals"] = [PLANT["terminals"][1] | {"id": n, "name": n, "grid_id": grid, "nominal_kv": 11} for n in names]
    ends = list(zip(names, names[1:], strict=False)) + ([(names[-1], names[0])] if ring else [])
    net["lines"] = [{"id": a + b, "name": a + b, "from": {"terminal": a}, "to": {"terminal": b}, "model": "direct", "length_km": 2, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.2,
                     "r0_ohm_per_km": 0.3, "x0_ohm_per_km": 0.7, "b0_us_per_km": 0} for a, b in ends]
    source = copy.deepcopy(PLANT["external_grids"][0])
    net["external_grids"] = [source | {"id": f"grid-{t}", "name": f"grid-{t}", "bus": {"terminal": t}, "s_sc_max_mva": 200, "s_sc_min_mva": 100, "control": "slack" if t == grids[0] else "pv", **({} if t == grids[0] else {"p_mw": 0})} for t in grids]
    return net


def test_the_simple_network_is_valid():
    assert run_short_circuit(radial(), {"schema_version": "1.0.0", "id": "s", "method": "classical_no_load", "fault_type": "three_phase", "case": "max", "voltage_pu": 1.0, "terminal_ids": None})[0]


# Currents ------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("terminal", [t["id"] for t in PLANT["terminals"]])
def test_currents_at_a_busbar_agree_with_the_fault_engine(kind, terminal):
    quiet = copy.deepcopy(PLANT)
    quiet["asynchronous_machines"][0]["out_of_service"] = True
    asked = {"schema_version": "1.0.0", "id": "s", "method": "classical_no_load", "fault_type": kind, "case": "max", "voltage_pu": 1.0, "terminal_ids": [terminal], "fault_r_ohm": 0.05}
    row = run_short_circuit(quiet, asked)[0]["faults"][0]
    # Every study of the largest current takes the smallest transformer impedance.
    total, through, _ = FaultPlace(with_tolerance(PLANT, -1), command([], []), fault(terminal, None, kind, 0.05), None).at()
    assert total == pytest.approx(row["ik_ka"], rel=1e-9)
    for part in row["contributions"]:
        phases = PHASES @ through[part["element_id"], part["side"]]
        for got, name in zip(phases, ("i_a", "i_b", "i_c"), strict=True):
            assert abs(got) == pytest.approx(part["currents"][name]["magnitude"], rel=1e-9, abs=1e-9)
        assert 3 * abs(through[part["element_id"], part["side"]][0]) == pytest.approx(part["currents"]["earth"]["magnitude"], rel=1e-9, abs=1e-9)


@pytest.mark.parametrize("kind", KINDS)
def test_a_fault_near_the_end_of_a_line_approaches_the_fault_at_its_busbar(kind):
    for position, terminal in ((1e-3, "main-A"), (100 - 1e-3, "mill")):
        near, through, _ = FaultPlace(PLANT, command([], []), fault("F1", position, kind), None).at()
        there, _, _ = FaultPlace(PLANT, command([], []), fault(terminal, None, kind), None).at()
        assert near == pytest.approx(there, rel=2e-5)
        # Kirchhoff at the fault: both halves of the line together carry the whole current. At the far ends the cable charging is on top.
        assert max(abs(PHASES @ (through["F1~from", "to"] + through["F1~to", "from"]))) == pytest.approx(near, rel=1e-9)


def test_kirchhoff_holds_at_every_healthy_terminal_in_every_sequence():
    for kind in KINDS:
        place = FaultPlace(PLANT, command([], []), fault("F3", 37, kind), None)
        _, through, _ = place.at()
        sums = {}
        for (element, side), value in through.items():
            _, row, end = place.row(element, side) if element not in ("NEC-A", "NEC-B") else (None, next(r for r in PLANT["earthing_transformers"] if r["id"] == element), "bus")
            sums.setdefault(row[end]["terminal"], []).append(value)
        for terminal, values in sums.items():
            if terminal != "~fault":
                assert np.abs(sum(values)).max() < 1e-9 * max(np.abs(v).max() for v in values) + 1e-9, terminal


def test_a_fault_along_a_line_by_hand():
    """11 kV, grid 200 MVA with X/R 10, then 40 % of a line of 0.2 + j0.4 ohm behind one whole line."""
    grid = 11 ** 2 / 200 / math.hypot(1, 0.1)
    z = complex(0.1 * grid, grid) + 1.4 * complex(0.2, 0.4)
    total, through, _ = FaultPlace(radial(), command([], []), fault("bc", 40), None).at()
    assert total == pytest.approx(11 / math.sqrt(3) / abs(z), rel=1e-9)
    assert amperes(through["ab", "from"])[0] == pytest.approx(1000 * total, rel=1e-9)
    assert amperes(through["bc", "to"])[0] == pytest.approx(0, abs=1e-6)


# Times ---------------------------------------------------------------------------------------------------------------------------------

def three(settings=(0.5, 0.3, 0.1), **more):
    return [relay(f"R{k + 1}", line, "from", 200, s, **more) for k, (line, s) in enumerate(zip(("ab", "bc", "cd"), settings, strict=True))]


def test_radial_feeder_trips_first_second_and_third_by_the_curve():
    result = solve(radial(), three(), [fault("cd", 50)])
    row, = result["relay_operations"]
    ratio = row["fault_ka"] * 1000 / 200
    by_hand = [s * 0.14 / (ratio ** 0.02 - 1) for s in (0.1, 0.3, 0.5)]
    assert [(t["device_id"], t["order"], t["nearest"]) for t in row["trips"]] == [("R3", 1, True), ("R2", 2, False), ("R1", 3, False)]
    assert [t["relay_s"] for t in row["trips"]] == pytest.approx(by_hand, rel=1e-9)
    assert [t["open_s"] for t in row["trips"]] == pytest.approx([t + 0.06 for t in by_hand], rel=1e-9)
    assert (row["verdict"], result["violations"]) == ("selective", []) and row["cleared_s"] == pytest.approx(by_hand[0] + 0.06)


def test_verdicts_with_known_answers():
    asked = [fault("cd", 50)]
    def verdict(network, devices, faults=asked, **more):
        result = solve(network, devices, faults, **more)
        return result["relay_operations"][0]["verdict"], [v["kind"] for v in result["violations"]], result["messages"]
    assert verdict(radial(), three())[0] == "selective"
    kind, wrong, _ = verdict(radial(), three((0.05, 0.3, 0.1)))  # the relay at the grid is the fastest
    assert kind == "not_selective" and any("R1 opens although it is not the nearest" in w for w in wrong)
    kind, wrong, _ = verdict(radial(), three((0.5, 0.15, 0.1)))  # 0.12 s later: enough for the breaker of 0.06 s, but not the needed 0.3 s
    assert kind == "margin_short" and any("margin of R2 behind R3" in w for w in wrong)
    # 0.05 s later the first breaker is still opening, so the current goes on and the second relay trips as well.
    kind, wrong, _ = verdict(radial(), three((0.5, 0.12, 0.1)))
    assert kind == "not_selective" and any("R2 opens although" in w for w in wrong)
    kind, _, said = verdict(radial(), three()[1:], [fault("ab", 50)])  # nothing stands between the grid and the first line
    assert kind == "not_cleared" and said == ["f: no relay stands between the fault and grid-a"]
    kind, _, said = verdict(radial(), [relay("R1", "ab", "from", 1e6)])  # it is there, but it never picks up
    assert kind == "not_cleared" and said == ["f: R1 should open and does not"]
    dead = radial()
    dead["lines"][0]["out_of_service"] = True
    assert verdict(dead, three())[0] == "no_current"


def test_a_missing_backup_is_named():
    one = solve(radial(), three()[2:], [fault("cd", 50)])
    assert one["relay_operations"][0]["verdict"] == "selective" and one["messages"] == ["f: nothing clears the fault if R3 fails"]
    assert solve(radial(), three(), [fault("cd", 50)])["messages"] == []


def test_ring_and_two_sources_need_both_ends():
    """A fault inside a ring, or between two grids, is only cut off when a relay opens at each end."""
    for network in (radial(3, ring=True), radial(3, ("a", "d"))):
        both = [relay("L", "bc", "from", 100, 0.1), relay("R", "bc", "to", 100, 0.1)]
        row, = solve(network, both, [fault("bc", 30)])["relay_operations"]
        assert {t["device_id"] for t in row["trips"] if t["order"] == 1} == {"L", "R"} and row["verdict"] == "selective"
        row, = solve(network, both[:1], [fault("bc", 30)])["relay_operations"]
        assert row["verdict"] == "not_cleared"


def test_parallel_feeder_that_is_healthy_must_stay():
    """Two lines from a to b, the fault on one of them. The far end of the healthy line is not on the way to be opened."""
    network = radial(1)
    network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": "ab2", "name": "ab2"})
    ends = [relay(f"{line}-{side}", line, side, 100, 0.1) for line in ("ab", "ab2") for side in ("from", "to")]
    row, = solve(network, ends, [fault("ab", 90)])["relay_operations"]
    must = {t["device_id"] for t in row["trips"] if t["nearest"]}
    assert "ab-from" in must and must <= {"ab-from", "ab-to"}
    # Without direction both ends of the healthy line see the same current as the far end of the faulty one, so this scheme cannot be selective.
    assert row["verdict"] == "not_selective"


def fed(network, asked, opened):
    """Is the fault joined to a grid with these breakers open? A plain walk over the lines, apart from the engine."""
    start, joined = "FAULT" if asked["position_percent"] is not None else asked["element_id"], []
    for line in network["lines"]:
        a, b = line["from"]["terminal"], line["to"]["terminal"]
        ends = [(line["id"], side) not in opened for side in ("from", "to")]
        if line["id"] == asked["element_id"]:
            joined += [(t, "FAULT") for t, closed in zip((a, b), ends, strict=True) if closed]
        elif all(ends):
            joined.append((a, b))
    reached, grew = {start}, True
    while grew:
        more = {q for p in joined for q in p if set(p) & reached} - reached
        reached |= more
        grew = bool(more)
    return any(g["bus"]["terminal"] in reached for g in network["external_grids"])


def test_two_ways_to_the_next_busbar_and_a_relay_on_only_one():
    """Lines ab and ab2 lead from b to a, only ab has a relay. Opening it changes nothing, so it is not one that must open."""
    network = radial(2)
    network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": "ab2", "name": "ab2"})
    network["external_grids"][0]["bus"]["terminal"] = "c"
    devices = [relay("one of two", "ab", "from", 100, 0.05), relay("both", "bc", "from", 100, 0.3)]
    row, = solve(network, devices, [fault("a")])["relay_operations"]
    assert {t["device_id"]: t["nearest"] for t in row["trips"]} == {"one of two": False, "both": True} and row["verdict"] == "not_selective"


def test_either_end_of_the_last_line_is_right():
    """Opening ab at a or at b switches off the same line. Without any of them both names stand in the message."""
    devices = [relay("near", "ab", "to", 200, 0.4), relay("far", "ab", "from", 200, 0.1), relay("behind", "bc", "from", 200, 0.05)]
    for first in ("far", "near"):
        quick = [d | {"time_setting": 0.1 if d["id"] == first else 0.4} if d["id"] != "behind" else d for d in devices]
        row, = solve(radial(2), quick, [fault("b")])["relay_operations"]
        assert row["verdict"] == "selective" and next(t for t in row["trips"] if t["order"] == 1) | {} == {**next(t for t in row["trips"] if t["device_id"] == first), "nearest": True}
    blind = solve(radial(2), [d | {"pickup_a": 1e6} for d in devices], [fault("b")])
    assert blind["relay_operations"][0]["verdict"] == "not_cleared" and "f: far or near should open and does not" in blind["messages"]


def test_faults_need_no_data_of_motors_and_pairs_do():
    plant = copy.deepcopy(PLANT)
    for motor in plant["asynchronous_machines"]:
        for key in ("locked_rotor_current_ratio", "locked_rotor_rx"):
            motor.pop(key, None)
    devices, asked = [relay("near", "F3", "from"), relay("far", "T1", "lv", 900, 0.3)], [fault("pumps")]
    result, notes = run_plant_study(plant, command(devices, asked))
    assert result, [n.message for n in notes]
    assert result["relay_operations"] == run_plant_study(PLANT, command(devices, asked))[0]["relay_operations"]
    refused, notes = run_plant_study(plant, command(devices, asked, [("near", "far", "pumps")]))
    assert refused is None and "MISSING_FAULT_DATA" in [n.code for n in notes]


@pytest.mark.parametrize("case,limit,feeds", [("max", 1.2, True), ("min", 1.2, False), ("max", 0, False)])
def test_a_converter_is_a_source_only_when_it_feeds_the_fault(case, limit, feeds):
    """A solar plant at the faulted busbar b. It is named as a source without a relay only when it gives fault current."""
    network = radial(1)
    network["static_generators"].append({"id": "pv", "name": "pv", "bus": {"terminal": "b"}, "sn_mva": 5, "p_mw": 3, "q_mvar": 0, "max_fault_current_pu": limit, "control": "pq"})
    result, notes = run_plant_study(network, command([relay("R", "ab", "from")], [fault("b")], case=case))
    assert result, [n.message for n in notes]
    assert any("pv" in m for m in result["messages"]) == feeds
    assert result["relay_operations"][0]["verdict"] == "selective"  # a converter that follows the grid stops when the relay has opened


@pytest.mark.parametrize("how", ["terminal", "grid"])
@pytest.mark.parametrize("line", ["bc", "cd"])
def test_a_fault_on_a_line_that_the_calculation_leaves_out_is_refused(how, line):
    """c is out of service, or in another grid. Both lines at c are left out, so neither half of them may carry a fault."""
    network, chosen = radial(3), None
    c = next(t for t in network["terminals"] if t["id"] == "c")
    if how == "terminal":
        c["out_of_service"] = True
    else:
        network["grids"].append(copy.deepcopy(network["grids"][0]) | {"id": "other", "name": "other"})
        chosen, c["grid_id"] = [network["grids"][0]["id"]], "other"
    result, notes = run_plant_study(network, command([relay("R", "ab", "from")], [fault(line, 50)]), grid_ids=chosen)
    assert result is None and any("left out of this study" in n.message for n in notes)


@pytest.mark.parametrize("how", ["terminal", "grid", "both"])
def test_a_way_that_the_calculation_leaves_out_is_no_way(how):
    """A bypass a-x-c over a dead terminal or another grid, and a source behind it. The relay at bc clears the fault at c alone."""
    network = radial(2)
    network["terminals"].append(copy.deepcopy(network["terminals"][0]) | {"id": "x", "name": "x"})
    for name, start, end in (("ax", "a", "x"), ("xc", "x", "c")):
        network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": name, "name": name, "from": {"terminal": start}, "to": {"terminal": end}})
    network["external_grids"].append(copy.deepcopy(network["external_grids"][0]) | {"id": "far", "name": "far", "bus": {"terminal": "x"}})
    main, chosen = network["terminals"][0]["grid_id"], None
    if how != "grid":
        network["terminals"][-1]["out_of_service"] = True
    if how != "terminal":
        network["grids"].append(copy.deepcopy(network["grids"][0]) | {"id": "other", "name": "other"})
        network["terminals"][-1]["grid_id"], chosen = "other", [main]
    result, notes = run_plant_study(network, command([relay("R", "bc", "from")], [fault("c")]), grid_ids=chosen)
    assert result, [n.message for n in notes]
    row, = result["relay_operations"]
    assert row["verdict"] == "selective" and [(t["device_id"], t["nearest"]) for t in row["trips"]] == [("R", True)]
    assert not any("no relay" in m for m in result["messages"])


def test_verdicts_in_random_meshed_networks():
    """400 networks. Cleared means that no grid reaches the fault, and in a right order every element that is switched off is needed for that."""
    seen = set()
    for seed in range(400):
        draw = random.Random(seed)
        names = "abcdef"[:draw.randint(2, 6)]
        network = radial(len(names) - 1, tuple(draw.sample(names, draw.randint(1, 2))))
        for k in range(draw.randint(0, 3)):
            a, b = draw.sample(names, 2)
            network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": f"x{k}", "name": f"x{k}", "from": {"terminal": a}, "to": {"terminal": b}})
        ends = [(line["id"], side) for line in network["lines"] for side in ("from", "to")]
        devices = [relay(f"{e}-{s}", e, s, draw.uniform(50, 900), draw.uniform(0.05, 0.5), draw.choice(["iec_standard_inverse", "iec_very_inverse", "definite_time"]), draw.choice([None, 3000]),
                         earth=(draw.uniform(20, 60), draw.uniform(0.05, 0.5)) if draw.random() < 0.4 else None) for e, s in draw.sample(ends, draw.randint(1, len(ends)))]
        kind = draw.choice(KINDS)
        asked = fault(draw.choice(network["lines"])["id"], draw.uniform(1, 99), kind) if draw.random() < 0.6 else fault(draw.choice(names), None, kind)
        row, = solve(network, devices, [asked])["relay_operations"]
        opened = {(t["element_id"], t["side"]) for t in row["trips"] if t["order"] == 1}
        assert fed(network, asked, opened) == (row["cleared_s"] is None), seed
        if row["verdict"] in ("selective", "margin_short"):
            # Both ends of one healthy line may open: that is one line off. On the faulty line each end is needed by itself.
            on_line = asked["position_percent"] is not None
            assert all(fed(network, asked, opened - ({end} if on_line and end[0] == asked["element_id"] else {(end[0], "from"), (end[0], "to")})) for end in opened), seed
        seen.add(row["verdict"])
    assert seen == {"selective", "margin_short", "not_selective", "not_cleared"}


def small_steps(network, devices, asked, dt):
    """The same rules by brute force: fixed steps, no events."""
    place, share, trips, opened, t = FaultPlace(network, command(devices, [asked]), asked, None), {}, {}, set(), 0.0
    while t < 20:
        total, through, _ = place.at(frozenset(opened))
        if total < 1e-9:
            return trips, t
        for d in devices:
            if d["id"] in trips:
                if t >= trips[d["id"]] + d["breaker_s"]:
                    opened.add((d["element_id"], d["side"]))
                continue
            seconds = operating_time(d, amperes(through[d["element_id"], d["side"]])[0]) if (d["element_id"], d["side"]) in through else None
            share[d["id"]] = 0 if seconds is None else share.get(d["id"], 0) + dt / max(seconds, 1e-12)
            if share[d["id"]] >= 1:
                trips[d["id"]] = t + dt
        t += dt
    return trips, None


@pytest.mark.parametrize("seed", range(6))
def test_changing_currents_agree_with_an_integration_in_small_steps(seed):
    """In a ring every opening changes the current in all other relays, so the times are not on one curve any more."""
    draw = random.Random(seed)
    network, asked = radial(3, ("a",), ring=True), fault("bc", draw.uniform(5, 95), draw.choice(["three_phase", "phase_to_phase"]))
    devices = [relay(f"{line}-{side}", line, side, draw.uniform(100, 400), draw.uniform(0.05, 0.3), draw.choice(["iec_standard_inverse", "iec_very_inverse"]))
               for line, side in (("ab", "from"), ("bc", "from"), ("bc", "to"), ("da", "to"))]
    row, = solve(network, devices, [asked])["relay_operations"]
    trips, cleared = small_steps(network, devices, asked, 1e-3)
    assert {t["device_id"]: t["relay_s"] for t in row["trips"] if t["order"] == 1} == pytest.approx(trips, abs=8e-3)
    assert cleared == pytest.approx(row["cleared_s"], abs=8e-3)


# Earth faults, switches, damaged input ---------------------------------------------------------------------------------------------------

def test_earth_element_sees_what_the_phase_element_misses():
    """The neutral resistors limit an earth fault at 11 kV to some hundred amperes, below every phase setting."""
    ends = [("F1", "from"), ("F1", "to"), ("T1", "lv"), ("F2", "from"), ("F2", "to")]
    phase_only = [relay(f"{e}-{s}", e, s, 1000, 0.1) for e, s in ends]
    row, = solve(PLANT, phase_only, [fault("F1", 50, "phase_to_earth")])["relay_operations"]
    assert row["verdict"] == "not_cleared" and row["trips"] == []
    with_earth = [relay(f"{e}-{s}", e, s, 1000, 0.1, earth=(20, 0.05 if e == "F1" else 0.4)) for e, s in ends]
    row, = solve(PLANT, with_earth, [fault("F1", 50, "phase_to_earth")])["relay_operations"]
    first = [t for t in row["trips"] if t["order"] == 1]
    assert {t["device_id"] for t in first} == {"F1-from", "F1-to"} and {t["stage"] for t in first} == {"earth"} and row["verdict"] == "selective"


def test_a_relay_at_the_bus_coupler_measures_its_current():
    """With the coupler closed and one transformer out, the other one feeds half of the plant through it."""
    closed = copy.deepcopy(PLANT)
    closed["switches"][0]["closed"] = True
    closed["transformers_2w"][1]["out_of_service"] = True
    for line in closed["lines"]:  # F1 to F4 would lead round the coupler, over the mill and the pumps
        line["out_of_service"] = line["id"] in ("F2", "F3")
    asked, devices = fault("main-B"), [relay("BC", "bus-coupler", "from", 500, 0.1), relay("T1", "T1", "lv", 1000, 0.3)]
    without = FaultPlace(closed, command([], []), asked, None).at()
    measured = FaultPlace(with_relay_switches(closed, devices), command(devices, []), asked, None).at()
    assert measured[0] == pytest.approx(without[0], rel=1e-6)
    row, = solve(closed, devices, [asked])["relay_operations"]
    assert [(t["device_id"], t["order"]) for t in row["trips"]] == [("BC", 1), ("T1", 2)] and row["verdict"] == "selective"
    assert amperes(measured[1]["bus-coupler", "from"])[0] == pytest.approx(1000 * abs(np.max(measured[0])), rel=0.35)
    # Grading of pairs knows the coupler as well.
    graded = solve(closed, devices, [], [("BC", "T1", "main-B")])
    assert next(t for t in graded["tables"] if t["title"] == "Grading")["rows"][0]["cells"][-1] == "graded"


def test_an_open_switch_with_a_relay_and_parallel_circuits():
    row, = solve(PLANT, [relay("BC", "bus-coupler", "from"), relay("F", "F1", "from")], [fault("main-A")])["relay_operations"]
    assert "BC" not in {t["device_id"] for t in row["trips"]}
    twin = radial()
    twin["lines"][0]["parallel"] = 2
    result, notes = run_plant_study(twin, command(three(), [fault("ab", 50)]))
    assert result is None and "circuits in parallel" in notes[0].message


def test_two_relays_on_one_breaker_and_several_faults():
    pair = [*three(), relay("R3b", "cd", "from", 5000, 0.1, "definite_time")]
    result = solve(radial(), pair, [fault("cd", 50, name="one"), fault("b", None, name="two")])
    one, two = result["relay_operations"]
    assert one["verdict"] == "selective" and [t["device_id"] for t in one["trips"]][:1] == ["R3"]
    assert [t["device_id"] for t in two["trips"]] == ["R1"] and two["verdict"] == "selective"


@pytest.mark.parametrize("change,code", [
    ({"element_id": "nowhere"}, "UNKNOWN_ELEMENT"), ({"position_percent": None}, "FAULT_POSITION"), ({"element_id": "b"}, "FAULT_POSITION"),
    ({"position_percent": 0}, "SCHEMA_INVALID"), ({"position_percent": 100}, "SCHEMA_INVALID"), ({"fault_r_ohm": -1}, "SCHEMA_INVALID"), ({"fault_type": "all"}, "SCHEMA_INVALID")])
def test_a_wrong_fault_is_named(change, code):
    network, asked = radial(), command(three(), [fault("ab", 50) | change])
    assert [d.code for d in validate_plant_command(asked, network)][0] == code
    assert run_plant_study(network, asked)[0] is None


def test_a_command_without_faults_means_what_it_meant():
    old = json.loads(Path("examples/power_v1/protection.json").read_text())
    old.pop("faults", None)
    old["devices"] = old["devices"][:3]
    for d, setting in zip(old["devices"], (0.1, 0.2, 0.25), strict=True):  # the settings that the numbers below were recorded with, before WP-3.64
        d.pop("earth", None)
        d["time_setting"] = setting
    result, _ = run_plant_study(PLANT, old)
    assert "relay_operations" not in result and [t["title"] for t in result["tables"]] == ["Grading", "Operating times"] and result["messages"] == []
    assert [r["cells"][3:6] for r in result["tables"][0]["rows"]] == [pytest.approx([0.3199472492, 4.1543762784, 3.8344290292]), pytest.approx([0.4920040152, 1.1203825236, 0.6283785084])]
