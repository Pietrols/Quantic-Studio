"""One study from its document to its result. Nothing here knows about files or the network."""
from importlib.metadata import version

import numpy as np
from qe_core.validation import diagnostic

from . import operation as operate
from .layout import LayoutError
from .pump import PumpError
from .results import drawing, series, summary
from .simulate import Plant, grid_limit, simulate
from .trace import working
from .weather import WeatherError, arrays, check
from .wiring import WiringError

ENGINE = "qe_pv.plant"
# What no part of this engine calculates. Every result says so.
LEFT_OUT = ("Spectrum of the light and snow", "Rows on uneven ground are built in level pieces; the ground itself throws no shadow", "Sun path and light come from the weather file; one file stands for all years",
            "Walls are upright and trees are solid blocks", "Cable lengths follow right angles on the plan")


def _notes(rows):
    out = []
    for row in rows:
        code, severity, text, *where = row
        ref = {"element_type": where[0], "element_id": where[1], "field": "result"} if where else None
        out.append({"code": code, "severity": severity, "message": text, "element_ref": ref})
    return out


def _about(site, weather):
    """The place and the weather of this run. A report of an old result reads them here, because the project can have changed since."""
    return {"site": site["name"], **{k: site[k] for k in ("latitude_deg", "longitude_deg", "altitude_m", "time_zone")}, **site["design_temperatures"], "weather_id": weather["id"], "weather": weather["name"], "weather_source": weather["source"]}


def _refuse(exc):
    if isinstance(exc, (LayoutError, WiringError)):
        kind = "zone" if isinstance(exc, WiringError) else "area"
        return [diagnostic("DESIGN_IMPOSSIBLE", str(exc), kind, exc.element, exc.field).to_dict()]
    return [diagnostic("WEATHER_REFUSED", str(exc), "weather", "weather", "ghi").to_dict()]


def nothing_to_study(plant):
    """The refusal for a drawing without any string, or with parts that do not go together, or None. For a study and for a series."""
    conditions = plant.design["conditions"]
    if conditions["delivery"]["transformer"] and any(i.get("output") == "dc" for i in plant.design["inverters"]):
        return [diagnostic("NOT_SUPPORTED", "A direct-current network has no transformer. Take it out of the conditions", "conditions", conditions["id"], "delivery.transformer").to_dict()]
    return None if plant.strings else [diagnostic("NOTHING_TO_STUDY", "The design has no string. Draw an area and give it a zone with an inverter", "design", "design", "zones").to_dict()]


def refuse_operation(exc, operation):
    """The refusal for an operation whose inputs cannot be used. For a study and for a series."""
    if isinstance(exc, PumpError):
        return [diagnostic("PUMP_CURVE", str(exc), "operation", operation["id"], "pump.curve").to_dict()]
    return [diagnostic("OPERATION_INPUT", str(exc), "operation", operation["id"], "demand").to_dict()]


def preview(design):
    """(drawing, notices) without any weather, for the plan while it is being drawn. Modules show even when no string fits."""
    problems = []
    try:
        plant = Plant(design, wire=False)
        plant.wire()
    except LayoutError as exc:
        return None, _refuse(exc)
    except WiringError as exc:
        problems = _refuse(exc)
    from .results import checks

    table, notes = checks(plant) if plant.strings else ([], [])
    return drawing(plant) | {"zones": table, "dc_kw": plant.rated_kw(), "module_count": len(plant.modules)}, problems + _notes(notes)


def run(design, weather_document, profiles=None, progress=lambda *_: None):
    """(result, notices), or (None, problems)."""
    site, conditions, operation = design["site"], design["conditions"], design["operation"]
    try:
        weather = arrays(weather_document, site)
        notes = check(weather, weather_document, site)
        plant = Plant(design)
        if nothing := nothing_to_study(plant):
            return None, nothing
        answer = simulate(plant, weather, lambda part, text: progress(0.85 * part, text))
    except (LayoutError, WiringError, WeatherError) as exc:
        return None, _refuse(exc)
    total = float(answer["hours"].sum())
    complete = 8759 <= total <= 8785
    if not complete:
        notes.append(("PART_OF_A_YEAR", "warning", f"The weather covers {total / 24:.1f} days. All sums are for this time only, and nothing is scaled up to a year"))
    result, more = summary(plant, answer, weather, complete)
    notes += more
    coldest = float(np.min(np.asarray(weather["air_c"])[answer["day"]])) if len(answer["day"]) else None
    if coldest is not None and coldest < site["design_temperatures"]["cold_cell_c"]:
        notes.append(("DESIGN_TEMPERATURE", "warning", f"The weather has {coldest:.1f} degC by day, colder than the {site['design_temperatures']['cold_cell_c']:g} degC used for the string length", "site", "site"))
    hottest = float(np.nanmax(answer["cell"]))
    if hottest > site["design_temperatures"]["hot_cell_c"]:
        notes.append(("DESIGN_TEMPERATURE", "warning", f"The cells reach {hottest:.0f} degC, hotter than the {site['design_temperatures']['hot_cell_c']:g} degC used for the string length", "site", "site"))
    if any(m["bifaciality_percent"] for m in design["modules"]):
        if conditions["rear"] is None:
            notes.append(("REAR_LIGHT", "info", "A module takes light from both sides, but the light on the back is switched off in the conditions"))
        else:
            notes.append(("REAR_LIGHT", "info", "The light on the back is that of long even rows. Walls and the ends of the rows do not change it"))
    extra, plan = {}, None
    if operation:
        try:
            plan, extra = operate.evaluate(operation, answer["year"], weather, profiles or {}, complete, lambda part, text: progress(0.85 + 0.13 * part, text), conditions["year"])
        except ValueError as exc:
            return None, refuse_operation(exc, operation)
        if operation["money"] and not complete:
            notes.append(("NO_LIFETIME", "warning", "Years and money need a whole year of weather", "operation", operation["id"]))
        if grid_limit(conditions["delivery"]) is not None:
            notes.append(("TWO_LIMITS", "info", "The conditions and the operation both limit the power into the grid. The limit in the conditions acts first, on the plant alone, also on power that the site could use itself", "operation", operation["id"]))
        if plan["energy"]["no_voltage_kwh"] > 0:
            notes.append(("NO_VOLTAGE", "info", f"{plan['energy']['no_voltage_kwh']:.0f} kWh of sun are lost in outages, because solar inverters stop without a voltage to follow", "operation", operation["id"]))
        water = plan["water"]
        if water and (water["missing_m3"] > 0 or water["overflow_m3"] > 0):
            short = water["missing_m3"] > 0
            notes.append(("WATER", "warning", f"{water['missing_m3' if short else 'overflow_m3']:.0f} m3 of water {'are missing for the users' if short else 'do not find room in the sump'}", "operation", operation["id"]))
        battery = operation["battery"]
        if battery and abs(plan["battery"]["last_kwh"] - plan["battery"]["first_kwh"]) > 0.001 * plan["energy"]["demand_kwh"]:
            notes.append(("BATTERY_START", "info", f"The battery starts with {plan['battery']['first_kwh']:.0f} kWh and ends with {plan['battery']['last_kwh']:.0f} kWh", "operation", operation["id"]))
        if operation["uncertainty"] and complete:
            plan["exceedance"] = operate.exceedance(result["totals"]["energy_kwh"], operation["uncertainty"])
    result = {"schema_version": "1.0.0", "status": "completed", "engine": ENGINE, "engine_version": version("qe-pv"), "about": _about(site, weather_document), **result, "operation": plan, "series": series(answer, weather, extra), "drawing": drawing(plant), "left_out": list(LEFT_OUT), "working": working(plant, answer, weather), "weather_rights": weather_document.get("rights", "unknown")}
    progress(1.0, "result")
    return result, _notes(notes)
