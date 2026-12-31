"""What the plant does for its owner: demand, grid with outages, battery, generator, bills and years.

    each interval, with the grid
        sun feeds the demand -> surplus charges the battery -> the rest goes to the grid, up to its limit -> what is left is not made
        missing power comes from the battery if its rule allows it, then from the grid up to its limit, then from the generator
    a pump for water
        takes the sun that the demand leaves, before the battery, because a tank is the cheaper store. Only when the tank is low, or the
        sump is high, it runs from any source
    without the grid
        solar inverters follow a voltage. Only a battery that forms one, or the generator, keeps them running
        sun -> battery down to its lowest charge -> generator, never below its lowest load

The same loop runs without sun and battery. The difference between both bills is what the plant saves.
"""
import math
from datetime import timedelta
from statistics import NormalDist

import numpy as np

from .pump import Tank

FLOWS = ("served", "unmet", "critical_unmet", "imported", "exported", "not_made", "no_voltage", "charged", "discharged", "battery_loss", "generated", "fuel_l", "dumped", "pump_direct")
WATER = ("pump", "moved", "missing", "overflow", "level")  # kW, m3/h, and m3 in the tank at the end


def _applies(period, moment):
    """Whether an outage or a price holds at a moment of the calendar: from_h <= hour < to_h on its days and in its months.

    A period whose end is before its start runs over midnight and belongs to the day it starts on: "Monday 22 to 2" ends on Tuesday at 2,
    and "January 22 to 2" ends on 1 February at 2. So the hours after midnight ask for the day and the month of yesterday.
    """
    month, day, hour, month_before = moment
    start, end = period["from_h"], period["to_h"]
    if start > end and hour < end:
        month, day = month_before, (day - 1) % 7
    elif hour < start or (start <= end and hour >= end):
        return False
    return day in period["days"] and month + 1 in period["months"]


def calendar(weather):
    """[(month 0 to 11, weekday 0 to 6, hour as a number, month of the day before)] at the middle of each interval, in local time."""
    out = []
    for t, h in zip(weather["start"], weather["hours"], strict=True):
        local = (t + timedelta(hours=float(h) / 2)).astimezone(weather["zone"])
        out.append((local.month - 1, local.weekday(), local.hour + local.minute / 60 + local.second / 3600, (local.date() - timedelta(days=1)).month - 1))
    return out


def demand_of(operation, when, weather, profiles):
    """Demand in kW for each interval of the weather."""
    d = operation["demand"]
    if d["kind"] == "day":
        weekend = d["weekend_kw"] or d["weekday_kw"]
        return np.array([(weekend if day > 4 else d["weekday_kw"])[int(hour)] * d["month_factor"][month] for month, day, hour, _ in when])
    profile = profiles[d["profile_id"]]
    from datetime import UTC, datetime

    first = datetime.fromisoformat(profile["start_utc"].replace("Z", "+00:00")).astimezone(UTC)
    step, kw = profile["step_minutes"] * 60, np.asarray(profile["kw"], dtype=float)
    if len(kw) * step < 364 * 86400:
        raise ValueError(f"Profile {profile['id']} covers {len(kw) * step / 86400:.0f} days. A demand file needs a whole year")
    # Weather and demand can come from different years. The hour of the year joins them, moved by whole weeks so that weekdays agree.
    edges = np.concatenate([[0], np.cumsum(kw) * step])
    starts = np.array([(t - first).total_seconds() for t in weather["start"]])
    week = 7 * 86400
    shift = round((starts[0]) / (52 * week)) * 52 * week if abs(starts[0]) > 60 * 86400 else 0
    starts = (starts - shift) % (len(kw) * step)
    whole = edges[-1]

    def total(x):
        turns, rest = np.divmod(x, len(kw) * step)
        return turns * whole + np.interp(rest, np.arange(len(edges)) * step, edges)

    length = weather["hours"] * 3600
    return (total(starts + length) - total(starts)) / length


def outages_of(operation, when):
    grid = operation["grid"]
    if grid is None:
        return np.zeros(len(when), dtype=bool)
    return np.array([not any(_applies(o, moment) for o in grid["outages"]) for moment in when])


def export_limit(grid):
    """Largest export in kW. A limit in kVA leaves less room for power when the power factor is below 1."""
    if grid is None:
        return math.inf
    limits = [grid["export_limit_kw"], grid["export_limit_kva"] * grid.get("power_factor", 1) if grid.get("export_limit_kva") is not None else None]
    return min((x for x in limits if x is not None), default=math.inf)


def dispatch(operation, sun, clipped, demand, on, when, hours, fade=1.0, battery=True, headroom=None):
    """{flow: kW for each interval} and the state of charge in kWh at the end of each interval.

    `headroom`: kW that the solar inverters could give beside the sun. A battery on their direct-current side has no other way out or in.
    """
    b = operation["battery"] if battery else None
    g, grid = operation["generator"], operation["grid"]
    critical = operation["demand"]["critical_percent"] / 100
    most_in = math.inf if grid is None or grid["import_limit_kw"] is None else grid["import_limit_kw"]
    most_out = export_limit(grid)
    size = b["capacity_kwh"] * fade if b else 0.0
    low, keep = (size * b["lowest_percent"] / 100, size * b["reserve_percent"] / 100) if b else (0.0, 0.0)
    into, out_of = (b["charge_efficiency_percent"] / 100, b["discharge_efficiency_percent"] / 100) if b else (1.0, 1.0)
    state = max(low, size * b["first_percent"] / 100) if b else 0.0
    peak = min(b["export_peak_kw"], most_out) if b and b["use"] == "export_peak" else None
    tank = Tank(operation["pump"], when) if operation.get("pump") else None
    flows = {k: np.zeros(len(sun)) for k in (*FLOWS, *(WATER if tank else ()))}
    charge_state = np.zeros(len(sun))
    for k in range(len(sun)):
        h, hour = float(hours[k]), int(when[k][2])
        s, need = float(sun[k]), float(demand[k])
        if s < 0:  # at night the plant itself is a small load
            need, s = need - s, 0.0
        shared = b is not None and b["coupling"] == "dc" and headroom is not None
        way_out = min(b["discharge_kw"], float(headroom[k])) if shared else b["discharge_kw"] if b else 0.0
        way_in = float(headroom[k]) + s if shared else math.inf  # the inverters turned round: all of their rating
        whole = need
        forms = b is not None and b["forms_island"] and state > low + 1e-9
        if tank:
            most, urgent = tank.needs(k, h)
            # What can feed a pump whose tank is nearly empty. With the grid the battery keeps its reserve; in an outage it is there for this.
            stored = min(way_out, max(0.0, state - (keep if on[k] else low)) * out_of / h) if b else 0.0
            if on[k] and b and b["coupling"] == "dc" and clipped[k] > 0:
                stored = 0.0  # this hour the battery takes in what the inverter turns away, so it gives nothing
            engine = g["p_kw"] if g and (g["with_grid"] or not on[k]) else 0.0
            supply = s + most_in + stored + engine if on[k] else s + stored + engine if g or forms else 0.0
            if tank.own:
                direct = tank.usable(s, most)
                s -= direct
                # The drive needs its least power from both sources together, or it cannot lift the water.
                more = max(0.0, tank.usable(direct + max(0.0, supply - direct - need), most) - direct) if urgent else 0.0
                flows["pump_direct"][k] = direct
                pumping = direct + more
                need += more
            else:
                free = max(0.0, s - need) if on[k] or forms else 0.0
                if not on[k] and g and need > (s + stored if forms else 0.0) + 1e-9:
                    # The generator has to run for the site, so there is a voltage. Below its lowest load it leaves room that costs no more fuel.
                    free = max(free, s + g["p_kw"] * g["lowest_load_percent"] / 100 - need)
                if urgent:
                    free = max(free, supply - need)
                pumping = tank.usable(free, most)
                need += pumping
            whole = need
            flows["pump"][k] = pumping
            flows["moved"][k], flows["missing"][k], flows["overflow"][k] = tank.move(k, pumping, h)
            flows["level"][k] = tank.level
        charge = discharge = made = brought = sent = 0.0
        running = False
        room = min(b["charge_kw"], max(0.0, size - state) / into / h) if b else 0.0
        if on[k]:
            used = min(s, need)
            spare, need = s - used, need - used
            charge = min(spare if peak is None else max(0.0, spare - peak), room)
            spare -= charge
            if b and b["coupling"] == "dc":  # a battery before the inverter also takes what the inverter had to turn away
                extra = min(float(clipped[k]), room - charge)
                charge += extra
            sent = min(spare, most_out)
            flows["not_made"][k] = spare - sent
            if peak is not None and charge == 0:  # what was stored above the limit comes out below it
                discharge = min(way_out, max(0.0, state - keep) * out_of / h, need + max(0.0, peak - spare))
                served_first = min(need, discharge)
                need -= served_first
                sent += discharge - served_first
            elif b and need > 0 and charge == 0:
                wanted = {"own_use": need, "peak": max(0.0, need - b["peak_kw"]), "hours": need if hour in b["discharge_hours"] else 0.0, "outage_only": 0.0}[b["use"]]
                wanted = max(wanted, need - most_in)  # better empty than dark
                discharge = min(wanted, way_out, max(0.0, state - keep) * out_of / h)
                need -= discharge
            brought = min(need, most_in)
            need -= brought
            if g and need > 1e-9:
                made = min(g["p_kw"], max(need, g["p_kw"] * g["lowest_load_percent"] / 100)) if g["with_grid"] else 0.0
                over = max(0.0, made - need)
                need = max(0.0, need - made)
                # Its lowest load can be more than is missing. The rest replaces import, then the battery; then it charges, leaves to the grid, or is burnt.
                less = min(over, brought)
                brought, over = brought - less, over - less
                less = min(over, discharge)
                discharge, over = discharge - less, over - less
                if b and discharge == 0:
                    more = max(0.0, min(over, room - charge, way_in - charge))
                    charge, over = charge + more, over - more
                more = min(over, most_out - sent)
                sent, flows["dumped"][k] = sent + more, over - more
            if b and discharge == 0 and (hour in b["grid_charge_hours"] or state < keep):
                # The reserve for outages fills up again as soon as the grid is back; more than that only in the chosen hours.
                full = size if hour in b["grid_charge_hours"] else keep
                ceiling = min(most_in, b["peak_kw"]) if b["use"] == "peak" else most_in
                extra = max(0.0, min(room - charge, way_in - charge, ceiling - brought, (full - state) / into / h - charge))
                charge += extra
                brought += extra
        else:
            ready = min(way_out, max(0.0, state - low) * out_of / h) if b else 0.0
            have = ready if forms else 0.0
            if g and need > (s if forms else 0.0) + have + 1e-9:
                # The generator carries what is missing, but never less than its lowest load. Then the sun has to step back.
                running, least = True, g["p_kw"] * g["lowest_load_percent"] / 100
                # Once it runs there is a voltage, so a battery that cannot form one helps as well.
                made = min(g["p_kw"], max(least, need - s - ready))
                used = min(s, max(0.0, need - made))
                discharge = min(ready, max(0.0, need - made - used))
                over = max(0.0, made - need)
                stored = min(over, way_in)  # of the generator; the sun needs no inverter to reach the battery
                charge = min(room, stored + s - used) if b and discharge == 0 else 0.0
                from_sun = max(0.0, charge - stored)
                flows["dumped"][k] = over - (charge - from_sun)
                flows["not_made"][k] = s - used - from_sun
                need = max(0.0, need - made - used - discharge)
            elif forms:
                used = min(s, need)
                charge = min(s - used, room)
                discharge = min(need - used, have)
                flows["not_made"][k] = s - used - charge
                need -= used + discharge
            else:
                flows["no_voltage"][k] = s
            if b and b["coupling"] == "dc" and discharge == 0 and (forms or running):  # the same as with the grid: what the inverter turns away
                charge += min(float(clipped[k]), room - charge)
        if b:
            state += charge * into * h - discharge / out_of * h
            flows["battery_loss"][k] = charge * (1 - into) + discharge * (1 / out_of - 1)
        served = whole - need
        # The site comes first. What the plant itself cannot get at night is switched off: nobody on the site misses it.
        need -= min(need, max(0.0, -float(sun[k])))
        flows["served"][k], flows["unmet"][k] = served, need
        flows["critical_unmet"][k] = max(0.0, float(demand[k]) * critical - served)
        flows["imported"][k], flows["exported"][k] = brought, sent
        flows["charged"][k], flows["discharged"][k], flows["generated"][k] = charge, discharge, made
        flows["fuel_l"][k] = (g["fuel_idle_l_per_h"] + g["fuel_l_per_kwh"] * made) if g and (made > 0 or running) else 0.0  # litres per hour, also when it only gives the voltage
        charge_state[k] = state
    return flows, charge_state


def bill(operation, flows, when, hours):
    """Money for one period: energy, highest import of each month, export, fuel."""
    t = operation["tariff"]
    rate = np.full(len(when), float(t["import_rate"]))
    for k, moment in enumerate(when):
        for p in t["periods"]:
            if _applies(p, moment):
                rate[k] = p["import_rate"]
                break
    # Weather covers a year at most, see validate_solar_file. A typical year that starts at midnight in Greenwich ends in the first hours of the next January at the
    # site: these belong to the January that is there already, so a year has twelve bills and not thirteen.
    months = {}
    for (month, *_), kw in zip(when, flows["imported"], strict=True):
        months[month] = max(months.get(month, 0.0), float(kw))
    fuel = float(np.sum(flows["fuel_l"] * hours)) * operation["generator"]["fuel_price"] if operation["generator"] else 0.0
    parts = {"energy": float(np.sum(rate * flows["imported"] * hours)), "demand": sum(months.values()) * t["demand_charge"], "fixed": len(months) * t["fixed_monthly"], "export": -float(np.sum(flows["exported"] * hours)) * t["export_credit"], "fuel": fuel}
    return parts | {"total": sum(parts.values())}


def _rate_of_return(flows):
    """Interest at which the present value of all years is zero, or None."""
    def value(r):
        return sum(c / (1 + r) ** k for k, c in enumerate(flows))
    low, high = -0.9, 1.0
    while value(high) > 0 and high < 1e3:
        high *= 2
    if value(low) * value(high) > 0 or flows[0] >= 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        low, high = (middle, high) if value(middle) > 0 else (low, middle)
    return low


def through_inverters(flow, coupling=None, limit=None):
    """kW at the output of the solar inverters in one interval, after the dispatch. `flow[name]` holds the columns of the stored result.

    The column inverter_kw is what the sun could give. What nobody takes never leaves the inverters, so it carries no reactive power.
    A battery on the direct-current side passes the same inverters. One beside them, and a generator, do not.
    """
    meter, able = flow["meter_kw"], max(0.0, flow["inverter_kw"])
    if "served_kw" not in flow:
        out = meter
    elif coupling == "dc":
        out = flow["served_kw"] + flow["exported_kw"] + flow["dumped_kw"] - flow["imported_kw"] - flow["generated_kw"]
    else:
        out = meter - flow["not_made_kw"] - flow["no_voltage_kw"] - flow.get("pump_direct_kw", 0.0)
    held = limit is not None and meter >= limit - 1e-6  # then the difference to the meter is no loss on the way
    return max(0.0, out) * (able / meter if meter > 0 and not held else 1.0)


def ways_of_the_sun(operation, flows, state, hours, fade=1.0):
    """(kW of sun that reach the demand, kW of sun that are exported) in each interval, straight or through the battery.

    The sun serves first, then what comes out of the battery. A battery mixes sun with energy from the grid or the generator, so what comes
    out holds the same part of sun as what lies in it. Its charge at the start counts as not from the sun.
    """
    # What of the sun is used at all: everything that leaves, less everything else that comes in.
    sun = flows["served"] + flows["exported"] + flows["charged"] + flows["dumped"] - flows["imported"] - flows["generated"] - flows["discharged"]
    straight = np.minimum(flows["served"], np.maximum(0, sun))
    battery = operation["battery"]
    # While the generator runs beside the grid no sun is left over, so what is exported then comes from the generator.
    sold = np.where(flows["generated"] > 0, 0.0, flows["exported"])
    if not battery:
        return straight, sold
    into, out_of = battery["charge_efficiency_percent"] / 100, battery["discharge_efficiency_percent"] / 100
    full = battery["capacity_kwh"] * fade * max(battery["lowest_percent"], battery["first_percent"]) / 100
    held, out = 0.0, straight.copy()
    for k in range(len(sun)):
        h, gone = float(hours[k]), flows["discharged"][k]
        if gone > 0 and full > 0:
            part = min(1.0, held / full)
            home = min(gone, flows["served"][k] - straight[k])  # the site comes first, the rest of the battery goes to the grid
            out[k] += part * home
            sold[k] -= min(sold[k], (1 - part) * (gone - home))
            held -= part * gone / out_of * h
        held += min(flows["charged"][k], max(0.0, sun[k] - straight[k])) * into * h
        full = state[k]
    return out, sold


def rescued(flows, sun):
    """kW that a battery before the inverters took from what these turned away. It never was at the meter, so the balance shows it: what goes
    somewhere, less everything that the meter saw coming."""
    out = flows["served"] + flows["exported"] + flows["charged"] + flows["dumped"] + flows["pump_direct"]
    seen = np.maximum(sun, 0) - flows["not_made"] - flows["no_voltage"] + flows["imported"] + flows["generated"] + flows["discharged"]
    more = out - seen
    return np.where(more > 1e-9, more, 0.0)


def evaluate(operation, plant_year, weather, profiles, complete, progress=lambda *_: None, year=1):
    """`plant_year(year)` -> (power at the meter, input power turned away by the inverters, what the inverters could give beside it), for a year of operation.

    Energy, bill and hours belong to `year`, the same as every other table of the study. The years of the money start at 1.
    """
    when, hours = calendar(weather), weather["hours"]
    demand = demand_of(operation, when, weather, profiles)
    on = outages_of(operation, when)
    fade_in = lambda y: (1 - operation["battery"]["yearly_fade_percent"] / 100) ** (y - 1) if operation["battery"] else 1.0  # noqa: E731
    sun, clipped, headroom = plant_year(year)
    flows, state = dispatch(operation, sun, clipped, demand, on, when, hours, fade_in(year), headroom=headroom)
    before, _ = dispatch(operation, np.zeros(len(sun)), np.zeros(len(sun)), demand, on, when, hours, battery=False)
    energy = {k: float(np.sum(flows[k] * hours)) for k in FLOWS}
    made = float(np.sum(np.maximum(sun, 0) * hours))
    whole = energy["served"] + energy["unmet"]  # with the pump and the own use of the plant
    vital = float(np.sum(demand * hours)) * operation["demand"]["critical_percent"] / 100  # of the site alone; a pump or the plant itself is no part of it
    lit, sold = (float(np.sum(x * hours)) for x in ways_of_the_sun(operation, flows, state, hours, fade_in(year)))
    caught = made + float(np.sum(rescued(flows, sun) * hours))  # all sun that the plant could use, also what went into the battery before the inverters
    used = caught - sold - energy["not_made"] - energy["no_voltage"]
    first = operation["battery"]["capacity_kwh"] * max(operation["battery"]["lowest_percent"], operation["battery"]["first_percent"]) / 100 * fade_in(year) if operation["battery"] else 0.0
    answer = {"energy": {"demand_kwh": float(np.sum(demand * hours)), "sun_kwh": made, **{f"{k}_kwh" if k != "fuel_l" else k: v for k, v in energy.items()}},
              "shares": {"own_use_percent": 100 * used / caught if caught else None, "covered_percent": 100 * lit / whole if whole else None,
                         "critical_covered_percent": 100 * (1 - energy["critical_unmet"] / vital) if vital else None},
              "water": _water(operation, flows, before, hours) if operation.get("pump") else None,
              "outage_hours": float(np.sum(hours[~on])), "dark_hours": float(np.sum(hours[flows["unmet"] > 1e-6])), "dark_hours_before": float(np.sum(hours[before["unmet"] > 1e-6])),
              "before": {f"{k}_kwh" if k != "fuel_l" else k: float(np.sum(before[k] * hours)) for k in ("imported", "generated", "unmet", "critical_unmet", "fuel_l")},
              "battery": {"cycles": energy["discharged"] / (operation["battery"]["discharge_efficiency_percent"] / 100) / operation["battery"]["capacity_kwh"], "first_kwh": first, "last_kwh": float(state[-1])} if operation["battery"] else None,
              "highest_import_kw": {"before": float(before["imported"].max()), "after": float(flows["imported"].max())}, "bill": None, "years": None, "money": None, "exceedance": None}
    if operation["tariff"]:
        a, z = bill(operation, before, when, hours), bill(operation, flows, when, hours)
        answer["bill"] = {"currency": operation["tariff"]["currency"], "before": a, "after": z, "saving": a["total"] - z["total"]}
    money = operation["money"]
    if money and complete:
        cash, years, sunny = [-money["capital"]], [], []
        known = {}
        marks = sorted({1, (1 + money["years"]) // 2, money["years"]})
        for y in marks:
            known[y] = plant_year(y)
        for y in range(1, money["years"] + 1):
            progress(y / money["years"], f"year {y}")
            low, high = max(m for m in marks if m <= y), min(m for m in marks if m >= y)
            w = (y - low) / (high - low) if high > low else 0.0
            now, off, beside = (known[low][i] * (1 - w) + known[high][i] * w for i in (0, 1, 2))
            own, _ = dispatch(operation, now, off, demand, on, when, hours, fade_in(y), headroom=beside)
            rise, cost_rise = ((1 + money[k] / 100) ** (y - 1) for k in ("tariff_growth_percent", "cost_growth_percent"))
            saving = (answer["bill"]["before"]["total"] - bill(operation, own, when, hours)["total"]) * rise
            cost = money["yearly_maintenance"] * cost_rise + sum(r["cost"] for r in money["replacements"] if r["year"] == y)
            cash.append(saving - cost)
            kwh = float(np.sum(np.maximum(now, 0) * hours))
            useful = kwh + float(np.sum((rescued(own, now) - own["not_made"] - own["no_voltage"]) * hours))
            sunny.append((useful, cost))
            years.append({"year": y, "sun_kwh": kwh, "useful_kwh": useful, "saving": saving, "cost": cost, "cash": saving - cost, "sum": sum(cash)})
        rate = 1 + money["discount_percent"] / 100
        worth = sum(c / rate ** k for k, c in enumerate(cash))
        useful = sum(e / rate ** (k + 1) for k, (e, _) in enumerate(sunny))
        spent = money["capital"] + sum(c / rate ** (k + 1) for k, (_, c) in enumerate(sunny))
        back = next((y["year"] - y["sum"] / y["cash"] for y in years if y["sum"] >= 0 and y["cash"] > 0), None)
        answer["years"] = years
        interest = _rate_of_return(cash)
        answer["money"] = {"currency": operation["tariff"]["currency"], "present_value": worth, "return_percent": interest * 100 if interest is not None else None, "payback_years": back, "cost_per_kwh": spent / useful if useful > 0 else None}
    columns = {"demand_kw": demand, "grid_on": on, **{f"{k}_kw" if k != "fuel_l" else "fuel_l_per_h": flows[k] for k in FLOWS}, "charge_kwh": state}
    if operation.get("pump"):
        columns |= {"pump_kw": flows["pump"], "water_m3_h": flows["moved"], "tank_m3": flows["level"]}
    else:
        del columns["pump_direct_kw"]
    return answer, columns


def _water(operation, flows, before, hours):
    tank, names = Tank(operation["pump"], []), {"moved_m3": "moved", "missing_m3": "missing", "overflow_m3": "overflow", "pump_kwh": "pump"}
    after, without = ({k: float(np.sum(f[v] * hours)) for k, v in names.items()} for f in (flows, before))
    return after | {"kwh_per_m3": after["pump_kwh"] / after["moved_m3"] if after["moved_m3"] else None, "first_m3": tank.first, "last_m3": float(flows["level"][-1]), "rated_kw": tank.pump.rated_power, "rated_m3_h": tank.pump.rated_flow, "before": without}


def exceedance(energy_kwh, parts):
    """Energy that is reached with a given probability, for independent normal parts. Not a statement about single years unless a part says so."""
    sigma = math.sqrt(sum(p["sigma_percent"] ** 2 for p in parts)) / 100
    return {"sigma_percent": sigma * 100, "levels": [{"probability_percent": p, "energy_kwh": energy_kwh * (1 + sigma * NormalDist().inv_cdf(1 - p / 100))} for p in (50, 75, 90, 95, 99)]}
