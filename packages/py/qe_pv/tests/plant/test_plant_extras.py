"""Pump and tank, optimisers, uneven ground, stored heat, uneven ageing, apparent power and direct-current output, against cases worked by hand (Phase 4)."""
import math
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from plant_cases import CONDITIONS, INVERTER, MODULE, SEGMENT, TRACKER, plant, wall, weather
from qe_pv.plant.inverter import Converter
from qe_pv.plant.layout import build
from qe_pv.plant.operation import (
    evaluate,
    export_limit,
    rescued,
    through_inverters,
    ways_of_the_sun,
)
from qe_pv.plant.pump import Pump, PumpError
from qe_pv.plant.results import _output_drop
from qe_pv.plant.shade import kinds, shadows
from qe_pv.plant.simulate import grid_limit
from qe_pv.plant.wiring import resistance
from test_plant_operation import BATTERY, GENERATOR, solve
from test_plant_shade import ray_is_blocked, suns, turned
from test_plant_strings import module_voltage
from test_plant_year import NOTHING, run

FLOW = np.linspace(0, 45, 30)
# Head 50 - 0.02 Q^2, efficiency 0.05 + 3.6 Q - 0.06 Q^2 percent: a made-up pump whose every point can be written as a formula.
PUMP = {"name": "Made up", "use": "fill", "tank_m3": 100, "first_percent": 50, "alarm_percent": 20, "flow_m3_h": [10] * 24, "month_factor": [1] * 12, "static_head_m": 20, "friction_head_m": 10, "rated_m3_h": 30,
        "curve": [[float(q), float(50 - 0.02 * q * q), float(0.05 + 3.6 * q - 0.06 * q * q)] for q in FLOW], "count": 1, "motor_efficiency_percent": 90, "speed": "variable", "own_drive": False}


def by_formula(speed, count=1):
    """Flow and power at a speed: 50 n^2 - 0.02 Q^2 = 20 + 10 (count Q / 30)^2 for one pump."""
    q = math.sqrt((50 * speed ** 2 - 20) / (0.02 + 10 * count ** 2 / 900))
    head, x = 20 + 10 * (count * q / 30) ** 2, q / speed
    return count * q, 9.80665 * count * q * head / 3600 / ((0.05 + 3.6 * x - 0.06 * x * x) / 100) / 0.9


@pytest.mark.parametrize("count", [1, 2])
def test_pump_against_the_affinity_laws(count):
    p = Pump(PUMP | {"count": count})
    flow, power = by_formula(1, count)
    assert (p.rated_flow, p.rated_power) == pytest.approx((flow, power), rel=2e-3)
    for speed in (0.95, 0.85, 0.75):
        flow, power = by_formula(speed, count)
        assert p.flow(power) == pytest.approx(flow, rel=4e-3) and p.power(flow) == pytest.approx(power, rel=4e-3)
    assert p.flow(0.01) == 0  # below the speed that lifts the water nothing moves


def test_pump_with_one_speed_and_pumps_that_cannot_work():
    p = Pump(PUMP | {"speed": "fixed"})
    assert p.flow(p.rated_power / 2) == pytest.approx(p.rated_flow / 2)  # half of the hour
    with pytest.raises(PumpError, match="cannot lift"):
        Pump(PUMP | {"static_head_m": 60})
    with pytest.raises(PumpError, match="end of its curve"):
        Pump(PUMP | {"curve": PUMP["curve"][:12]})


def test_the_tank_takes_the_sun_before_the_battery():
    """Need 20 of 50 kW: the pump takes its full power from the rest, and only what is left charges the battery."""
    p = Pump(PUMP)
    f, state = solve([50, 0], [20, 20], [1, 1], battery=BATTERY, pump=PUMP)
    assert f["pump"].tolist() == pytest.approx([p.rated_power, 0]) and f["charged"][0] == pytest.approx(30 - p.rated_power)
    assert f["level"].tolist() == pytest.approx([50 + p.rated_flow - 10, 50 + p.rated_flow - 20])
    # Own drive: no voltage is needed. In an outage without a battery the pump still runs.
    f, _ = solve([50], [20], [0], pump=PUMP | {"own_drive": True})
    assert f["pump_direct"][0] == pytest.approx(p.rated_power) and f["unmet"][0] == 20 and f["no_voltage"][0] == pytest.approx(50 - p.rated_power)


def test_a_low_tank_and_a_full_sump_call_for_the_grid():
    f, _ = solve([0, 0], [20, 20], [1, 1], pump=PUMP | {"first_percent": 10})
    assert f["pump"][0] == pytest.approx(Pump(PUMP).rated_power) and f["imported"][0] == pytest.approx(20 + f["pump"][0])
    assert f["pump"][1] == 0  # 10 + 31 - 10 m3 is above the alarm of 20 m3
    drain = PUMP | {"use": "drain", "first_percent": 90, "alarm_percent": 80}
    f, _ = solve([0], [20], [1], pump=drain)
    assert f["moved"][0] == pytest.approx(Pump(PUMP).rated_flow) and f["level"][0] == pytest.approx(90 + 10 - f["moved"][0])
    f, _ = solve([0, 0], [20, 20], [0, 0], pump=drain)
    assert f["overflow"].tolist() == pytest.approx([0, 10]) and f["level"].tolist() == [100, 100]
    f, _ = solve([0] * 6, [20] * 6, [0] * 6, pump=PUMP)
    assert f["missing"].tolist() == [0, 0, 0, 0, 0, 10]


def test_a_battery_feeds_the_pump_when_the_tank_is_nearly_empty():
    """Night, no grid, no generator. The battery holds 50 kWh, 40 of them for use at 80 percent, and gives at most 30 kW (review of PR 102)."""
    low, full = PUMP | {"first_percent": 10}, Pump(PUMP).rated_power
    for own in (False, True):
        f, state = solve([0], [20], [0], battery=BATTERY, pump=low | {"own_drive": own})
        assert f["pump"][0] == pytest.approx(full) and f["discharged"][0] == pytest.approx(20 + full) and f["unmet"][0] == 0
        assert state[0] == pytest.approx(50 - (20 + full) / 0.8) and f["level"][0] == pytest.approx(10 + Pump(PUMP).rated_flow - 10)
    # The site comes first. What is left of the 30 kW is less than the pump needs to lift the water at all.
    f, _ = solve([0], [30 - 0.9 * float(Pump(PUMP).powers[0])], [0], battery=BATTERY, pump=low)
    assert f["pump"][0] == 0 and f["unmet"][0] == 0
    # No voltage, no pump. And a tank above its alarm waits for the sun.
    assert solve([0], [20], [0], battery=BATTERY | {"forms_island": False}, pump=low)[0]["pump"][0] == 0
    assert solve([0], [20], [0], battery=BATTERY, pump=PUMP)[0]["pump"][0] == 0


def test_a_generator_beside_a_weak_grid_feeds_the_pump():
    """The grid gives its 20 kW to the site. A generator that may run beside it takes the pump; one that may not stays off (review of PR 102)."""
    weak, low, full = {"import_limit_kw": 20, "export_limit_kw": None, "outages": []}, PUMP | {"first_percent": 10}, Pump(PUMP).rated_power
    f, _ = solve([0], [20], [1], pump=low, grid=weak, generator=GENERATOR | {"with_grid": True})
    assert f["pump"][0] == pytest.approx(full) and f["unmet"][0] == 0 and f["generated"][0] == pytest.approx(20)  # its lowest load
    assert f["imported"][0] == pytest.approx(full)  # which takes the place of the grid
    f, _ = solve([0], [20], [1], pump=low, grid=weak, generator=GENERATOR)
    assert f["pump"][0] == 0 and f["generated"][0] == 0


def test_the_sun_reaches_the_pump_while_a_generator_gives_the_voltage():
    """Outage, no battery, tank above its alarm. The generator runs at its lowest 20 kW for a demand of 20, and 50 kW of sun are free (review of PR 102)."""
    full = Pump(PUMP).rated_power
    f, _ = solve([50], [20], [0], pump=PUMP, generator=GENERATOR)
    assert f["pump"][0] == pytest.approx(full) and f["generated"][0] == 20 and f["not_made"][0] == pytest.approx(50 - full) and f["unmet"][0] == 0
    # A demand of 60 with 50 kW of sun: the generator gives its 20, so 10 kW are free. With 80 nothing is, and the pump waits.
    f, _ = solve([50], [60], [0], pump=PUMP, generator=GENERATOR)
    assert f["pump"][0] == pytest.approx(full) and f["generated"][0] == 20
    assert solve([50], [80], [0], pump=PUMP, generator=GENERATOR)[0]["pump"][0] == 0
    # Nothing to supply: no generator, no voltage, no pump.
    assert solve([50], [0], [0], pump=PUMP, generator=GENERATOR)[0]["pump"][0] == 0
    rng, ran = np.random.default_rng(21), 0
    for turn in range(400):  # a pump that is not urgent never burns more fuel and never takes from the site
        battery = BATTERY | {"forms_island": bool(rng.random() < 0.5), "first_percent": float(rng.uniform(10, 100)), "coupling": str(rng.choice(["ac", "dc"]))} if rng.random() < 0.6 else None
        sun, demand = [float(rng.uniform(0, 90))], [float(rng.uniform(0, 70))]
        pump = PUMP | {"speed": str(rng.choice(["variable", "fixed"]))}
        f, before = (solve(sun, demand, [0], battery=battery, generator=GENERATOR, **more)[0] for more in ({"pump": pump}, {}))
        assert f["fuel_l"][0] <= before["fuel_l"][0] + 1e-9 and f["unmet"][0] <= before["unmet"][0] + 1e-9 and f["discharged"][0] <= before["discharged"][0] + 1e-9, turn
        ran += f["pump"][0] > 0
    assert 100 < ran < 400


def test_a_drive_of_its_own_needs_its_least_power_as_well():
    """A fixed pump cannot run on 1 kW of the grid. With sun and grid together it may (review of PR 102)."""
    full = Pump(PUMP).rated_power
    fixed, thin = PUMP | {"first_percent": 10, "own_drive": True, "speed": "fixed"}, {"import_limit_kw": 1.0, "export_limit_kw": None, "outages": []}
    f, _ = solve([0], [0], [1], pump=fixed, grid=thin)
    assert f["pump"][0] == 0 and f["moved"][0] == 0 and f["imported"][0] == 0
    f, _ = solve([full - 0.5], [0], [1], pump=fixed, grid=thin)
    assert f["pump"][0] == pytest.approx(full) and f["imported"][0] == pytest.approx(0.5)
    least = float(Pump(PUMP).powers[0])
    f, _ = solve([0], [0], [1], pump=fixed | {"speed": "variable"}, grid=thin | {"import_limit_kw": 0.9 * least})
    assert f["pump"][0] == 0 and f["moved"][0] == 0


def test_only_what_leaves_the_inverters_counts():
    """100 kW of sun, 10 kW of demand and no export: 10 kW leave the inverters, with their loss on the way (review of PR 102)."""
    flow = {"inverter_kw": 102.0, "meter_kw": 100.0, "served_kw": 10.0, "exported_kw": 0.0, "dumped_kw": 0.0, "imported_kw": 0.0, "generated_kw": 0.0, "not_made_kw": 90.0, "no_voltage_kw": 0.0}
    assert through_inverters(flow) == pytest.approx(10.2) and through_inverters(flow, "ac") == pytest.approx(10.2) and through_inverters({"inverter_kw": 102.0, "meter_kw": 100.0}) == pytest.approx(102)
    # 40 kW more go into a battery: beside the inverters they pass them, before them they do not.
    flow |= {"not_made_kw": 50.0}
    assert through_inverters(flow, "ac") == pytest.approx(51) and through_inverters(flow, "dc") == pytest.approx(10.2)
    # Night: a battery on the direct-current side comes through the inverters, one beside them does not.
    night = flow | {"inverter_kw": 0.0, "meter_kw": -0.1, "not_made_kw": 0.0, "served_kw": 20.0}
    assert through_inverters(night, "dc") == 20 and through_inverters(night, "ac") == 0
    # A limit of 60 kW: the rest is not lost on the way, it is never made.
    assert through_inverters({"inverter_kw": 102.0, "meter_kw": 60.0}, None, 60.0) == 60


def test_an_urgent_pump_takes_nothing_from_the_site():
    """The same chance plants with and without the pump: in the first interval the site gets what it got before. Only a drive of its own takes sun first, by its nature."""
    rng = np.random.default_rng(8)
    ran = 0
    for turn in range(400):
        pump = PUMP | {"first_percent": 5, "own_drive": bool(rng.random() < 0.4), "speed": str(rng.choice(["variable", "fixed"]))}
        battery = BATTERY | {"use": str(rng.choice(["own_use", "peak", "export_peak", "outage_only"])), "coupling": str(rng.choice(["ac", "dc"])), "export_peak_kw": 25, "peak_kw": 10, "forms_island": bool(rng.random() < 0.7), "first_percent": float(rng.uniform(10, 100))} if rng.random() < 0.8 else None
        more = {"battery": battery, "generator": GENERATOR | {"with_grid": bool(rng.random() < 0.5)} if rng.random() < 0.4 else None, "grid": {"import_limit_kw": float(rng.choice([0, 10, 60])), "export_limit_kw": None, "outages": []}, "clipped": [float(rng.uniform(0, 5) * (rng.random() < 0.5))]}
        sun, demand, on = rng.uniform(0, 60, 1) * (rng.random() < 0.6), rng.uniform(0, 50, 1), rng.random(1) < 0.5
        f, g = solve(sun, demand, on, pump=pump, **more)[0], solve(sun, demand, on, **more)[0]
        assert f["unmet"][0] <= g["unmet"][0] + f["pump_direct"][0] + 1e-9, turn
        ran += f["pump"][0] > 0
    assert 100 < ran < 400


def test_nothing_is_lost_between_power_water_and_battery():
    """Balance of power and of water in every interval, for chance plants. The sums are written here."""
    rng = np.random.default_rng(5)
    for turn in range(120):
        n, limit = 48, lambda: float(rng.choice([0, 10, 60])) if rng.random() < 0.6 else None  # noqa: E731
        use = str(rng.choice(["fill", "drain"]))
        pump = PUMP | {"use": use, "alarm_percent": 20 if use == "fill" else 80, "speed": str(rng.choice(["variable", "fixed"])), "own_drive": bool(rng.random() < 0.4), "first_percent": float(rng.uniform(0, 100)), "flow_m3_h": rng.uniform(0, 30, 24).tolist()}
        battery = BATTERY | {"use": str(rng.choice(["own_use", "export_peak", "outage_only"])), "export_peak_kw": 25, "forms_island": bool(rng.random() < 0.7)} if rng.random() < 0.6 else None
        generator = GENERATOR | {"with_grid": bool(rng.random() < 0.5)} if rng.random() < 0.6 else None
        sun, demand = rng.uniform(-1, 90, n), rng.uniform(0, 60, n)
        f, state = solve(sun, demand, rng.random(n) < 0.7, battery=battery, generator=generator, pump=pump, grid={"import_limit_kw": limit(), "export_limit_kw": limit(), "outages": []})
        come = np.maximum(sun, 0) - f["not_made"] - f["no_voltage"] + f["imported"] + f["generated"] + f["discharged"]
        assert come == pytest.approx(f["served"] + f["exported"] + f["charged"] + f["dumped"] + f["pump_direct"], abs=1e-9), turn
        site = demand + f["pump"] - f["pump_direct"]
        assert f["unmet"] == pytest.approx(np.maximum(0, site - f["served"]), abs=1e-9) and np.all(f["served"] <= site + np.maximum(0, -sun) + 1e-9) and np.all(f["critical_unmet"] <= demand / 2 + 1e-9)
        lit = ways_of_the_sun({"battery": battery}, f, state, np.ones(n))[0]
        assert lit.min() >= 0 and np.all(lit <= f["served"] + 1e-9) and lit.sum() <= (np.maximum(sun, 0) - f["not_made"] - f["no_voltage"] - f["pump_direct"]).sum() + 1e-6
        other = np.array([pump["flow_m3_h"][k % 24] for k in range(n)])
        before = np.concatenate([[pump["first_percent"]], f["level"][:-1]])
        sign = 1 if use == "fill" else -1
        assert f["level"] == pytest.approx(before + sign * (f["moved"] - other) + f["missing"] - f["overflow"], abs=1e-9)
        assert min(v.min() for v in f.values()) > -1e-9 and f["level"].max() <= 100 + 1e-9
        room = 100 - before + other if use == "fill" else before + other
        assert np.all(f["moved"] <= room + 1e-6), turn  # never more than the tank holds or the sump gives


def test_battery_shaves_the_export():
    """Export above 30 goes into the battery (27 kWh stored of 30 kW at 90 percent) and comes out below 30 later."""
    f, state = solve([80, 20, 0], [20, 20, 20], [1] * 3, battery=BATTERY | {"use": "export_peak", "export_peak_kw": 30})
    assert f["exported"][0] == 30 and f["charged"][0] == 30 and state[0] == pytest.approx(77)
    assert f["discharged"][1] == 30 and f["exported"][1] == 30 and state[1] == pytest.approx(77 - 30 / 0.8)
    assert f["discharged"][2] == pytest.approx((77 - 37.5 - 10) * 0.8) and f["exported"][2] == pytest.approx(f["discharged"][2] - 20)


def test_only_the_sun_counts_as_sold_sun():
    """A battery with 50 kWh that are not from the sun, 5 kW of sun, no demand, export up to 30 kW: 5 kW of the 30 are sun (review of PR 102)."""
    use = BATTERY | {"use": "export_peak", "export_peak_kw": 30}
    f, state = solve([5], [0], [1], battery=use)
    home, sold = ways_of_the_sun({"battery": use}, f, state, np.ones(1))
    assert f["exported"][0] == 30 and home[0] == 0 and sold[0] == pytest.approx(5)
    # An empty battery that the sun has filled gives sun back: 40 kW x 0.9 stored, and all that comes out is sun.
    empty = use | {"first_percent": 10, "lowest_percent": 0, "reserve_percent": 0, "capacity_kwh": 100}
    f, state = solve([70, 0], [0, 0], [1, 1], battery=empty)
    _, sold = ways_of_the_sun({"battery": empty}, f, state, np.ones(2))
    assert f["charged"][0] == 40 and f["discharged"][1] == 30 and sold.tolist() == pytest.approx([30, 30 * 36 / 46])
    rng = np.random.default_rng(12)
    for turn in range(60):
        use = BATTERY | {"use": str(rng.choice(["own_use", "export_peak"])), "export_peak_kw": 25, "grid_charge_hours": [1, 2], "first_percent": float(rng.uniform(10, 100))}
        sun = np.maximum(0, rng.normal(20, 40, 72))
        f, state = solve(sun, rng.uniform(0, 40, 72), rng.random(72) < 0.8, battery=use)
        home, sold = ways_of_the_sun({"battery": use}, f, state, np.ones(72))
        used = sun.sum() - sold.sum() - f["not_made"].sum() - f["no_voltage"].sum()
        assert sold.min() >= 0 and np.all(sold <= f["exported"] + 1e-9) and -1e-6 <= used <= sun.sum() + 1e-6 and home.sum() <= used + 1e-6, turn


def test_sun_that_the_battery_rescues_is_sun():
    """1 kW at the meter is used, 3 kW that a full inverter turned away are stored without loss and sold later: a quarter of 4 kWh is used on site (review of PR 102)."""
    battery = BATTERY | {"use": "export_peak", "export_peak_kw": 1, "coupling": "dc", "first_percent": 0, "lowest_percent": 0, "reserve_percent": 0, "charge_efficiency_percent": 100, "discharge_efficiency_percent": 100}
    operation = {"demand": {"kind": "day", "weekday_kw": [1.0] + [0.0] * 23, "weekend_kw": None, "month_factor": [1] * 12, "critical_percent": 50}, "grid": {"import_limit_kw": None, "export_limit_kw": None, "outages": []}, "battery": battery, "generator": None, "tariff": None, "money": None, "uncertainty": None}
    start = datetime(2025, 6, 2, tzinfo=UTC)  # a Monday
    four = {"start": [start + timedelta(hours=k) for k in range(4)], "hours": np.ones(4), "zone": ZoneInfo("UTC")}
    answer, columns = evaluate(operation, lambda y: (np.array([1.0, 0, 0, 0]), np.array([3.0, 0, 0, 0]), np.array([0.0, 1, 1, 1])), four, {}, False)
    assert columns["charged_kw"].tolist() == [3, 0, 0, 0] and columns["exported_kw"].tolist() == [0, 1, 1, 1]
    assert answer["shares"]["own_use_percent"] == pytest.approx(25) and answer["energy"]["sun_kwh"] == 1
    rng = np.random.default_rng(33)
    for turn in range(120):  # with an empty battery at the start, everything adds up between 0 and 100 percent
        n = 72
        sun, clipped = np.maximum(-0.5, rng.normal(15, 40, n)), rng.uniform(0, 20, n) * (rng.random(n) < 0.3)
        use = battery | {"use": str(rng.choice(["own_use", "export_peak"])), "export_peak_kw": 25, "coupling": str(rng.choice(["ac", "dc"])), "charge_efficiency_percent": 90, "discharge_efficiency_percent": 90, "forms_island": bool(rng.random() < 0.5)}
        f, state = solve(sun, rng.uniform(0, 40, n), rng.random(n) < 0.8, clipped=clipped.tolist(), headroom=rng.uniform(0, 30, n), battery=use, generator=GENERATOR if rng.random() < 0.4 else None)
        extra = rescued(f, sun)
        assert np.all(extra <= clipped + 1e-9) and (use["coupling"] == "dc" or extra.max() == 0), turn
        caught = np.maximum(sun, 0).sum() + extra.sum()
        used = caught - ways_of_the_sun({"battery": use}, f, state, np.ones(n))[1].sum() - f["not_made"].sum() - f["no_voltage"].sum()
        assert -1e-6 <= used <= caught + 1e-6, turn


def test_heat_and_apparent_power_are_two_limits():
    """100 kW, 100 kVA, power factor 0.8, half of the power at 60 degC: 80 kW in the cool, 50 kW in the heat, not 40 (review of PR 102)."""
    machine = Converter(INVERTER | {"s_ac_max_kva": 100, "derating": [[45, 100], [60, 50]]}, 0.8)
    assert machine.rating(np.array([20.0, 60.0])).tolist() == [80, 50]


def test_apparent_power():
    machine = Converter(INVERTER | {"p_ac_max_kw": 110, "s_ac_max_kva": 110}, 0.9)
    assert machine.convert(np.array([130.0]), np.array([700.0]), np.array([25.0]))[0][0] == pytest.approx(99)
    assert grid_limit({"grid_limit_kw": 100, "grid_limit_kva": 100, "power_factor": 0.95}) == pytest.approx(95)
    assert grid_limit({"grid_limit_kw": 90, "grid_limit_kva": 100, "power_factor": 0.95}) == 90 and grid_limit({"grid_limit_kw": None}) is None
    assert export_limit({"export_limit_kw": None, "export_limit_kva": 50, "power_factor": 0.8}) == pytest.approx(40)
    delivery = NOTHING["delivery"]
    wide = {"efficiency": [{"v_dc_v": None, "points": [[1, 100], [100, 100]]}], "p_dc_start_kw": 0, "night_w": 0, "p_ac_kw": 500, "i_dc_max_a": None}
    lost = [next(x[3] for x in run(conditions=NOTHING | {"delivery": delivery | {"power_factor": f}}, inverter=wide, when=weather(days=(80,)))[1]["ledger"].lines if x[0] == "ac_wires") for f in (1, 0.8)]
    assert lost[1] == pytest.approx(lost[0] / 0.64)  # the same power needs 1 / 0.8 of the current


def test_direct_current_output_by_hand():
    """100 kW at 700 V is 142.9 A through two conductors; three phases at 400 V would carry 144.3 A in three."""
    cable = {"material": "copper", "mm2": 95}
    dc, ac = INVERTER | {"output": "dc", "v_ac_v": 700}, INVERTER
    ohm = resistance(cable, 100)
    assert ohm == pytest.approx(0.0225 * 100 / 95)  # in normal service, IEC 60364-5-52 Annex G
    assert _output_drop(dc, cable, 100) == pytest.approx(100 * 2 * 100000 / 700 * ohm / 700)
    assert _output_drop(ac, cable, 100) == pytest.approx(100 * 100000 / 400 * ohm / 400)
    wide = {"efficiency": [{"v_dc_v": None, "points": [[1, 100], [100, 100]]}], "p_dc_start_kw": 0, "night_w": 0, "p_ac_kw": 500, "i_dc_max_a": None, "output": "dc", "v_ac_v": 700}
    p, r = run(conditions=NOTHING, inverter=wide, when=weather(days=(80,)), zone={"inverter_at": [0, 0], "meter_at": [100, 0]})
    line = next(x for x in r["ledger"].lines if x[0] == "ac_wires")
    by_hand = sum(2 * (out * 1000 / 700) ** 2 * resistance(cable, i.cable_m) / 1000 for i, (out, _, _) in zip(p.inverters, r["per_inverter"], strict=True))
    assert line[3] == pytest.approx(by_hand) and line[3].max() > 0


def test_every_module_with_an_optimiser_by_hand():
    """Three thirds of a module behind their diodes, each module at its own best point, added over the plant."""
    walls = [wall(20, 15, 5, 5, 4)]
    wide = {"i_dc_max_a": None, "p_ac_kw": 1000}
    p, r = run({}, keepouts=walls, conditions=NOTHING, inverter=wide, zone={"optimizer": {"efficiency_percent": 97}}, when=weather(days=(172,), cloud=0.5))
    face, sun = r["faces"][0], r["sun"]
    h, b = np.radians(sun["height"]), np.radians(sun["bearing"])
    worst = shadows(p.kinds, p.modules, p.tables, p.segments, p.types, np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1), {})[1]
    done = 0
    for k in np.flatnonzero(sun["height"] > 15)[:4]:
        total, known = 0.0, {}
        for m in p.wired:
            c = p.kinds.of[m]
            if c not in known:
                rest = float(face["rest_of"](r["seen_sky"][c], r["seen_ground"][c])[k])
                lights = [face["direct"][k] * (1 - d) + rest for d in worst[c, k, :3]] if worst[c, k, :3].max() > 1e-3 else [face["direct"][k] * (1 - r["dark"][c, k]) + rest] * 3
                top = max(lights) / 1000 * 13.9
                known[c] = max(i * sum(max(module_voltage(i, g, face["cell"][k]) / 3, -0.5) for g in lights) for i in np.linspace(0.02, 1, 260) * top)
            total += known[c]
        done += len({round(v) for v in known.values()}) > 3
        assert sum(f["power"][k] for own in r["feeds"] for f in own) == pytest.approx(0.97 * total / 1000, rel=0.006)
    assert done > 1
    # With and without: shadows cost the strings more than the single modules.
    _, plain = run({}, keepouts=walls, conditions=NOTHING, inverter=wide, when=weather(days=(172,), cloud=0.5))
    lost = [next(x[3].sum() for x in q["ledger"].lines if x[0] == "electrical_shade") for q in (r, plain)]
    assert 0 < lost[0] < 0.7 * lost[1]


def test_a_dusty_area_shares_no_string_with_a_clean_one():
    field = lambda x: [[x, 0], [x + 14, 0], [x + 14, 40], [x, 40]]  # noqa: E731
    for dust, shared in ((0, True), (10, False)):
        p = run({"id": "A", "polygon": field(0)}, {"id": "B", "polygon": field(30), "extra_dust_percent": dust}, zone={"modules_per_string": 17}, when=weather(days=(80,)))[0]
        assert any(len({p.modules[m].segment for m in s.modules}) > 1 for s in p.strings) == shared


SLOPE = [[-200.0, -200.0, -16.0], [200.0, -200.0, 24.0], [200.0, 200.0, 12.0], [-200.0, 200.0, -28.0]]  # z = 0.1 x - 0.03 y - 2


def test_rows_follow_the_ground():
    d = plant({"polygon": [[0, 0], [60, 0], [60, 40], [0, 40]]})
    d["ground"] = SLOPE
    modules, tables = build(d)
    flat, _ = build(plant())
    assert len(modules) == len(flat) and len(tables) > 5 * 4
    for t in tables:
        depth = t.height * math.cos(math.radians(15))
        x, y = t.corner[0] + t.along[0] * t.length / 2, t.corner[1] + depth / 2 * t.up[1] / math.cos(math.radians(15))
        assert t.length <= 12 and t.corner[2] == pytest.approx(0.6 + 0.1 * x - 0.03 * y - 2, abs=0.0251)
    d["ground"] = [[0.0, 0.0, 3.0]]  # one point: the whole field lies at that height
    assert {round(float(t.corner[2]), 6) for t in build(d)[1]} == {3.6}


@pytest.mark.parametrize("segment, walls, angle", [({"tilt_deg": 20, "row_spacing": {"mode": "pitch", "pitch_m": 5.6}}, [], 0), ({"tilt_deg": 20, "row_spacing": {"mode": "pitch", "pitch_m": 5.6}}, [wall(25, 14, 5, 5, 4)], 0), (TRACKER | {"row_spacing": {"mode": "pitch", "pitch_m": 4}}, [], math.radians(30))])
def test_shadows_on_uneven_ground_against_single_rays(segment, walls, angle):
    """The same second program as for level ground. Pieces of a row stand at different heights, and the wall stands on the hill."""
    d = plant(SEGMENT | segment, keepouts=walls)
    d["ground"] = SLOPE
    from qe_pv.plant.layout import ground_of
    terrain = ground_of(d)
    modules, tables = build(d)
    which = kinds(modules, tables, d["segments"], walls, terrain)
    directions = suns(60, seed=4)
    linear, _ = shadows(which, modules, tables, d["segments"], {"M": MODULE}, directions, {0: np.full(len(directions), angle)})
    stands = [w | {"height_m": w["height_m"] + 0.1 * 27.5 - 0.03 * 16.5 - 2} for w in walls]
    rng = np.random.default_rng(6)
    seen, by_hand = [], []
    for m, k in [(m, k) for m in rng.integers(0, len(modules), 300) for k in rng.integers(0, len(directions), 3)]:
        module, table = modules[m], tables[modules[m].table]
        corner, up = turned(table, angle)
        if np.cross(up, table.along) @ directions[k] < 0.02:
            continue
        steps = (np.arange(6) + 0.5) / 6
        hits = [ray_is_blocked(corner + (module.u + x * module.width) * table.along + (module.v + (table.height / 2 if table.tracker else 0) + y * module.height) * up, directions[k], tables, stands, module.table, angle) for x in steps for y in steps]
        seen.append(float(linear[which.of[m], k]))
        by_hand.append(np.mean(hits))
    seen, by_hand = np.array(seen), np.array(by_hand)
    assert len(seen) > 300 and (by_hand > 0.05).sum() > 40
    # 36 rays find an area within about a twelfth; walls are tested at twelve points of a module in the engine.
    assert np.abs(seen - by_hand).max() < (0.45 if walls else 0.18) and abs((seen - by_hand).mean()) < (0.008 if walls else 0.004)


def test_stored_heat_makes_the_module_late():
    """dT/dt = U (T_end - T) / C in steps of one second for a day, against the closed form of the engine."""
    w = weather(days=(80,), cloud=1)
    plain = run(conditions=NOTHING, when=w)[1]
    late = run(conditions=NOTHING | {"heat": CONDITIONS["heat"] | {"capacity_kj_per_m2k": 11}}, when=w)[1]
    end = w["air_c"].copy()
    end[plain["day"]] = plain["faces"][0]["cell"]
    t, mean = end[0], []
    for value in end:
        total = 0.0
        for _ in range(3600):
            total += t
            t += 29 * (value - t) / 11000
        mean.append(total / 3600)
    assert late["faces"][0]["cell"] == pytest.approx(np.array(mean)[plain["day"]], abs=0.02)
    clear = weather(days=(80,))  # without clouds the light only rises and falls once
    plain, late = (run(conditions=NOTHING | {"heat": CONDITIONS["heat"] | {"capacity_kj_per_m2k": c}}, when=clear)[1] for c in (None, 11))
    difference = late["faces"][0]["cell"] - plain["faces"][0]["cell"]
    assert difference[:4].max() < 0 < difference[-3:].min()  # cooler in the morning, warmer in the evening


def test_modules_that_age_apart():
    """Bucciarelli: (C + 2) / 2 x variance, for small spreads. After 20 years of 0.1 percent the spread is 2 percent of the current."""
    base = NOTHING | {"yearly_loss_percent": 0}
    lost = {}
    for year in (1, 21):
        _, r = run({"polygon": [[0, 0], [60, 0], [60, 14], [0, 14]]}, conditions=base | {"year": year, "yearly_spread_percent": 0.1}, when=weather(days=(80,)))
        line = next(x for x in r["ledger"].lines if x[0] == "spread")
        lost[year] = line[3].sum() / line[4].sum()
    assert lost[1] < 2e-4
    c = MODULE["v_mpp_v"] / (1.0 * 72 * 1.380649e-23 * 298.15 / 1.602176634e-19)
    assert lost[21] == pytest.approx((c + 2) / 2 * 0.02 ** 2, rel=0.45)  # as wide as in test_plant_strings: one sample of modules, not the mean of all
    _, apart = run(conditions=base | {"year": 21, "yearly_spread_percent": 0.4}, zone={"optimizer": {"efficiency_percent": 100}}, when=weather(days=(80,)))
    assert next(x[3].sum() for x in apart["ledger"].lines if x[0] == "spread") == 0


def test_more_dust_beside_the_road():
    a, b = (run({"extra_dust_percent": x}, conditions=NOTHING, when=weather(days=(80,)))[1]["faces"][0] for x in (0, 7))
    assert b["dust"] == pytest.approx(0.93 * a["dust"])
