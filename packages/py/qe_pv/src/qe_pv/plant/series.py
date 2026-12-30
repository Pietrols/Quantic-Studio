"""One study many times with one value changed: which tilt, which row distance, how many modules for each inverter?

Every step is the whole calculation, from the layout to the meter, because each of these values changes the drawing. A value that
cannot be built, or breaks an electrical limit, becomes a row with its reason, and the others go on.
"""
import copy
from importlib.metadata import version

from . import operation as operate
from .layout import LayoutError
from .results import summary
from .simulate import Plant, simulate
from .study import ENGINE
from .trace import working
from .weather import WeatherError, arrays, check
from .wiring import WiringError

MOST = 15
# What can change: (label, unit, whether it concerns a segment of this racking)
PARAMETERS = {"tilt_deg": ("Tilt", "deg", ("fixed", "east_west")), "azimuth_deg": ("Direction", "deg", ("fixed", "east_west")), "pitch_m": ("Row distance", "m", ("fixed", "east_west", "tracker")), "dc_ac_ratio": ("Modules to inverters", "kWp per kW", None)}


# Lowest and highest value: those of the field in contracts/pv/solar.schema.json. A direction may pass north on either side.
LIMITS = {"tilt_deg": (0, 90), "azimuth_deg": (-360, 360), "pitch_m": (0.1, 200), "dc_ac_ratio": (0.2, 4)}


def refuse_values(parameter, values):
    """Why these values cannot be tried, or None. Such a value is a slip of the pen, so nothing is calculated."""
    label, unit, _ = PARAMETERS[parameter]
    low, high = LIMITS[parameter]
    wrong = [v for v in values if not low <= v <= high]  # also true for a value that is no number
    return f"{label}: {', '.join(f'{v:g}' for v in wrong)} is not between {low:g} and {high:g} {unit}" if wrong else None


def changed(design, parameter, value):
    """A copy of the design with the value in every area or zone that it concerns. None when it concerns none."""
    out = copy.deepcopy(design)
    rackings = PARAMETERS[parameter][2]
    if rackings is None:
        for z in out["zones"]:
            z["dc_ac_ratio"], z["inverter_count"] = value, None
        return out
    own = [s for s in out["segments"] if s["racking"] in rackings]
    for s in own:
        if parameter == "pitch_m":
            s["row_spacing"] = {k: v for k, v in s["row_spacing"].items() if k == "ridge_gap_m"} | {"mode": "pitch", "pitch_m": value}
        else:
            s[parameter] = value % 360 if parameter == "azimuth_deg" else value
    return out if own else None


def run_series(design, weather_document, profiles, parameter, values, progress=lambda *_: None):
    """(result, problems)"""
    from .study import _notes, _refuse, nothing_to_study, refuse_operation

    label, unit, _ = PARAMETERS[parameter]
    if text := refuse_values(parameter, values):
        return None, _notes([("VALUE_RANGE", "error", text)])
    if changed(design, parameter, values[0]) is None:
        return None, _notes([("NOTHING_TO_CHANGE", "error", f"No area of this design has a {label.lower()} that can change")])
    try:
        weather = arrays(weather_document, design["site"])
        notes = check(weather, weather_document, design["site"])
    except WeatherError as exc:
        return None, _refuse(exc)
    complete, rows, trace = 8759 <= float(weather["hours"].sum()) <= 8785, [], []
    for k, value in enumerate(values):
        progress(k / len(values), f"{label} {value:g} {unit}")
        row = {"value": value, "problem": None, "energy_kwh": None, "yield_kwh_per_kw": None, "performance_ratio": None, "dc_kw": None, "ac_kw": None, "modules": None, "shade_percent": None, "limit_percent": None, "saving": None}
        rows.append(row)
        try:
            plant = Plant(changed(design, parameter, value))
            if nothing := nothing_to_study(plant):
                return None, nothing
            answer = simulate(plant, weather)
        except (LayoutError, WiringError) as exc:
            row["problem"] = str(exc)
            continue
        result, found = summary(plant, answer, weather, complete)
        broken = [text for _, severity, text, *_ in found if severity == "error"]
        if broken:  # it can be drawn, but it would destroy equipment: no numbers, so nobody can choose it
            row["problem"] = ". ".join(broken)
            continue
        lost = {x["id"]: x["percent"] for x in result["losses"]}
        # Shade costs light and then current. Both together, as one part of the energy.
        shade = 100 * (1 - (1 - lost["near"] / 100) * (1 - lost["electrical_shade"] / 100))
        row |= {k: result["totals"][k] for k in ("energy_kwh", "yield_kwh_per_kw", "performance_ratio")} | {"dc_kw": result["plant"]["dc_kw"], "ac_kw": result["plant"]["ac_kw"], "modules": result["plant"]["modules"], "shade_percent": shade, "limit_percent": lost["clipping"]}
        trace.append({"value": value, "steps": working(plant, answer, weather), "bill": None})
        operation = design["operation"]
        if operation and operation["tariff"]:
            # Without the years: the cost to build would have to change with the size, and nobody has given that.
            try:
                trace[-1]["bill"] = operate.evaluate(operation | {"money": None}, answer["year"], weather, profiles or {}, complete, year=design["conditions"]["year"])[0]["bill"]
            except ValueError as exc:
                return None, refuse_operation(exc, operation)
            row["saving"] = trace[-1]["bill"]["saving"]
    if all(r["problem"] for r in rows):
        return None, _notes([("DESIGN_IMPOSSIBLE", "error", f"None of the values can be built. {rows[0]['problem']}")])
    currency = design["operation"]["tariff"]["currency"] if design["operation"] and design["operation"]["tariff"] else None
    progress(1.0, "result")
    return {"schema_version": "1.0.0", "status": "completed", "engine": ENGINE, "engine_version": version("qe-pv"), "parameter": parameter, "label": label, "unit": unit, "currency": currency, "complete_year": complete, "rows": rows, "working": trace}, _notes(notes)
