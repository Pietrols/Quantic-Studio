"""Hand-written network v1 models beside the same networks built directly in pandapower.

Reference side only. Each case writes the equipment twice from the same nameplate,
once per data model, so neither side is converted from the other. All values are
hypothetical and authored here.
"""
import numpy as np

import pandapower as pp
from pandapower import networks

from .public_cases import MATPOWER_CASES, load_reference


def _empty(name):
    model = {key: [] for key in (
        "terminals", "switches", "lines", "transformers_2w", "transformers_3w", "loads",
        "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids",
        "shunts", "series_reactors", "scenarios")}
    return model | {"schema_version": "1.0.0", "network_id": name, "base_mva": 100, "types": {},
                    "grids": [{"id": "g", "name": "g", "frequency_hz": 50}]}


def _add(network, kind, identifier, /, **fields):
    network[kind].append({"id": identifier, "name": identifier, **fields})


def _terminals(model, net, levels):
    buses = []
    for k, kv in enumerate(levels):
        _add(model, "terminals", f"n{k}", grid_id="g", nominal_kv=kv, phase_technology="ABC", usage="busbar")
        buses.append(pp.create_bus(net, kv))
    return buses


def _solution(net, **options):
    settings = {"trafo_model": "pi", "calculate_voltage_angles": True, "init": "dc", "tolerance_mva": 1e-10, "numba": False}
    pp.runpp(net, **settings, **options)
    if not net.converged:
        raise RuntimeError("Reference did not converge")
    return net.res_bus.vm_pu.to_numpy() * np.exp(1j * np.deg2rad(net.res_bus.va_degree.to_numpy()))


def nameplate_transformer(tap_side="hv", position=0, vector_group="Dyn5", shift=150):
    """33/11 kV, 10 MVA unit from its rating plate (uk, Pcu) feeding a load over a typed line."""
    model, net = _empty("nameplate"), pp.create_empty_network(sn_mva=100)
    a, b, c = _terminals(model, net, (33, 11, 11))
    model["types"] = {
        "transformer_2w": [{"id": "t10", "name": "t10", "sn_mva": 10, "vn_hv_kv": 33, "vn_lv_kv": 11.5, "uk_percent": 8.35,
                            "pcu_kw": 62, "tap_step_percent": 1.25, "tap_min": -8, "tap_max": 8, "tap_neutral": 0,
                            "tap_side": tap_side, "vector_group": vector_group}],
        "line": [{"id": "wire", "name": "wire", "r_ohm_per_km": 0.3, "x_ohm_per_km": 0.34, "b_us_per_km": 3.4, "max_current_ka": 0.3}]}
    at = [{"terminal": f"n{k}"} for k in range(3)]
    _add(model, "external_grids", "source", bus=at[0], control="slack", v_setpoint_pu=1.02)
    _add(model, "transformers_2w", "t", hv=at[0], lv=at[1], model="type", type_id="t10", tap_position=position)
    _add(model, "lines", "l", **{"from": at[1], "to": at[2]}, model="type", type_id="wire", length_km=4, parallel=2,
         overrides={"r_ohm_per_km": 0.25, "x_ohm_per_km": None})
    _add(model, "loads", "load", bus=at[2], model="constant_power", p_mw=6, q_mvar=2.5)
    pp.create_ext_grid(net, a, vm_pu=1.02)
    pp.create_transformer_from_parameters(
        net, a, b, sn_mva=10, vn_hv_kv=33, vn_lv_kv=11.5, vkr_percent=0.62, vk_percent=8.35, pfe_kw=0, i0_percent=0,
        shift_degree=shift, tap_side=tap_side, tap_neutral=0, tap_min=-8, tap_max=8, tap_step_percent=1.25,
        tap_pos=position, tap_changer_type="Ratio")
    pp.create_line_from_parameters(net, b, c, 4, 0.25, 0.34, 3.4e-6 / (2 * np.pi * 50) * 1e9, 0.3, parallel=2)
    pp.create_load(net, c, 6, 2.5)
    return model, _solution(net)


def three_winding(position=0, tap_side="hv"):
    """132/33/11 kV unit with unequal ratings, off-nominal voltages and a lagging tertiary."""
    model, net = _empty("three-winding"), pp.create_empty_network(sn_mva=100)
    a, b, c = _terminals(model, net, (132, 33, 11))
    at = [{"terminal": f"n{k}"} for k in range(3)]
    pairs = {"hl": (0.005, 0.12), "ht": (0.006, 0.19), "lt": (0.007, 0.065)}
    _add(model, "external_grids", "source", bus=at[0], control="slack", v_setpoint_pu=1.0)
    _add(model, "transformers_3w", "t", hv=at[0], lv=at[1], tv=at[2], model="direct", sn_hv_mva=60, sn_lv_mva=60, sn_tv_mva=20,
         vn_hv_kv=135, vn_lv_kv=33.5, vn_tv_kv=11, vector_group="YNyn0d11", tap_side=tap_side, tap_neutral=0,
         tap_step_percent=1.5, tap_position=position,
         **{f"{part}_{name}_pu": z[k] for name, z in pairs.items() for k, part in enumerate("rx")})
    _add(model, "loads", "l1", bus=at[1], model="constant_power", p_mw=35, q_mvar=12)
    _add(model, "loads", "l2", bus=at[2], model="constant_power", p_mw=9, q_mvar=4)
    percent = {name: (100 * np.hypot(*z), 100 * z[0]) for name, z in pairs.items()}
    pp.create_ext_grid(net, a)
    pp.create_transformer3w_from_parameters(
        net, a, b, c, vn_hv_kv=135, vn_mv_kv=33.5, vn_lv_kv=11, sn_hv_mva=60, sn_mv_mva=60, sn_lv_mva=20,
        vk_hv_percent=percent["hl"][0], vk_mv_percent=percent["lt"][0], vk_lv_percent=percent["ht"][0],
        vkr_hv_percent=percent["hl"][1], vkr_mv_percent=percent["lt"][1], vkr_lv_percent=percent["ht"][1],
        pfe_kw=0, i0_percent=0, shift_mv_degree=0, shift_lv_degree=330, tap_side={"hv": "hv", "lv": "mv", "tv": "lv"}[tap_side],
        tap_neutral=0, tap_step_percent=1.5, tap_pos=position, tap_min=-9, tap_max=9, tap_changer_type="Ratio")
    pp.create_load(net, b, 35, 12)
    pp.create_load(net, c, 9, 4)
    return model, _solution(net)


def voltage_dependent_loads():
    """A weak feeder with constant-current, constant-impedance and ZIP demand on its nodes."""
    model, net = _empty("zip"), pp.create_empty_network(sn_mva=100)
    buses = _terminals(model, net, (11, 11, 11, 11))
    at = [{"terminal": f"n{k}"} for k in range(4)]
    _add(model, "external_grids", "source", bus=at[0], control="slack", v_setpoint_pu=1.0)
    pp.create_ext_grid(net, buses[0])
    for k in range(3):
        _add(model, "lines", f"l{k}", **{"from": at[k], "to": at[k + 1]}, model="direct", length_km=3, r_ohm_per_km=0.4, x_ohm_per_km=0.35)
        pp.create_line_from_parameters(net, buses[k], buses[k + 1], 3, 0.4, 0.35, 0, 1)
    _add(model, "loads", "current", bus=at[1], model="constant_current", p_mw=1.5, q_mvar=0.6)
    _add(model, "loads", "impedance", bus=at[2], model="constant_impedance", p_mw=1.0, q_mvar=0.7)
    _add(model, "loads", "mixed", bus=at[3], model="zip", p_mw=1.2, q_mvar=0.5, p_zip=[0.3, 0.45, 0.25], q_zip=[0.6, 0.1, 0.3])
    share = {"const_i_p_percent": 0, "const_i_q_percent": 0, "const_z_p_percent": 0, "const_z_q_percent": 0}
    pp.create_load(net, buses[1], 1.5, 0.6, **share | {"const_i_p_percent": 100, "const_i_q_percent": 100})
    pp.create_load(net, buses[2], 1.0, 0.7, **share | {"const_z_p_percent": 100, "const_z_q_percent": 100})
    pp.create_load(net, buses[3], 1.2, 0.5, const_z_p_percent=30, const_i_p_percent=45, const_z_q_percent=60, const_i_q_percent=10)
    return model, _solution(net, voltage_depend_loads=True)


def limited_machines(name="case14", factor=0.5):
    """A public case with every machine limit scaled down until some of them bind."""
    if name not in MATPOWER_CASES:
        raise ValueError(f"Unknown public case {name}")
    model, net = load_reference(name).model, getattr(networks, name)()
    net.gen["max_q_mvar"] *= factor
    net.gen["min_q_mvar"] *= factor
    limits = {int(row.bus): (float(row.min_q_mvar), float(row.max_q_mvar)) for row in net.gen.itertuples()}
    voltage = _solution(net, enforce_q_lims=True)
    lookup = net._pd2ppc_lookups["bus"]
    by_node = {f"n{int(lookup[bus])}": pair for bus, pair in limits.items()}
    for row in model["synchronous_machines"]:
        row["q_min_mvar"], row["q_max_mvar"] = by_node[row["bus"]["terminal"]]
    order = [int(lookup[bus]) for bus in net.bus.index]
    result = np.empty(len(voltage), dtype=complex)
    result[order] = voltage
    return model, result
