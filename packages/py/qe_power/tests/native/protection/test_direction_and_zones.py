"""Directional elements, differential zones and thermal limits against hand calculations and known answers (WP-3.66)."""
import cmath
import copy
import json
import math
import random
from pathlib import Path

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command
from qe_power.native.fault import PHASES
from qe_power.native.protection.anywhere import FaultPlace
from qe_power.native.protection.differential import ends_of, quantities, threshold
from qe_power.native.protection.direction import earth_current, phase_current
from qe_power.native.protection.operation import seen
from qe_power.native.study import run_plant_study
from test_relay_operation import KINDS, command, fault, radial, relay, solve

PLANT = json.loads(Path("examples/power_v1/network.json").read_text())
WAY = {"looks": "forward", "angle_degree": 45}


def zone(element, name="Z", pickup=50.0, slopes=(30, 100), corner=2000.0, time=0.03):
    return {"id": name, "name": name, "element_id": element, "pickup_a": pickup, "slope_1_percent": slopes[0], "corner_a": corner, "slope_2_percent": slopes[1], "time_s": time, "breaker_s": 0.06}


def at_winding(element, side, kind="three_phase", name="winding"):
    return fault(element, None, kind, name=name) | {"side": side}


def parallel():
    """a = b over two lines, then one line to c."""
    network = radial(2)
    network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": "ab2", "name": "ab2"})
    return network


# Direction ------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lag,expected", [(45, True), (0, True), (90, True), (-44, True), (134, True), (-46, False), (136, False), (225, False)])
def test_phase_element_with_the_90_45_connection_by_hand(lag, expected):
    """It acts from 45 degrees leading to 135 degrees lagging."""
    healthy = np.array([0, 1.0, 0], dtype=complex)
    current = np.array([0, cmath.exp(-1j * math.radians(lag)), 0])
    assert phase_current(current, healthy, 1.0, WAY) == pytest.approx(1.0 if expected else 0.0)
    assert phase_current(current, healthy, 1.0, WAY | {"looks": "reverse"}) == pytest.approx(0.0 if expected else 1.0)
    assert phase_current(current, healthy * 1e-3, 1.0, WAY) == pytest.approx(1.0 if expected else 0.0)  # no voltage left: it remembers


def test_earth_element_by_hand():
    """In front: V0 = -Z0 I0 with the impedance of the network behind the relay."""
    i0, z0 = 0.2 + 0j, cmath.rect(3, math.radians(70))
    way = {"looks": "forward", "angle_degree": 60, "polarised_by": "residual_voltage"}
    assert earth_current([i0, 0, 0], [-z0 * i0, 0, 0], way) == pytest.approx(0.6) and earth_current([i0, 0, 0], [z0 * i0, 0, 0], way) == 0
    by_two = way | {"polarised_by": "negative_sequence"}
    assert earth_current([i0, 0, i0], [0, 0, -z0 * i0], by_two) == pytest.approx(0.6) and earth_current([i0, 0, i0], [0, 0, z0 * i0], by_two) == 0


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("position", [2, 50, 98])
def test_parallel_feeders_need_direction_at_the_far_end(kind, position):
    network, asked = parallel(), fault("ab", position, kind)
    near = [relay(f"{line}-a", line, "from", 200, 0.3) for line in ("ab", "ab2")]
    far = [relay(f"{line}-b", line, "to", 200, 0.1) for line in ("ab", "ab2")]
    plain, = solve(network, near + far, [asked])["relay_operations"]
    aware, = solve(network, near + [d | {"direction": WAY} for d in far], [asked])["relay_operations"]
    def first(row):
        return {t["device_id"] for t in row["trips"] if t["order"] == 1}

    assert first(aware) == {"ab-a", "ab-b"} and aware["verdict"] in ("selective", "margin_short")
    assert "ab2-b" in first(plain) and plain["verdict"] == "not_selective"


def test_directional_far_ends_leave_a_fault_at_their_busbar_to_the_near_ends():
    """They look into the lines, away from the fault. That both lines open is right, as both feed it."""
    near = [relay(f"{line}-a", line, "from", 200, 0.1) for line in ("ab", "ab2")]
    far = [relay(f"{line}-b", line, "to", 200, 0.05) | {"direction": WAY} for line in ("ab", "ab2")]
    row, = solve(parallel(), near + far, [fault("b")])["relay_operations"]
    assert row["verdict"] == "selective" and {t["device_id"] for t in row["trips"] if t["order"] == 1} == {"ab-a", "ab2-a"}


def test_direction_in_300_random_networks():
    for seed in range(300):
        draw = random.Random(seed)
        network, kind = radial(3, ("a", "d")), draw.choice(KINDS)
        for grid in network["external_grids"]:
            grid["s_sc_max_mva"], grid["x0x1_max"] = 10 ** draw.uniform(1, 3.5), draw.uniform(0.3, 8)
        earth = {"curve": "iec_standard_inverse", "pickup_a": 1, "time_setting": 0.1, "instantaneous_a": None}
        for polarised in ("residual_voltage", "negative_sequence"):
            device = relay("D", "bc", "from") | {"direction": WAY, "earth": earth | {"direction": WAY | {"polarised_by": polarised}}}
            for place, front in ((fault("bc", draw.uniform(0.01, 99.9), kind), True), (fault("ab", draw.uniform(0.1, 99.99), kind), False), (fault("b", None, kind), False)):
                phase, residual = seen(FaultPlace(network, command([device], [place]), place, None), device)
                if front:
                    assert phase > 0 and (residual > 0 or "earth" not in kind), (seed, kind, "in front")
                else:
                    assert residual == 0 or "earth" not in kind, (seed, kind, "behind", polarised)
                    assert phase == 0, (seed, kind, phase, "behind")


# Differential zones ----------------------------------------------------------------------------------------------------------------------

def test_threshold_on_both_slopes_and_at_the_corner():
    z = zone("x", pickup=100, slopes=(30, 150), corner=1000)
    assert [threshold(z, bias) for bias in (0, 200, 500, 1000, 2000)] == pytest.approx([100, 100, 150, 300, 300 + 1500])


def transformer_network(group):
    """A stiff grid at a, transformer T from a (66 kV) to b (11 kV), a second grid at b, and one line from b to c."""
    network = radial(2, ("a", "c"))
    network["terminals"][0]["nominal_kv"] = 66
    network["lines"] = [row for row in network["lines"] if row["id"] == "bc"]
    star = [part[:2].lower() == "yn" for part in (group, group[len(group.rstrip("0123456789")) - (2 if "yn" in group else 1):])]
    network["types"]["transformer_2w"] = [next(t for t in PLANT["types"]["transformer_2w"] if t["id"] == "tx-20") | {"vector_group": group}]
    network["transformers_2w"] = [{"id": "T", "name": "T", "hv": {"terminal": "a"}, "lv": {"terminal": "b"}, "model": "type", "type_id": "tx-20",
                                   **{f"neutral_{side}": {"earthing": "solid"} for side, earthed in zip(("hv", "lv"), star, strict=True) if earthed}}]
    return network


GROUPS = ["Dyn1", "Dyn5", "Dyn11", "YNyn0", "YNyn6", "YNyn2", "YNd1", "YNd11"]


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("kind", KINDS)
def test_a_transformer_zone_is_quiet_outside_and_sees_the_fault_inside(group, kind):
    network, protects = transformer_network(group), zone("T", pickup=20)
    for place in (fault("a", None, kind), fault("b", None, kind), fault("bc", 30, kind), fault("c", None, kind)):
        difference, bias = quantities(FaultPlace(network, command([], []), place, None), protects)
        assert max(bias) > 100 and max(difference) < 1e-6 * max(bias), (group, kind, place["element_id"])
    for side in ("hv", "lv"):
        place = FaultPlace(network, command([], []), at_winding("T", side, kind), None)
        busbar = FaultPlace(network, command([], []), fault("a" if side == "hv" else "b", None, kind), None)
        assert place.at()[0] == pytest.approx(busbar.at()[0], rel=1e-5)  # the same place electrically
        difference, bias = quantities(place, protects)
        # A fault between two phases looks like 1 : 2 : 1 behind an odd clock number, sqrt(3) smaller than the fault current.
        odd = int(group.lstrip("DYNdyn")) % 2
        turned = 2 / math.sqrt(3) if kind == "phase_to_phase" and side == "lv" and odd else 1
        if kind in ("three_phase", "phase_to_phase"):  # no zero sequence is taken out, so the difference is the fault current itself
            assert max(difference) == pytest.approx(1000 * place.at()[0] * (1 if side == "hv" else 11 / 66) * turned, rel=1e-5)
        assert max(difference) > 1.5 * max(bias) * (1 if "earth" not in kind else 0.99), (group, kind, side)


@pytest.mark.parametrize("kind", KINDS)
def test_line_and_busbar_zones(kind):
    """The plant has cables with charging current, earthing transformers and motors at its busbars."""
    for protects, within, without in ((zone("F1"), [fault("F1", 5, kind), fault("F1", 95, kind)], [fault("mill", None, kind), fault("main-A", None, kind), fault("F2", 50, kind)]),
                                      (zone("mill"), [fault("mill", None, kind)], [fault("F1", 98, kind), fault("F2", 2, kind), fault("pumps", None, kind)]),
                                      (zone("main-A"), [fault("main-A", None, kind)], [fault("F1", 0.5, kind), fault("F3", 50, kind), fault("grid-66", None, kind), at_winding("T1", "lv", kind)])):
        for place in within:
            shot = FaultPlace(PLANT, command([], []), place, None)
            difference, _ = quantities(shot, protects)
            assert max(difference) == pytest.approx(1000 * shot.at()[0], rel=2e-2 if protects["element_id"] == "F1" else 1e-6), place["element_id"]
        for place in without:
            difference, bias = quantities(FaultPlace(PLANT, command([], []), place, None), protects)
            limit = 5 if protects["element_id"] == "F1" else 1e-6 * max(bias) + 1e-6  # A; the cable takes a few ampere of charging current
            assert max(difference) < limit, (protects["element_id"], place["element_id"], max(difference))


def test_tap_changer_gives_the_difference_of_its_ratio():
    network = transformer_network("YNd11")
    network["transformers_2w"][0]["tap_position"] = -8  # 8 steps of 1.25 % at the HV side
    difference, bias = quantities(FaultPlace(network, command([], []), fault("bc", 50), None), zone("T"))
    hv, lv = 1.0, 0.9  # an HV winding with 10 % fewer turns carries 1 / 0.9 of the current that the relay expects
    assert max(difference) / max(bias) == pytest.approx((hv / lv - 1) / ((hv / lv + 1) / 2), rel=1e-3)


def test_a_zone_opens_all_ends_and_leaves_faults_outside_to_the_others():
    network = parallel()
    devices = [relay("A", "ab", "from", 200, 0.3), relay("A2", "ab2", "from", 200, 0.3), relay("BC", "bc", "from", 200, 0.1)]
    asked = command(devices, [fault("ab", 40, name="in"), fault("bc", 40, name="out"), fault("b", None, name="bar")]) | {"differentials": [zone("ab", "ZL"), zone("b", "ZB")]}
    result, notes = run_plant_study(network, asked)
    assert result, [n.message for n in notes]
    order = {o["name"]: [(t["device_id"], t["element_id"], t["side"], t["order"], t["stage"]) for t in o["trips"] if t["order"] == 1] for o in result["relay_operations"]}
    assert order["in"] == [("ZL", "ab", "from", 1, "differential"), ("ZL", "ab", "to", 1, "differential")]
    assert order["out"] == [("BC", "bc", "from", 1, "phase")]
    assert sorted(t[1] for t in order["bar"]) == ["ab", "ab2", "bc"] and {t[0] for t in order["bar"]} == {"ZB"}
    assert {o["verdict"] for o in result["relay_operations"]} == {"selective"}
    rows = [r["cells"] for r in next(t for t in result["tables"] if t["title"] == "What the differential zones measure")["rows"]]
    assert [(r[0], r[1], r[-1]) for r in rows] == [("in", "ZL", "yes"), ("in", "ZB", "no"), ("out", "ZL", "no"), ("out", "ZB", "no"), ("bar", "ZL", "no"), ("bar", "ZB", "yes")]
    # The zone fails as a whole; then the overcurrent relays follow.
    second = [t["device_id"] for t in next(o for o in result["relay_operations"] if o["name"] == "in")["trips"] if t["order"] == 2]
    assert "ZL" not in second and "A" in second


def test_a_zone_needs_no_other_relay():
    result, notes = run_plant_study(transformer_network("Dyn11"), command([], [at_winding("T", "lv")]) | {"differentials": [zone("T")]})
    row, = result["relay_operations"]
    assert row["side"] == "lv" and row["verdict"] == "selective" and row["cleared_s"] == pytest.approx(0.09)


# Heat ------------------------------------------------------------------------------------------------------------------------------------

def test_heat_of_a_fault_cleared_in_two_steps_by_hand():
    """Grids at both ends of ab. b opens at 0.16 s, a at 0.36 s. The relay sees its own source only, so its current stays the same."""
    network = radial(1, ("a", "b"))
    devices = [relay("A", "ab", "from", 100, 0.3) | {"curve": "definite_time"}, relay("B", "ab", "to", 100, 0.1) | {"curve": "definite_time"}]
    asked = fault("ab", 25)
    grid = 11 ** 2 / 200 / math.hypot(1, 0.1) * complex(0.1, 1)
    near, far = (11 / math.sqrt(3) / abs(grid + share * complex(0.2, 0.4)) for share in (0.25, 0.75))
    first, last = max(near, far), near
    result, _ = run_plant_study(network, command(devices, [asked]) | {"withstands": [{"element_id": "ab", "side": "from", "ka": 10, "seconds": 0.5}]})
    table = next(t for t in result["tables"] if t["title"] == "Heat until the fault is cleared")
    row, = table["rows"]
    heat = first ** 2 * 0.16 + last ** 2 * 0.2
    assert row["cells"][2:] == [pytest.approx(heat, rel=1e-6), None, 50, pytest.approx(2 * heat, rel=1e-6), "yes" if heat < 50 else "no", "not cleared"]
    weak, _ = run_plant_study(network, command(devices, [asked]) | {"withstands": [{"element_id": "ab", "side": "to", "ka": 1, "seconds": 1}]})
    assert any("heat in ab" in v["kind"] and v["limit"] == 1 for v in weak["violations"])
    limit = next(s for s in weak["charts"][0]["series"] if s["name"] == "Limit of ab")
    assert all(x ** 2 * y == pytest.approx(1e6) for x, y in zip(limit["x"], limit["y"], strict=True))


def test_a_fault_at_the_terminals_does_not_heat_the_winding_with_its_own_current():
    """Fault at the 66 kV terminals of T. The winding carries only what comes from the grid at c, through T and the line bc."""
    network, asked = transformer_network("YNd11"), at_winding("T", "hv")
    limit = {"withstands": [{"element_id": "T", "side": "hv", "ka": 10, "seconds": 1}], "differentials": [zone("T")]}
    row, = next(t for t in run_plant_study(network, command([], [asked]) | limit)[0]["tables"] if t["title"] == "Heat until the fault is cleared")["rows"]
    place = FaultPlace(network, command([], []), asked, None)
    lv = np.abs(PHASES @ place.at()[1]["T", "lv"]).max() * 11 / 66
    assert row["cells"][2] == pytest.approx(lv ** 2 * 0.09, rel=1e-6) and lv < place.at()[0] / 3


@pytest.mark.parametrize("more,code", [
    ({"differentials": [zone("nowhere")]}, "UNKNOWN_ELEMENT"), ({"differentials": [zone("ab", slopes=(50, 20))]}, "SLOPES"), ({"differentials": [zone("ab", "R")]}, "DUPLICATE_ID"),
    ({"withstands": [{"element_id": "b", "side": "from", "ka": 1, "seconds": 1}]}, "UNKNOWN_ELEMENT"), ({"withstands": [{"element_id": "ab", "side": "hv", "ka": 1, "seconds": 1}]}, "UNKNOWN_SIDE"),
    ({"faults": [fault("ab", 50) | {"side": "hv"}]}, "FAULT_POSITION"), ({"devices": []}, "NOTHING_TO_STUDY")])
def test_wrong_input_is_named(more, code):
    assert code in [d.code for d in validate_plant_command(command([relay("R", "ab", "from")], [fault("ab", 50)]) | more, radial())]


def test_a_transformer_fault_needs_its_side():
    network = transformer_network("Dyn11")
    assert [d.code for d in validate_plant_command(command([relay("R", "T", "hv")], [fault("T", None)]), network)] == ["FAULT_POSITION"]
    assert validate_plant_command(command([relay("R", "T", "hv")], [at_winding("T", "hv")]), network) == []


def test_ends_of_a_busbar_zone_are_its_breakers():
    assert {(e["element_id"], e["side"]) for e in ends_of(PLANT, zone("main-A"))} == {("T1", "lv"), ("F1", "from"), ("F3", "from")}


def test_a_relay_in_front_of_a_faulty_winding():
    """The fault lies behind the relay at the HV side: it opens the way from the 66 kV grid, and the LV relay the way from the other one."""
    network = transformer_network("Dyn11")
    devices = [relay("HV", "T", "hv", 100, 0.1), relay("LV", "T", "lv", 400, 0.1)]
    whole, inside = (solve(network, devices, [place])["relay_operations"][0] for place in (fault("a", None), at_winding("T", "hv")))
    assert {t["device_id"] for t in inside["trips"] if t["order"] == 1} == {"HV", "LV"} and inside["verdict"] == "selective"
    assert whole["verdict"] == "not_cleared"  # at the busbar itself nothing can stop the grid
    distance = {"line_angle_degree": 80, "k0_magnitude": 0, "k0_degree": 0, "zones": [{"direction": "forward", "reach_ohm": 5, "time_s": 0.05}]}
    seen_by = solve(network, [relay("HV", "T", "hv") | {"distance": distance, "curve": None, "pickup_a": None, "time_setting": None}, devices[1]], [at_winding("T", "hv")])
    assert next(t for t in seen_by["relay_operations"][0]["trips"] if t["device_id"] == "HV")["stage"] == "zone_1"


def test_a_zone_on_everything_in_40_random_networks():
    """Meshed networks with one or two sources. Only the zone with the fault inside opens, and that clears it."""
    for seed in range(40):
        draw = random.Random(seed)
        lines = draw.randint(2, 5)
        network = radial(lines, tuple(draw.sample("abcdef"[:lines + 1], draw.randint(1, 2))), draw.random() < 0.5)
        places = [t["id"] for t in network["terminals"]]
        for n in range(draw.randint(0, 3)):
            start, end = draw.sample(places, 2)
            network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": f"x{n}", "name": f"x{n}", "from": {"terminal": start}, "to": {"terminal": end}, "length_km": draw.uniform(0.5, 6)})
        zones = [zone(name, f"Z {name}", pickup=20) for name in [row["id"] for row in network["lines"]] + places]
        kind, on_line = draw.choice(KINDS), draw.random() < 0.6
        asked = fault(draw.choice(network["lines"])["id"], draw.uniform(0.5, 99.5), kind) if on_line else fault(draw.choice(places), None, kind)
        result, notes = run_plant_study(network, command([], [asked]) | {"differentials": zones})
        assert result, [n.message for n in notes]
        row, = result["relay_operations"]
        assert row["verdict"] == "selective" and {t["device_id"] for t in row["trips"] if t["order"] == 1} == {f"Z {asked['element_id']}"}, seed


def test_what_the_calculation_leaves_out_has_no_breaker_and_no_fault():
    """c is out of service, so the line bc is left out: it is no end of the busbar zone at b, and a transformer that touches a dead terminal takes no fault."""
    network = radial(2)
    next(t for t in network["terminals"] if t["id"] == "c")["out_of_service"] = True
    assert [(e["element_id"], e["side"]) for e in ends_of(network, zone("b"))] == [("ab", "to")]
    dead = transformer_network("Dyn11")
    next(t for t in dead["terminals"] if t["id"] == "b")["out_of_service"] = True
    result, notes = run_plant_study(dead, command([relay("R", "T", "hv")], [at_winding("T", "hv")]))
    assert result is None and any("left out of this study" in n.message for n in notes)


def test_a_thermal_limit_is_drawn_without_any_overcurrent_curve():
    """Only a differential zone, and 10 kA for 1 s: the line goes through 10 kA at 1 s and 100 kA at 0.01 s."""
    result, _ = run_plant_study(radial(1), command([], [fault("ab", 50)]) | {"differentials": [zone("ab")], "withstands": [{"element_id": "ab", "side": "from", "ka": 10, "seconds": 1}]})
    drawn, = result["charts"]
    limit, = drawn["series"]
    assert limit["name"] == "Limit of ab" and (limit["x"][-1], limit["y"][-1]) == pytest.approx((100000, 0.01))
    assert all(x ** 2 * y == pytest.approx(1e8) for x, y in zip(limit["x"], limit["y"], strict=True))
