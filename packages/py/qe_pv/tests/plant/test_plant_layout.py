"""Filling an area with modules, counted and measured by hand (Phase 4, layout)."""
import math

import numpy as np
import pytest
from plant_cases import EAST_WEST, SEGMENT, TRACKER, plant, wall
from qe_pv.adapters.pvlib.models import darkest_day
from qe_pv.plant.layout import LayoutError, build


def corners(module, table):
    a = table.corner + module.u * table.along + module.v * table.up
    return np.array([a, a + module.width * table.along, a + module.width * table.along + module.height * table.up, a + module.height * table.up])


def away(point, p, q):
    way = q - p
    t = np.clip((point - p) @ way / (way @ way), 0, 1)
    return np.hypot(*(point - p - t * way))


def test_count_by_hand():
    """58 m between the setbacks hold 50 frames of 1.134 + 0.02 m. A row is 4.576 m x cos 15 deep, and five fit at a pitch of 7 m into 38 m."""
    modules, tables = build(plant())
    assert int((58 + 0.02) // 1.154) == 50 and int((38 - 4.576 * math.cos(math.radians(15))) // 7) + 1 == 5
    assert len(modules) == 50 * 2 * 5 and len(tables) == 5
    assert len({m.key for m in modules}) == 500


@pytest.mark.parametrize("change", [{}, {"azimuth_deg": 37, "tilt_deg": 25}, {"azimuth_deg": 200, "orientation": "landscape", "frame": {"up": 3, "wide": 2}, "frame_gap_m": 0.5}, EAST_WEST | {"azimuth_deg": 70}, TRACKER | {"azimuth_deg": 100},
                                    {"racking": "flush", "tilt_deg": 12, "azimuth_deg": 20, "row_spacing": {"mode": "pitch", "gap_m": 0.02}}, {"alignment": "justify", "frame": {"up": 1, "wide": 4}, "frame_gap_m": 0.3}])
def test_no_module_leaves_the_area_or_touches_a_wall(change):
    outline = [[0, 0], [70, -10], [85, 40], [40, 25], [5, 60]]  # with a corner that points inwards
    walls = [wall(20, 8, 6, 5, 3), wall(50, 15, 4, 4, 0)]
    modules, tables = build(plant(SEGMENT | change | {"polygon": outline}, keepouts=walls))
    assert len(modules) > 100
    boxes = []
    for m in modules:
        plan = corners(m, tables[m.table])[:, :2]
        boxes.append(plan)
        for polygon, least, keep_in in ((outline, 1.0, True), *((w["polygon"], 0.5, False) for w in walls)):
            edge = np.asarray(polygon, dtype=float)
            nearest = min(away(c, p, q) for c in plan for p, q in zip(edge, np.roll(edge, -1, axis=0), strict=True))
            nearest = min(nearest, *(away(c, p, q) for c in edge for p, q in zip(plan, np.roll(plan, -1, axis=0), strict=True)))
            assert nearest > least - 1e-6
            # Winding number of the middle of the module: once around inside the area, not at all inside a wall.
            middle = plan.mean(axis=0)
            turn = sum(math.atan2(*(np.cross(np.append(p - middle, 0), np.append(q - middle, 0))[2], (p - middle) @ (q - middle))) for p, q in zip(edge, np.roll(edge, -1, axis=0), strict=True))
            assert (abs(turn) > 3) == keep_in
    # No two modules lie on each other: separated along one of their own axes.
    centre = np.array([b.mean(axis=0) for b in boxes])
    for i in range(0, len(boxes), 7):
        for j in np.flatnonzero(np.hypot(*(centre - centre[i]).T) < 3):
            if i != j:
                gaps = []
                for box in (boxes[i], boxes[j]):
                    for way in (box[1] - box[0], box[3] - box[0]):
                        a, b = boxes[i] @ way, boxes[j] @ way
                        gaps.append(max(a.min() - b.max(), b.min() - a.max()))
                assert max(gaps) > -1e-6


def test_modules_look_where_they_should():
    for azimuth in (0, 90, 215):
        modules, tables = build(plant({"azimuth_deg": azimuth, "tilt_deg": 20}))
        normal = np.cross(tables[0].up, tables[0].along)
        assert math.degrees(math.atan2(normal[0], normal[1])) % 360 == pytest.approx(azimuth, abs=1e-6)
        assert math.degrees(math.acos(normal[2])) == pytest.approx(20)
    _, tables = build(plant(EAST_WEST))
    looks = {round(math.degrees(math.atan2(*np.cross(t.up, t.along)[:2])) % 360) for t in tables}
    assert looks == {90, 270}


def test_east_west_pairs_meet_at_the_ridge():
    modules, tables = build(plant(EAST_WEST))
    one, two = tables[0], tables[1]
    tops = [t.corner + t.up * t.height for t in (one, two)]
    assert tops[0][2] == pytest.approx(tops[1][2])
    assert abs(tops[0][0] - tops[1][0]) == pytest.approx(0.05)


def test_flush_modules_lie_in_the_roof():
    modules, _ = build(plant({"racking": "flush", "tilt_deg": 12, "azimuth_deg": 0, "row_spacing": {"mode": "pitch", "gap_m": 0.02}, "base_height_m": 5}))
    for m in modules:  # the roof falls to the north
        assert m.centre[2] == pytest.approx(5 + (40 - 1 - m.centre[1]) * math.tan(math.radians(12)) + math.tan(math.radians(12)), abs=1e-6)


def test_shade_free_rows_by_hand():
    """Between nine and three on the darkest day the sun is lowest at nine and three."""
    d = plant({"row_spacing": {"mode": "shade_free", "from_h": 9, "to_h": 15}, "tilt_deg": 20})
    _, tables = build(d, darkest_day)
    pitch = tables[1].corner[1] - tables[0].corner[1]
    phi, tilt, w = math.radians(-12.8), math.radians(23.44), math.radians(-45)
    height = math.asin(math.sin(phi) * math.sin(tilt) + math.cos(phi) * math.cos(tilt) * math.cos(w))
    north = math.cos(phi) * math.sin(tilt) - math.sin(phi) * math.cos(tilt) * math.cos(w)
    slope = math.radians(20)
    assert abs(pitch) == pytest.approx(4.576 * math.cos(slope) + 4.576 * math.sin(slope) * north / math.sin(height), rel=1e-6)


def test_choices_of_the_user():
    first = build(plant())[0]
    fewer = build(plant({"removed": [first[0].key, first[7].key], "max_modules": 300}))[0]
    assert len(fewer) == 300 and first[0].key not in {m.key for m in fewer}
    right = build(plant({"alignment": "right"}))[0]
    assert max(m.centre[0] for m in right) == pytest.approx(59 - 1.134 / 2)
    assert min(m.centre[0] for m in build(plant({"alignment": "left"}))[0]) == pytest.approx(1 + 1.134 / 2)


@pytest.mark.parametrize(("change", "word"), [({"polygon": [[0, 0], [10, 10], [10, 0], [0, 10]]}, "crosses itself"), ({"row_spacing": {"mode": "pitch", "pitch_m": 3}}, "do not fit into a pitch"),
                                              ({"row_spacing": {"mode": "shade_free", "from_h": 4, "to_h": 15}}, "below the horizon")])
def test_drawings_that_cannot_be_built_are_refused_by_name(change, word):
    with pytest.raises(LayoutError, match=word) as problem:
        build(plant(change), darkest_day)
    assert problem.value.element == "A" and problem.value.field


def test_outlines_that_can_and_cannot_be_built():
    """A U, an E and a comb have sides on one line that do not touch. A bow tie, a side that runs back over another, and a corner on another side are refused."""
    from qe_pv.plant.layout import crosses_itself
    u = [[0, 0], [60, 0], [60, 40], [40, 40], [40, 15], [20, 15], [20, 40], [0, 40]]
    comb = [[0, 0], [50, 0], [50, 20], [40, 20], [40, 10], [30, 10], [30, 20], [20, 20], [20, 10], [10, 10], [10, 20], [0, 20]]
    turned = [[x * 0.8 - y * 0.6, x * 0.6 + y * 0.8] for x, y in u]
    assert not any(crosses_itself(p) for p in (u, u[::-1], comb, turned))
    for bad in ([[0, 0], [10, 10], [10, 0], [0, 10]], [[0, 0], [10, 0], [10, 5], [8, 0], [2, 0], [0, 5]], [[0, 0], [10, 0], [10, 10], [5, 0], [0, 10]]):
        assert crosses_itself(bad)
    modules, _ = build(plant({"polygon": u}))
    assert modules and all(not (20 < m.centre[0] < 40 and m.centre[1] > 15) for m in modules)  # nothing between the wings
    assert any(m.centre[0] < 20 and m.centre[1] > 20 for m in modules) and any(m.centre[0] > 40 and m.centre[1] > 20 for m in modules)


@pytest.mark.parametrize("tilt", [90, 89.9999])
@pytest.mark.parametrize("most", [None, 1])
def test_an_upright_flush_area_is_refused_and_does_not_run_for_ever(tilt, most):
    """Its rows have no depth on the plan, so the next row would never come (review of PR 103)."""
    upright = {"racking": "flush", "tilt_deg": tilt} | ({"max_modules": most} if most else {})
    with pytest.raises(LayoutError, match="cannot stand upright") as problem:
        build(plant(upright))
    assert problem.value.field == "tilt_deg"
    steep, _ = build(plant({"racking": "flush", "tilt_deg": 80, "max_modules": 7}))
    assert len(steep) == 7
