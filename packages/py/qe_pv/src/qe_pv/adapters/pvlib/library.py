"""Modules and inverters: the open CEC library that comes with pvlib, and files in the PAN and OND formats.

The library is the list of the California Energy Commission as SAM shipped it in 2019 (BSD-3-Clause). It holds the electrical data of
the makers, but not how the cells lie in a module and how many inputs an inverter has. Those are filled in with the usual layout and
named in the notes, so that the user checks them against the data sheet.
"""
import math
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pvlib

from .models import K_OVER_Q

LIBRARY = "CEC list in SAM, version of 2019 (pvlib, BSD-3-Clause)"
TECHNOLOGY = {"Mono-c-Si": "mono", "Multi-c-Si": "poly", "CdTe": "cdte", "CIGS": "cis", "Thin Film": "a_si"}
LOADS = (5, 10, 20, 30, 50, 75, 100)


@lru_cache(maxsize=2)
def _table(name):
    return pvlib.pvsystem.retrieve_sam(name).T


def search(kind, words, limit=50):
    """[{name, ...}] of the library whose name holds all words, largest power first."""
    table = _table("CECMod" if kind == "modules" else "CECInverter")
    wanted = [w for w in re.split(r"[\s_\-./]+", words.lower()) if w]
    names = [(n, re.sub(r"[_\-./]+", " ", n.lower())) for n in table.index]
    hits = [n for n, plain in names if all(w in plain for w in wanted)]
    size = "STC" if kind == "modules" else "Paco"
    rows = table.loc[hits].sort_values(size, ascending=False, kind="stable")
    found = [{"name": n, "watt": float(r[size]), "note": f"{r['Technology']}, {float(r['V_oc_ref']):.1f} V open circuit" if kind == "modules" else f"{float(r['Mppt_low']):.0f} to {float(r['Mppt_high']):.0f} V, output {r['Vac']} V"} for n, r in rows.head(limit).iterrows()]
    return {"total": len(hits), "rows": found}


def _identifier(name):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-_.")[:100] or "equipment"


def cells_of(count, halves=False):
    """Usual layout of a module with this many cells in series: six across, three bypass diodes."""
    if count % 6 == 0 and count >= 36:
        return {"in_series": count, "across": 6, "along": count // 6 * (2 if halves else 1), "diodes": 3, "half_cut": halves}
    if count == 96:
        return {"in_series": 96, "across": 8, "along": 12, "diodes": 4, "half_cut": False}
    return {"in_series": count, "across": 1, "along": min(200, count), "diodes": 1, "half_cut": False}


def library_module(name):
    """(module, notes)"""
    table = _table("CECMod")
    if name not in table.index:
        raise KeyError(name)
    r = table.loc[name]
    count, isc, voc = int(r["N_s"]), float(r["I_sc_ref"]), float(r["V_oc_ref"])
    length, width = float(r["Length"]), float(r["Width"])
    notes = ["The library does not say how the cells lie or where the bypass diodes are. Six cells across and three diodes are assumed", "The largest system voltage is not in the library. 1000 V is assumed"]
    if not (math.isfinite(length) and math.isfinite(width)):
        width = 0.992
        length = round(float(r["A_c"]) / width, 3)
        notes.append("The size is not in the library. It is estimated from the area")
    imp, vmp = float(r["I_mp_ref"]), float(r["V_mp_ref"])
    return {"id": _identifier(name), "name": name.replace("_", " "), "source": f"{LIBRARY}, {r['Version']}, {r['Date']}", "technology": TECHNOLOGY.get(r["Technology"], "poly"),
            "length_m": max(length, width), "width_m": min(length, width), "p_mpp_w": round(imp * vmp, 3), "i_sc_a": isc, "v_oc_v": voc, "i_mpp_a": imp, "v_mpp_v": vmp,
            "alpha_isc_percent_per_k": round(float(r["alpha_sc"]) / isc * 100, 5), "beta_voc_percent_per_k": round(float(r["beta_oc"]) / voc * 100, 5), "gamma_pmpp_percent_per_k": float(r["gamma_r"]),
            "v_system_max_v": 1000, "bifaciality_percent": 0, "cells": cells_of(count)}, notes


def library_inverter(name):
    table = _table("CECInverter")
    if name not in table.index:
        raise KeyError(name)
    r = table.loc[name]
    paco, low, high = float(r["Paco"]), float(r["Mppt_low"]), float(r["Mppt_high"])
    curves = []
    for volts in sorted({low, min(max(float(r["Vdco"]), low), high), high}):
        dc = np.linspace(0, 1.25 * float(r["Pdco"]), 4000)
        ac = pvlib.inverter.sandia(np.full_like(dc, volts), dc, r.astype(object).to_dict() | {k: float(r[k]) for k in ("Paco", "Pdco", "Vdco", "Pso", "C0", "C1", "C2", "C3", "Pnt")})
        points = []
        for load in LOADS:
            k = int(np.argmax(ac >= load / 100 * paco * (1 - 1e-9)))
            if ac[k] >= load / 100 * paco * (1 - 1e-9) and k:
                part = (load / 100 * paco - ac[k - 1]) / (ac[k] - ac[k - 1]) if ac[k] > ac[k - 1] else 1
                points.append([load, round(min(100.0, load * paco / (dc[k - 1] + part * (dc[k] - dc[k - 1]))), 3)])
        curves.append({"v_dc_v": round(volts, 1), "points": points})
    current = float(r["Idcmax"])
    return {"id": _identifier(name), "name": name.replace("_", " "), "source": LIBRARY, "p_ac_kw": paco / 1000, "v_ac_v": float(str(r["Vac"]).split("/")[0].split("-")[0]), "p_dc_start_kw": max(0.0, float(r["Pso"])) / 1000,
            "v_mpp_min_v": low, "v_mpp_max_v": high, "v_dc_max_v": max(high, float(r["Vdcmax"])), "mppt_count": 1, "i_dc_max_a": current if math.isfinite(current) and current > 0 else None, "i_sc_max_a": None, "night_w": max(0.0, float(r["Pnt"])),
            "efficiency": curves, "derating": None}, ["The library does not say how many inputs the inverter has. One is assumed, with the whole input current"]


class FileProblem(ValueError):
    pass


def _read(text):
    # pvlib reads from a path only.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "equipment.txt"
        path.write_text(text.lstrip("\ufeff"), encoding="utf-8")
        try:
            return pvlib.iotools.read_panond(str(path), encoding="utf-8")
        except Exception as exc:
            raise FileProblem(f"The file could not be read: {exc}") from exc


def _find(tree, name):
    """First value with this name at any depth; the letter case does not matter."""
    if isinstance(tree, dict):
        for key, value in tree.items():
            if key.lower() == name.lower() and not isinstance(value, dict):
                return value
        for value in tree.values():
            found = _find(value, name)
            if found is not None:
                return found
    return None


def _number(tree, name, need=True):
    value = _find(tree, name)
    try:
        return float(value)
    except (TypeError, ValueError):
        if need:
            raise FileProblem(f"The file has no number for {name}") from None
        return None


def read_pan(text):
    """(module, notes) from a PAN file."""
    f = _read(text)
    get = lambda n, need=True: _number(f, n, need)  # noqa: E731
    isc, voc, imp, vmp = get("Isc"), get("Voc"), get("Imp"), get("Vmp")
    series, beside = int(get("NCelS")), int(get("NCelP", False) or 1)
    layout = str(_find(f, "SubModuleLayout") or "").lower()
    halves = "half" in layout or (beside == 2 and series % 6 == 0)
    a, b = get("Height"), get("Width")
    notes = []
    name = " ".join(str(x) for x in (_find(f, "Manufacturer"), _find(f, "Model")) if x) or "Module from a PAN file"
    technology = {"mtsimono": "mono", "mtsipoly": "poly", "mtcdte": "cdte", "mtcis": "cis"}.get(str(_find(f, "Technol")).lower())
    if technology is None:
        technology = "mono"
        notes.append(f"Technology {_find(f, 'Technol')} is not known here. Crystalline silicon is assumed")
    alpha = get("muISC") / 1000 / isc * 100  # mA per degree
    beta = get("muVocSpec", False)
    if beta is None:
        beta = -0.28 / 100 * voc * 1000
        notes.append("The file has no voltage coefficient. -0.28 percent per degree is assumed; check the data sheet before you choose the string length")
    diodes = int(get("NDiode", False) or 3)
    cells = cells_of(series, halves)
    if cells["diodes"] > 1 and cells["across"] % diodes == 0:
        cells["diodes"] = diodes
    volts = max((v for v in (get("VMaxIEC", False), get("VMaxUL", False)) if v), default=None)
    if volts is None:
        volts = 1000
        notes.append("The file has no largest system voltage. 1000 V is assumed")
    back = get("BifacialityFactor", False) or 0
    module = {"id": _identifier(name), "name": name[:200], "source": f"PAN file, data of {_find(f, 'DataSource') or 'unknown origin'}"[:200], "technology": technology, "length_m": max(a, b), "width_m": min(a, b), "p_mpp_w": round(imp * vmp, 3),
              "i_sc_a": isc, "v_oc_v": voc, "i_mpp_a": imp, "v_mpp_v": vmp, "alpha_isc_percent_per_k": round(alpha, 5), "beta_voc_percent_per_k": round(beta / 1000 / voc * 100, 5), "gamma_pmpp_percent_per_k": get("muPmpReq"),
              "v_system_max_v": volts, "bifaciality_percent": round(back * 100, 2), "cells": cells}
    numbers = {n: get(n, False) for n in ("Gamma", "muGamma", "RSerie", "RShunt", "Rp_0", "Rp_Exp")}
    if all(numbers[n] is not None for n in ("Gamma", "RSerie", "RShunt")):
        module["diode"] = diode_of(module, numbers)
    else:
        notes.append("The file has no diode numbers. They are fitted to the data sheet")
    return module, notes


def diode_of(module, n):
    """The diode numbers of a file. Light current and dark current follow from open and short circuit."""
    from .models import GAP, SHUNT

    series, isc, voc = module["cells"]["in_series"], module["i_sc_a"], module["v_oc_v"]
    a = n["Gamma"] * series * K_OVER_Q * 298.15
    rs, rsh = n["RSerie"], n["RShunt"]
    rise_sc, rise_oc = math.expm1(isc * rs / a), math.expm1(voc / a)
    dark = (isc * (1 + rs / rsh) - voc / rsh) / (rise_oc - rise_sc)
    return {"alpha_isc_a_per_k": module["alpha_isc_percent_per_k"] / 100 * isc, "ideality": n["Gamma"], "ideality_per_k": n["muGamma"] or 0.0, "i_light_a": dark * rise_oc + voc / rsh, "i_dark_a": dark, "r_shunt_ohm": rsh,
            "r_shunt_dark_ohm": max(rsh, n["Rp_0"] or 4 * rsh), "r_shunt_exponent": n["Rp_Exp"] or SHUNT[module["technology"]], "r_series_ohm": rs, "cells_in_series": series, "gap_ev": GAP[module["technology"]]}


def read_ond(text):
    """(inverter, notes) from an OND file."""
    f = _read(text)
    get = lambda n, need=True: _number(f, n, need)  # noqa: E731
    rated = get("PNomConv")
    notes, curves = [], []
    volts = [float(v) for v in re.findall(r"[\d.]+", str(_find(f, "VNomEff") or ""))]
    for k in (1, 2, 3):
        profile = _branch(f, f"ProfilPIOV{k}")
        points = _points(profile)
        if points and k <= len(volts):
            curves.append({"v_dc_v": volts[k - 1], "points": points})
    if not curves:
        points = _points(_branch(f, "ProfilPIO"))
        if points:
            curves = [{"v_dc_v": None, "points": points}]
    if not curves:
        best = get("EfficMax", False) or get("EfficEuro")
        curves = [{"v_dc_v": None, "points": [[5, best * 0.95], [100, best]]}]
        notes.append("The file has no efficiency curve. Its best efficiency is used, 5 percent less at 5 percent load")
    for curve in curves:
        curve["points"] = [[round(p / rated * 100, 4), round(e, 4)] for p, e in _to_loads(curve["points"], notes)] if isinstance(curve["points"][0], tuple) else curve["points"]
    curves = [c for c in curves if c["points"]]
    name = " ".join(str(x) for x in (_find(f, "Manufacturer"), _find(f, "Model")) if x) or "Inverter from an OND file"
    inputs = int(get("NbMPPT", False) or 1)
    current = get("IMaxDC", False)
    if current and inputs > 1:
        notes.append(f"The file gives {current:g} A for the whole input side. It is divided evenly among the {inputs} inputs; check the data sheet")
    largest = get("PMaxOUT", False)
    derating = None
    hot = [(get(t, False), get(p, False)) for t, p in (("TPMax", "PMaxOUT"), ("TPNom", "PNomConv"), ("TPLim1", "PLim1"), ("TPLimAbs", "PLimAbs"))]
    hot = [(t, p) for t, p in hot if t is not None and p is not None]
    if largest and len(hot) >= 2:
        rising = {}
        for t, p in hot:
            rising.setdefault(t, p)
        derating = [[t, round(min(100.0, p / largest * 100), 3)] for t, p in sorted(rising.items())]
    if not get("PSeuil", False):
        notes.append("The file has no starting power. 0.5 percent of the rated power is assumed")
    return {"id": _identifier(name), "name": name[:200], "source": f"OND file, data of {_find(f, 'DataSource') or 'unknown origin'}"[:200], "p_ac_kw": rated, "p_ac_max_kw": largest if largest and largest >= rated else None, "v_ac_v": get("VOutConv"),
            "p_dc_start_kw": (get("PSeuil", False) or rated * 5) / 1000, "v_mpp_min_v": get("VMppMin"), "v_mpp_max_v": get("VMPPMax"), "v_dc_max_v": max(get("VAbsMax"), get("VMPPMax")), "mppt_count": inputs, "i_dc_max_a": current / inputs if current else None,
            "i_sc_max_a": None, "night_w": get("Night_Loss", False) or 0.0, "efficiency": curves, "derating": derating}, notes


def _branch(tree, name):
    if isinstance(tree, dict):
        for key, value in tree.items():
            if key.lower() == name.lower() and isinstance(value, dict):
                return value
            found = _branch(value, name)
            if found:
                return found
    return None


def _points(profile):
    """[(input kW, output kW)] of a curve in a file."""
    out = []
    for key, value in (profile or {}).items():
        if re.fullmatch(r"Point_\d+", key):
            pair = [float(x) for x in (value if isinstance(value, (list, tuple)) else re.findall(r"-?[\d.]+(?:[eE][-+]?\d+)?", str(value)))]
            if len(pair) >= 2:
                out.append((pair[0] / 1000, pair[1] / 1000))
    return sorted(out)


def _to_loads(points, notes):
    """[(output kW, efficiency in percent)]: only points that give something, with rising input for rising output."""
    kept = []
    for dc, ac in points:
        if ac > 0 and dc > 0 and (not kept or (ac > kept[-1][0] and dc > kept[-1][2])):
            kept.append((ac, min(100.0, ac / dc * 100), dc))
    return [(ac, e) for ac, e, _ in kept]
