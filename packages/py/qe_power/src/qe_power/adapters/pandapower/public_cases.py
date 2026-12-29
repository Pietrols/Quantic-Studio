"""Public test networks as network v1 models, with pandapower's own solution.

Reference side only: nothing in native/ may import this module. The cases ship
with pandapower (BSD-3-Clause) and originate from MATPOWER; "dyn5" is authored
here. pandapower's solved bus and branch tables give the inputs and the expected
results, but solved flows, solved voltages at PQ nodes and slack power are never
passed to the model.
"""
from dataclasses import dataclass

import numpy as np
import pandapower as pp
from pandapower import networks
from pandapower.pypower.idx_brch import BR_B, BR_R, BR_X, F_BUS, PF, PT, QF, QT, SHIFT, T_BUS, TAP
from pandapower.pypower.idx_bus import BASE_KV, BS, BUS_TYPE, GS, PD, PV, QD, REF, VA, VM
from pandapower.pypower.idx_gen import GEN_BUS, GEN_STATUS, PG, VG

MATPOWER_CASES = ("case9", "case14", "case30", "case57", "case118")
CASES = (*MATPOWER_CASES, "dyn5")


@dataclass(frozen=True)
class Reference:
    """Arrays follow the terminal order; flows are keyed by element id."""

    model: dict
    vm_pu: np.ndarray
    va_degree: np.ndarray
    flows: dict
    ybus: np.ndarray | None


def _dyn5():
    """Authored 11/0.4 kV feeder with a clock-5 transformer; hypothetical values."""
    net = pp.create_empty_network(sn_mva=100)
    source, middle, low = (pp.create_bus(net, kv) for kv in (11, 11, 0.4))
    pp.create_ext_grid(net, source, va_degree=20)
    pp.create_line_from_parameters(net, source, middle, 1, 0.1, 0.2, 0, 1)
    pp.create_transformer_from_parameters(net, middle, low, 1.6, 11.5, 0.42, 1, 6, 0, 0, shift_degree=150)
    pp.create_load(net, low, 1, 0.2)
    return net


def _model(name, data, slack_angle):
    bus, gen, branch = (data[k].real for k in ("bus", "gen", "branch"))
    base = float(data["baseMVA"])
    model = {key: [] for key in (
        "terminals", "switches", "lines", "transformers_2w", "transformers_3w", "loads",
        "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids",
        "shunts", "series_reactors", "scenarios")}
    model |= {"schema_version": "1.0.0", "network_id": name, "base_mva": base, "types": {},
              "grids": [{"id": "g", "name": "g", "frequency_hz": 50}]}

    def add(kind, identifier, **fields):
        model[kind].append({"id": identifier, "name": identifier, **fields})

    def at(index):
        return {"terminal": f"n{int(index)}"}

    for i, row in enumerate(bus):
        add("terminals", f"n{i}", grid_id="g", nominal_kv=float(row[BASE_KV]), phase_technology="ABC", usage="busbar")
        if row[PD] or row[QD]:
            add("loads", f"load{i}", bus=at(i), model="constant_power", p_mw=float(row[PD]), q_mvar=float(row[QD]))
        if row[GS] or row[BS]:
            add("shunts", f"shunt{i}", bus=at(i), p_mw=float(row[GS]), q_mvar=float(-row[BS]))
    for k, row in enumerate(branch):
        start, end = int(row[F_BUS]), int(row[T_BUS])
        impedance = {"model": "direct", "r_pu": float(row[BR_R]), "x_pu": float(row[BR_X])}
        kv = [float(bus[i, BASE_KV]) for i in (start, end)]
        if row[TAP] in (0, 1) and row[SHIFT] == 0 and kv[0] == kv[1]:
            add("lines", f"b{k}", **{"from": at(start), "to": at(end)}, length_km=1, b_pu=float(row[BR_B]), **impedance)
            continue
        if row[BR_B]:
            raise ValueError(f"{name} branch {k}: transformer charging has no network v1 field")
        # Impedance is on the system base and the node voltages, tap on the first side.
        add("transformers_2w", f"b{k}", hv=at(start), lv=at(end), sn_mva=base, vn_hv_kv=kv[0], vn_lv_kv=kv[1],
            tap_ratio=float(row[TAP] or 1), phase_shift_degree=float(row[SHIFT]), **impedance)
    for k, row in enumerate(gen):
        i = int(row[GEN_BUS])
        if not row[GEN_STATUS]:
            continue
        if bus[i, BUS_TYPE] == REF:
            add("external_grids", f"grid{k}", bus=at(i), control="slack", v_setpoint_pu=float(row[VG]),
                va_setpoint_degree=slack_angle)
        elif bus[i, BUS_TYPE] == PV:
            add("synchronous_machines", f"sg{k}", bus=at(i), control="voltage", p_mw=float(row[PG]),
                v_setpoint_pu=float(row[VG]))
        else:
            raise ValueError(f"{name} generator {k}: unexpected node type")
    return model


def load_reference(name, dc=False):
    """Return the network v1 model of a public case and pandapower's AC or DC solution."""
    if name not in CASES:
        raise ValueError(f"Unknown public case {name}")
    net = _dyn5() if name == "dyn5" else getattr(networks, name)()
    if dc:
        pp.rundcpp(net, trafo_model="pi", calculate_voltage_angles=True)
    else:
        pp.runpp(net, trafo_model="pi", calculate_voltage_angles=True, init="dc", tolerance_mva=1e-10, numba=False)
    if not net.converged:
        raise RuntimeError(f"{name}: reference did not converge")
    data = net._ppc
    bus, branch = data["bus"].real, data["branch"].real
    columns = {"from_mw": PF, "from_mvar": QF, "to_mw": PT, "to_mvar": QT}
    flows = {f"b{k}": {key: float(row[column]) for key, column in columns.items()} for k, row in enumerate(branch)}
    return Reference(_model(name, data, float(net.ext_grid.va_degree.iloc[0])), bus[:, VM].copy(), bus[:, VA].copy(),
                     flows, None if dc else data["internal"]["Ybus"].toarray())
