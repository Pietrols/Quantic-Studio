"""The sky, the glass and the diode equation from pvlib (BSD-3-Clause), in the form that the plant engine needs.

Sources of the models: docs/sources/entries/pv-plant-engine-2026-12-30.yaml.
"""
import math

import numpy as np
import pandas as pd
import pvlib
from scipy.optimize import least_squares

K_OVER_Q = 8.617333262e-5  # V/K, Boltzmann constant over elementary charge (CODATA 2018)
# Energy gap in eV: silicon after De Soto and others (2006), CdTe and CIS after Madelung (2004), both from the table in the pvlib 0.16.1
# documentation of calcparams_desoto; amorphous silicon after Masters (2004), page 495 (1.75 eV with hydrogen).
GAP = {"mono": 1.121, "poly": 1.121, "cdte": 1.475, "cis": 1.010, "a_si": 1.75}
# How fast the shunt resistance falls with light: Mermoud and Lejeune (2010), 2.0 for CdTe and 5.5 for the others.
SHUNT = {"mono": 5.5, "poly": 5.5, "cdte": 2.0, "cis": 5.5, "a_si": 5.5}


def sun(times, site, temperature=12.0):
    """{height, bearing, zenith} in degrees with refraction, for UTC times. 12 degC is the default of pvlib; it moves the refraction only."""
    pressure = pvlib.atmosphere.alt2pres(site["altitude_m"])
    found = pvlib.solarposition.spa_python(pd.DatetimeIndex(times), site["latitude_deg"], site["longitude_deg"], altitude=site["altitude_m"], pressure=pressure, temperature=temperature)
    return {"height": found["apparent_elevation"].to_numpy(), "bearing": found["azimuth"].to_numpy(), "zenith": found["apparent_zenith"].to_numpy()}


def outside(times):
    """Sunlight outside the air, W/m2 on a plane that faces the sun."""
    return pvlib.irradiance.get_extra_radiation(pd.DatetimeIndex(times)).to_numpy()


def darkest_day(latitude, from_h, to_h):
    """Heights and bearings of the sun between two solar hours of the winter solstice."""
    hours = np.linspace(from_h, to_h, 41)
    tilt = math.radians(-23.44 if latitude >= 0 else 23.44)
    phi, w = math.radians(latitude), np.radians(15 * (hours - 12))
    up = math.sin(phi) * math.sin(tilt) + math.cos(phi) * math.cos(tilt) * np.cos(w)
    east = -math.cos(tilt) * np.sin(w)
    north = math.cos(phi) * math.sin(tilt) - math.sin(phi) * math.cos(tilt) * np.cos(w)
    return np.degrees(np.arcsin(up)), np.degrees(np.arctan2(east, north)) % 360


def tracker_angle(sky, axis_bearing, largest, ground_cover, backtrack):
    """Angle about the axis in degrees, positive when the module looks to the right of the axis bearing."""
    found = pvlib.tracking.singleaxis(sky["zenith"], sky["bearing"], axis_tilt=0, axis_azimuth=axis_bearing, max_angle=largest, backtrack=backtrack, gcr=ground_cover)
    return np.nan_to_num(np.asarray(found["tracker_theta"], dtype=float))


def split_global(ghi, zenith, times):
    """DHI from GHI alone, with the correlation of Erbs and others (1982)."""
    return np.nan_to_num(np.asarray(pvlib.irradiance.erbs(ghi, zenith, pd.DatetimeIndex(times))["dhi"], dtype=float))


def plane_light(tilt, azimuth, sky, light, albedo, model):
    """Light on a tilted plane in W/m2: direct, ring around the sun, sky, ground. No shadows yet."""
    zenith, bearing = sky["zenith"], sky["bearing"]
    aoi = np.asarray(pvlib.irradiance.aoi(tilt, azimuth, zenith, bearing))
    direct = np.where((sky["height"] > 0) & (aoi < 90), light["dni"] * np.cos(np.radians(aoi)), 0.0)
    if model == "hay_davies":
        part = pvlib.irradiance.haydavies(tilt, azimuth, light["dhi"], light["dni"], light["outside"], zenith, bearing, return_components=True)
        ring, rest = part["poa_circumsolar"], part["poa_isotropic"]
    elif model == "perez":
        mass = pvlib.atmosphere.get_relative_airmass(zenith)
        part = pvlib.irradiance.perez(tilt, azimuth, light["dhi"], light["dni"], light["outside"], zenith, bearing, mass, return_components=True)
        ring, rest = part["poa_circumsolar"], np.asarray(part["poa_isotropic"]) + np.asarray(part["poa_horizon"])
    else:
        ring, rest = np.zeros_like(direct), pvlib.irradiance.isotropic(tilt, light["dhi"])
    up = sky["height"] > 0
    ring = np.where(up & (aoi < 90), np.maximum(0, np.nan_to_num(np.asarray(ring, dtype=float))), 0)
    # With the sun near the horizon the Perez fit can fail. The even sky takes its place, so that no light is lost.
    even = np.asarray(pvlib.irradiance.isotropic(tilt, light["dhi"]), dtype=float)
    rest = np.asarray(rest, dtype=float)
    rest = np.where(np.isfinite(rest) & up, np.maximum(0, rest), even)
    ground = np.asarray(pvlib.irradiance.get_ground_diffuse(tilt, light["ghi"], albedo=albedo), dtype=float)
    return {"direct": direct, "ring": ring, "sky": rest, "ground": ground, "aoi": aoi}


def glass(settings, aoi, tilts):
    """(factor for direct light by angle, factor for sky, factor for ground): what passes the glass, 1 at right angles."""
    model = settings["model"]
    if model == "none":
        one = np.ones_like(np.asarray(aoi, dtype=float))
        return one, 1.0, 1.0
    if model == "ashrae":
        name, extra = "ashrae", {"b": settings["b0"]}
    else:
        # Glass after De Soto and others (2006): refractive index 1.526, extinction 4 per m, 2 mm thick. Coat 1.29: pvlib documentation of iam.physical.
        name, extra = "physical", {"n": 1.526, "K": 4.0, "L": 0.002} | ({"n_ar": 1.29} if model == "fresnel_coated" else {})
    direct = np.nan_to_num(np.asarray(getattr(pvlib.iam, name)(aoi, **extra), dtype=float))
    # The integral over the sky is slow, so it is made once for each angle in steps of five degrees, and read between them.
    tilts = np.abs(np.asarray(tilts, dtype=float))
    table = np.array(sorted({*np.arange(5.0, 86, 5), 1.0, 89.0})) if np.ptp(tilts) else np.array([min(89.0, max(1.0, float(tilts.flat[0])))])
    spread = [pvlib.iam.marion_diffuse(name, float(angle), **extra) for angle in table]
    return np.clip(direct, 0, None), np.interp(tilts, table, [float(s["sky"]) for s in spread]), np.interp(tilts, table, [float(s["ground"]) for s in spread])


def rear_light(tilt, azimuth, sky, light, albedo, ground_cover, height, pitch):
    """Light on the back of endless regular rows, W/m2."""
    zenith = np.minimum(sky["zenith"], 89.9)
    # The back looks the other way: tilt 180 - t, azimuth + 180.
    found = pvlib.bifacial.infinite_sheds.get_irradiance_poa(180 - np.asarray(tilt, dtype=float), (np.asarray(azimuth, dtype=float) + 180) % 360, zenith, sky["bearing"], ground_cover, height, pitch, light["ghi"], light["dhi"], np.where(sky["height"] > 0, light["dni"], 0), albedo)
    return np.nan_to_num(np.asarray(found["poa_global"], dtype=float))


def diode(model, light, cell_c):
    """The five numbers of the diode equation for one module at effective light in W/m2 and cell temperature."""
    il, io, rs, rsh, a = pvlib.pvsystem.calcparams_pvsyst(np.maximum(light, 1e-3), cell_c, model["alpha_isc_a_per_k"], model["ideality"], model["ideality_per_k"], model["i_light_a"], model["i_dark_a"], model["r_shunt_ohm"], model["r_shunt_dark_ohm"], model["r_series_ohm"], model["cells_in_series"], R_sh_exp=model["r_shunt_exponent"], EgRef=model["gap_ev"])
    return np.asarray(il), np.asarray(io), np.broadcast_to(np.asarray(rs, dtype=float), np.shape(il)), np.asarray(rsh), np.asarray(a)


def best_point(model, light, cell_c):
    """(power W, voltage V, current A) of one evenly lit module at its best point."""
    light, cell_c = np.broadcast_arrays(np.asarray(light, dtype=float), np.asarray(cell_c, dtype=float))
    p, v, i = np.zeros(light.shape), np.zeros(light.shape), np.zeros(light.shape)
    on = light > 0.5  # below half a watt per square metre the equation has no useful answer
    if np.any(on):
        il, io, rs, rsh, a = diode(model, light[on], cell_c[on])
        i[on], v[on], p[on] = (np.asarray(x) for x in pvlib.singlediode.bishop88_mpp(il, io, rs, rsh, a, method="newton"))
    return p, v, i


def voltage(numbers, current):
    """Voltage of a module at a given current, from the diode equation solved with the Lambert W function."""
    il, io, rs, rsh, a = numbers
    return np.asarray(pvlib.pvsystem.v_from_i(current, il, io, rs, rsh, a))


def open_circuit(model, light, cell_c):
    il, io, rs, rsh, a = diode(model, np.asarray(light, dtype=float), np.asarray(cell_c, dtype=float))
    return np.asarray(pvlib.singlediode.bishop88_v_from_i(0.0, il, io, rs, rsh, a, method="newton"))


def weak_light(model):
    """Efficiency at 200 W/m2 in percent of the efficiency at 1000 W/m2, both with cells at 25 degC."""
    low, full = (float(best_point(model, g, 25.0)[0]) for g in (200.0, 1000.0))
    return 500.0 * low / full


def fit_diode(module):
    """(diode numbers of a module from its data sheet, largest miss of the data in percent).

    A data sheet holds six facts: short circuit, open circuit, the best point (two), and how open-circuit voltage and best power
    change with temperature. The equation has the light current, the dark current, both resistances, the ideality and its change with
    temperature. Six facts, six numbers.

    The facts about temperature are rounded and do not always fit one diode. So the first four are met exactly, the power coefficient
    as well as possible, and the voltage coefficient decides what is left.

    What happens in weak light is not on most data sheets. When the efficiency at 200 W/m2 is given, the shunt resistance in the dark
    follows from it. Else it is four times that at full light, and the study says that weak light is an estimate.
    """
    t0, cells = 298.15, module["cells"]["in_series"]
    isc, voc, imp, vmp = (module[k] for k in ("i_sc_a", "v_oc_v", "i_mpp_a", "v_mpp_v"))
    alpha, gamma, beta = module["alpha_isc_percent_per_k"] / 100 * isc, module["gamma_pmpp_percent_per_k"] / 100, module["beta_voc_percent_per_k"] / 100
    shunt = math.log(5 * vmp / max(isc - imp, 1e-3 * isc))  # five times the slope between short circuit and best point (Mermoud and Wittmer, 2017)
    gap, weak = GAP[module["technology"]], module.get("weak_light_efficiency_percent")

    def model(x):
        ideality, rs, rsh = x[0], math.exp(x[1]), math.exp(x[2])
        a = ideality * cells * K_OVER_Q * t0
        # Open and short circuit give the light current and the dark current directly.
        rise_sc, rise_oc = math.expm1(min(700, isc * rs / a)), math.expm1(min(700, voc / a))
        io = max(1e-30, (isc * (1 + rs / rsh) - voc / rsh) / (rise_oc - rise_sc))
        return {"alpha_isc_a_per_k": alpha, "ideality": ideality, "ideality_per_k": x[3], "i_light_a": io * rise_oc + voc / rsh, "i_dark_a": io, "r_shunt_ohm": rsh,
                "r_shunt_dark_ohm": rsh * (math.exp(x[4]) if weak else 4.0), "r_shunt_exponent": SHUNT[module["technology"]], "r_series_ohm": rs, "cells_in_series": cells, "gap_ev": gap}

    def misses(x):
        m = model(x)
        a = m["ideality"] * cells * K_OVER_Q * t0
        inner = vmp + imp * m["r_series_ohm"]
        e = m["i_dark_a"] * math.exp(min(700, inner / a))
        current = m["i_light_a"] - e + m["i_dark_a"] - inner / m["r_shunt_ohm"]
        slope = e / a + 1 / m["r_shunt_ohm"]
        slope /= 1 + m["r_series_ohm"] * slope  # -dI/dV; at the best point it is I / V
        power = best_point(m, 1000.0, np.array([25.0, 45.0]))[0]
        volts = open_circuit(m, 1000.0, np.array([25.0, 45.0]))
        out = [(current - imp) / imp * 1000, (slope * vmp / imp - 1) * 100, (power[1] / power[0] - 1 - 20 * gamma) * 3000, (volts[1] / volts[0] - 1 - 20 * beta) * 50]
        out.append((x[2] - shunt) * 0.5)  # where the data leaves a choice
        if weak:
            out.append((float(best_point(m, 200.0, 25.0)[0]) * 5 / (vmp * imp) - weak / 100) * 1000)
        return out

    best = None
    low, high = [0.7, math.log(1e-3), math.log(5 * voc / isc), -0.01], [2.0, math.log(voc / isc / 3), math.log(1e4 * voc / isc), 0.01]
    if weak:
        low, high = [*low, 0.0], [*high, 5.0]
    for ideality in (1.0, 1.2):
        first = [ideality, math.log(0.05 * voc / isc), min(max(shunt, low[2] + 0.01), high[2] - 0.01), 0.0, *([math.log(4.0)] if weak else [])]
        found = least_squares(misses, first, bounds=(low, high), x_scale=[0.1, 0.5, 1, 1e-3, *([1] if weak else [])], xtol=1e-11, ftol=1e-11, gtol=1e-11)
        if best is None or found.cost < best.cost:
            best = found
    m = model(best.x)
    power = float(best_point(m, 1000.0, 25.0)[0])
    return m, abs(power / (vmp * imp) - 1) * 100
