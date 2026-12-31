"""Demand, outages, battery, generator and money against small cases worked by hand (Phase 4, operation)."""
import copy
import math
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from qe_pv.plant.operation import (
    bill,
    calendar,
    demand_of,
    dispatch,
    evaluate,
    exceedance,
    outages_of,
    ways_of_the_sun,
)

ALL, YEAR = list(range(7)), list(range(1, 13))
BATTERY = {"capacity_kwh": 100, "charge_kw": 40, "discharge_kw": 30, "charge_efficiency_percent": 90, "discharge_efficiency_percent": 80, "lowest_percent": 10, "reserve_percent": 10, "first_percent": 50, "coupling": "ac", "use": "own_use", "peak_kw": 0,
           "discharge_hours": [], "grid_charge_hours": [], "forms_island": True, "yearly_fade_percent": 0}
GENERATOR = {"p_kw": 50, "lowest_load_percent": 40, "fuel_idle_l_per_h": 2, "fuel_l_per_kwh": 0.25, "fuel_price": 1.5, "with_grid": False}
BASE = {"id": "O", "demand": {"kind": "day", "weekday_kw": [20.0] * 24, "weekend_kw": None, "month_factor": [1] * 12, "critical_percent": 50}, "grid": {"import_limit_kw": None, "export_limit_kw": None, "outages": []}, "battery": None, "generator": None, "tariff": None, "money": None, "uncertainty": None}


def days(count, start=datetime(2025, 1, 6, tzinfo=ZoneInfo("Africa/Lusaka"))):  # a Monday
    n = 24 * count
    return {"start": [start.astimezone(UTC) + timedelta(hours=k) for k in range(n)], "hours": np.ones(n), "zone": ZoneInfo("Africa/Lusaka")}


def solve(sun, demand, on, clipped=None, headroom=None, **change):
    operation = copy.deepcopy(BASE) | change
    n = len(sun)
    when = calendar(days(n // 24 + 1))[:n]
    flows, state = dispatch(operation, np.array(sun, dtype=float), np.array(clipped or [0] * n, dtype=float), np.array(demand, dtype=float), np.array(on, dtype=bool), when, np.ones(n), headroom=None if headroom is None else np.array(headroom, dtype=float))
    return flows, state


def test_grid_and_battery_by_hand():
    """30 kW spare: 30 x 0.9 = 27 kWh stored. Then 20 kW missing: 20 / 0.8 = 25 kWh taken. Export only when the battery is full or slow."""
    f, state = solve([50, 0, 80, 120], [20, 20, 20, 20], [1] * 4, battery=BATTERY)
    assert state == pytest.approx([77, 52, 88, 100])
    assert f["charged"] == pytest.approx([30, 0, 40, 12 / 0.9]) and f["discharged"] == pytest.approx([0, 20, 0, 0])
    assert f["exported"] == pytest.approx([0, 0, 20, 100 - 12 / 0.9]) and f["imported"].sum() == 0


def test_limits_of_the_grid():
    f, _ = solve([70, 0], [20, 20], [1, 1], grid={"import_limit_kw": 15, "export_limit_kw": 30, "outages": []})
    assert f["exported"][0] == 30 and f["not_made"][0] == 20 and f["imported"][1] == 15 and f["unmet"][1] == 5


def test_outage_needs_a_voltage():
    """Solar inverters alone stop in an outage. With a battery the island takes the sun, and charges no more than it can."""
    f, _ = solve([50, 50], [20, 20], [1, 0])
    assert f["no_voltage"].tolist() == [0, 50] and f["unmet"].tolist() == [0, 20] and f["critical_unmet"].tolist() == [0, 10]
    f, state = solve([90, 0, 0], [20, 20, 20], [0, 0, 0], battery=BATTERY)
    assert f["not_made"][0] == pytest.approx(90 - 20 - 40) and state[0] == pytest.approx(86) and f["unmet"].sum() == 0 and f["exported"].sum() == 0
    f, _ = solve([90], [20], [0], battery=BATTERY | {"forms_island": False})
    assert f["no_voltage"][0] == 90


def test_battery_runs_down_to_its_lowest_charge():
    f, state = solve([0] * 4, [30] * 4, [0] * 4, battery=BATTERY)
    assert state[:2] == pytest.approx([12.5, 10])  # 30 kWh out take 37.5; then 2.5 kWh are left above the lowest charge
    assert f["discharged"][1] == pytest.approx(2) and f["unmet"] == pytest.approx([0, 28, 30, 30])


def test_generator_never_below_its_lowest_load():
    """Need 25, sun 15: the generator would carry 10 but must make 20. So the sun steps back to 5."""
    f, _ = solve([15, 0, 0], [25, 60, 5], [0, 0, 0], generator=GENERATOR)
    assert f["generated"].tolist() == [20, 50, 20] and f["not_made"][0] == 10 and f["unmet"].tolist() == [0, 10, 0] and f["dumped"].tolist() == [0, 0, 15]
    assert f["fuel_l"].tolist() == [7, 14.5, 7]


def test_generator_gives_the_voltage_for_the_battery():
    """60 kW wanted, a generator of 50 and a battery that cannot form a voltage: 30 from the battery, 30 from the generator. Alone it gives nothing."""
    weak = BATTERY | {"forms_island": False, "first_percent": 100}
    f, state = solve([0], [60], [0], generator=GENERATOR, battery=weak)
    assert f["generated"][0] == 30 and f["discharged"][0] == 30 and f["unmet"][0] == 0 and state[0] == pytest.approx(100 - 30 / 0.8)
    # Allowed down to no load at all it only gives the voltage, but it runs and burns what it burns when idle.
    f, _ = solve([0], [20], [0], generator=GENERATOR | {"lowest_load_percent": 0}, battery=weak)
    assert f["generated"][0] == 0 and f["discharged"][0] == 20 and f["fuel_l"][0] == 2
    f, _ = solve([0], [60], [0], battery=weak)
    assert f["discharged"][0] == 0 and f["unmet"][0] == 60


def test_reserve_comes_back_and_rules_of_use():
    keep = BATTERY | {"reserve_percent": 60, "first_percent": 60, "use": "own_use"}
    f, state = solve([0, 0, 0, 0], [20] * 4, [1, 0, 1, 1], battery=keep)
    assert f["discharged"].tolist() == [0, 20, 0, 0]  # nothing above the reserve to give while the grid is there
    assert state == pytest.approx([60, 35, 60, 60]) and f["imported"][2] == pytest.approx(20 + 25 / 0.9)
    f, _ = solve([0, 0], [20, 50], [1, 1], battery=BATTERY | {"use": "peak", "peak_kw": 35})
    assert f["discharged"].tolist() == [0, 15] and f["imported"].max() == 35
    f, _ = solve([0, 0, 0], [20] * 3, [1] * 3, battery=BATTERY | {"use": "hours", "discharge_hours": [1]})
    assert f["discharged"].tolist() == [0, 20, 0]
    f, state = solve([0, 0], [20] * 2, [1] * 2, battery=BATTERY | {"use": "hours", "discharge_hours": [5], "grid_charge_hours": [0, 1]})
    assert state == pytest.approx([86, 100]) and f["imported"][0] == 60


def test_battery_before_the_inverter_takes_what_the_limit_turns_away():
    f, state = solve([50], [50], [1], clipped=[10], battery=BATTERY | {"coupling": "dc"})
    assert f["charged"][0] == 10 and state[0] == pytest.approx(59)
    dc = BATTERY | {"coupling": "dc"}
    f, state = solve([50, 80, 0], [50, 20, 20], [0, 0, 0], clipped=[10, 10, 10], battery=dc)  # in an outage too, up to 40 kW, and never while it gives
    assert f["charged"].tolist() == pytest.approx([10, 40, 0]) and state == pytest.approx([59, 95, 70]) and f["not_made"].tolist() == [0, 20, 0]
    f, state = solve([50], [50], [0], clipped=[10], battery=dc | {"forms_island": False})  # no voltage: the inverter stands still
    assert f["charged"][0] == 0 and f["no_voltage"][0] == 50
    assert solve([50], [50], [1], clipped=[10], battery=BATTERY)[0]["charged"][0] == 0


def test_battery_behind_a_full_inverter_cannot_give_more():
    """50 kW of sun fill an inverter of 50 kW. A battery on its direct-current side has no way out; one beside it gives its 30 kW (review of PR 103)."""
    dc = BATTERY | {"coupling": "dc"}
    for on in (1, 0):
        f, state = solve([50], [90], [on], headroom=[0], battery=dc)
        assert f["discharged"][0] == 0 and state[0] == 50 and f["imported" if on else "unmet"][0] == 40
        assert solve([50], [90], [on], headroom=[0], battery=BATTERY)[0]["discharged"][0] == 30
        assert solve([50], [90], [on], headroom=[12], battery=dc)[0]["discharged"][0] == 12
    # The way in from the grid is as wide as the whole inverter: 20 kW at night, for a battery that could take 40.
    f, state = solve([0], [0], [1], headroom=[20], battery=dc | {"grid_charge_hours": [0]})
    assert f["charged"][0] == 20 and state[0] == pytest.approx(68)
    # The generator runs at its lowest load of 20 kW for a demand of 5; the inverter of 8 kW takes 8 of the 15 that are left, the rest is burnt.
    f, _ = solve([0], [5], [0], headroom=[8], battery=dc | {"forms_island": False}, generator=GENERATOR)
    assert f["generated"][0] == 20 and f["charged"][0] == 8 and f["dumped"][0] == 7


@pytest.mark.parametrize("seed", range(6))
def test_no_energy_appears_or_vanishes(seed):
    rng = np.random.default_rng(seed)
    n = 480
    sun = np.maximum(-1, rng.normal(30, 50, n))
    demand, on = rng.uniform(0, 80, n), rng.random(n) > 0.3
    battery = BATTERY | {"use": ["own_use", "peak", "hours", "outage_only"][seed % 4], "peak_kw": 25, "discharge_hours": [1, 7, 19], "grid_charge_hours": [2, 3], "reserve_percent": 40, "coupling": "dc" if seed % 2 else "ac"}
    clipped = np.where(sun > 80, 10.0, 0.0).tolist()
    beside = np.maximum(0, 80 - np.maximum(sun, 0))  # inverters of 80 kW
    f, state = solve(sun, demand, on, clipped, battery=battery if seed < 5 else None, generator=GENERATOR | {"with_grid": bool(seed % 2)} if seed > 1 else None, headroom=beside, grid={"import_limit_kw": 45, "export_limit_kw": 20, "outages": []})
    assert all(np.all(v >= -1e-9) for v in f.values())
    before = np.concatenate([[50 if seed < 5 else 0], state[:-1]])
    stored = f["charged"] * 0.9 - f["discharged"] / 0.8
    assert state - before == pytest.approx(stored, abs=1e-9)
    if seed % 2 and seed < 5:  # sun and battery together pass the inverters, in or out
        through = f["served"] + f["exported"] + f["dumped"] - f["imported"] - f["generated"]
        assert np.all(np.abs(through) <= np.maximum(80, sun) + 1.0 + 1e-9)
    from_limit = np.zeros(n) if seed % 2 == 0 or seed == 5 else np.minimum(clipped, f["charged"])
    came = np.maximum(sun, 0) + f["imported"] + f["generated"] + f["discharged"]
    went = f["served"] + f["exported"] + f["charged"] + f["not_made"] + f["no_voltage"] + f["dumped"]
    assert np.all(came - went <= 1e-9) and np.all(went - came <= from_limit + 1e-9)
    # What the plant itself does not get at night is no demand that somebody misses (review of PR 103).
    assert f["unmet"] == pytest.approx(np.maximum(0, demand - f["served"]), abs=1e-9) and np.all(f["served"] <= demand - np.minimum(sun, 0) + 1e-9)
    assert np.all(f["imported"][~on] == 0) and np.all(f["exported"][~on] == 0) and f["imported"].max() <= 45 + 1e-9 and f["exported"].max() <= 20 + 1e-9
    assert state.max(initial=0) <= 100 + 1e-9 and (seed == 5 or state.min() >= 10 - 1e-9)


def test_calendar_outages_and_demand():
    w = days(7)
    when = calendar(w)
    operation = copy.deepcopy(BASE)
    operation["grid"]["outages"] = [{"days": [0, 5], "from_h": 22, "to_h": 2, "months": [1]}]
    off = ~outages_of(operation, when)
    # Monday 22:00 to Tuesday 02:00 and Saturday 22:00 to Sunday 02:00. The hours after midnight belong to the evening before them.
    assert np.flatnonzero(off).tolist() == [22, 23, 24, 25, 142, 143, 144, 145]
    operation["demand"] |= {"weekend_kw": [5.0] * 24, "month_factor": [2] + [1] * 11}
    d = demand_of(operation, when, w, {})
    assert d[:120].tolist() == [40] * 120 and d[120:].tolist() == [10] * 48


@pytest.mark.parametrize("seed", range(40))
def test_periods_against_a_list_of_all_evenings(seed):
    """Every start of a period is written out with its end as a date, and each hour is looked up in that list. Around New Year and the end of February,
    on the days of a clock change too: a price or an outage follows the clock on the wall."""
    draw = np.random.default_rng(seed)
    zone = ZoneInfo(["Africa/Lusaka", "Europe/Berlin", "America/New_York"][seed % 3])
    start = datetime(2024 + seed % 2, *[(12, 20), (2, 20), (3, 5), (10, 22)][seed % 4], tzinfo=zone)
    w = days(24, start) | {"zone": zone}
    period = {"days": sorted(int(d) for d in draw.choice(7, draw.integers(1, 6), replace=False)), "months": sorted(int(m) for m in draw.choice(12, draw.integers(3, 12), replace=False) + 1),
              "from_h": float(draw.integers(0, 48)) / 2, "to_h": float(draw.integers(1, 49)) / 2, "import_rate": 1.0, "name": "p"}
    first, spans = start.replace(tzinfo=None) - timedelta(days=2), []
    for n in range(30):
        day = datetime(first.year, first.month, first.day) + timedelta(days=n)
        if day.weekday() in period["days"] and day.month in period["months"]:
            spans.append((day + timedelta(hours=period["from_h"]), day + timedelta(hours=period["to_h"] + (24 if period["to_h"] < period["from_h"] else 0))))
    middles = [(t + timedelta(minutes=30)).astimezone(zone).replace(tzinfo=None) for t in w["start"]]
    inside = np.array([any(a <= t < b for a, b in spans) for t in middles])
    when = calendar(w)
    assert (~outages_of(BASE | {"grid": BASE["grid"] | {"outages": [period]}}, when)).tolist() == inside.tolist()
    imported = draw.uniform(0, 50, len(when))
    paid = bill(BASE | {"tariff": TARIFF | {"periods": [period]}}, {"imported": imported, "exported": 0 * imported, "fuel_l": 0 * imported}, when, np.ones(len(when)))
    assert paid["energy"] == pytest.approx(0.1 * imported[~inside].sum() + 1.0 * imported[inside].sum())


def test_a_price_over_midnight_by_hand():
    """Monday 22 to 2 at 1.0, else 0.1. Imports of 1 kWh in the hours 0, 1, 22 and 23 and of 10 kWh in the hours 24 and 25: 2 x 0.1 + 2 x 1 + 20 x 1 = 22.2."""
    imported = np.zeros(48)
    imported[[0, 1, 22, 23]], imported[[24, 25]] = 1, 10
    tariff = TARIFF | {"periods": [{"name": "night", "days": [0], "months": [1], "from_h": 22, "to_h": 2, "import_rate": 1.0}]}
    parts = bill(BASE | {"tariff": tariff}, {"imported": imported, "exported": np.zeros(48), "fuel_l": np.zeros(48)}, calendar(days(2)), np.ones(48))
    assert parts["energy"] == pytest.approx(22.2)


def test_demand_file_of_half_hours():
    w = days(2)
    first = datetime(2025, 1, 1, tzinfo=UTC)
    kw = np.arange(17520, dtype=float)
    profile = {"id": "P", "start_utc": first.isoformat(), "step_minutes": 30, "kw": kw.tolist()}
    d = demand_of({"demand": {"kind": "file", "profile_id": "P"}}, calendar(w), w, {"P": profile})
    k = round((w["start"][0] - first).total_seconds() / 1800)
    assert d[:3] == pytest.approx([k + 0.5, k + 2.5, k + 4.5])
    with pytest.raises(ValueError, match="whole year"):
        demand_of({"demand": {"kind": "file", "profile_id": "P"}}, calendar(w), w, {"P": profile | {"kw": kw[:100].tolist()}})


TARIFF = {"currency": "USD", "import_rate": 0.1, "periods": [{"name": "evening", "days": [0, 1, 2, 3, 4], "months": YEAR, "from_h": 18, "to_h": 22, "import_rate": 0.3}], "export_credit": 0.05, "demand_charge": 10, "fixed_monthly": 7}


def test_bill_by_hand():
    w = days(7)
    n = 168
    imported, exported = np.full(n, 10.0), np.zeros(n)
    imported[30], exported[40] = 25, 100
    parts = bill(BASE | {"tariff": TARIFF, "generator": GENERATOR}, {"imported": imported, "exported": exported, "fuel_l": np.where(np.arange(n) == 3, 8.0, 0)}, calendar(w), np.ones(n))
    # 5 evenings of 4 hours at 0.3; 148 hours at 0.1; 15 kWh more in one cheap hour.
    assert parts["energy"] == pytest.approx(5 * 4 * 10 * 0.3 + 148 * 10 * 0.1 + 1.5)
    assert parts["demand"] == 250 and parts["fixed"] == 7 and parts["export"] == pytest.approx(-5) and parts["fuel"] == 12
    assert parts["total"] == pytest.approx(sum(parts[k] for k in ("energy", "demand", "fixed", "export", "fuel")))


def test_a_typical_year_has_twelve_bills():
    """8,760 hours from midnight in Greenwich reach into January again in Zambia. 20 kW all year: 12 x 20 x 10 and 12 x 7 (review of PR 103)."""
    start = [datetime(2025, 1, 1, tzinfo=UTC) + timedelta(hours=k) for k in range(8760)]
    when = calendar({"start": start, "hours": np.ones(8760), "zone": ZoneInfo("Africa/Lusaka")})
    assert when[0][0] == when[-1][0] == 0 and len({m for m, *_ in when}) == 12
    parts = bill(BASE | {"tariff": TARIFF | {"demand_charge": 10, "fixed_monthly": 7}}, {"imported": np.full(8760, 20.0), "exported": np.zeros(8760), "fuel_l": np.zeros(8760)}, when, np.ones(8760))
    assert parts["demand"] == 2400 and parts["fixed"] == 84


def test_years_by_hand():
    """Sun of 10 kW for every hour of a year, all used: 87600 kWh. Saving 8760 in the first year, 2 % less light and 5 % more price each year."""
    w = days(365)
    operation = BASE | {"tariff": TARIFF | {"periods": [], "demand_charge": 0, "fixed_monthly": 0}, "money": {"capital": 20000, "yearly_maintenance": 500, "replacements": [{"name": "x", "year": 2, "cost": 1000}], "years": 3, "discount_percent": 10, "tariff_growth_percent": 5, "cost_growth_percent": 0}}
    zero = np.zeros(8760)
    answer, _ = evaluate(operation, lambda y: (np.full(8760, 10 * 0.98 ** (y - 1)), zero, zero), w, {}, True)
    saving = [8760 * 0.98 ** k * 1.05 ** k for k in range(3)]
    cash = [saving[0] - 500, saving[1] - 1500, saving[2] - 500]
    assert [y["cash"] for y in answer["years"]] == pytest.approx(cash)
    worth = -20000 + sum(c / 1.1 ** (k + 1) for k, c in enumerate(cash))
    assert answer["money"]["present_value"] == pytest.approx(worth)
    assert answer["money"]["payback_years"] == pytest.approx(2 + (20000 - cash[0] - cash[1]) / cash[2])
    r = answer["money"]["return_percent"] / 100
    assert -20000 + sum(c / (1 + r) ** (k + 1) for k, c in enumerate(cash)) == pytest.approx(0, abs=1e-6)
    energy = sum(87600 * 0.98 ** k / 1.1 ** (k + 1) for k in range(3))
    assert answer["money"]["cost_per_kwh"] == pytest.approx((20000 + 500 / 1.1 + 1500 / 1.21 + 500 / 1.331) / energy)


def test_the_operation_belongs_to_the_year_of_the_study():
    w = days(365)
    zero = np.zeros(8760)
    operation = BASE | {"battery": BATTERY | {"yearly_fade_percent": 10, "first_percent": 100}}
    asked = []

    def plant_year(y):
        asked.append(y)
        return np.full(8760, 30 * 0.9 ** (y - 1)), zero, zero

    answer, columns = evaluate(operation, plant_year, w, {}, True, year=3)
    assert asked == [3] and answer["energy"]["sun_kwh"] == pytest.approx(30 * 0.81 * 8760)
    assert answer["battery"]["first_kwh"] == pytest.approx(81) and columns["charge_kwh"].max() == pytest.approx(81)


def test_exceedance_by_hand():
    e = exceedance(1000.0, [{"sigma_percent": 3}, {"sigma_percent": 4}])
    assert e["sigma_percent"] == pytest.approx(5)
    levels = {x["probability_percent"]: x["energy_kwh"] for x in e["levels"]}
    assert levels[50] == 1000
    # P90: the point of the normal curve with 10 % below it.
    z = (levels[90] / 1000 - 1) / 0.05
    assert 0.5 * (1 + math.erf(z / math.sqrt(2))) == pytest.approx(0.10)


def test_a_generator_beside_the_grid_loses_nothing():
    """Need 5, no import: the generator must make 20. 15 are left: burnt, sold, or stored, in the order that is possible."""
    beside, closed = GENERATOR | {"with_grid": True}, {"import_limit_kw": 0, "export_limit_kw": 0, "outages": []}
    f, _ = solve([0], [5], [1], generator=beside, grid=closed)
    assert f["generated"][0] == 20 and f["served"][0] == 5 and f["dumped"][0] == 15
    f, _ = solve([0], [5], [1], generator=beside, grid=closed | {"export_limit_kw": 6})
    assert f["exported"][0] == 6 and f["dumped"][0] == 9
    f, state = solve([0], [5], [1], generator=beside, grid=closed, battery=BATTERY | {"first_percent": 10})
    assert f["charged"][0] == 15 and state[0] == pytest.approx(10 + 13.5) and f["dumped"][0] == 0


def test_power_balance_of_every_interval():
    """What comes in goes out, for chance plants of every kind. Sources and sinks are added here, not in the program."""
    rng = np.random.default_rng(11)
    for turn in range(120):
        n, limit = 48, lambda: float(rng.choice([0, 10, 60])) if rng.random() < 0.6 else None  # noqa: E731
        battery = BATTERY | {"use": str(rng.choice(["own_use", "peak", "hours", "outage_only"])), "peak_kw": 15, "discharge_hours": [18, 19], "grid_charge_hours": [2], "reserve_percent": float(rng.choice([10, 40])), "forms_island": bool(rng.random() < 0.7)} if rng.random() < 0.6 else None
        generator = GENERATOR | {"with_grid": bool(rng.random() < 0.6)} if rng.random() < 0.6 else None
        sun, demand = rng.uniform(-1, 90, n), rng.uniform(0, 80, n)
        f, state = solve(sun, demand, rng.random(n) < 0.7, battery=battery, generator=generator, grid={"import_limit_kw": limit(), "export_limit_kw": limit(), "outages": []})
        come = np.maximum(sun, 0) - f["not_made"] - f["no_voltage"] + f["imported"] + f["generated"] + f["discharged"]
        assert come == pytest.approx(f["served"] + f["exported"] + f["charged"] + f["dumped"], abs=1e-9), turn
        # The site is served first, then the plant itself, whose own use is no demand that somebody misses.
        assert f["unmet"] == pytest.approx(np.maximum(0, demand - f["served"]), abs=1e-9) and np.all(f["served"] <= demand + np.maximum(0, -sun) + 1e-9)
        assert np.all(f["critical_unmet"] <= demand * 0.5 + 1e-9) and min(v.min() for v in f.values()) > -1e-9
        assert not np.any((f["charged"] > 1e-9) & (f["discharged"] > 1e-9)) and state.min() >= (10 if battery else 0) - 1e-9


def test_demand_covered_by_the_sun():
    """Only sun that reaches the demand counts: not what a generator burns, and from a battery only the part that came from the sun."""
    closed = {"import_limit_kw": 0, "export_limit_kw": 0, "outages": []}
    def covered(sun, demand, on, **change):
        f, state = solve(sun, demand, on, **change)
        return ways_of_the_sun(copy.deepcopy(BASE) | change, f, state, np.ones(len(sun)))[0]
    assert covered([0], [5], [1], generator=GENERATOR | {"with_grid": True}, grid=closed).tolist() == [0]
    assert covered([30, 50], [40, 20], [1, 1]).tolist() == [30, 20]
    # The battery starts with 50 kWh that are not from the sun and takes 40 x 0.9 = 36 kWh of sun. So 36 / 86 of what it gives is sun.
    assert covered([60, 0, 0], [20, 20, 20], [1, 1, 1], battery=BATTERY) == pytest.approx([20, 20 * 36 / 86, 20 * 36 / 86])
    # Filled from the grid at night it holds no sun at all.
    night = BATTERY | {"use": "hours", "grid_charge_hours": [0], "discharge_hours": [1]}
    assert covered([0, 0], [20, 20], [1, 1], battery=night).tolist() == [0, 0]


@pytest.mark.parametrize("critical", [100, 40])
def test_critical_part_counts_the_site_only(critical):
    """A day without grid. 1 kW of site, 0.5 kW own use of the plant at night, 0.1 kW of sun by day that no inverter can give: nothing is covered, and nothing less than nothing."""
    operation = copy.deepcopy(BASE) | {"grid": {"import_limit_kw": None, "export_limit_kw": None, "outages": [{"days": ALL, "from_h": 0, "to_h": 24, "months": YEAR}]}}
    operation["demand"] |= {"weekday_kw": [1.0] * 24, "critical_percent": critical}
    sun = np.where(np.arange(24) < 12, -0.5, 0.1)
    def share(**more):
        a, c = evaluate(operation | more, lambda year: (sun, np.zeros(24), np.zeros(24)), days(1), {}, False)
        assert a["energy"]["demand_kwh"] == 24 and c["unmet_kw"].max() <= 1 and a["energy"]["critical_unmet_kwh"] <= 24 * critical / 100 + 1e-9
        return a
    dark = share()
    assert dark["shares"]["critical_covered_percent"] == pytest.approx(0, abs=1e-9) and dark["energy"]["unmet_kwh"] == 24 and dark["energy"]["critical_unmet_kwh"] == pytest.approx(24 * critical / 100)
    # A battery with 5 kWh above its lowest charge covers some of it.
    some = share(battery=BATTERY | {"capacity_kwh": 10, "first_percent": 60, "discharge_kw": 5})
    assert 0 < some["shares"]["critical_covered_percent"] < 100
    full = share(generator=GENERATOR | {"lowest_load_percent": 0})
    assert full["shares"]["critical_covered_percent"] == pytest.approx(100) and full["energy"]["unmet_kwh"] == 0
    # The own use alone, with a site that needs nothing, is no dark hour, and there is no critical part to cover.
    operation["demand"]["weekday_kw"] = [0.0] * 24
    nobody, _ = evaluate(operation, lambda year: (sun, np.zeros(24), np.zeros(24)), days(1), {}, False)
    assert nobody["dark_hours"] == 0 and nobody["shares"]["critical_covered_percent"] is None and nobody["shares"]["covered_percent"] is None


def test_covered_share_in_the_answer():
    n = 24
    weather = days(1)
    operation = copy.deepcopy(BASE) | {"grid": {"import_limit_kw": 0, "export_limit_kw": 0, "outages": []}, "generator": GENERATOR | {"with_grid": True}}
    operation["demand"]["weekday_kw"] = [5.0] * 24
    answer, _ = evaluate(operation, lambda year: (np.zeros(n), np.zeros(n), np.zeros(n)), weather, {}, False)
    assert answer["shares"]["covered_percent"] == 0 and answer["energy"]["dumped_kwh"] == 15 * 24
