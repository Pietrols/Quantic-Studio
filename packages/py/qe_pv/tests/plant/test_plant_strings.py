"""Strings, bypass diodes, inputs and cables against circuits solved another way (Phase 4, electrical)."""
import math

import numpy as np
import pytest
from plant_cases import EAST_WEST, INVERTER, MODULE, TRACKER, plant
from qe_pv.adapters.pvlib.models import best_point, fit_diode, weak_light
from qe_pv.plant.electrical import Curves, depths, energy_points, peak, side_by_side, spread_loss
from qe_pv.plant.inverter import Converter
from qe_pv.plant.layout import build
from qe_pv.plant.results import checks
from qe_pv.plant.simulate import Plant
from qe_pv.plant.wiring import WiringError, bridges, connect, resistance
from scipy.optimize import brentq, minimize_scalar

K, Q = 1.380649e-23, 1.602176634e-19
MODEL, _ = fit_diode(MODULE)


def numbers(light, celsius):
    """The five numbers of the diode equation, from the published form (Mermoud and Lejeune, 2010), written out here."""
    t, t0, m = celsius + 273.15, 298.15, MODEL
    n = m["ideality"] + m["ideality_per_k"] * (t - t0)
    photo = light / 1000 * (m["i_light_a"] + MODULE["alpha_isc_percent_per_k"] / 100 * MODULE["i_sc_a"] * (t - t0))
    dark = m["i_dark_a"] * (t / t0) ** 3 * math.exp(Q * m["gap_ev"] / (K * n) * (1 / t0 - 1 / t))
    base = max(0.0, (m["r_shunt_ohm"] - m["r_shunt_dark_ohm"] * math.exp(-m["r_shunt_exponent"])) / (1 - math.exp(-m["r_shunt_exponent"])))
    shunt = base + (m["r_shunt_dark_ohm"] - base) * math.exp(-m["r_shunt_exponent"] * light / 1000)
    return photo, dark, shunt, m["r_series_ohm"], n * m["cells_in_series"] * K * t / Q


def module_voltage(current, light, celsius):
    """Voltage by bisection of the diode equation."""
    photo, dark, shunt, series, slope = numbers(light, celsius)
    def rest(vd):
        return photo - dark * math.expm1(vd / slope) - vd / shunt - current
    if rest(-0.0) < 0:
        return -math.inf
    return brentq(rest, 0, 80) - current * series


def test_fit_meets_the_data_sheet():
    voltage_open = brentq(lambda v: module_voltage(0, 1000, 25) - v, 0, 80)
    assert voltage_open == pytest.approx(MODULE["v_oc_v"], abs=1e-3)
    assert module_voltage(MODULE["i_mpp_a"], 1000, 25) == pytest.approx(MODULE["v_mpp_v"], abs=0.02)
    def power(light, t):
        return -minimize_scalar(lambda i: -i * module_voltage(i, light, t), bounds=(0.6 * light / 1000 * 13.8, 0.99 * light / 1000 * 13.8), method="bounded", options={"xatol": 1e-7}).fun
    assert power(1000, 25) == pytest.approx(MODULE["p_mpp_w"], rel=1e-4)
    assert (power(1000, 45) / power(1000, 25) - 1) / 20 * 100 == pytest.approx(MODULE["gamma_pmpp_percent_per_k"], abs=0.005)
    assert best_point(MODEL, 430.0, 61.0)[0] == pytest.approx(power(430, 61), rel=1e-5)


@pytest.mark.parametrize("given", [None, 95.0, 97.5, 120.0])
def test_weak_light_is_met_or_named(given, monkeypatch):
    """The efficiency at 200 W/m2 by bisection of the diode equation, and what the study says about it."""
    p = Plant(plant(module={"weak_light_efficiency_percent": given}))
    model = p.diodes["M"]
    monkeypatch.setitem(globals(), "MODEL", model)
    def power(light):
        return -minimize_scalar(lambda i: -i * module_voltage(i, light, 25), bounds=(0.6 * light / 1000 * 13.8, 0.99 * light / 1000 * 13.8), method="bounded", options={"xatol": 1e-7}).fun
    reached = 500 * power(200) / power(1000)
    assert weak_light(model) == pytest.approx(reached, abs=2e-3)
    said = {code: text for code, _, text, *_ in checks(p)[1]}
    assert ("WEAK_LIGHT" in said) == (given is None)
    assert ("WEAK_LIGHT_FIT" in said) == (given == 120)
    if given == 120:
        assert reached < 110 and "120 percent" in said["WEAK_LIGHT_FIT"] and f"{reached:.1f} percent" in said["WEAK_LIGHT_FIT"]
    elif given:
        assert reached == pytest.approx(given, abs=0.05)


def test_weak_light_of_a_stored_curve_is_compared_too():
    said = lambda given: {n[0] for n in checks(Plant(plant(module={"diode": MODEL, "weak_light_efficiency_percent": given})))[1]}  # noqa: E731
    assert "WEAK_LIGHT_FIT" not in said(round(weak_light(MODEL), 1)) and "WEAK_LIGHT_FIT" in said(99.0)


def curves(direct, rest, cell):
    return Curves(MODEL, 3, np.array([float(direct)]), np.array([float(rest)]), np.array([float(cell)]))


@pytest.mark.parametrize(("direct", "rest", "cell"), [(700, 150, 45), (300, 200, 30), (90, 60, 15)])
def test_partly_shaded_string_by_hand(direct, rest, cell):
    """20 modules: 45 parts in full light, 9 without any direct light, 6 half shaded. Each part is a third of a module behind its own diode."""
    c = curves(direct, rest, cell)
    counts = depths(np.array([[0.0, 1.0, 0.5]]), np.array([45, 9, 6]))
    def string(i):
        return sum(n * max(module_voltage(i, light, cell) / 3, -0.5) for n, light in ((45, direct + rest), (9, rest), (6, rest + direct / 2)))
    grid = np.linspace(0.05, 1.0, 1200) * (direct + rest) / 1000 * 13.9
    volts = np.array([string(i) for i in grid])
    for low, high in ((0, np.inf), (650, 1000)):
        power = np.where((volts >= low) & (volts <= high), grid * volts, 0)
        found, at = peak(c.current, c.string(counts), low, high)
        assert found[0] == pytest.approx(power.max(), rel=0.012)
        assert low - 1e-9 <= at[0] <= high


def test_shaded_string_beside_a_clean_one():
    """Two strings on one input: at each voltage their currents add."""
    c = curves(700, 150, 45)
    clean, shaded = depths(np.array([[0.0]]), np.array([60])), depths(np.array([[0.0, 1.0]]), np.array([48, 12]))
    grid, total = side_by_side([(c.current, c.string(clean)), (c.current, c.string(shaded))], [1, 1], 800)
    i = np.linspace(0.05, 0.9, 1500) * 13.9
    one = np.array([60 * max(module_voltage(x, 850, 45) / 3, -0.5) for x in i])
    two = np.array([48 * max(module_voltage(x, 850, 45) / 3, -0.5) + 12 * max(module_voltage(x, 150, 45) / 3, -0.5) for x in i])
    v = np.linspace(200, 900, 3000)
    by_hand = (v * (np.interp(v, one[::-1], i[::-1], right=0) + np.interp(v, two[::-1], i[::-1], right=0))).max()
    assert peak(total, grid)[0][0] == pytest.approx(by_hand, rel=0.004)


def test_depths_keep_the_mean():
    out = depths(np.array([[0.0, 0.37, 1.0, 0.999]]), np.array([5, 2, 1, 4]))
    assert out.sum() == pytest.approx(12)
    assert out[0] @ np.linspace(0, 1, 11) == pytest.approx(2 * 0.37 + 1 + 4 * 0.999)


def test_spread_is_nothing_for_equal_modules_and_grows_with_the_square():
    none = {"light_spread_percent": 0, "temperature_spread_k": 0, "tolerance_percent": [0, 0]}
    assert spread_loss(MODEL, 18, 6, none, 1) < 1e-4
    losses = [np.mean([spread_loss(MODEL, 18, 8, none | {"light_spread_percent": s}, seed) for seed in range(6)]) for s in (2, 4)]
    assert 3 < losses[1] / losses[0] < 5  # a small spread loses energy with its square (Bucciarelli, 1979)
    # Bucciarelli: (C + 2) / 2 x variance for a string without diodes, C from the shape of the curve.
    photo, dark, shunt, series, slope = numbers(1000, 25)
    c = MODULE["v_mpp_v"] / slope
    assert losses[0] == pytest.approx((c + 2) / 2 * 0.02 ** 2, rel=0.45)
    assert spread_loss(MODEL, 18, 6, none | {"light_spread_percent": 3}, 7) == spread_loss(MODEL, 18, 6, none | {"light_spread_percent": 3}, 7)


def test_spread_is_worked_out_where_the_energy_is_made():
    """Four hours of equal energy in four classes, then the same with one long dull hour that must not pull the mean."""
    points = energy_points(np.array([800.0, 200, 600, 400]), np.array([60.0, 20, 50, 30]), np.array([1.0, 2, 1, 1]), np.array([1.0, 0.5, 1, 1]), 4)
    assert points == [(200, 20, 0.25), (400, 30, 0.25), (600, 50, 0.25), (800, 60, 0.25)]
    assert sum(w for *_, w in energy_points(np.arange(1.0, 50), np.arange(1.0, 50), np.arange(1.0, 50) ** 2, np.ones(49))) == pytest.approx(1)
    spread = {"light_spread_percent": 3, "temperature_spread_k": 4, "tolerance_percent": [0, 2]}
    a, b = (spread_loss(MODEL, 18, 6, spread, 1, [p]) for p in ((1000.0, 25.0, 1.0), (300.0, 35.0, 1.0)))
    both = spread_loss(MODEL, 18, 6, spread, 1, [(1000.0, 25.0, 0.25), (300.0, 35.0, 0.75)])
    assert both == pytest.approx(0.25 * a + 0.75 * b)


VOLTS = [(53.0, 35.5, 44.7)]


def test_string_length_by_hand():
    """1100 / 53.0 = 20.7 and 500 / 35.5 = 14.1: between 15 and 20 modules."""
    d = plant()
    modules, _ = build(d)
    strings, inverters, _, idle = connect(d, modules, VOLTS)
    size = {len(s.modules) for s in strings}
    assert len(size) == 1 and 15 <= size.pop() <= 20
    assert len(strings) * len(strings[0].modules) + len(idle) == 500
    assert sorted(m for s in strings for m in s.modules) + [] == sorted(set(range(500)) - set(idle))
    with pytest.raises(WiringError, match="No string fits"):
        connect(plant(inverter={"v_mpp_min_v": 900}), modules, VOLTS)
    with pytest.raises(WiringError, match="not enough"):
        connect(plant({"polygon": [[0, 0], [7, 0], [7, 7], [0, 7]]}), build(plant({"polygon": [[0, 0], [7, 0], [7, 7], [0, 7]]}))[0], VOLTS)


@pytest.mark.parametrize(("inverter", "allowed"), [
    ({"v_mpp_max_v": 700}, {15}),  # 700 / 44.7 = 15.7 in the cold and 500 / 35.5 = 14.1 when hot
    ({"v_mpp_max_v": 800}, {15, 16, 17}),  # 800 / 44.7 = 17.9
    ({"v_mpp_max_v": 1000}, set(range(15, 21))),  # 1000 / 44.7 = 22.4, so the open voltage decides: 1100 / 53 = 20.8
    ({"v_mpp_max_v": 600}, {15}),  # 600 / 44.7 = 13.4 is less than 15: no length fits, and 15 leaves the range least
])
@pytest.mark.parametrize("count", [500, 487, 333])
def test_automatic_strings_stay_in_the_tracking_range(inverter, allowed, count):
    d = plant(inverter=inverter)
    strings, *_ = connect(d, build(d)[0][:count], VOLTS)
    assert {len(s.modules) for s in strings} <= allowed
    d["zones"][0]["modules_per_string"] = 20  # a number that the user gives stays
    assert {len(s.modules) for s in connect(d, build(d)[0][:count], VOLTS)[0]} == {20}


def test_inputs_hold_strings_that_look_the_same_way():
    d = plant(EAST_WEST, zone={"modules_per_string": 16})
    modules, _ = build(d)
    strings, inverters, _, _ = connect(d, modules, VOLTS)
    sides = {}
    for s in strings:
        look = {modules[m].key.split("/")[1][-1] for m in s.modules}
        assert len(look) == 1
        sides.setdefault((s.inverter, s.input), set()).update(look)
    assert all(len(v) == 1 for v in sides.values())
    loads = [sum(1 for s in strings if (s.inverter, s.input) == k) for k in sides]
    assert max(loads) - min(loads) <= 1


def test_strings_run_through_neighbours():
    d = plant(zone={"modules_per_string": 20})
    modules, _ = build(d)
    for strategy, most in (("along", 2.4), ("up_down", 2.4)):
        d["zones"][0]["strategy"] = strategy
        steps = []
        for s in connect(d, modules, VOLTS)[0]:
            steps += [math.dist(modules[a].centre, modules[b].centre) for a, b in zip(s.modules, s.modules[1:], strict=False)]
        assert np.mean(steps) < most


def test_cable_resistance_against_the_limits_for_new_cables():
    """IEC 60228:2004, tables 2 and 3: a cable of 6 mm2 may have at most 3.30 ohm/km at 20 degC (fine copper wires, class 5), one of 150 mm2 at most 0.206 (aluminium, class 2).
    In service it is warmer, so the engine must take more, but not more than such a cable has at 90 degC, the limit of its insulation (0.4 percent per degree)."""
    for cable, new in (({"material": "copper", "mm2": 6}, 3.30), ({"material": "aluminium", "mm2": 150}, 0.206)):
        assert new < resistance(cable, 1000) < new * (1 + 0.004 * 70)


def test_cable_lengths_by_hand():
    d = plant(zone={"modules_per_string": 20, "inverter_at": [0, 0], "meter_at": [30, 5], "inverter_count": 1})
    modules, _ = build(d)
    strings, inverters, _, _ = connect(d, modules, VOLTS)
    for s in strings:
        ends = (modules[s.modules[0]].centre, modules[s.modules[-1]].centre)
        assert s.cable_m == pytest.approx(sum(abs(x) + abs(y) + abs(z) for x, y, z in ends))
    assert inverters[0].cable_m == 35
    d["zones"][0]["combiner_strings"] = 2
    strings, inverters, boxes, _ = connect(d, modules, VOLTS)
    assert sorted(k for b in boxes for k in b.strings) == list(range(len(strings)))
    assert all(len(b.strings) <= 2 and len({strings[k].input for k in b.strings}) == 1 for b in boxes)


def test_cable_between_modules_that_do_not_touch():
    """A module takes 1.154 m of its row. Its own leads reach the next one, but not over a hole and not to the next row, 7 m away."""
    one = {"frame": {"up": 1, "wide": 1}, "polygon": [[0, 0], [26, 0], [26, 5], [0, 5]]}
    row, _ = build(plant(one))
    assert len(row) == 20
    names = [m.key for m in sorted(row, key=lambda m: m.u)]
    for hole, metres in (([], 0), (names[5:6], 2 * 1.154), (names[5:8], 4 * 1.154)):
        d = plant(one | {"removed": hole}, zone={"modules_per_string": 17, "inverter_at": [0, 0]})
        modules, _ = build(d)
        string = connect(d, modules, VOLTS)[0][0]
        ends = sum(abs(c) for m in (string.modules[0], string.modules[-1]) for c in modules[m].centre)
        assert bridges(modules, string.modules) == pytest.approx(metres, abs=1e-6) and string.cable_m == pytest.approx(ends + metres)
    d = plant(one | {"polygon": [[0, 0], [14, 0], [14, 12], [0, 12]]}, zone={"modules_per_string": 20, "inverter_at": [0, 0], "combiner_strings": 1})
    modules, _ = build(d)
    strings, _, boxes, _ = connect(d, modules, VOLTS)
    assert len({modules[m].row for m in strings[0].modules}) == 2
    ends = sum(abs(c - o) for m in (strings[0].modules[0], strings[0].modules[-1]) for c, o in zip(modules[m].centre, (*boxes[0].place, 0), strict=True))
    assert strings[0].cable_m == pytest.approx(ends + 7)  # the cable turns at the end of the row, so only the row distance is left
    # Two modules on top of each other, or side by side with the usual gap, touch. Any order of a string counts the same steps.
    pair, _ = build(plant({"polygon": [[0, 0], [26, 0], [26, 7], [0, 7]]}))
    assert bridges(pair, connect(plant({"polygon": [[0, 0], [26, 0], [26, 7], [0, 7]]}, zone={"modules_per_string": 20}), pair, VOLTS)[0][0].modules) == 0


@pytest.mark.parametrize(("other", "shared"), [({}, True), ({"tracker": {"largest_angle_deg": 20, "backtrack": True}}, False), ({"tracker": {"largest_angle_deg": 55, "backtrack": False}}, False), ({"row_spacing": {"mode": "pitch", "pitch_m": 5}}, False)])
def test_trackers_that_turn_in_another_way_share_no_string(other, shared):
    """Finding of the review of PR 103: a string is calculated with the light of one area, so areas with another light must not be in it."""
    field = lambda x: [[x, 0], [x + 14, 0], [x + 14, 40], [x, 40]]  # noqa: E731
    p = Plant(plant(TRACKER | {"id": "A", "polygon": field(0)}, TRACKER | {"id": "B", "polygon": field(30)} | other, zone={"modules_per_string": 17}))
    mixed = [s for s in p.strings if len({p.modules[m].segment for m in s.modules}) > 1]
    assert {p.modules[m].segment for s in p.strings for m in s.modules} == {0, 1} and bool(mixed) == shared


def test_modules_with_light_from_behind_share_strings_only_at_the_same_height():
    field = lambda x: [[x, 0], [x + 14, 0], [x + 14, 40], [x, 40]]  # noqa: E731
    for rear, shared in ((0, True), (70, False)):
        p = Plant(plant({"id": "A", "polygon": field(0)}, {"id": "B", "polygon": field(30), "base_height_m": 2}, module={"bifaciality_percent": rear}, zone={"modules_per_string": 17}))
        assert any(len({p.modules[m].segment for m in s.modules}) > 1 for s in p.strings) == shared


def test_inverter_by_hand():
    c = Converter(INVERTER)
    # 50 kW output needs 50 / 0.986 in; between two points the output follows a straight line.
    assert c.output(np.array([50 / 0.986]), np.array([700.0]))[0] == pytest.approx(50)
    a, b = 30 / 0.984, 50 / 0.986
    assert c.output(np.array([(a + b) / 2]), np.array([700.0]))[0] == pytest.approx(40)
    out, taken, small, over = c.convert(np.array([0.2, 40.0, 130.0]), np.full(3, 700.0), np.full(3, 25.0))
    assert small.tolist() == [0.2, 0, 0] and out[2] == 100
    assert taken[2] == pytest.approx(100 / 0.983) and over[2] == pytest.approx(130 - 100 / 0.983)
    hot = Converter(INVERTER | {"derating": [[45, 100], [60, 70]]})
    assert hot.convert(np.array([130.0]), np.array([700.0]), np.array([50.0]))[0][0] == pytest.approx(90)
    three = Converter(INVERTER | {"efficiency": [{"v_dc_v": v, "points": [[50, e], [100, e]]} for v, e in ((500, 97), (700, 98), (900, 97))]})
    assert three.output(np.full(3, 60.0), np.array([500, 700, 800.0])) == pytest.approx([58.2, 58.8, 60 * 0.9775], rel=1e-3)




@pytest.mark.parametrize("sizes, inputs", [((98, 1, 1), 10), ((1, 98, 1, 1), 5), ((7,), 3), ((50, 50), 7), ((3, 0, 200), 12), ((10, 2), 2)])
def test_unequal_groups_share_the_inputs(sizes, inputs):
    """Every string gets an input that exists, no input mixes two groups, and the fullest input is as empty as it can be."""
    from types import SimpleNamespace

    from qe_pv.plant.wiring import _spread
    groups = [[SimpleNamespace() for _ in range(n)] for n in sizes]
    slots = [(k // 5, k % 5) for k in range(inputs)]
    _spread(groups, slots, 0)
    held = {}
    for g, group in enumerate(groups):
        for s in group:
            held.setdefault((s.inverter, s.input), []).append(g)
    assert set(held) <= set(slots) and all(len(set(v)) == 1 for v in held.values()) and sum(map(len, held.values())) == sum(sizes)
    # Smallest possible fullest input: the smallest m for which the groups need no more inputs than there are.
    least = next(m for m in range(1, 1000) if sum(math.ceil(n / m) for n in sizes) <= inputs)
    assert max(map(len, held.values())) == least
