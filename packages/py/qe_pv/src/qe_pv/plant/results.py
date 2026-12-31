"""What a person reads: totals, months, losses, tables of areas, strings and inverters, a value for each module, a list of material."""
import math
from collections import Counter

import numpy as np

from qe_pv.adapters.pvlib import models

from .wiring import resistance, series_limits


def drawing(plant):
    """Everything the plan shows: modules as rectangles on the ground, strings as chains, inverters and combiners as points."""
    owner = {m: k for k, s in enumerate(plant.strings) for m in s.modules}
    rows = []
    for number, m in enumerate(plant.modules):
        t = plant.tables[m.table]
        a = t.corner[:2] + m.u * t.along[:2] + m.v * t.up[:2]
        rows.append([m.key, *(round(float(x), 3) for x in (*a, *(m.width * t.along[:2]), *(m.height * t.up[:2]))), owner.get(number, -1), round(m.centre[2], 2)])
    return {"module_columns": ["key", "x", "y", "along_x", "along_y", "up_x", "up_y", "string", "height_m"], "modules": rows, "removed_by_shade": plant.removed,
            "strings": [{"zone": plant.design["zones"][s.zone]["id"], "inverter": s.inverter, "input": s.input + 1, "combiner": s.combiner, "modules": s.modules, "cable_m": round(s.cable_m, 1)} for s in plant.strings],
            "inverters": [{"zone": plant.design["zones"][i.zone]["id"], "inverter_id": i.kind, "at": [round(float(c), 2) for c in i.place[:2]], "strings": i.strings, "cable_m": round(i.cable_m, 1)} for i in plant.inverters],
            "combiners": [{"at": [round(c, 2) for c in b.place], "inverter": b.inverter, "strings": b.strings, "cable_m": round(b.cable_m, 1)} for b in plant.combiners], "idle": plant.idle}


def _type(plant, module):
    return plant.types[plant.segments[plant.modules[module].segment]["module_id"]]


def checks(plant):
    """(table of each zone, notices): voltages at the design temperatures and currents against the limits of the inverter."""
    design, kinds, table, notes = plant.design, {i["id"]: i for i in plant.design["inverters"]}, [], []
    limits = design["site"]["design_temperatures"]
    for z, zone in enumerate(design["zones"]):
        inverter = kinds[zone["inverter_id"]]
        own = [s for s in plant.strings if s.zone == z]
        module, (open_cold, best_hot, best_cold) = _type(plant, own[0].modules[0]), plant.volts[z]
        size = len(own[0].modules)
        fewest, most, reasons = series_limits(module, inverter, open_cold, best_hot, best_cold)
        beside = Counter((s.inverter, s.input) for s in own)
        strings = max(beside.values())
        count = len({s.inverter for s in own})
        dc = sum(len(s.modules) for s in own) * module["p_mpp_w"] / 1000
        hot_gain = 1 + module["alpha_isc_percent_per_k"] / 100 * (limits["hot_cell_c"] - 25)
        row = {"zone": zone["id"], "modules_in_series": size, "shortest": fewest, "longest": most, "strings": len(own), "strings_per_input": strings, "inverters": count, "dc_kw": dc, "ac_kw": count * inverter["p_ac_kw"], "dc_ac_ratio": dc / (count * inverter["p_ac_kw"]),
               "open_cold_v": open_cold * size, "voltage_limit_v": min(inverter["v_dc_max_v"], module["v_system_max_v"]), "best_hot_v": best_hot * size, "best_cold_v": best_cold * size, "tracking_from_v": inverter["v_mpp_min_v"], "tracking_to_v": inverter["v_mpp_max_v"],
               "working_current_a": strings * module["i_mpp_a"] * hot_gain, "current_limit_a": inverter.get("i_dc_max_a"), "short_circuit_a": strings * module["i_sc_a"] * hot_gain, "short_circuit_limit_a": inverter.get("i_sc_max_a")}
        table.append(row)

        def say(code, severity, text, name=zone["id"]):
            notes.append((code, severity, text, "zone", name))

        if row["open_cold_v"] > row["voltage_limit_v"]:
            say("STRING_TOO_LONG", "error", f"{size} modules reach {row['open_cold_v']:.0f} V at {limits['cold_cell_c']:g} degC. The limit is {row['voltage_limit_v']:.0f} V, so this can destroy the inverter. At most {most} modules")
        if row["best_hot_v"] < inverter["v_mpp_min_v"]:
            say("STRING_TOO_SHORT", "warning", f"{size} modules work at {row['best_hot_v']:.0f} V when the cells have {limits['hot_cell_c']:g} degC. The tracking range starts at {inverter['v_mpp_min_v']:.0f} V. At least {fewest} modules")
        if row["best_cold_v"] > inverter["v_mpp_max_v"]:
            say("ABOVE_TRACKING", "warning", f"In the cold the strings work at {row['best_cold_v']:.0f} V, above the tracking range that ends at {inverter['v_mpp_max_v']:.0f} V. At most {reasons['cold working voltage']} modules")
        if row["current_limit_a"] and row["working_current_a"] > row["current_limit_a"]:
            say("INPUT_CURRENT", "warning", f"{strings} strings on one input give {row['working_current_a']:.1f} A and the input takes {row['current_limit_a']:.1f} A. The rest is lost")
        if row["short_circuit_limit_a"] and row["short_circuit_a"] > row["short_circuit_limit_a"]:
            say("SHORT_CIRCUIT_CURRENT", "error", f"{strings} strings on one input give {row['short_circuit_a']:.1f} A in a short circuit. The input is made for {row['short_circuit_limit_a']:.1f} A")
        if zone.get("optimizer"):
            say("OPTIMIZERS", "info", "Every module works at its own best point. Whether the optimisers can hold the voltage and the power of these strings must be checked with the tool of their maker")
        if strings > 2:
            say("STRING_FUSES", "info", f"{strings} strings share one input. Check fuses or diodes against the reverse current that the module allows")
    owned = {s for z in design["zones"] for s in z["segment_ids"]}
    for s in design["segments"]:
        if s["id"] not in owned:
            notes.append(("AREA_WITHOUT_ZONE", "warning", "This area belongs to no electrical zone. Its modules make no energy", "area", s["id"]))
    if plant.idle:
        notes.append(("MODULES_LEFT", "info", f"{len(plant.idle)} modules are left over and make no energy: they do not fill a string", "design", "design"))
    for name, miss in plant.misfit.items():
        if miss is not None:
            if miss > 0.5:
                notes.append(("MODULE_FIT", "warning", f"No diode curve meets all numbers of this data sheet. The rated power is missed by {miss:.1f} percent", "module", name))
            if not plant.types[name].get("weak_light_efficiency_percent"):
                notes.append(("WEAK_LIGHT", "info", "The efficiency in weak light is estimated from the data at full light. Enter the value at 200 W/m2 if the data sheet has it", "module", name))
    for name, module in plant.types.items():
        given, reached = module.get("weak_light_efficiency_percent"), None
        if given:
            reached = models.weak_light(plant.diodes[name])
        # Half a point, the same as for the rated power above: decided by the product owner on 2026-12-31, no standard gives a limit for a fit.
        if given and abs(reached - given) > 0.5:
            notes.append(("WEAK_LIGHT_FIT", "warning", f"The data ask for {given:g} percent of the full efficiency at 200 W/m2 and the diode curve gives {reached:.1f} percent. The study uses the curve", "module", name))
        if module.get("diode"):
            model = module["diode"]
            power, hot = (float(models.best_point(model, 1000.0, t)[0]) for t in (25.0, 65.0))
            volts, slope = float(models.open_circuit(model, 1000.0, 25.0)), 100 * (hot / power - 1) / 40
            if abs(power / module["p_mpp_w"] - 1) > 0.03 or abs(volts / module["v_oc_v"] - 1) > 0.03 or abs(slope - module["gamma_pmpp_percent_per_k"]) > 0.1:
                notes.append(("MODULE_CURVE", "warning", f"The stored curve of this module gives {power:.0f} W, {volts:.1f} V open and {slope:.2f} %/K. Its data say {module['p_mpp_w']:.0f} W, {module['v_oc_v']:.1f} V and {module['gamma_pmpp_percent_per_k']:.2f} %/K. The study uses the curve", "module", name))
    return table, notes


def material(plant):
    """What to buy, counted and measured on the drawing."""
    design, rows = plant.design, []
    kinds = {i["id"]: i["name"] for i in design["inverters"]}
    for name, n in Counter(_type(plant, m)["name"] for m in plant.wired).items():
        rows.append({"item": "Module", "detail": name, "quantity": n, "unit": "pieces"})
    for kind, n in Counter(i.kind for i in plant.inverters).items():
        rows.append({"item": "Inverter", "detail": kinds[kind], "quantity": n, "unit": "pieces"})
    many = sum(len(s.modules) for s in plant.strings if design["zones"][s.zone].get("optimizer"))
    if many:
        rows.append({"item": "Optimiser", "detail": "one for each module", "quantity": many, "unit": "pieces"})
    boxes = Counter(len(b.strings) for b in plant.combiners)
    rows += [{"item": "Combiner box", "detail": f"{size} strings", "quantity": n, "unit": "pieces"} for size, n in sorted(boxes.items())]
    cables = Counter()
    for s in plant.strings:
        c = design["zones"][s.zone]["string_cable"]
        # Between two modules the leads of the modules themselves are used when they lie side by side.
        cables["String cable", c["material"], c["mm2"], "1 core"] += s.cable_m
    for b in plant.combiners:
        c = design["zones"][b.zone]["main_cable"]
        cables["Main direct-current cable", c["material"], c["mm2"], "1 core"] += b.cable_m
    for i in plant.inverters:
        c = design["zones"][i.zone]["ac_cable"]
        cores = 2 if next(k for k in design["inverters"] if k["id"] == i.kind).get("output") == "dc" else 3
        cables["Alternating-current cable" if cores == 3 else "Direct-current cable to the network", c["material"], c["mm2"], "each of 3 phases" if cores == 3 else "each of 2 conductors"] += cores * i.cable_m
    rows += [{"item": item, "detail": f"{metal}, {size:g} mm2, {cores}", "quantity": round(metres), "unit": "m"} for (item, metal, size, cores), metres in cables.items() if metres > 0.5]
    if design["conditions"]["delivery"]["transformer"]:
        rows.append({"item": "Transformer", "detail": f"{design['conditions']['delivery']['transformer']['rated_kva']:g} kVA", "quantity": 1, "unit": "pieces"})
    return rows


def _best_plane(run, plant, weights):
    """Largest yearly light that any fixed plane could catch here, with its tilt and azimuth. Found on a grid that gets finer."""
    view, light = run["sun"], run["light"]
    albedo = run["albedo"]
    model = plant.design["conditions"]["sky_model"]

    def year(tilt, azimuth):
        p = models.plane_light(float(tilt), float(azimuth) % 360, view, light, albedo, model)
        return float(np.sum((p["direct"] + p["ring"] + p["sky"] + p["ground"]) * weights))

    # Every direction and every tilt first: far from the equator, or in weather of one season, steep planes win.
    best, tilt, azimuth = max((year(t, a), t, a) for t in range(0, 91, 10) for a in range(0, 360, 30))
    for step_t, step_a in ((3, 10), (1, 3)):
        centre = tilt, azimuth
        for t, a in ((centre[0] + i * step_t, centre[1] + j * step_a) for i in range(-3, 4) for j in range(-3, 4)):
            if 0 <= t <= 90 and (found := year(t, a)) > best:
                best, tilt, azimuth = found, t, a
    return best, tilt, azimuth % 360


def by_module(plant, run, weights):
    """For each module, over the whole time: light without shadows, part that the shadows leave, light in W/m2 terms."""
    kinds = plant.kinds
    open_, seen = np.zeros(len(kinds)), np.zeros(len(kinds))
    for f, face in enumerate(run["faces"]):
        if not face:
            continue
        mine = [c for c in range(len(kinds)) if plant.face_of[kinds.example[c]] == f]
        plane = face["parts"]
        whole = float(np.sum((plane["beam"] + plane["sky"] + plane["ground"]) * weights))
        sky, ground = run["seen_sky"], run["seen_ground"]
        for c in mine:
            open_[c] = whole
            seen[c] = float(np.sum((plane["clear"] * (1 - run["dark"][c]) + plane["sky"] * run["far"][c] * sky[c] + plane["ground"] * ground[c]) * weights))
    return open_[kinds.of], np.divide(seen, open_, out=np.zeros(len(kinds)), where=open_ > 0)[kinds.of]


def summary(plant, run, weather, complete):
    """All tables of a study: plain numbers and texts, ready for the result file."""
    hours, month = run["hours"], run["month"]
    rated, area = plant.rated_kw(), run["area"]
    weights = hours[run["day"]] / 1000
    ghi = np.asarray(weather["ghi"], dtype=float)
    energy = float(np.sum(run["grid"] * hours))
    plane = float(np.sum(run["plane"] * hours)) / 1000
    ac = sum(next(i for i in plant.design["inverters"] if i["id"] == x.kind)["p_ac_kw"] for x in plant.inverters)
    share = lambda e, light: e / (rated * light) if light > 0 else None  # noqa: E731
    totals = {"energy_kwh": energy, "yield_kwh_per_kw": energy / rated, "performance_ratio": share(energy, plane), "ghi_kwh_m2": float(np.sum(ghi * hours)) / 1000, "plane_kwh_m2": plane, "highest_kw": float(run["grid"].max()),
              "capacity_factor_percent": 100 * energy / (ac * float(hours.sum())), "hours": float(hours.sum()), "complete_year": complete}
    months = []
    for m in range(12):
        own = month == m
        if not own.any():
            continue
        light = float(np.sum(run["plane"][own] * hours[own])) / 1000
        e = float(np.sum(run["grid"][own] * hours[own]))
        months.append({"month": m + 1, "ghi_kwh_m2": float(np.sum(ghi[own] * hours[own])) / 1000, "plane_kwh_m2": light, "air_c": float(np.mean(np.asarray(weather["air_c"])[own])), "dc_kwh": float(np.sum(run["dc"][own] * hours[own])), "energy_kwh": e, "performance_ratio": share(e, light)})
    losses = []
    for name, label, group, lost, before in run["ledger"].lines:
        scale = hours / 1000 if group == "light" else hours
        a, b = float(np.sum(before * scale)), float(np.sum(lost * scale))
        losses.append({"id": name, "label": label, "group": group, "before": a, "lost": b, "percent": 100 * b / a if a else 0.0})
    open_, left = by_module(plant, run, weights)
    best, tilt, azimuth = _best_plane(run, plant, weights)
    owner = {m: k for k, s in enumerate(plant.strings) for m in s.modules}
    look = open_ / best if best > 0 else np.zeros(len(open_))
    areas = []
    for number, s in enumerate(plant.segments):
        own = [m for m in range(len(plant.modules)) if plant.modules[m].segment == number]
        if own:
            kind = plant.types[s["module_id"]]
            wired = sum(1 for m in own if m in owner)
            areas.append({"area": s["id"], "modules": len(own), "wired": wired, "dc_kw": wired * kind["p_mpp_w"] / 1000, "rows": len({plant.modules[m].row for m in own}), "light_kwh_m2": float(np.mean(open_[own])), "shade_percent": 100 * (1 - float(np.mean(left[own]))),
                          "orientation_percent": 100 * float(np.mean(look[own])), "pitch_m": _pitch_of(plant, number)})
    sizes = {i["id"]: i for i in plant.design["inverters"]}
    inverters = []
    for number, (x, (out, used, off)) in enumerate(zip(plant.inverters, run["per_inverter"], strict=True)):
        dc = sum(len(plant.strings[k].modules) * _type(plant, plant.strings[k].modules[0])["p_mpp_w"] for k in x.strings) / 1000
        inverters.append({"number": number + 1, "zone": plant.design["zones"][x.zone]["id"], "inverter_id": x.kind, "strings": len(x.strings), "dc_kw": dc, "dc_ac_ratio": dc / sizes[x.kind]["p_ac_kw"], "energy_kwh": float(np.sum(out * hours)), "lost_at_limit_kwh": float(np.sum(off * hours)),
                          "hours_at_limit": float(np.sum(hours[off > 1e-9])), "efficiency_percent": 100 * float(np.sum(out * hours)) / float(np.sum(used * hours)) if used.any() else None, "ac_cable_m": x.cable_m,
                          "ac_drop_percent": _output_drop(sizes[x.kind], plant.design["zones"][x.zone]["ac_cable"], x.cable_m)})
    strings = []
    for number, s in enumerate(plant.strings):
        kind = _type(plant, s.modules[0])
        volts = len(s.modules) * kind["v_mpp_v"]
        drop = kind["i_mpp_a"] * resistance(plant.design["zones"][s.zone]["string_cable"], s.cable_m)
        strings.append({"number": number + 1, "inverter": s.inverter + 1, "input": s.input + 1, "modules": len(s.modules), "cable_m": s.cable_m, "drop_percent": 100 * drop / volts, "shade_percent": 100 * (1 - float(np.mean(left[s.modules])))})
    table, notes = checks(plant)
    worst = max(strings, key=lambda s: s["drop_percent"])
    if worst["drop_percent"] > 1.5:
        notes.append(("STRING_CABLE", "warning", f"The cable of string {worst['number']} loses {worst['drop_percent']:.1f} percent of the voltage at full power. Take a thicker cable or move the inverter", "string", str(worst["number"])))
    return {"totals": totals, "plant": {"modules": len(plant.wired), "modules_left": len(plant.idle), "strings": len(plant.strings), "inverters": len(plant.inverters), "dc_kw": rated, "ac_kw": ac, "dc_ac_ratio": rated / ac, "module_area_m2": float(area)},
            "months": months, "losses": losses, "areas": areas, "zones": table, "inverters": inverters, "strings": strings, "best_plane": {"tilt_deg": float(tilt), "azimuth_deg": float(azimuth), "light_kwh_m2": best}, "material": material(plant),
            "modules": {"light_left_percent": [round(100 * float(x), 2) for x in left], "orientation_percent": [round(100 * float(x), 2) for x in look], "string": [owner.get(m, -1) for m in range(len(plant.modules))]}}, notes


def _output_drop(kind, cable, metres):
    """Voltage drop to the meter at rated power in percent: sqrt(3) I R between two phases, 2 I R in a direct-current network."""
    from .simulate import output_current

    amps, cores = output_current(kind, kind["p_ac_kw"])
    return 100 * (3 ** 0.5 if cores == 3 else 2) * amps * resistance(cable, metres) / kind["v_ac_v"]


def _pitch_of(plant, number):
    from .simulate import _pitch

    levels = {t.row for t in plant.tables if t.segment == number}
    return float(_pitch(plant, number)) if len(levels) > 1 else None


def series(run, weather, extra):
    """Values of each interval, rounded, in columns."""
    first = weather["start"][0]
    columns = {"ghi": weather["ghi"], "air_c": weather["air_c"], "plane": run["plane"], "cell_c": run["cell"], "dc_kw": run["dc"], "inverter_kw": run["made"], "meter_kw": run["grid"], **extra}
    clean = lambda v: [None if not math.isfinite(x) else round(float(x), 3) for x in np.asarray(v, dtype=float)]  # noqa: E731
    return {"start_utc": first.isoformat().replace("+00:00", "Z"), "step_minutes": round(float(run["hours"][0]) * 60), "columns": {k: clean(v) for k, v in columns.items()}}


__all__ = ["checks", "drawing", "material", "series", "summary"]
