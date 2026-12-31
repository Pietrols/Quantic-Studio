"""Report of a solar study as Markdown. Every number comes from the result; nothing is calculated here except shares and sums."""

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
RACKING = {"fixed": "fixed", "flush": "in the roof", "east_west": "east-west", "tracker": "tracker"}

RIGHTS = {"may_share": "may be passed on", "own_use": "for own use only, so tables of hours leave it out", "unknown": "nobody has stated whether it may be passed on"}


def _n(value, digits=0, empty="-"):
    # Adding zero turns the minus zero of a rounded small number into zero.
    return empty if value is None else f"{round(value, digits) + 0.0:,.{digits}f}"


def _table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return out + ["| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |" for r in rows] + [""]


def render_solar(result, project, study, envelope, freshness):
    t, p, about = result["totals"], result["plant"], result["about"]
    design = next((d for d in project["designs"] if d["id"] == study["design_id"]), None)
    conditions = next((c for c in project["conditions"] if c["id"] == study["conditions_id"]), None)
    lines = [f"# Solar study: {study['name']}", "", f"Site: {about['site']}, latitude {about['latitude_deg']:.4f}, longitude {about['longitude_deg']:.4f}, {about['altitude_m']:.0f} m above the sea", ""]
    if not t["complete_year"]:
        lines += [f"> The weather covers {t['hours'] / 24:.1f} days. All sums are for this time and not for a year.", ""]
    if freshness == "stale":
        lines += ["> The inputs changed after this run. This is a historical result.", ""]
    lines += ["## Result", ""]
    lines += _table(("Quantity", "Value", "Unit"), [
        ("Energy at the meter", _n(t["energy_kwh"]), "kWh"), ("Yield", _n(t["yield_kwh_per_kw"]), "kWh per kWp"), ("Performance ratio", _n(None if t["performance_ratio"] is None else 100 * t["performance_ratio"], 1), "%"), ("Highest power at the meter", _n(t["highest_kw"], 1), "kW"),
        ("Modules", _n(p["modules"]), "pieces"), ("Power of the modules", _n(p["dc_kw"], 1), "kWp"), ("Power of the inverters", _n(p["ac_kw"], 1), "kW"), ("Modules to inverters", _n(p["dc_ac_ratio"], 2), "kWp per kW"),
        ("Light on level ground", _n(t["ghi_kwh_m2"]), "kWh/m2"), ("Light on the modules", _n(t["plane_kwh_m2"]), "kWh/m2")])
    lines += ["## Months", ""]
    lines += _table(("Month", "Level ground kWh/m2", "Modules kWh/m2", "Air degC", "Energy kWh", "Performance ratio %"), [(MONTHS[m["month"] - 1], _n(m["ghi_kwh_m2"], 1), _n(m["plane_kwh_m2"], 1), _n(m["air_c"], 1), _n(m["energy_kwh"]), _n(None if m["performance_ratio"] is None else 100 * m["performance_ratio"], 1)) for m in result["months"]])
    lines += ["## Where the energy goes", "", "Each loss is a part of what arrives at its line. A negative loss is a gain.", ""]
    unit = {"light": "kWh/m2", "dc": "kWh", "ac": "kWh"}
    lines += _table(("Step", "Arrives", "Lost", "Unit", "Lost %"), [(x["label"], _n(x["before"], 1 if x["group"] == "light" else 0), _n(x["lost"], 1 if x["group"] == "light" else 0), unit[x["group"]], _n(x["percent"], 2)) for x in result["losses"]])
    lines += ["## Areas", ""]
    areas = {s["id"]: s for s in design["segments"]} if design and freshness == "current" else {}
    best = result["best_plane"]
    lines += [f"The best fixed plane here has a tilt of {best['tilt_deg']:.0f} degrees and looks to {best['azimuth_deg']:.0f} degrees from north. It catches {best['light_kwh_m2']:.0f} kWh/m2.", ""]
    lines += _table(("Area", "Racking", "Tilt", "Azimuth", "Modules", "kWp", "Rows", "Row distance m", "Light against the best plane %", "Lost to shadows %"), [
        (a["area"], RACKING[s["racking"]] if (s := areas.get(a["area"])) else "-", _n(s["tilt_deg"], 1) if s and s["racking"] != "tracker" else "-", _n(s["azimuth_deg"], 1) if s else "-", _n(a["modules"]), _n(a["dc_kw"], 1), a["rows"], _n(a["pitch_m"], 2), _n(a["orientation_percent"], 1), _n(a["shade_percent"], 2)) for a in result["areas"]])
    lines += ["## Strings against the limits", "", f"Coldest cell {about['cold_cell_c']:g} degC, hottest cell {about['hot_cell_c']:g} degC.", ""]
    lines += _table(("Zone", "In series", "Allowed", "Open circuit, cold V", "Limit V", "Working, hot V", "Working, cold V", "Tracking range V", "Current of one input A", "Limit A"), [
        (z["zone"], z["modules_in_series"], f"{z['shortest']} to {z['longest']}", _n(z["open_cold_v"]), _n(z["voltage_limit_v"]), _n(z["best_hot_v"]), _n(z["best_cold_v"]), f"{z['tracking_from_v']:.0f} to {z['tracking_to_v']:.0f}", _n(z["working_current_a"], 1), _n(z["current_limit_a"], 1)) for z in result["zones"]])
    lines += ["## Inverters", ""]
    rows = result["inverters"]
    lines += _table(("No.", "Zone", "Strings", "kWp", "Modules to inverter", "Energy kWh", "Lost at the limit kWh", "Hours at the limit", "Efficiency %"), [(x["number"], x["zone"], x["strings"], _n(x["dc_kw"], 1), _n(x["dc_ac_ratio"], 2), _n(x["energy_kwh"]), _n(x["lost_at_limit_kwh"]), _n(x["hours_at_limit"]), _n(x["efficiency_percent"], 2)) for x in rows[:60]])
    if len(rows) > 60:
        lines += [f"{len(rows) - 60} more inverters are in the result file.", ""]
    if result["operation"]:
        lines += _operation(result["operation"])
    lines += ["## Material", "", "Counted and measured on the drawing, without waste and without the mounting structure.", ""]
    lines += _table(("Item", "Detail", "Quantity", "Unit"), [(m["item"], m["detail"], _n(m["quantity"]), m["unit"]) for m in result["material"]])
    if conditions and freshness == "current":
        lines += ["## Conditions", ""] + _conditions(conditions)
    if design and design.get("ground") and freshness == "current":
        heights = [p[2] for p in design["ground"]]
        lines += [f"The ground is given by {len(heights)} points between {min(heights):.1f} m and {max(heights):.1f} m.", ""]
    notes = envelope["diagnostics"]
    lines += ["## Notices", ""] + ([f"- **{d['severity']}** {d['message']}" for d in notes] or ["None."]) + [""]
    lines += ["## What this study leaves out", ""] + [f"- {x}" for x in result["left_out"]] + [""]
    lines += ["## How it was calculated", "", "The interval with the highest power at the meter, for the string with the most light.", ""]
    for x in result["working"]:
        numbers = ", ".join(f"{n} = {v['value']:.6g} {v['unit']}" for n, v in x["substitutions"].items())
        lines += [f"- {x['equation']}: {numbers}; result {x['result']['value']:.6g} {x['result']['unit']}. {x['source']['citation']}, {x['source']['locator']}."]
    lines += ["", "## Origin", "", f"- Engine: {result['engine']} {result['engine_version']}", f"- Input hash: {envelope['input_hash']}", f"- Run: {envelope['run_id']}", f"- Weather: {about['weather']} ({about['weather_id']}), {about['weather_source']}. {RIGHTS[result.get('weather_rights', 'unknown')].capitalize()}", f"- Result state at export: {freshness}"]
    return "\n".join(lines) + "\n"


def _conditions(c):
    glass = {"none": "no reflection", "ashrae": "ASHRAE formula", "fresnel": "Fresnel, plain glass", "fresnel_coated": "Fresnel, coated glass"}[c["glass"]["model"]]
    sky = {"perez": "Perez", "hay_davies": "Hay and Davies", "even": "even sky"}[c["sky_model"]]
    return _table(("Setting", "Value"), [("Sky", sky), ("Glass", glass), ("Dust, each month %", ", ".join(f"{x:g}" for x in c["soiling_percent"])), ("Heat loss W/m2K", f"{c['heat']['u_constant']:g} + {c['heat']['u_wind']:g} x wind"), ("Module quality loss %", f"{c['module_quality_loss_percent']:g}"),
                                         ("Loss in the first hours of light %", f"{c['first_light_loss_percent']:g}"), ("Loss each year %, year of operation", f"{c['yearly_loss_percent']:g}, {c['year']}"),
                                         ("Differences between modules", f"light {c['spread']['light_spread_percent']:g} %, temperature {c['spread']['temperature_spread_k']:g} K, tolerance {c['spread']['tolerance_percent'][0]:g} to {c['spread']['tolerance_percent'][1]:g} %"),
                                         ("Plant not available %", f"{c['delivery']['unavailable_percent']:g}"), ("Limit of the grid kW", "none" if c["delivery"]["grid_limit_kw"] is None else f"{c['delivery']['grid_limit_kw']:g}"),
                                         *([("Limit of the grid kVA", f"{c['delivery']['grid_limit_kva']:g}")] if c["delivery"].get("grid_limit_kva") is not None else []), *([("Power factor of the inverters", f"{c['delivery']['power_factor']:g}, {'take' if c['delivery'].get('reactive') == 'take' else 'give'} reactive power")] if c["delivery"].get("power_factor", 1) < 1 else []),
                                         *([("Heat that the modules store kJ/m2K", f"{c['heat']['capacity_kj_per_m2k']:g}")] if c["heat"].get("capacity_kj_per_m2k") else []), *([("Modules age apart, one standard deviation each year %", f"{c['yearly_spread_percent']:g}")] if c.get("yearly_spread_percent") else [])])


def _operation(o):
    e, s = o["energy"], o["shares"]
    lines = ["## Operation", ""]
    lines += _table(("Quantity", "Value", "Unit"), [
        ("Demand", _n(e["demand_kwh"]), "kWh"), ("Sun at the meter", _n(e["sun_kwh"]), "kWh"), ("Used on site", _n(s["own_use_percent"], 1), "% of the sun"), ("Demand covered by the sun", _n(s["covered_percent"], 1), "%"), ("From the grid", _n(e["imported_kwh"]), "kWh"), ("From the grid without the plant", _n(o["before"]["imported_kwh"]), "kWh"),
        ("Into the grid", _n(e["exported_kwh"]), "kWh"), ("Sun that is not made", _n(e["not_made_kwh"] + e["no_voltage_kwh"]), "kWh"), ("Generator", _n(e["generated_kwh"]), "kWh"), ("Fuel, before and after", f"{_n(o['before']['fuel_l'])}, {_n(e['fuel_l'])}", "litres"),
        ("Hours without supply from the grid", _n(o["outage_hours"]), "h"), ("Hours with missing power, before and after", f"{_n(o['dark_hours_before'])}, {_n(o['dark_hours'])}", "h"), ("Critical demand covered", _n(s["critical_covered_percent"], 2), "%"),
        ("Highest import, before and after", f"{_n(o['highest_import_kw']['before'], 1)}, {_n(o['highest_import_kw']['after'], 1)}", "kW"), ("Full cycles of the battery", _n(o["battery"]["cycles"], 0) if o["battery"] else "-", "")])
    if o.get("water"):
        w, b = o["water"], o["water"]["before"]
        lines += ["### Water", ""] + _table(("Quantity", "Without the plant", "With the plant", "Unit"), [("Pumped", _n(b["moved_m3"]), _n(w["moved_m3"]), "m3"), ("Missing for the users", _n(b["missing_m3"]), _n(w["missing_m3"]), "m3"), ("Overflow of the sump", _n(b["overflow_m3"]), _n(w["overflow_m3"]), "m3"), ("Energy of the pump", _n(b["pump_kwh"]), _n(w["pump_kwh"]), "kWh")])
        lines += [f"At full speed the pump moves {_n(w['rated_m3_h'], 1)} m3/h with {_n(w['rated_kw'], 1)} kW. On average it needs {_n(w['kwh_per_m3'], 3)} kWh for each m3.", ""]
    if o["bill"]:
        b = o["bill"]
        names = {"energy": "Energy", "demand": "Highest import of each month", "fixed": "Fixed", "export": "Paid for export", "fuel": "Fuel", "total": "Total"}
        lines += ["### Bill", ""] + _table(("Part", f"Without the plant, {b['currency']}", f"With the plant, {b['currency']}"), [(names[k], _n(b["before"][k]), _n(b["after"][k])) for k in names]) + [f"Saving: {_n(b['saving'])} {b['currency']}.", ""]
    if o["money"]:
        m = o["money"]
        lines += ["### Money over the years", "", "From the prices that the user gave. This is no advice to invest.", ""]
        lines += _table(("Quantity", "Value", "Unit"), [("Present value", _n(m["present_value"]), m["currency"]), ("Internal rate of return", _n(m["return_percent"], 1), "%"), ("Paid back after", _n(m["payback_years"], 1), "years"), ("Cost of the solar energy", _n(m["cost_per_kwh"], 4), f"{m['currency']} per kWh")])
        lines += _table(("Year", "Sun kWh", "Saving", "Cost", "Result", "Sum"), [(y["year"], _n(y["sun_kwh"]), _n(y["saving"]), _n(y["cost"]), _n(y["cash"]), _n(y["sum"])) for y in o["years"]])
    if o["exceedance"]:
        x = o["exceedance"]
        lines += ["### Energy that is reached with a given probability", "", f"Independent normal parts, together {x['sigma_percent']:.1f} percent for one standard deviation. The parts are inputs of the user.", ""]
        lines += _table(("Probability %", "Energy kWh"), [(y["probability_percent"], _n(y["energy_kwh"])) for y in x["levels"]])
    return lines
