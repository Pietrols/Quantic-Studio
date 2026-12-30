"""Shadows against a second program that throws single rays at every table and wall (Phase 4, shading)."""
import math
from dataclasses import replace

import numpy as np
import pytest
from plant_cases import EAST_WEST, MODULE, SEGMENT, TRACKER, plant, wall
from qe_pv.plant.layout import build
from qe_pv.plant.shade import kinds, shadows, sky

TURNED = {"id": "B", "azimuth_deg": 320, "tilt_deg": 30, "polygon": [[70, 0], [110, 0], [110, 40], [70, 40]], "row_spacing": {"mode": "pitch", "pitch_m": 6}}


def suns(count, seed=1, lowest=6):
    rng = np.random.default_rng(seed)
    h, b = np.radians(rng.uniform(lowest, 75, count)), np.radians(rng.uniform(0, 360, count))
    return np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1)


def turned(table, angle):
    if not table.tracker:
        return table.corner, table.up
    back = np.array([table.along[1], -table.along[0], 0])
    up = back * math.cos(angle) + np.array([0, 0, math.sin(angle)])
    return table.corner - up * table.height / 2, up


def ray_is_blocked(point, sun, tables, walls, own, angle):
    for j, t in enumerate(tables):
        if j == own:
            continue
        corner, up = turned(t, angle)
        a = np.stack([t.along, up, -sun], axis=1)
        if abs(np.linalg.det(a)) < 1e-9:
            continue
        u, v, s = np.linalg.solve(a, point - corner)
        if s > 1e-6 and -1e-9 <= u <= t.length + 1e-9 and -1e-9 <= v <= t.height + 1e-9:
            return True
    for w in walls:
        # Small steps along the ray: slow and without any geometry that the engine uses.
        x0, y0 = w["polygon"][0]
        x1, y1 = w["polygon"][2]
        far = max(0, w["height_m"] - point[2]) / sun[2]
        s = np.arange(0, far, 0.02)
        x, y = point[0] + s * sun[0], point[1] + s * sun[1]
        if np.any((x > x0) & (x < x1) & (y > y0) & (y < y1)):
            return True
    return False


@pytest.mark.parametrize("name,segments,walls", [("rows", [{"row_spacing": {"mode": "pitch", "pitch_m": 5.2}}], []), ("turned rows, four across", [{"azimuth_deg": 33, "orientation": "landscape", "frame": {"up": 4, "wide": 1}, "row_spacing": {"mode": "pitch", "pitch_m": 5.5}}], []),
                                                 ("east-west", [EAST_WEST | {"tilt_deg": 25, "row_spacing": {"mode": "pitch", "pitch_m": 9.2, "ridge_gap_m": 0.3}}], []), ("trackers", [TRACKER | {"row_spacing": {"mode": "pitch", "pitch_m": 3.2}}], []),
                                                 ("walls", [{}], [wall(20, 15, 5, 5, 4), wall(40, 28, 1, 8, 6)]), ("two areas", [{"base_height_m": 0.5}, TURNED | {"base_height_m": 1.5}], [])])
def test_shaded_area_against_single_rays(name, segments, walls):
    d = plant(*(SEGMENT | s for s in segments), keepouts=walls)
    modules, tables = build(d)
    which = kinds(modules, tables, d["segments"], walls)
    directions = suns(60)
    angle = math.radians(35)
    linear, worst = shadows(which, modules, tables, d["segments"], {"M": MODULE}, directions, {0: np.full(len(directions), angle)})
    rng = np.random.default_rng(2)
    seen, by_hand, checked = [], [], 0
    pairs = [(m, k) for m in rng.integers(0, len(modules), 260) for k in rng.integers(0, len(directions), 3)]
    for m, k in pairs:
        module, table = modules[m], tables[modules[m].table]
        corner, up = turned(table, angle)
        facing = np.cross(up, table.along) @ directions[k]
        if facing < 0.02:
            assert facing > 0 or linear[which.of[m], k] == 0  # light from behind
            continue
        steps = (np.arange(6) + 0.5) / 6
        hits = [ray_is_blocked(corner + (module.u + x * module.width) * table.along + (module.v + (table.height / 2 if table.tracker else 0) + y * module.height) * up, directions[k], tables, walls, module.table, angle) for x in steps for y in steps]
        seen.append(float(linear[which.of[m], k]))
        by_hand.append(np.mean(hits))
        checked += 1
    seen, by_hand = np.array(seen), np.array(by_hand)
    assert checked > 200 and (by_hand > 0.05).sum() > 15, name
    exact = not walls and len(segments) == 1 and "east" not in name
    # 36 rays find an area within about a twelfth. Walls and other planes are tested at twelve points of a module in the engine.
    assert np.abs(seen - by_hand).max() < (0.18 if exact else 0.45)
    assert abs((seen - by_hand).mean()) < (0.004 if exact else 0.012)


def as_built(modules, tables):
    """One rectangle for each module that is there."""
    return [replace(tables[m.table], corner=tables[m.table].corner + m.u * tables[m.table].along + (0 if tables[m.table].tracker else m.v) * tables[m.table].up, length=m.width, height=m.height if not tables[m.table].tracker else tables[m.table].height) for m in modules]


@pytest.mark.parametrize("name, segments", [("holes", [{"row_spacing": {"mode": "pitch", "pitch_m": 5.2}}]), ("other planes", [{"base_height_m": 0.5}, TURNED | {"base_height_m": 1.5}]), ("trackers", [TRACKER | {"row_spacing": {"mode": "pitch", "pitch_m": 3.2}}])])
def test_modules_that_are_not_there_throw_no_shadow(name, segments):
    """Two modules in five are taken out at random, some of them only in the upper or lower half of a row. Rays are thrown at the modules that stay."""
    d = plant(*(SEGMENT | s for s in segments))
    rng, whole = np.random.default_rng(8), build(d)[0]
    for number, s in enumerate(d["segments"]):
        s["removed"] = [m.key for m in whole if m.segment == number and rng.random() < 0.4]
    modules, tables = build(d)
    assert 0.5 < len(modules) / len(whole) < 0.7
    which, stand = kinds(modules, tables, d["segments"], []), as_built(modules, tables)
    directions, angle = suns(60, seed=5), math.radians(35)
    linear, _ = shadows(which, modules, tables, d["segments"], {"M": MODULE}, directions, {0: np.full(60, angle)})
    seen, by_hand, full = [], [], []
    for m, k in [(m, k) for m in rng.integers(0, len(modules), 150) for k in rng.integers(0, 60, 2)]:
        module, table = modules[m], tables[modules[m].table]
        corner, up = turned(table, angle)
        if np.cross(up, table.along) @ directions[k] < 0.02:
            continue
        steps = (np.arange(6) + 0.5) / 6
        spots = [corner + (module.u + x * module.width) * table.along + (module.v + (table.height / 2 if table.tracker else 0) + y * module.height) * up for x in steps for y in steps]
        near = [t for t in stand if np.hypot(*(t.corner - table.corner)[:2]) < 200]
        by_hand.append(np.mean([ray_is_blocked(p, directions[k], near, [], -1, angle) for p in spots]))
        full.append(np.mean([ray_is_blocked(p, directions[k], tables, [], module.table, angle) for p in spots]))
        seen.append(float(linear[which.of[m], k]))
    seen, by_hand, full = map(np.array, (seen, by_hand, full))
    assert (by_hand > 0.05).sum() > 10 and full.mean() > 1.2 * by_hand.mean()  # with the whole rows the answer would be clearly another
    assert np.abs(seen - by_hand).max() < (0.2 if name != "other planes" else 0.45) and abs((seen - by_hand).mean()) < (0.006 if name != "other planes" else 0.012)


def test_shadows_of_two_rows_side_by_side():
    """The two rows before a module keep every second column. Low sun from the side moves their shadows by one column, so they fill each other's gaps."""
    d = plant(SEGMENT | {"azimuth_deg": 0, "tilt_deg": 25, "row_spacing": {"mode": "pitch", "pitch_m": 5}})
    whole = build(d)[0]
    column = {c: k for k, c in enumerate(sorted({m.column for m in whole}))}
    d["segments"][0]["removed"] = [m.key for m in whole if m.row in (0, 1) and column[m.column] % 2]
    modules, tables = build(d)
    which, stand = kinds(modules, tables, d["segments"], []), as_built(modules, tables)
    h, b = np.radians([4, 8, 6]), np.radians([13, 20, 6.5])
    directions = np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1)
    linear, worst = shadows(which, modules, tables, d["segments"], {"M": MODULE}, directions)
    rng, gained = np.random.default_rng(3), []
    for m in [m for m, x in enumerate(modules) if x.row == 2 and 24 < column[x.column] < 27 and x.key.endswith("-0")]:
        module, table = modules[m], tables[modules[m].table]
        # One point at random in each of 24 x 24 fields: a regular grid would count the gap of 2 cm between two modules as a whole line.
        spots = [table.corner + (module.u + (i + rng.random()) / 24 * module.width) * table.along + (module.v + (j + rng.random()) / 24 * module.height) * table.up for i in range(24) for j in range(24)]
        for k, sun in enumerate(directions):
            each = [np.array([ray_is_blocked(p, sun, [t for t in stand if t.row == row], [], -1, 0) for p in spots]) for row in (0, 1)]
            assert linear[which.of[m], k] == pytest.approx((each[0] | each[1]).mean(), abs=0.025)
            assert worst[which.of[m], k].max() >= linear[which.of[m], k] - 1e-6
            gained.append((each[0] | each[1]).mean() - max(e.mean() for e in each))
    assert max(gained) > 0.15  # the larger of the two shadows alone would be clearly too small


def test_worst_cell_by_counting_cells():
    """A shadow that covers the lowest 60 mm of a module: the worst cell is covered as far as 60 mm go into it."""
    d = plant({"row_spacing": {"mode": "pitch", "pitch_m": 5.0}, "tilt_deg": 20})
    modules, tables = build(d)
    which = kinds(modules, tables, d["segments"], [])
    for height in np.radians(np.linspace(8, 40, 33)):
        sun = np.array([[0, math.cos(height), math.sin(height)]])  # straight across the rows, which look north
        linear, worst = shadows(which, modules, tables, d["segments"], {"M": MODULE}, sun)
        slope, c = math.radians(20), 4.576
        covered = max(0.0, c - 5.0 * math.sin(height) / math.sin(slope + height))  # length of the slope in the shade
        # The front row stands in the sun; the others are alike.
        front = max(m.centre[1] for m in modules)
        for m in (next(m for m in range(500) if modules[m].centre[1] < front - 5 and abs(modules[m].v) < 1e-9 and 20 < modules[m].centre[0] < 40),):
            assert linear[which.of[m], 0] == pytest.approx(min(1, covered / 2.278), abs=1e-5)
            cell = 2.278 / 24
            lower = min(1.0, covered / cell)
            upper = min(1.0, max(0.0, covered - 1.139) / cell)
            assert worst[which.of[m], 0] == pytest.approx([(lower + upper) / 2] * 3, abs=1e-5)


def test_landscape_loses_one_diode_after_the_other():
    d = plant({"row_spacing": {"mode": "pitch", "pitch_m": 5.0}, "tilt_deg": 20, "orientation": "landscape", "frame": {"up": 4, "wide": 1}})
    modules, tables = build(d)
    which = kinds(modules, tables, d["segments"], [])
    m = next(m for m in range(len(modules)) if modules[m].row == 1 and modules[m].v == 0 and 25 < modules[m].centre[0] < 35)
    slope = math.radians(20)
    for wanted in (0.2, 0.5, 0.9):  # length of the shadow on the slope
        c = 4 * 1.134 + 0.06
        # c - p sin(h) / sin(b + h) = wanted, solved for h
        x = (c - wanted) / 5.0
        height = math.atan(x * math.sin(slope) / (1 - x * math.cos(slope)))
        sun = np.array([[0, math.cos(height), math.sin(height)]])
        worst = shadows(which, modules, tables, d["segments"], {"M": MODULE}, sun)[1][which.of[m], 0]
        assert (worst > 0.99).tolist() == [wanted > 0.19, wanted > 0.57, wanted > 0.95]


def test_sky_between_endless_rows():
    """Crossed strings (Hottel): a strip of width c sees (c + top to top - bottom to front top) / 2c of a sky that is even."""
    d = plant({"polygon": [[0, 0], [400, 0], [400, 60], [0, 60]], "tilt_deg": 30, "row_spacing": {"mode": "pitch", "pitch_m": 6}})
    modules, tables = build(d)
    which = kinds(modules, tables, d["segments"], [])
    light, ground, _ = sky(which, modules, tables, d["segments"], {"M": MODULE}, [])
    slope, c, p = math.radians(30), 4.576, 6.0
    top, bottom, front = np.array([0, c * math.sin(slope)]), np.array([c * math.cos(slope), 0]), np.array([p, c * math.sin(slope)])
    part = (c + math.dist(top, front) - math.dist(bottom, front)) / (2 * c)
    middle = [m for m in range(len(modules)) if 190 < modules[m].centre[0] < 210 and modules[m].row in (1, 2, 3)]
    assert np.mean([light[which.of[m]] for m in middle]) == pytest.approx(part / ((1 + math.cos(slope)) / 2), abs=0.006)
    lone = plant({"polygon": [[0, 0], [20, 0], [20, 7], [0, 7]], "tilt_deg": 30})
    modules, tables = build(lone)
    light, ground, _ = sky(kinds(modules, tables, lone["segments"], []), modules, tables, lone["segments"], {"M": MODULE}, [])
    assert light == pytest.approx(1) and ground == pytest.approx(1)


def test_horizon_takes_light_from_every_direction():
    d = plant({"polygon": [[0, 0], [20, 0], [20, 7], [0, 7]], "tilt_deg": 0.01})
    modules, tables = build(d)
    _, _, far = sky(kinds(modules, tables, d["segments"], []), modules, tables, d["segments"], {"M": MODULE}, [[0, 30], [180, 30]])
    assert far[0] == pytest.approx(math.cos(math.radians(30)) ** 2, abs=0.01)  # even sky above 30 degrees on flat ground
