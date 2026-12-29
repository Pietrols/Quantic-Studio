"""Optimal power flow of the public cases by pandapower, as an independent reference (WP-3.32). Never imported by native/."""
from unittest.mock import patch

import pandas as pd

import pandapower as pp
from pandapower import auxiliary, networks


def _pi_transformers(add):
    """The case data mean pi transformers, but runopp offers only its T model; the load flow reference uses pi too."""
    return patch.object(auxiliary, "_add_ppc_options", lambda net, **options: add(net, **(options | {"trafo_model": "pi"})))


def reference_optimum(name, sources, v_min, v_max, line_ka=None):
    """Voltages, dispatch and cost. sources: list of (p_min, p_max, q_min, q_max, quadratic, linear); the grid first, then the generators.

    line_ka: {line number: rated current}. The solver limits currents, like the native engine.
    """
    net = getattr(networks, name)()
    net.poly_cost, net.pwl_cost = net.poly_cost.iloc[0:0], net.pwl_cost.iloc[0:0]
    net.bus["min_vm_pu"], net.bus["max_vm_pu"] = float(v_min), float(v_max)
    net.ext_grid["controllable"] = True  # otherwise its voltage stays at the setpoint
    for table in (net.line, net.trafo):  # no column means no limit; a huge number would spoil the scaling
        table.drop(columns="max_loading_percent", errors="ignore", inplace=True)
    if line_ka:
        net.line["max_loading_percent"], net.line["max_i_ka"] = 100.0, 100.0
    for k, rated in (line_ka or {}).items():
        net.line.loc[net.line.index[k], "max_i_ka"] = rated
    tables = [("ext_grid", net.ext_grid.index[0])] + [("gen", k) for k in net.gen.index]
    if len(tables) != len(sources):
        raise ValueError(f"{name} has {len(tables)} sources")
    for (table, k), (p_low, p_high, q_low, q_high, quadratic, linear) in zip(tables, sources, strict=True):
        for field, value in (("min_p_mw", p_low), ("max_p_mw", p_high), ("min_q_mvar", q_low), ("max_q_mvar", q_high)):
            net[table].loc[k, field] = float(value)
        if table == "gen":
            net.gen["controllable"] = True
        pp.create_poly_cost(net, k, "ext_grid" if table == "ext_grid" else "gen", cp1_eur_per_mw=linear, cp2_eur_per_mw2=quadratic)
    with _pi_transformers(auxiliary._add_ppc_options):
        pp.runopp(net, init="pf", delta=1e-12, PDIPM_GRADTOL=1e-9, PDIPM_FEASTOL=1e-9, PDIPM_COMPTOL=1e-9, PDIPM_COSTTOL=1e-10)
    if not net.OPF_converged:
        raise RuntimeError(f"{name}: the reference did not converge")
    power = pd.concat([net.res_ext_grid.p_mw, net.res_gen.p_mw]).to_numpy()
    return {"cost": float(net.res_cost), "vm": net.res_bus.vm_pu.to_numpy(), "p": power, "price": net.res_bus.lam_p.to_numpy(),
            "line_ka": net.res_line.i_ka.to_numpy(), "losses": float(net.res_line.pl_mw.sum() + (net.res_trafo.pl_mw.sum() if len(net.trafo) else 0))}
