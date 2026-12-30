"""How one interval was calculated, step by step, for the string that has the most light in it: equation, numbers, result and source.

Each result is worked out here again from the numbers that stand beside it. It is then compared with what the engine used, so a step
that no longer describes the engine stops the study instead of telling a story.
"""
import math

import numpy as np

from qe_pv.adapters.pvlib import models

from .inverter import Converter

ENTRY = "docs/sources/entries/pv-plant-engine-2026-12-30.yaml"


class TraceError(ArithmeticError):
    """The written steps and the engine do not agree."""


def working(plant, run, weather):
    """Steps for the interval with the highest power at the meter."""
    if not len(run["day"]) or not plant.strings:
        return []
    k = int(np.argmax(run["grid"]))
    found = np.flatnonzero(run["day"] == k)
    if not len(found):
        return []
    j, steps = int(found[0]), []
    # Areas can look several ways, and one of them can lie in the dark while another works. The string with the most light is followed.
    chosen = max(range(len(plant.strings)), key=lambda s: run["looks"][run["members"][s]]["light"][j])
    string, look = plant.strings[chosen], run["looks"][run["members"][chosen]]
    if look["light"][j] <= 0:
        return []
    face, conditions = run["faces"][look["face"]], plant.design["conditions"]
    module, model = face["module"], face["model"]

    def step(equation, unit, value, engine, citation, locator, **numbers):
        """`numbers`: name=(value, unit)."""
        if not math.isclose(value, engine, rel_tol=2e-3, abs_tol=1e-3 * max(1.0, abs(engine))):
            raise TraceError(f"{equation}: {value:.6g} here and {engine:.6g} in the engine")
        steps.append({"equation": equation, "source": {"citation": citation, "locator": locator}, "substitutions": {n: {"value": float(v), "unit": u} for n, (v, u) in numbers.items()}, "result": {"value": float(value), "unit": unit}})
        return value

    height, light = math.radians(run["sun"]["height"][j]), run["light"]
    dni = step("DNI = (GHI - DHI) / sin(h)", "W/m2", (light["ghi"][j] - light["dhi"][j]) / math.sin(height), light["dni"][j], "definition of global, direct and sky light", ENTRY,
               GHI=(light["ghi"][j], "W/m2"), DHI=(light["dhi"][j], "W/m2"), h=(math.degrees(height), "deg"))
    parts = face["parts"]
    aoi = math.radians(float(np.asarray(face["aoi"])[j]))
    step("G_direct = DNI cos(angle of incidence)", "W/m2", dni * max(0.0, math.cos(aoi)), face["direct_only"][j], "plane geometry", ENTRY, DNI=(dni, "W/m2"), angle=(math.degrees(aoi), "deg"))
    tilt = math.radians(float(np.asarray(face["tilt"])[j]))
    step("G_ground = GHI albedo (1 - cos tilt) / 2", "W/m2", light["ghi"][j] * run["albedo"][j] * (1 - math.cos(tilt)) / 2, parts["ground"][j], "even ground seen by a tilted plane", ENTRY, GHI=(light["ghi"][j], "W/m2"), albedo=(run["albedo"][j], "1"), tilt=(math.degrees(tilt), "deg"))
    names = {"perez": "Perez and others (1990)", "hay_davies": "Hay and Davies (1980)", "even": "even sky"}
    step("G = G_beam + G_sky + G_ground", "W/m2", parts["beam"][j] + parts["sky"][j] + parts["ground"][j], face["plane"][j], f"{names[conditions['sky_model']]}, evaluated by pvlib 0.16.1", ENTRY, G_beam=(parts["beam"][j], "W/m2"), G_sky=(parts["sky"][j], "W/m2"), G_ground=(parts["ground"][j], "W/m2"))
    glass, dust = face["glass_factor"][j], face["dust_factor"][j]
    after = step("G_cell = G_shaded_and_reflected (1 - dust) + G_rear", "W/m2", face["glass"][j] * dust + face["rear"][j], face["dust"][j] + face["rear"][j], "ledger of the light: horizon, shadows, glass, dust", ENTRY,
                 G_shaded_and_reflected=(face["glass"][j], "W/m2"), glass_factor_direct=(glass, "1"), dust=(1 - dust, "1"), G_rear=(face["rear"][j], "W/m2"))
    heat, air, wind = conditions["heat"], float(weather["air_c"][k]), float(weather["wind_ms"][k])
    power = float(models.best_point(model, after, face.get("steady", face["cell"])[j])[0])
    area = module["length_m"] * module["width_m"]
    cell = step("T_cell = T_air + absorption G_cell (1 - P / (G_cell A)) / (U0 + U1 wind)", "degC", air + heat["absorption"] * after * (1 - power / (after * area)) / (heat["u_constant"] + heat["u_wind"] * wind), face.get("steady", face["cell"])[j], "balance of heat with loss factors U", ENTRY,
                T_air=(air, "degC"), absorption=(heat["absorption"], "1"), G_cell=(after, "W/m2"), P=(power, "W"), A=(area, "m2"), U0=(heat["u_constant"], "W/m2K"), U1=(heat["u_wind"], "W/m2K per m/s"), wind=(wind, "m/s"))
    if "late" in face:
        # Turned round: the temperature at the start of the interval follows from the mean that the engine used.
        x, mean = float(face["late"][j]), float(face["cell"][j])
        part = (1 - math.exp(-x)) / x
        begin = cell + (mean - cell) / part
        cell = step("T_mean = T_cell + (T_start - T_cell) (1 - exp(-x)) / x,  x = t U / C", "degC", cell + (begin - cell) * part, mean, "one heat store, exact for a constant light", ENTRY, T_cell=(cell, "degC"), T_start=(begin, "degC"), x=(x, "1"), C=(heat["capacity_kj_per_m2k"], "kJ/m2K"))
    bright = look["light"][j]
    il, io, rs, rsh, a = (float(x) for x in models.diode(model, np.array(bright), np.array(cell)))
    _, volts, amps = (float(x) for x in models.best_point(model, bright, cell))
    current = amps
    for _ in range(60):  # the current stands on both sides
        current += 0.5 * (il - io * math.expm1((volts + current * rs) / a) - (volts + current * rs) / rsh - current)
    step("I = I_light - I_dark (exp((V + I Rs) / a) - 1) - (V + I Rs) / Rsh", "A", current, amps, "one-diode equation, Mermoud and Lejeune (2010); best point found by pvlib 0.16.1", ENTRY,
         I_light=(il, "A"), I_dark=(io, "A"), V=(volts, "V"), Rs=(rs, "ohm"), a=(a, "V"), Rsh=(rsh, "ohm"), G_string=(bright, "W/m2"), T_cell=(cell, "degC"))
    size = len(string.modules)
    step("P_string = modules V I, without shadows and differences", "W", size * volts * amps, look["warm"][j], "series connection", ENTRY, modules=(size, "1"), V=(volts, "V"), I=(amps, "A"))
    n = next(i for i, f in enumerate(run["feeds"][string.inverter]) if f["input"] == string.input)
    feed, into = run["feeds"][string.inverter][n], run["fed"][string.inverter][n]
    at, before = float(feed["volts"][j]), float(into[j])
    step("P_cable = (P / V)^2 R", "kW", (before * 1000 / at) ** 2 * feed["ohm"] / 1000, float(run["cable_loss"][string.inverter][n][j]), "Joule loss; resistivity in normal service, IEC 60364-5-52 Annex G", ENTRY, P=(before, "kW"), V=(at, "V"), R=(feed["ohm"], "ohm"))
    lines = run["ledger"].lines
    leaving = float(run["made"][k])
    _inverter(step, plant, run, string.inverter, k, float(weather["air_c"][k]))
    rest = [x for x in lines if x[2] == "ac" and x[0] not in ("start", "clipping", "conversion")]
    step("P_meter = P_ac - sum of the losses behind the inverters", "kW", leaving - sum(float(x[3][k]) for x in rest), float(run["grid"][k]), "ledger of the plant", ENTRY, P_ac=(leaving, "kW"), **{x[0]: (float(x[3][k]), "kW") for x in rest})
    return steps


def _inverter(step, plant, run, number, k, air):
    """The inverter of that string by itself: its curves read at this input, joined over the voltage, and its limit."""
    out, taken, away = (float(x[k]) for x in run["per_inverter"][number])
    if out <= 0:
        return
    machine = Converter(next(i for i in plant.design["inverters"] if i["id"] == plant.inverters[number].kind), plant.design["conditions"]["delivery"].get("power_factor", 1))
    if away > 0:
        most = float(machine.rating(air))
        step("P_ac = largest output at this air temperature", "kW", most, out, "limits of the data sheet", "inverters[].p_ac_max_kw, derating", P_limit=(most, "kW"), T_air=(air, "degC"), P_turned_away=(away, "kW"))
        return
    volts = float(run["inverter_volts"][number][k])
    marks = [c[0] for c in machine.curves]
    read = []
    for _, x, y in machine.curves:
        n = min(max(int(np.searchsorted(x, taken)), 1), len(x) - 1)
        read.append(taken * y[-1] / x[-1] if taken > x[-1] else y[n - 1] + (taken - x[n - 1]) * (y[n] - y[n - 1]) / (x[n] - x[n - 1]))
    source = ("efficiency curve of the data sheet, straight lines between its points of output; loading after IEC 61683", "inverters[].efficiency")
    if len(read) == 1:
        step("P_ac = output of the curve at P_dc", "kW", read[0], out, *source, P_dc=(taken, "kW"), efficiency=(read[0] / taken, "1"))
        return
    at = min(max(volts, marks[0]), marks[-1])
    # Lagrange: a straight line through two curves, a parabola through three.
    value = sum(p * math.prod((at - w) / (v - w) for w in marks if w != v) for p, v in zip(read, marks, strict=True))
    step("P_ac = sum of P_curve prod((V - V_other) / (V_curve - V_other))", "kW", value, out, *source, P_dc=(taken, "kW"), V=(at, "V"), **{f"P_curve_{n + 1}": (p, "kW") for n, p in enumerate(read)}, **{f"V_curve_{n + 1}": (v, "V") for n, v in enumerate(marks)})
