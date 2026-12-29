"""Hand-written fault networks beside the same networks in pandapower. Reference side only.

All values are hypothetical and authored here, once per data model, so neither side is
converted from the other.
"""
import numpy as np

import pandapower as pp
from pandapower.shortcircuit import calc_sc

from .authored_cases import _add, _empty, _terminals


def ring_with_two_grids(factor=1.1):
    """110 kV ring fed from two sides. Returns the model and pandapower's Ik'' in kA, R and X in ohm.

    Only lines and external grids, where IEC 60909 adds no correction to the impedances, so
    the classical method at V = c gives the same current. c = 1.1 is pandapower's own
    maximum voltage factor above 1 kV.
    """
    model, net = _empty("fault-ring"), pp.create_empty_network(sn_mva=100)
    buses = _terminals(model, net, (110, 110, 110, 110))
    for k, (name, bus, level, rx) in enumerate((("west", 0, 3000, 0.1), ("east", 2, 1800, 0.15))):
        _add(model, "external_grids", name, bus={"terminal": f"n{bus}"}, control="slack" if k == 0 else "pv",
             v_setpoint_pu=1, p_mw=0, s_sc_max_mva=level, rx_max=rx)
        pp.create_ext_grid(net, buses[bus], s_sc_max_mva=level, rx_max=rx, x0x_max=1, r0x0_max=rx)
    for k, (a, b, km) in enumerate(((0, 1, 20), (1, 2, 35), (2, 3, 15), (3, 0, 28), (1, 3, 40))):
        _add(model, "lines", f"L{k}", **{"from": {"terminal": f"n{a}"}, "to": {"terminal": f"n{b}"}},
             model="direct", length_km=km, r_ohm_per_km=0.12, x_ohm_per_km=0.39, b_us_per_km=2.9)
        pp.create_line_from_parameters(net, buses[a], buses[b], km, 0.12, 0.39, 0, 1)
    calc_sc(net, case="max", fault="3ph", ip=False, ith=False, branch_results=False)
    if not np.isclose(net._ppc["bus"][:, 13:].real, factor).any():
        raise RuntimeError("pandapower did not use the expected voltage factor")
    return model, net.res_bus_sc.ikss_ka.to_numpy(), net.res_bus_sc.rk_ohm.to_numpy(), net.res_bus_sc.xk_ohm.to_numpy()


def plant_with_generator():
    """33/11/0.4 kV plant with shifted, tapped transformers in a loop and a generator.

    The reference is dense: pandapower's own admittance matrix, the source admittances
    written out by hand, and numpy's full inverse. Returns the model and Z in per unit.
    """
    model, net = _empty("fault-plant"), pp.create_empty_network(sn_mva=100)
    buses = _terminals(model, net, (33, 11, 11, 0.4))
    at = [{"terminal": f"n{k}"} for k in range(4)]
    _add(model, "external_grids", "utility", bus=at[0], control="slack", v_setpoint_pu=1, s_sc_max_mva=800, rx_max=0.1,
         s_sc_min_mva=500, rx_min=0.1)
    pp.create_ext_grid(net, buses[0])
    units = (("Ta", 0, 1, 12.5, 33, 11, 9, 70, "Dyn11", 330, 2), ("Tb", 0, 2, 10, 33, 11.5, 8, 60, "Dyn11", 330, -1),
             ("Tc", 2, 3, 1, 11, 0.4, 6, 11, "Dyn5", 150, 0))
    for name, i, j, sn, vh, vl, uk, pcu, group, shift, tap in units:
        _add(model, "transformers_2w", name, hv=at[i], lv=at[j], model="direct", sn_mva=sn, vn_hv_kv=vh, vn_lv_kv=vl,
             uk_percent=uk, pcu_kw=pcu, vector_group=group, tap_side="hv", tap_neutral=0, tap_step_percent=1.25, tap_position=tap)
        pp.create_transformer_from_parameters(
            net, buses[i], buses[j], sn, vh, vl, vkr_percent=pcu / 10 / sn, vk_percent=uk, pfe_kw=0, i0_percent=0,
            shift_degree=shift, tap_side="hv", tap_neutral=0, tap_step_percent=1.25, tap_pos=tap, tap_changer_type="Ratio")
    _add(model, "lines", "tie", **{"from": at[1], "to": at[2]}, model="direct", length_km=1.5, r_ohm_per_km=0.1, x_ohm_per_km=0.11)
    pp.create_line_from_parameters(net, buses[1], buses[2], 1.5, 0.1, 0.11, 0, 1)
    _add(model, "synchronous_machines", "gen", bus=at[1], control="pq", p_mw=3, q_mvar=1, sn_mva=6, vn_kv=11.5, xdss_pu=0.16, rdss_ohm=0.2)
    pp.runpp(net, trafo_model="pi", calculate_voltage_angles=True, numba=False)
    lookup = net._pd2ppc_lookups["bus"][buses]
    admittance = net._ppc["internal"]["Ybus"].toarray()[np.ix_(lookup, lookup)]
    x_grid = 100 / 800 / np.sqrt(1.01)
    admittance[0, 0] += 1 / complex(0.1 * x_grid, x_grid)
    admittance[1, 1] += 1 / (complex(0.2 + 1j * 0.16 * 11.5 ** 2 / 6) / (11 ** 2 / 100))
    return model, np.linalg.inv(admittance)


def earthed_transformer():
    """110/20 kV Dyn transformer with an earthed star point and a line, for phase faults.

    The transformer reactance is exactly 0.075 per unit, where the IEC 60909 factor
    KT = 0.95 c / (1 + 0.6 xT) is one for c = 1.1. pandapower then changes no impedance and
    its answer is the classical one at V = 1.1. Returns the model and Ik'' per terminal in kA.
    """
    model, net = _empty("fault-earthed"), pp.create_empty_network(sn_mva=100)
    model["schema_version"] = "1.1.0"
    buses = _terminals(model, net, (110, 20, 20))
    at = [{"terminal": f"n{k}"} for k in range(3)]
    _add(model, "external_grids", "utility", bus=at[0], control="slack", v_setpoint_pu=1, s_sc_max_mva=2500, rx_max=0.1, x2x1_max=1, x0x1_max=1.2, r0x0_max=0.1)
    pp.create_ext_grid(net, buses[0], s_sc_max_mva=2500, rx_max=0.1, x0x_max=1.2, r0x0_max=0.1)
    ur = 0.5
    uk = float(np.hypot(ur, 7.5))
    _add(model, "transformers_2w", "T", hv=at[0], lv=at[1], model="direct", sn_mva=25, vn_hv_kv=110, vn_lv_kv=20, uk_percent=uk, pcu_kw=ur * 250,
         uk0_percent=uk, ur0_percent=ur, vector_group="Dyn5", neutral_lv={"earthing": "solid"})
    pp.create_transformer_from_parameters(
        net, buses[0], buses[1], 25, 110, 20, vkr_percent=ur, vk_percent=uk, pfe_kw=0, i0_percent=0, shift_degree=150, vector_group="Dyn",
        vk0_percent=uk, vkr0_percent=ur, mag0_percent=100, mag0_rx=0, si0_hv_partial=0.5)
    _add(model, "lines", "O", **{"from": at[1], "to": at[2]}, model="direct", length_km=6, r_ohm_per_km=0.2, x_ohm_per_km=0.35,
         r0_ohm_per_km=0.4, x0_ohm_per_km=1.2, b0_us_per_km=0)
    pp.create_line_from_parameters(net, buses[1], buses[2], 6, 0.2, 0.35, 0, 1, r0_ohm_per_km=0.4, x0_ohm_per_km=1.2, c0_nf_per_km=0)
    found = {}
    for fault in ("2ph", "1ph"):
        calc_sc(net, case="max", fault=fault, ip=False, ith=False, branch_results=False)
        found[fault] = {f"n{k}": float(net.res_bus_sc.ikss_ka.loc[b]) for k, b in enumerate(buses)}
    return model, found


def iec_plant(case, fault="3ph", generator=True, frequency=50):
    """110/20/0.4 kV network with a loop, for IEC 60909 with pandapower's own correction factors.

    Voltage factors are ours in both engines (decisions D10 and D12). Returns the model and a table
    per terminal: ikss, ip and ith in kA.
    """
    from .shortcircuit import _engine_voltage_factors

    model, net = _empty("iec-plant"), pp.create_empty_network(sn_mva=100, f_hz=frequency)
    model["schema_version"], model["grids"][0]["frequency_hz"] = "1.1.0", frequency
    buses = _terminals(model, net, (110, 20, 20, 0.4))
    at = [{"terminal": f"n{k}"} for k in range(4)]
    _add(model, "external_grids", "utility", bus=at[0], control="slack", v_setpoint_pu=1, s_sc_max_mva=3000, rx_max=0.1, s_sc_min_mva=1800, rx_min=0.12,
         x2x1_max=1, x2x1_min=1, x0x1_max=1.3, x0x1_min=1.3, r0x0_max=0.1, r0x0_min=0.12)
    pp.create_ext_grid(net, buses[0], s_sc_max_mva=3000, rx_max=0.1, s_sc_min_mva=1800, rx_min=0.12, x0x_max=1.3, r0x0_max=0.1, x0x_min=1.3, r0x0_min=0.12)
    for name, i, j, sn, vh, vl, uk, ur, group in (("T1", 0, 1, 25, 110, 21, 11, 0.4, "Dyn5"), ("T2", 1, 3, 1, 20, 0.4, 6, 1.1, "Dyn5")):
        _add(model, "transformers_2w", name, hv=at[i], lv=at[j], model="direct", sn_mva=sn, vn_hv_kv=vh, vn_lv_kv=vl, uk_percent=uk, pcu_kw=ur * sn * 10,
             uk0_percent=uk, ur0_percent=ur, vector_group=group, neutral_lv={"earthing": "solid"}, tap_side="hv", tap_neutral=0, tap_step_percent=1.5, tap_position=2)
        pp.create_transformer_from_parameters(
            net, buses[i], buses[j], sn, vh, vl, vkr_percent=ur, vk_percent=uk, pfe_kw=0, i0_percent=0, shift_degree=150, vector_group="Dyn",
            vk0_percent=uk, vkr0_percent=ur, mag0_percent=100, mag0_rx=0, si0_hv_partial=0.5)
    for k, km in enumerate((3, 4.5)):
        _add(model, "lines", f"C{k}", **{"from": at[1], "to": at[2]}, model="direct", length_km=km, r_ohm_per_km=0.16, x_ohm_per_km=0.12,
             r0_ohm_per_km=0.5, x0_ohm_per_km=0.4, b0_us_per_km=0, end_temperature_celsius=80)
        pp.create_line_from_parameters(net, buses[1], buses[2], km, 0.16, 0.12, 0, 1, r0_ohm_per_km=0.5, x0_ohm_per_km=0.4, c0_nf_per_km=0, endtemp_degree=80)
    if generator:
        _add(model, "synchronous_machines", "G", bus=at[2], control="pq", p_mw=1, q_mvar=0, sn_mva=8, vn_kv=21, xdss_pu=0.14, rdss_ohm=0.05, cos_phi=0.8)
        pp.create_gen(net, buses[2], p_mw=1, vn_kv=21, xdss_pu=0.14, rdss_ohm=0.05, cos_phi=0.8, sn_mva=8, pg_percent=0)
    with _engine_voltage_factors(10):
        calc_sc(net, case=case, fault=fault, ip=fault == "3ph", ith=fault == "3ph", tk_s=0.4, kappa_method="C", topology="meshed", branch_results=False, lv_tol_percent=10)
    return model, net.res_bus_sc.reset_index(drop=True)


def power_station(case, on_load_taps, generator_range=0.0):
    """Generator with its own transformer on a 110 kV network, by pandapower. Returns the model and ikss and ip per terminal."""
    from .shortcircuit import _engine_voltage_factors

    model, net = _empty("power-station"), pp.create_empty_network(sn_mva=100)
    model["schema_version"] = "1.1.0"
    buses = _terminals(model, net, (110, 110, 10))
    at = [{"terminal": f"n{k}"} for k in range(3)]
    _add(model, "external_grids", "utility", bus=at[0], control="slack", v_setpoint_pu=1, s_sc_max_mva=2000, rx_max=0.1, s_sc_min_mva=1500, rx_min=0.1)
    pp.create_ext_grid(net, buses[0], s_sc_max_mva=2000, rx_max=0.1, s_sc_min_mva=1500, rx_min=0.1)
    _add(model, "lines", "O", **{"from": at[0], "to": at[1]}, model="direct", length_km=12, r_ohm_per_km=0.12, x_ohm_per_km=0.39, end_temperature_celsius=80)
    pp.create_line_from_parameters(net, buses[0], buses[1], 12, 0.12, 0.39, 0, 1, endtemp_degree=80)
    _add(model, "transformers_2w", "UT", hv=at[1], lv=at[2], model="direct", sn_mva=60, vn_hv_kv=115, vn_lv_kv=10.5, uk_percent=12, pcu_kw=240, oltc=on_load_taps, power_station_unit=True)
    pp.create_transformer_from_parameters(net, buses[1], buses[2], 60, 115, 10.5, vkr_percent=0.4, vk_percent=12, pfe_kw=0, i0_percent=0, oltc=on_load_taps, power_station_unit=True, pt_percent=0)
    _add(model, "synchronous_machines", "G", bus=at[2], control="pq", p_mw=40, q_mvar=0, sn_mva=55, vn_kv=10.5, xdss_pu=0.17, rdss_ohm=0.004, cos_phi=0.85,
         voltage_control_range_percent=100 * generator_range, power_station_transformer_id="UT")
    pp.create_gen(net, buses[2], p_mw=40, vn_kv=10.5, xdss_pu=0.17, rdss_ohm=0.004, cos_phi=0.85, sn_mva=55, pg_percent=100 * generator_range, power_station_trafo=0)
    with _engine_voltage_factors(10):
        calc_sc(net, case=case, fault="3ph", ip=True, ith=False, kappa_method="C", topology="meshed", branch_results=False, lv_tol_percent=10)
    return model, net.res_bus_sc.reset_index(drop=True)
