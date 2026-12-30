"""The standard types of pandapower as a Quantic type library (WP-3.42).

pandapower is under the BSD 3-clause licence, so its data may be shipped with the notice in libraries/power/NOTICE.md.
libraries/power/standard-types.json is the output of library(); a test compares the two.
"""
import math

import pandapower as pp

NOTE_IRON = "Iron losses {pfe} kW and no-load current {i0} % are in the source; the network model has no field for them."


def _line(name, row):
    data = {"r_ohm_per_km": row["r_ohm_per_km"], "x_ohm_per_km": row["x_ohm_per_km"], "b_us_per_km": round(2 * math.pi * 50 * row["c_nf_per_km"] * 1e-3, 4), "max_current_ka": row["max_i_ka"]}
    return {"group": "cable" if row["type"] == "cs" else "line", "data": data, "note": f"Cross-section {row['q_mm2']:g} mm2. Zero-sequence data are not in the source."}


def _taps(row):
    if not row["tap_step_percent"] or math.isnan(row["tap_step_percent"]):
        return {}
    return {"tap_step_percent": row["tap_step_percent"], "tap_min": row["tap_min"], "tap_max": row["tap_max"], "tap_neutral": row["tap_neutral"], "tap_side": row["tap_side"]}


def _transformer(name, row):
    data = {"sn_mva": row["sn_mva"], "vn_hv_kv": row["vn_hv_kv"], "vn_lv_kv": row["vn_lv_kv"], "uk_percent": row["vk_percent"], "pcu_kw": round(row["vkr_percent"] * row["sn_mva"] * 10, 6),
            "vector_group": row["vector_group"], **_taps(row)}
    return {"group": "transformer_2w", "data": data, "note": NOTE_IRON.format(pfe=row["pfe_kw"], i0=row["i0_percent"]) + " Zero-sequence data are not in the source."}


def _three_winding(name, row):
    data = {"sn_hv_mva": row["sn_hv_mva"], "sn_lv_mva": row["sn_mv_mva"], "sn_tv_mva": row["sn_lv_mva"], "vn_hv_kv": row["vn_hv_kv"], "vn_lv_kv": row["vn_mv_kv"], "vn_tv_kv": row["vn_lv_kv"]}
    for pair, side in (("hl", "hv"), ("lt", "mv"), ("ht", "lv")):  # pandapower: hv-mv, mv-lv and hv-lv, each on the smaller rating
        z, r = row[f"vk_{side}_percent"] / 100, row[f"vkr_{side}_percent"] / 100
        data[f"r_{pair}_pu"], data[f"x_{pair}_pu"] = round(r, 8), round(math.sqrt(z * z - r * r), 8)
    group = row["vector_group"].replace("YN0", "YN")
    return {"group": "transformer_3w", "data": data | {"vector_group": group, **_taps(row)}, "note": NOTE_IRON.format(pfe=row["pfe_kw"], i0=row["i0_percent"])}


def library():
    kinds, rows = pp.create_empty_network().std_types, []
    for kind, convert in (("line", _line), ("trafo", _transformer), ("trafo3w", _three_winding)):
        for name, row in kinds[kind].items():
            slug = "".join(c.lower() if c.isalnum() or c == "." else "-" for c in name).strip("-")
            rows.append({"id": slug, "name": name, **convert(name, row), "source": f"std_types, {kind}, {name}"})
    order = ("id", "name", "group", "data", "source", "note")
    return {
        "schema_version": "1.0.0", "library_id": "standard-types", "name": "Common European types (pandapower)", "frequency_hz": 50, "source": f"pandapower {pp.__version__}, Fraunhofer IEE and University of Kassel",
        "license": "BSD 3-clause, see libraries/power/NOTICE.md", "notes": ["Typical data for planning. Replace them by the data sheet or the test report of the real equipment.", "Resistance at 20 degC."],
        "types": [{k: row[k] for k in order} for row in rows]}


def standard_type_flow(group, name, levels, loads):
    """Voltages (pu, degree) of the program itself: one element of this type fed at 1.02 pu, tap position 2, no iron losses."""
    net = pp.create_empty_network(sn_mva=100)
    buses = [pp.create_bus(net, kv) for kv in levels]
    pp.create_ext_grid(net, buses[0], vm_pu=1.02)
    for k, p, q in loads:
        pp.create_load(net, buses[k], p, q)
    if group in ("line", "cable"):
        pp.create_line(net, buses[0], buses[1], 0.3, name)
    elif group == "transformer_2w":
        pp.create_transformer(net, buses[0], buses[1], name, tap_pos=2)
        net.trafo[["pfe_kw", "i0_percent"]] = 0.0
    else:
        pp.create_transformer3w(net, *buses, name, tap_pos=2)
        net.trafo3w[["pfe_kw", "i0_percent"]] = 0.0
    pp.runpp(net, calculate_voltage_angles=True, tolerance_mva=1e-9, numba=False)
    return net.res_bus.vm_pu.to_numpy(), net.res_bus.va_degree.to_numpy()
