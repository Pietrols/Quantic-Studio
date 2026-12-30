"""What the plant does for its owner: demand, grid with outages, battery, generator, bills and years.

    each interval, with the grid
        sun feeds the demand -> surplus charges the battery -> the rest goes to the grid, up to its limit -> what is left is not made
        missing power comes from the battery if its rule allows it, then from the grid up to its limit, then from the generator
    without the grid
        solar inverters follow a voltage. Only a battery that forms one, or the generator, keeps them running
        sun -> battery down to its lowest charge -> generator, never below its lowest load

The same loop runs without sun and battery. The difference between both bills is what the plant saves.
"""
import math
from datetime import timedelta
from statistics import NormalDist

import numpy as np

FLOWS = ("served", "unmet", "critical_unmet", "imported", "exported", "not_made", "no_voltage", "charged", "discharged", "battery_loss", "generated", "fuel_l", "dumped")


def _between(hour, start, end):
    """Whether an hour of the day lies in [start, end); a range over midnight has its end before its start."""
    return start <= hour < end if start <= end else hour >= start or hour < end


def calendar(weather):
    """[(month 0 to 11, weekday 0 to 6, hour as a number)] at the middle of each interval, in local time."""
    out = []
    for t, h in zip(weather["start"], weather["hours"], strict=True):
        local = (t + timedelta(hours=float(h) / 2)).astimezone(weather["zone"])
        out.append((local.month - 1, local.weekday(), local.hour + local.minute / 60 + local.second / 3600))
    return out


def demand_of(operation, when, weather, profiles):
    """Demand in kW for each interval of the weather."""
    d = operation["demand"]
    if d["kind"] == "day":
        weekend = d["weekend_kw"] or d["weekday_kw"]
        return np.array([(weekend if day > 4 else d["weekday_kw"])[int(hour)] * d["month_factor"][month] for month, day, hour in when])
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
    return np.array([not any(day in o["days"] and month + 1 in o["months"] and _between(hour, o["from_h"], o["to_h"]) for o in grid["outages"]) for month, day, hour in when])


def dispatch(operation, sun, clipped, demand, on, when, hours, fade=1.0, battery=True, headroom=None):
    """{flow: kW for each interval} and the state of charge in kWh at the end of each interval.

    `headroom`: kW that the solar inverters could give beside the sun. A battery on their direct-current side has no other way out or in.
    """
    b = operation["battery"] if battery else None
    g, grid = operation["generator"], operation["grid"]
    critical = operation["demand"]["critical_percent"] / 100
    most_in = math.inf if grid is None or grid["import_limit_kw"] is None else grid["import_limit_kw"]
    most_out = math.inf if grid is None or grid["export_limit_kw"] is None else grid["export_limit_kw"]
    size = b["capacity_kwh"] * fade if b else 0.0
    low, keep = (size * b["lowest_percent"] / 100, size * b["reserve_percent"] / 100) if b else (0.0, 0.0)
    into, out_of = (b["charge_efficiency_percent"] / 100, b["discharge_efficiency_percent"] / 100) if b else (1.0, 1.0)
    state = max(low, size * b["first_percent"] / 100) if b else 0.0
    flows = {k: np.zeros(len(sun)) for k in FLOWS}
    charge_state = np.zeros(len(sun))
    for k in range(len(sun)):
        h, hour = float(hours[k]), int(when[k][2])
        s, need = float(sun[k]), float(demand[k])
        if s < 0:  # at night the plant itself is a small load
            need, s = need - s, 0.0
        whole = need
        charge = discharge = made = brought = sent = 0.0
        running = False
        room = min(b["charge_kw"], max(0.0, size - state) / into / h) if b else 0.0
        shared = b is not None and b["coupling"] == "dc" and headroom is not None
        way_out = min(b["discharge_kw"], float(headroom[k])) if shared else b["discharge_kw"] if b else 0.0
        way_in = float(headroom[k]) + s if shared else math.inf  # the inverters turned round: all of their rating
        if on[k]:
            used = min(s, need)
            spare, need = s - used, need - used
            charge = min(spare, room)
            spare -= charge
            if b and b["coupling"] == "dc":  # a battery before the inverter also takes what the inverter had to turn away
                extra = min(float(clipped[k]), room - charge)
                charge += extra
            sent = min(spare, most_out)
            flows["not_made"][k] = spare - sent
            if b and need > 0 and charge == 0:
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
            forms = b is not None and b["forms_island"] and state > low + 1e-9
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
    for k, (month, day, hour) in enumerate(when):
        for p in t["periods"]:
            if day in p["days"] and month + 1 in p["months"] and _between(hour, p["from_h"], p["to_h"]):
                rate[k] = p["import_rate"]
                break
    # Weather covers a year at most, see validate_solar_file. A typical year that starts at midnight in Greenwich ends in the first hours of the next January at the
    # site: these belong to the January that is there already, so a year has twelve bills and not thirteen.
    months = {}
    for (month, _, _), kw in zip(when, flows["imported"], strict=True):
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


def sun_to_demand(operation, flows, state, hours, fade=1.0):
    """kW of sun that reach the demand in each interval, straight or through the battery.

    The sun serves first, then what comes out of the battery. A battery mixes sun with energy from the grid or the generator, so what comes
    out holds the same part of sun as what lies in it. Its charge at the start counts as not from the sun.
    """
    # What of the sun is used at all: everything that leaves, less everything else that comes in.
    sun = flows["served"] + flows["exported"] + flows["charged"] + flows["dumped"] - flows["imported"] - flows["generated"] - flows["discharged"]
    straight = np.minimum(flows["served"], np.maximum(0, sun))
    battery = operation["battery"]
    if not battery:
        return straight
    into, out_of = battery["charge_efficiency_percent"] / 100, battery["discharge_efficiency_percent"] / 100
    full = battery["capacity_kwh"] * fade * max(battery["lowest_percent"], battery["first_percent"]) / 100
    held, out = 0.0, straight.copy()
    for k in range(len(sun)):
        h, gone = float(hours[k]), flows["discharged"][k]
        if gone > 0 and full > 0:
            part = min(1.0, held / full)
            out[k] += part * min(gone, flows["served"][k] - straight[k])
            held -= part * gone / out_of * h
        held += min(flows["charged"][k], max(0.0, sun[k] - straight[k])) * into * h
        full = state[k]
    return out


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
    energy = {k: float(np.sum(v * hours)) for k, v in flows.items()}
    made = float(np.sum(np.maximum(sun, 0) * hours))
    whole = float(np.sum(demand * hours))
    # While the generator runs beside the grid no sun is left over, so what is exported then comes from the generator.
    sold = float(np.sum(np.where(flows["generated"] > 0, 0, flows["exported"]) * hours))
    used = made - sold - energy["not_made"] - energy["no_voltage"]
    lit = float(np.sum(sun_to_demand(operation, flows, state, hours, fade_in(year)) * hours))
    first = operation["battery"]["capacity_kwh"] * max(operation["battery"]["lowest_percent"], operation["battery"]["first_percent"]) / 100 * fade_in(year) if operation["battery"] else 0.0
    answer = {"energy": {"demand_kwh": whole, "sun_kwh": made, **{f"{k}_kwh" if k != "fuel_l" else k: v for k, v in energy.items()}},
              "shares": {"own_use_percent": 100 * used / made if made else None, "covered_percent": 100 * lit / (energy["served"] + energy["unmet"]) if whole else None,
                         "critical_covered_percent": 100 * (1 - energy["critical_unmet"] / (whole * operation["demand"]["critical_percent"] / 100)) if whole and operation["demand"]["critical_percent"] else None},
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
            useful = kwh - float(np.sum((own["not_made"] + own["no_voltage"]) * hours))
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
    return answer, {"demand_kw": demand, "grid_on": on, **{f"{k}_kw" if k != "fuel_l" else "fuel_l_per_h": v for k, v in flows.items()}, "charge_kwh": state}


def exceedance(energy_kwh, parts):
    """Energy that is reached with a given probability, for independent normal parts. Not a statement about single years unless a part says so."""
    sigma = math.sqrt(sum(p["sigma_percent"] ** 2 for p in parts)) / 100
    return {"sigma_percent": sigma * 100, "levels": [{"probability_percent": p, "energy_kwh": energy_kwh * (1 + sigma * NormalDist().inv_cdf(1 - p / 100))} for p in (50, 75, 90, 95, 99)]}
