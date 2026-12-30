"""Optimal power flow (WP-3.32): the cheapest dispatch, or the smallest losses, inside voltage, current and machine limits.

The power balance prices of the result are the cost of one more megawatt at each terminal. Without network limits and losses
every free machine runs at the same incremental cost (Grainger and Stevenson, Power System Analysis (1994), section 13.1,
pages 535 to 537), which is the check used in the tests.
"""
from dataclasses import replace

import numpy as np

from qe_power.native.loadflow.flows import branch_flows
from qe_power.native.loadflow.islands import _subset, start_angles
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import present, violations, without_supply
from qe_power.native.study import StudyError, column, fact, prepared, table
from qe_power.native.topology import find_islands

from .interior import minimise
from .problem import Problem

SOURCES = ("external_grids", "synchronous_machines", "static_generators")
ASSUMPTIONS = [
    "Tap positions and shunt steps stay where they are; only powers and voltages are chosen",
    "Loads draw their power whatever the voltage, except constant-impedance loads, which follow it",
    "The method finds a local optimum. In ordinary plants it is the only one, but that is not proven here",
    "One moment in time: no start-up costs, no ramps, and no reserve for an outage",
]


def _energised(whole):
    """The parts with exactly one reference, as one snapshot, and their reference nodes."""
    islands = find_islands(whole, True)
    for island in islands:
        if island.status == "ambiguous_reference":
            raise StudyError(f"{', '.join(whole.node_ids[i] for i in island.nodes if whole.kinds[i] == 'slack')}: two references feed one part of the network, so its angles are not defined")
    alive = [i for i in islands if i.status == "supplied"]
    if not alive:
        raise StudyError("Nothing is supplied in this study")
    nodes = tuple(n for i in alive for n in i.nodes)
    shot = _subset(whole, replace(alive[0], nodes=nodes, branches=tuple(b for i in alive for b in i.branches)))
    local = {n: k for k, n in enumerate(nodes)}
    return shot, [[local[n] for n in i.nodes] for i in alive], [local[i.reference] for i in alive]


def _with_impedance_loads(shot):
    """Constant-impedance loads as shunts; the remaining voltage-dependent demand at nominal voltage, and whether there was any."""
    shunts, fixed, rough = list(shot.shunts), np.zeros(len(shot.node_ids), dtype=complex), False
    for node, p0, a, q0, b in shot.load_terms:
        node = int(node)
        shunts.append((node, complex(p0 if a == 2 else 0, -q0 if b == 2 else 0)))
        fixed[node] += complex(p0 if a != 2 else 0, q0 if b != 2 else 0)
        rough |= (a not in (0, 2) and p0 != 0) or (b not in (0, 2) and q0 != 0)
    return replace(shot, shunts=tuple(shunts), load_terms=()), fixed, rough


def _units(model, shot, command, demand):
    """The generators of the problem. demand gives back what the schedule had taken from it."""
    base, listed, units, held = shot.base_mva, {s["element_id"]: s for s in command["sources"]}, [], {}
    for kind in SOURCES:
        for row in model[kind]:
            node, chosen = shot.terminal_to_node.get(row["bus"]["terminal"]), listed.pop(row["id"], None)
            if row.get("out_of_service") or node is None:
                if chosen:
                    raise StudyError(f"{row['id']} is not in service in this study")
                continue
            p, q = (row.get("p_mw") or 0) / base, (row.get("q_mvar") or 0) / base
            regulates = row["control"] != "pq"
            if chosen is None and not regulates:
                continue  # stays in the fixed injections
            demand[node] += p if regulates else complex(p, q)
            if chosen:
                bounds = [chosen[f] / base for f in ("p_min_mw", "p_max_mw", "q_min_mvar", "q_max_mvar")]
            elif row["control"] == "slack":
                raise StudyError(f"{row['id']} balances the network, so it has to be one of the sources with limits")
            else:
                low, high = (row.get(f) for f in ("q_min_mvar", "q_max_mvar"))
                bounds = [p, p, -np.inf if low is None else low / base, np.inf if high is None else high / base]
                target = shot.terminal_to_node[row.get("controlled_terminal") or row["bus"]["terminal"]]
                held[target] = row["v_setpoint_pu"]
            units.append({"id": row["id"], "node": node, "bounds": bounds, "cost": (chosen["cost_quadratic"], chosen["cost_linear"]) if chosen else (0.0, 0.0),
                          "listed": bool(chosen), "slack": row["control"] == "slack", "p": p})
    return units, held


def _enough(shot, parts, units, demand):
    for nodes in parts:
        inside, need = set(nodes), float(demand[nodes].real.sum())
        most = sum(u["bounds"][1] for u in units if u["node"] in inside)
        if most < need:
            raise StudyError(f"The sources can give {most * shot.base_mva:.4g} MW at most, but the loads need {need * shot.base_mva:.4g} MW before losses")


def optimal_power_flow_study(model, command, grid_ids, progress):
    whole, notes = prepared(model, grid_ids)
    shot, parts, references = _energised(whole)
    base = shot.base_mva
    network, extra, rough = _with_impedance_loads(shot)
    demand = -(shot.p + 1j * shot.q) + extra
    units, held = _units(model, shot, command, demand)
    _enough(shot, parts, units, demand)
    cheap = command["objective"] == "cost"
    a, b = (np.array([u["cost"][k] * base ** (2 - k) for u in units]) for k in (0, 1))  # money per hour at Pg per unit
    bounds = np.array([u["bounds"] for u in units])
    scale = 1.0  # solver units per money
    if cheap:
        steepest = float(np.max(np.abs(np.r_[2 * a * bounds[:, 0] + b, 2 * a * bounds[:, 1] + b])))
        if steepest == 0:
            raise StudyError("Every source costs nothing. Enter costs, or minimise the losses")
        scale = 1 / steepest
    low, high = _bands(model, shot, command)
    loading = command["loading_percent"]
    problem = Problem(network, demand, np.array([u["node"] for u in units]), *bounds.T, low, high, held, references,
                      a * scale * cheap, b * scale * cheap, 0.0 if cheap else 1.0, loading / 100 if loading else None)
    now = solve_nr(whole, Options(1e-6 * base, 50))
    found = minimise(problem, _start(shot, whole, now, parts, references, bounds, units), progress=progress)
    if not found.converged:
        raise StudyError(_hardest(problem, found, units))
    return _present(model, command, whole, shot, units, problem, found, now, scale, rough), notes


def _bands(model, shot, command):
    """Narrowest band of the terminals in each node. Inner nodes of three-winding transformers have none."""
    low, high = np.zeros(len(shot.node_ids)), np.full(len(shot.node_ids), np.inf)
    for row in model["terminals"]:
        node = shot.terminal_to_node.get(row["id"])
        if node is not None:
            low[node] = max(low[node], row.get("v_min_pu", command["v_min_pu"]))
            high[node] = min(high[node], row.get("v_max_pu", command["v_max_pu"]))
    bad = np.flatnonzero(low >= high)
    if len(bad):
        raise StudyError(f"{shot.node_ids[bad[0]]}: the lowest voltage is not below the highest")
    return low, high


def _start(shot, whole, now, parts, references, bounds, units):
    """The present load flow, or 1 pu with the phase shifts of the transformers; each part turned so that its reference is at zero."""
    if now.valid:
        place = {name: k for k, name in enumerate(whole.node_ids)}
        v = now.voltage[[place[name] for name in shot.node_ids]]
    else:
        v = np.ones(len(shot.node_ids), dtype=complex)
        for nodes, r in zip(parts, references, strict=True):
            v[nodes] = np.exp(1j * start_angles(shot, r)[nodes])
    for nodes, r in zip(parts, references, strict=True):
        v[nodes] = v[nodes] * np.conj(v[r]) / abs(v[r])
    p = np.clip([u["p"] for u in units], bounds[:, 0], bounds[:, 1])
    q = np.where(np.isfinite(bounds[:, 2:]).all(axis=1), np.nan_to_num(bounds[:, 2:], posinf=0, neginf=0).mean(axis=1), 0)
    return np.r_[v.real, v.imag, p, q]


def _limit_name(problem, units, k):
    kind, name = problem.name_of(k)
    return kind, units[name]["id"] if isinstance(name, int) else name


def _hardest(problem, found, units):
    h = problem.inequalities(found.x)[0]
    g = problem.equalities(found.x)[0]
    text = "No operating point inside the limits was found."
    if len(h) and h.max() > 1e-6:
        kind, name = _limit_name(problem, units, int(np.argmax(h)))
        text += f" Hardest to meet: {kind} at {name}. Widen that limit first"
    elif np.max(np.abs(g)) > 1e-6:
        text += " The power balance cannot be closed; look for too little reactive power or a very weak connection"
    else:
        text += " The search did not settle; check for limits that contradict each other"
    return text


def _split_now(units, sources, names):
    """Present power of each unit; the reference takes what the schedule leaves."""
    total = {s["node_id"]: s["p_mw"] for s in sources}
    p = {}
    for u in units:
        others = [w for w in units if w["node"] == u["node"] and w is not u]
        p[u["id"]] = total[names[u["node"]]] - sum(w["p_mw"] for w in others) if u["slack"] and names[u["node"]] in total and not any(w["slack"] for w in others) else u["p_mw"]
    return p


def _present(model, command, whole, shot, units, problem, found, now, scale, rough):
    base, cheap = shot.base_mva, command["objective"] == "cost"
    v, pg, qg = problem.split(found.x)
    voltage = np.full(len(whole.node_ids), np.nan, dtype=complex)
    voltage[[whole.node_ids.index(name) for name in shot.node_ids]] = v
    flows = branch_flows(shot, v)
    after = present(shot, v, flows)
    unit, losses = "per hour", sum(f["loss_mw"] for f in flows.values())
    listed = [u["listed"] for u in units]
    cost = float((problem.quadratic @ pg ** 2 + problem.linear @ pg) / scale) if cheap else None
    messages, summary, before, now_p = [], [], None, {}
    for u in units:
        u["p_mw"] = u["p"] * base
    if now.valid:
        before = present(whole, now.voltage, now.flows)
        now_p = _split_now(units, before["sources"], shot.node_ids)
        limits = {"v_min_pu": command["v_min_pu"], "v_max_pu": command["v_max_pu"], "loading_percent": command["loading_percent"] or np.inf}
        broken = violations(model, before, limits)
        broken += [{} for u in units if u["listed"] and not u["bounds"][0] * base - 1e-6 <= now_p[u["id"]] <= u["bounds"][1] * base + 1e-6]
        if broken:
            messages.append(f"The present state breaks {len(broken)} of these limits, so part of the difference is the price of keeping them")
    else:
        messages.append("The load flow of the present state does not converge, so there is nothing to compare with")
    if cheap:
        summary.append(fact("Cost", cost, unit, 2))
        if before:
            was = sum(u["cost"][0] * now_p[u["id"]] ** 2 + u["cost"][1] * now_p[u["id"]] for u in units)
            summary += [fact("Cost now", was, unit, 2), fact("Saving", was - cost, unit, 2)]
    summary.append(fact("Losses", losses, "MW", 4))
    if before:
        summary.append(fact("Losses now", before["totals"]["losses_mw"], "MW", 4))
    if rough:
        messages.append("Loads that follow the voltage other than as an impedance are taken at their nominal power")
    price = found.equal[:problem.n] / scale / base
    vm, old = np.abs(v), None if not now.valid else {t: abs(now.voltage[k]) for t, k in whole.terminal_to_node.items()}
    columns = [column("Terminal"), column("Now", "pu", 4), column("Best", "pu", 4), column("Lowest allowed", "pu"), column("Highest allowed", "pu")]
    rows = [(t, [t, old[t] if old else None, vm[k], problem.v_low[k], problem.v_high[k], *([price[k]] if cheap else [])]) for t, k in shot.terminal_to_node.items()]
    if cheap:
        columns.append(column("Cost of one more MWh here", "", 4))
    loading = {b["element_id"]: b["loading_percent"] for b in before["branches"]} if before else {}
    tables = [
        table("Sources", [column("Source"), column("P now", "MW"), column("P best", "MW"), column("Q best", "Mvar"), column("Smallest P", "MW"), column("Largest P", "MW"), column("Voltage to set", "pu", 4), *([column("Incremental cost", "per MWh", 4)] if cheap else [])],
              [(u["id"], [u["id"], now_p.get(u["id"]), pg[k] * base, qg[k] * base, u["bounds"][0] * base, u["bounds"][1] * base, vm[u["node"]], *([2 * u["cost"][0] * pg[k] * base + u["cost"][1]] if cheap else [])]) for k, u in enumerate(units)],
              "" if all(listed) else "Sources without limits in this study keep their power and voltage."),
        table("Limits that hold the result", [column("Element"), column("Limit"), column("Relaxed by"), column("Saves", unit if cheap else "MW", 4)], _binding(problem, found, units, scale, base, command), "What a wider limit is worth, for a small change."),
        table("Voltages", columns, rows),
        table("Loading", [column("Element"), column("Now", "%", 1), column("Best", "%", 1), column("Losses", "MW", 4)], [(b["element_id"], [b["element_id"], loading.get(b["element_id"]), b["loading_percent"], b["loss_mw"]]) for b in after["branches"]]),
    ]
    supplied = {"terminals": [{"terminal_id": t, "supplied": bool(np.isfinite(voltage[k]))} for t, k in whole.terminal_to_node.items()]}
    broken = without_supply(model, supplied)
    for node, size in problem.fixed_v.items():
        for kind, limit, bad in (("undervoltage", problem.v_low[node], size < problem.v_low[node]), ("overvoltage", problem.v_high[node], size > problem.v_high[node])):
            if bad:
                broken.append({"element_id": next(t for t, k in shot.terminal_to_node.items() if k == node), "kind": kind, "value": size, "limit": float(limit), "unit": "pu"})
    return {
        "method": "interior_point", "limits_checked": True, "violations": broken, "summary": summary, "tables": tables, "messages": messages,
        "working": ["minimise the sum of a P^2 + b P" if cheap else "minimise the sum of the branch losses", "subject to S = V conj(Y V) at every node, voltage and current limits, and the limits of the sources",
                    f"{found.iterations} steps; largest error of the power balance {found.residuals['feasibility'] * base:.1e} MVA, optimality {found.residuals['stationarity']:.1e}"],
        "assumptions": ASSUMPTIONS,
    }


def _binding(problem, found, units, scale, base, command):
    """Limits with a price, dearest first. L = f + mu h gives d f / d limit = -mu dh/dlimit."""
    h, worths = problem.inequalities(found.x)[0], {}
    for k in np.flatnonzero((found.unequal > 1e-5) & (found.unequal > -h)):
        kind, name = _limit_name(problem, units, int(k))
        mu = found.unequal[k] / scale * (1 if command["objective"] == "cost" else base)
        if "voltage" in kind:
            node = problem.snapshot.terminal_to_node[name]
            size = problem.v_high[node] if kind == "highest voltage" else problem.v_low[node]
            worth, step = 2 * mu * size * 0.01, "0.01 pu"
        elif kind == "current":
            j = k - len(problem.high_nodes) - len(problem.low_nodes)
            worth, step = 2 * mu * problem.current_square[j] / problem.loading * 0.01, "1 % loading"
        else:
            worth, step = mu / base, "1 MW" if kind.endswith("P") else "1 Mvar"
        # Both ends of a branch can be at the limit of the one rating; their prices add up.
        worths[name, kind, step] = worths.get((name, kind, step), 0.0) + float(worth)
    return [(key[0], [*key, worth]) for key, worth in sorted(worths.items(), key=lambda item: -item[1])]


__all__ = ["optimal_power_flow_study"]
