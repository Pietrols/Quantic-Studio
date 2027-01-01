"""Distance elements against hand calculations and known answers (WP-3.65)."""
import cmath
import copy
import math
import random

import pytest
from qe_core.studies.plant import validate_plant_command
from qe_power.native.protection.anywhere import FaultPlace
from qe_power.native.protection.distance import LOOPS, circle, loops, sees, started
from qe_power.native.protection.operation import measure
from qe_power.native.study import run_plant_study
from test_relay_operation import KINDS, command, fault, radial, relay, solve

LINE = complex(0.2, 0.4)  # ohm, every line of the simple network
ZERO = complex(0.6, 1.4)
K0 = (ZERO - LINE) / (3 * LINE)
ANGLE = math.degrees(cmath.phase(LINE))
HIT = {"three_phase": set(LOOPS), "phase_to_phase": {"bc"}, "phase_to_earth": {"a-earth"}, "two_phase_to_earth": {"bc", "b-earth", "c-earth"}}


def zone(share, seconds, direction="forward"):
    return {"direction": direction, "reach_ohm": share * abs(LINE), "time_s": seconds}


def distance(name, element, side, zones=None, **more):
    zones = zones or [zone(0.8, 0.02), zone(1.2, 0.4)]
    off = {"curve": None, "pickup_a": None, "time_setting": None}
    return relay(name, element, side) | off | {"distance": {"line_angle_degree": ANGLE, "k0_magnitude": abs(K0), "k0_degree": math.degrees(cmath.phase(K0)), "zones": zones}} | more


def seen(network, device, asked):
    return measure(FaultPlace(network, command([device], [asked]), asked, None), device)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("position", [0.5, 30, 80, 99])
def test_the_faulty_loops_measure_the_way_to_the_fault(kind, position):
    found = seen(radial(), distance("D", "bc", "from"), fault("bc", position, kind))
    for loop in HIT[kind]:
        z, forward = found[loop]
        assert z == pytest.approx(LINE * position / 100, rel=1e-9) and forward, loop
    for loop, (z, _) in found.items():
        assert abs(z) >= abs(LINE) * position / 100 * (1 - 1e-9), loop  # no healthy loop measures less


@pytest.mark.parametrize("kind", KINDS)
def test_reach_goes_on_through_the_next_line(kind):
    z, _ = seen(radial(), distance("D", "ab", "from"), fault("bc", 25, kind))[min(HIT[kind])]
    assert z == pytest.approx(1.25 * LINE, rel=1e-9)


def test_infeed_makes_the_fault_look_farther_away():
    """Grids at a and b, fault half way along bc. The relay at a sees Zab + Zbc / 2 (1 + Ib / Ia), with both currents worked by hand."""
    network, asked = radial(2, ("a", "b")), fault("bc", 50)
    grid = 11 ** 2 / 200 / math.hypot(1, 0.1) * complex(0.1, 1)
    ratio = (grid + LINE) / grid  # current from b over current from a: two equal sources feed the busbar b
    found = seen(network, distance("D", "ab", "from"), asked)
    assert found["ab"][0] == pytest.approx(LINE + LINE / 2 * (1 + ratio), rel=1e-9)


def test_fault_resistance_moves_the_impedance_to_the_right():
    found = seen(radial(), distance("D", "bc", "from"), fault("bc", 50, "three_phase", 0.15))
    assert found["ab"][0] == pytest.approx(LINE / 2 + 0.15, rel=1e-9)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("position,expected", [(79, [0, 1]), (81, [1]), (100, [1])])
def test_faults_fall_in_the_right_zone(kind, position, expected):
    device = distance("D", "ab", "from")
    asked = fault("ab", position, kind) if position < 100 else fault("b", None, kind)
    assert started(device["distance"], seen(radial(), device, asked)) == expected
    beyond = [(19, [1]), (21, [])]
    for further, zones in beyond:
        assert started(device["distance"], seen(radial(), device, fault("bc", further, kind))) == zones


@pytest.mark.parametrize("kind", KINDS)
def test_direction_also_holds_at_the_relay_itself(kind):
    """Grids at both ends. The relay looks from b into bc; faults at b, just behind it and just in front of it have almost no voltage."""
    network = radial(3, ("a", "d"))
    device = distance("D", "bc", "from", [zone(0.8, 0.02), zone(1.2, 0.4), zone(0.3, 0.6, "reverse")])
    for asked, expected in ((fault("bc", 0.001, kind), [0, 1]), (fault("ab", 99.999, kind), [2]), (fault("b", None, kind), [2]), (fault("ab", 80, kind), [2]), (fault("ab", 10, kind), [])):
        assert started(device["distance"], seen(network, device, asked)) == expected, asked


def test_direction_and_reach_in_300_random_networks():
    """Sources from 10 to 3000 MVA with any zero sequence, reach up to 20 lines. Without the negative sequence about 1 in 6 earth
    faults behind the relay started a forward zone, through a loop of the healthy phases."""
    for seed in range(300):
        draw = random.Random(seed)
        network, reach, kind = radial(3, ("a", "d")), draw.uniform(0.5, 20), draw.choice(KINDS)
        for grid in network["external_grids"]:
            grid["s_sc_max_mva"], grid["x0x1_max"] = 10 ** draw.uniform(1, 3.5), draw.uniform(0.3, 8)
        device = distance("D", "bc", "from", [zone(reach, 0), zone(500, 0, "reverse")])
        behind = fault("ab", draw.uniform(0.5, 99.99), kind)
        assert started(device["distance"], seen(network, device, behind)) == [1], (seed, "behind")
        resistive = behind | {"fault_r_ohm": draw.uniform(0, 3)}
        assert 0 not in started(device["distance"], seen(network, device, resistive)), (seed, "behind, with resistance")
        front = fault("bc", draw.uniform(0.01, min(99, 99 * reach)), kind)
        assert started(device["distance"], seen(network, device, front)) == [0], (seed, "in front")


def test_mho_circle_by_hand():
    element = {"line_angle_degree": 60, "zones": [{"direction": "forward", "reach_ohm": 10, "time_s": 0}]}
    z, inside = element["zones"][0], lambda r, x: sees(element["zones"][0], element, complex(r, x), True)
    assert inside(0, 0) and inside(5, 8.660254) and not inside(5.01, 8.68)
    assert inside(4.99, 0) and not inside(5.01, 0)  # the circle meets the R axis at 10 cos 60
    assert not sees(z, element, complex(1, 1), False) and not inside(-0.01, -0.01)
    r, x = circle(z, element)
    assert all(abs(complex(a, b) - cmath.rect(5, math.radians(60))) == pytest.approx(5) for a, b in zip(r, x, strict=True))


def test_two_lines_with_distance_relays_trip_in_order():
    """Relays at a, b and c. A fault at 90 % of bc: b in zone 2, a behind it in zone 3. At 50 %: b in zone 1, a in zone 2 or 3."""
    third = zone(2.6, 1.0)
    devices = [distance(n, line, "from", [zone(0.8, 0.02), zone(1.2, 0.4), third]) for n, line in (("A", "ab"), ("B", "bc"), ("C", "cd"))]
    result = solve(radial(), devices, [fault("bc", 50, name="middle"), fault("bc", 90, "phase_to_earth", name="end"), fault("bc", 10, name="near")])
    order = {o["name"]: [(t["device_id"], t["order"], t["stage"], round(t["relay_s"], 9)) for t in o["trips"]] for o in result["relay_operations"]}
    assert order == {"middle": [("B", 1, "zone_1", 0.02), ("A", 2, "zone_3", 1.0)], "end": [("B", 1, "zone_2", 0.4), ("A", 2, "zone_3", 1.0)], "near": [("B", 1, "zone_1", 0.02), ("A", 2, "zone_2", 0.4)]}
    assert {o["verdict"] for o in result["relay_operations"]} == {"selective"}
    rows = next(t for t in result["tables"] if t["title"] == "What the distance relays measure")["rows"]
    assert len(rows) == 9 and next(r["cells"] for r in rows if r["cells"][:2] == ["end", "B"])[2:] == ["a-earth", pytest.approx(0.18), pytest.approx(0.36), pytest.approx(0.9 * abs(LINE)), "forward", "2", 0.4]
    assert next(r["cells"] for r in rows if r["cells"][:2] == ["middle", "B"])[2] == "ab"  # all six loops agree for a three-phase fault
    planes = [c for c in result["charts"] if c.get("equal")]
    assert [c["title"] for c in planes] == ["R-X diagram of A", "R-X diagram of B", "R-X diagram of C"]
    assert [s["name"] for s in planes[1]["series"]] == ["Zone 1", "Zone 2", "Zone 3", "Line bc", "middle", "end", "near"] and not any(c["title"].startswith("Time-current") for c in result["charts"])


def test_direction_solves_the_parallel_feeder_that_overcurrent_cannot():
    """Both ends of two parallel lines. The far relay of the healthy line sees the fault behind it and stays."""
    network = radial(1)
    network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": "ab2", "name": "ab2"})
    devices = [distance(f"{line}-{side}", line, side) for line in ("ab", "ab2") for side in ("from", "to")]
    for position in (5, 50, 95):
        row, = solve(network, devices, [fault("ab", position)])["relay_operations"]
        assert row["verdict"] == "selective" and {t["device_id"] for t in row["trips"] if t["order"] == 1} == {"ab-from", "ab-to"}


def test_distance_and_overcurrent_in_one_relay():
    both = distance("both", "ab", "from", [zone(0.8, 0.02)]) | {"curve": "iec_standard_inverse", "pickup_a": 200, "time_setting": 0.1}
    result = solve(radial(1), [both], [fault("ab", 50, name="zone"), fault("ab", 95, name="curve")])
    assert [o["trips"][0]["stage"] for o in result["relay_operations"]] == ["zone_1", "phase"]


@pytest.mark.parametrize("change,code", [
    ({"curve": None}, "OVERCURRENT"), ({"curve": None, "pickup_a": None, "time_setting": None}, "OVERCURRENT"),
    ({"distance": {"line_angle_degree": 0, "k0_magnitude": 0, "k0_degree": 0, "zones": [zone(1, 0)]}}, "SCHEMA_INVALID"), ({"distance": {"line_angle_degree": 60, "k0_magnitude": 0, "k0_degree": 0, "zones": []}}, "SCHEMA_INVALID")])
def test_an_incomplete_relay_is_named(change, code):
    network, asked = radial(), command([relay("R", "ab", "from") | change], [fault("ab", 50)])
    assert validate_plant_command(asked, network)[0].code == code and run_plant_study(network, asked)[0] is None


def test_a_relay_without_a_curve_cannot_be_graded_by_curves():
    asked = command([distance("D", "ab", "from"), relay("R", "bc", "from")], [], [("R", "D", "c")])
    assert [d.code for d in validate_plant_command(asked, radial())] == ["NO_CURVE"]


def test_no_current_measures_nothing():
    assert loops([0j, 0j, 0j], [0j, 1 + 0j, 0j], 1 + 0j, distance("D", "ab", "from")["distance"]) == {}


def test_a_correct_scheme_is_called_selective():
    """The relays at b look into their lines and do not see a fault at b. Zone 2 from the far ends is the right answer, not a mistake."""
    devices = [distance(f"{line}-{side}", line, side) for line in ("ab", "bc") for side in ("from", "to")]
    row, = solve(radial(2, ("a", "c")), devices, [fault("b")])["relay_operations"]
    assert row["verdict"] == "selective" and {(t["device_id"], t["stage"], t["nearest"]) for t in row["trips"] if t["order"] == 1} == {("ab-from", "zone_2", True), ("bc-to", "zone_2", True)}


@pytest.mark.parametrize("form", ["parallel", "per unit"])
def test_imported_and_parallel_lines_are_drawn_as_they_measure(form):
    """The line in the R-X diagram ends where the relay measures a fault at the next busbar."""
    network = radial(1)
    line = network["lines"][0]
    if form == "parallel":
        line["parallel"] = 2
    else:
        for key in ("r_ohm_per_km", "x_ohm_per_km", "r0_ohm_per_km", "x0_ohm_per_km", "b_us_per_km", "b0_us_per_km"):
            line.pop(key, None)
        base = 11 ** 2 / network["base_mva"]
        line |= {"length_km": 1, "r_pu": LINE.real / base, "x_pu": LINE.imag / base, "b_pu": 0, "r0_pu": ZERO.real / base, "x0_pu": ZERO.imag / base, "b0_pu": 0}
    result = solve(network, [distance("D", "ab", "from")], [fault("b", name="end")])
    series = {s["name"]: (s["x"][-1], s["y"][-1]) for s in next(c for c in result["charts"] if c.get("equal"))["series"]}
    ohm = LINE / 2 if form == "parallel" else LINE
    assert series["Line ab"] == pytest.approx(series["end"], rel=1e-9) and complex(*series["end"]) == pytest.approx(ohm, rel=1e-9)
