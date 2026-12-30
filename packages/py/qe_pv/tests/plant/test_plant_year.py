"""The whole chain, hour by hour (Phase 4): against a hand calculation, against limits, and its own bookkeeping."""
import math

import numpy as np
import pytest
from plant_cases import CONDITIONS, EAST_WEST, INVERTER, MODULE, TRACKER, plant, wall, weather
from qe_pv.adapters.pvlib.reference import endless_rows
from qe_pv.plant.simulate import Plant, simulate
from scipy.optimize import minimize_scalar
from test_plant_strings import module_voltage

NOTHING = {"sky_model": "even", "glass": {"model": "ashrae", "b0": 0.05}, "soiling_percent": [0] * 12, "first_light_loss_percent": 0, "spread": {"light_spread_percent": 0, "temperature_spread_k": 0, "tolerance_percent": [0, 0], "seed": 1},
           "delivery": {"transformer": None, "own_use_kw": 0, "own_use_night_kw": 0, "unavailable_percent": 0, "grid_limit_kw": None}}
ONE_ROW = {"polygon": [[0, 0], [25, 0], [25, 7], [0, 7]]}


def run(*segments, when=None, **more):
    p = Plant(plant(*segments, **more))
    return p, simulate(p, when or weather())


def test_one_row_by_hand():
    """No shadows, no spread, no dust: light on the plane, glass, heat and diode equation, all written out here."""
    w = weather(cloud=1)
    p, r = run(ONE_ROW, when=w, conditions=NOTHING, zone={"string_cable": {"material": "copper", "mm2": 1e9}, "ac_cable": {"material": "copper", "mm2": 1e9}, "modules_per_string": 20}, inverter={"efficiency": [{"v_dc_v": None, "points": [[1, 100], [100, 100]]}], "p_dc_start_kw": 0, "night_w": 0, "p_ac_kw": 500, "i_dc_max_a": None})
    n = sum(len(s.modules) for s in p.strings)
    slope = math.radians(15)
    # Even sky and even ground through the glass: integrals over the half sphere, by a fine grid.
    h, b = (g.ravel() for g in np.meshgrid(np.radians(np.arange(-89.75, 90, 0.5)), np.radians(np.arange(0.5, 360, 1)), indexing="ij"))
    face = np.cos(h) * np.cos(b) * math.sin(slope) + np.sin(h) * math.cos(slope)
    area = np.cos(h)
    glass = np.where(face > 0.0, np.maximum(0, 1 - 0.05 * (1 / np.maximum(face, 1e-9) - 1)), 0)
    front = face > 0
    sky_glass = np.sum((glass * face * area)[front & (h > 0)]) / np.sum((face * area)[front & (h > 0)])
    ground_glass = np.sum((glass * face * area)[front & (h < 0)]) / np.sum((face * area)[front & (h < 0)])
    total = []
    for k in range(len(w["start"])):
        height = math.radians(r["height"][k])
        if height < math.radians(2.5) or w["ghi"][k] <= 0:
            total.append(np.nan)
            continue
        j = int(np.flatnonzero(r["day"] == k)[0])
        aoi = math.radians(r["aoi"][0][j])
        dni = (w["ghi"][k] - w["dhi"][k]) / math.sin(height)
        direct = max(0, math.cos(aoi)) * dni * max(0, 1 - 0.05 * (1 / max(math.cos(aoi), 1e-6) - 1))
        light = direct + w["dhi"][k] * (1 + math.cos(slope)) / 2 * sky_glass + w["ghi"][k] * 0.2 * (1 - math.cos(slope)) / 2 * ground_glass
        power, cell = 0.0, w["air_c"][k]
        for _ in range(8):
            power = -minimize_scalar(lambda i, g=light, t=cell: -i * module_voltage(i, g, t), bounds=(0.5 * light / 1000 * 13.8, 0.995 * light / 1000 * 13.85), method="bounded", options={"xatol": 1e-8}).fun
            cell = w["air_c"][k] + (0.9 * light - 0.9 * power / (2.278 * 1.134)) / 29
        total.append(power * n / 1000)
    total = np.array(total)
    use = np.isfinite(total)
    assert use.sum() > 100
    assert np.abs(r["grid"][use] - total[use]).max() < 0.004 * total[use].max()
    assert r["grid"][use].sum() == pytest.approx(total[use].sum(), rel=0.0015)


@pytest.mark.parametrize("segments,walls", [([{}], [wall(20, 15, 5, 5, 4)]), ([EAST_WEST], []), ([TRACKER], []), ([{"row_spacing": {"mode": "pitch", "pitch_m": 5}}], [])])
def test_every_kilowatt_hour_is_on_a_line(segments, walls):
    p, r = run(*segments, keepouts=walls)
    for wanted, first, last in (("light", None, None), ("power", r["nominal"], r["grid"])):
        lines = [x for x in r["ledger"].lines if (x[2] == "light") == (wanted == "light")]
        for a, b in zip(lines, lines[1:], strict=False):
            assert a[4] - a[3] == pytest.approx(b[4], abs=1e-9)
        if first is not None:
            assert first - sum(x[3] for x in lines) == pytest.approx(last, abs=1e-9)
    for name, _, _, lost, before in r["ledger"].lines:
        assert np.all(np.isfinite(lost)), name
        # Only a tilt that gains light, cold cells and bright light may give a gain. (The string peak has a small error of its grid.)
        if name not in ("plane", "weak", "heat"):
            assert lost.sum() >= -3e-4 * before.sum(), name


def test_tracker_follows_the_sun():
    far = TRACKER | {"row_spacing": {"mode": "pitch", "pitch_m": 13}, "tracker": {"largest_angle_deg": 60, "backtrack": False}}
    _, r = run(far)
    tilt, bearing, sun = r["faces"][0]["tilt"], r["faces"][0]["azimuth"], r["sun"]
    for k in np.flatnonzero(sun["height"] > 8):
        h, b = math.radians(sun["height"][k]), math.radians(sun["bearing"][k])
        angles = np.radians(np.arange(-60, 60.01, 0.5))  # positive to the east
        best = np.degrees(angles[np.argmax(np.sin(h) * np.cos(angles) + np.cos(h) * np.sin(b) * np.sin(angles))])
        built = tilt[k] * (1 if abs(bearing[k] - 90) < 1 else -1)
        assert built == pytest.approx(best, abs=0.6)


def test_backtracking_avoids_shadows():
    lost = {}
    for back in (True, False):
        _, r = run(TRACKER | {"row_spacing": {"mode": "pitch", "pitch_m": 5}, "tracker": {"largest_angle_deg": 60, "backtrack": back}}, when=weather(cloud=0.1))
        lost[back] = np.sum(r["dark"].mean(axis=0) * r["faces"][0]["direct"]) / np.sum(r["faces"][0]["direct"])
    assert lost[True] < 0.002 < 0.03 < lost[False]


def test_rows_against_pvlib():
    """The rows in the middle of a long field against the endless rows of pvlib (Mikofski and others, 2019)."""
    long = {"polygon": [[0, 0], [260, 0], [260, 50], [0, 50]], "tilt_deg": 25, "row_spacing": {"mode": "pitch", "pitch_m": 5.5}}
    p, r = run(long)
    middle = [m for m, x in enumerate(p.modules) if 120 < x.centre[0] < 140 and 2 <= x.row <= 5]
    mine = np.mean([r["dark"][p.kinds.of[m]] for m in middle], axis=0)
    high = r["sun"]["height"] > 5
    other, lit = endless_rows(r["sun"]["height"][high], r["sun"]["bearing"][high], 25, 4.576, 5.5)
    assert other[lit].max() > 0.1
    # The gap of 2 cm between two modules lets through a little light that a closed row would not.
    assert mine[high][lit] == pytest.approx(other[lit], abs=0.01)


def test_shaded_strings_lose_more_than_light():
    """Portrait loses more than landscape when the lower edge lies in the shade; full cells lose more than half cells."""
    close = {"row_spacing": {"mode": "pitch", "pitch_m": 4.9}, "tilt_deg": 20}
    lost = {}
    for name, segment, module in (("portrait", close, {}), ("landscape", close | {"orientation": "landscape", "frame": {"up": 4, "wide": 1}}, {}), ("full cells", close, {"cells": MODULE["cells"] | {"along": 12, "half_cut": False}})):
        _, r = run(segment, module=module)
        line = next(x for x in r["ledger"].lines if x[0] == "electrical_shade")
        lost[name] = line[3].sum() / line[4].sum()
    assert 0.005 < lost["landscape"] < lost["portrait"] < lost["full cells"]


def test_limits_hold():
    d = CONDITIONS["delivery"]
    _, r = run({}, conditions={"delivery": d | {"grid_limit_kw": 120}}, zone={"inverter_count": 2, "dc_ac_ratio": None}, module={"p_mpp_w": 545.49})
    assert r["grid"].max() == pytest.approx(120)
    assert r["grid"][r["height"] < -5].max() < 0  # at night the plant takes a little
    assert all(out.max() <= INVERTER["p_ac_kw"] + 1e-9 for out, _, _ in r["per_inverter"])
    assert next(x for x in r["ledger"].lines if x[0] == "clipping")[3].sum() > 0


def test_a_plant_does_not_care_where_its_numbers_start():
    """The same field moved and its rows filled from the other side gives the same energy."""
    a = run({"polygon": [[0, 0], [60.02, 0], [60.02, 40], [0, 40]]})[1]["grid"].sum()
    b = run({"polygon": [[500, -300], [560.02, -300], [560.02, -260], [500, -260]], "alignment": "right"})[1]["grid"].sum()
    assert a == pytest.approx(b, rel=2e-4)


def test_east_west_sides_change_places_over_noon():
    _, r = run(EAST_WEST, when=weather(days=(80,), cloud=0))
    east, west = (r["faces"][k]["direct"] for k in ((0, 1) if r["faces"][0]["azimuth"][0] == 90 else (1, 0)))
    morning = (r["sun"]["bearing"] > 20) & (r["sun"]["bearing"] < 160)
    evening = (r["sun"]["bearing"] > 200) & (r["sun"]["bearing"] < 340)
    assert np.all(east[morning] >= west[morning]) and np.all(west[evening] >= east[evening])


def test_what_the_inverters_have_left():
    """Beside the sun: their rating less their output, never above a limit of the grid, and less by the part of the time in which the plant stands still."""
    p, r = run(conditions=NOTHING | {"delivery": NOTHING["delivery"] | {"unavailable_percent": 10}}, when=weather(days=(80,)))
    out, _, rest = r["year"](1)
    rating = 100 * len(p.inverters)
    assert rest == pytest.approx(0.9 * (rating - r["made"])) and rest.max() == pytest.approx(0.9 * rating) and out.max() > 0
    _, r = run(conditions=NOTHING | {"delivery": NOTHING["delivery"] | {"grid_limit_kw": 40}}, when=weather(days=(80,)))
    out, _, rest = r["year"](1)
    assert np.all(np.maximum(out, 0) + rest <= 40 + 1e-9) and out.max() == 40 and rest[np.argmax(out)] == 0
