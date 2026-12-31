"""Engine arrays to user-facing results, checks and a verification list (WP-3.10, WP-3.18).

Sign convention shown to users ("mixed"): branch and load power is positive out of
the terminal, generation is positive into the network. Loading is the terminal
current over the rated current of that side.
"""
import math

import numpy as np

from qe_power.native.guard import above, below

from .loads import Demand

CONVENTION = "mixed: branches and loads positive out of the terminal, generation positive into the network"
SIDES = {"lines": ("from", "to"), "series_reactors": ("from", "to"), "transformers_2w": ("hv", "lv")}


def present(snapshot, voltage, flows, voltage_dependent=True):
    """Terminal, branch, source and total tables. NaN voltage becomes null."""
    known = np.isfinite(voltage)
    terminals = []
    for name, i in snapshot.terminal_to_node.items():
        v = voltage[i]
        terminals.append({
            "terminal_id": name, "supplied": bool(known[i]),
            "vm_pu": float(abs(v)) if known[i] else None,
            "vm_kv": float(abs(v) * snapshot.nominal_kv[i]) if known[i] else None,
            "va_degree": float(np.angle(v, deg=True)) if known[i] else None})
    branches = _branches(snapshot, voltage, flows)
    demand = Demand(snapshot, voltage_dependent)
    magnitudes = np.where(known, np.abs(voltage), 0)
    drawn_p, drawn_q = demand.drawn(magnitudes)
    fixed_p, fixed_q = snapshot.generation - snapshot.p, -snapshot.q
    injected = np.zeros(len(voltage), dtype=complex)
    for branch in snapshot.branches:
        flow = flows.get(branch.id)
        if flow:
            injected[branch.i] += complex(flow["from_mw"], flow["from_mvar"])
            injected[branch.j] += complex(flow["to_mw"], flow["to_mvar"])
    shunt = np.zeros(len(voltage), dtype=complex)
    for i, y in snapshot.shunts:
        if known[i]:
            shunt[i] += abs(voltage[i]) ** 2 * y.conjugate() * snapshot.base_mva
    injected += shunt
    base = snapshot.base_mva
    load_p, load_q = (fixed_p + drawn_p) * base, (fixed_q + drawn_q) * base
    sources = []
    for i, kind in enumerate(snapshot.kinds):
        if kind != "pq" and known[i]:
            sources.append({"node_id": snapshot.node_ids[i], "control": kind,
                            "p_mw": float(injected[i].real + load_p[i]), "q_mvar": float(injected[i].imag + load_q[i]),
                            "q_min_mvar": _finite(snapshot.q_low[i] * base), "q_max_mvar": _finite(snapshot.q_high[i] * base)})
    controlled = np.array([kind != "pq" for kind in snapshot.kinds])
    # At uncontrolled nodes the schedule is used, so any mismatch left by the solver shows up here.
    generated = np.where(controlled, injected.real + load_p, snapshot.generation * base)[known].sum()
    losses = sum(flow["loss_mw"] for flow in flows.values() if flow)
    totals = {"generation_mw": float(generated), "load_mw": float(load_p[known].sum()), "shunt_mw": float(shunt.real.sum()),
              "losses_mw": float(losses)}
    totals["balance_residual_mw"] = totals["generation_mw"] - totals["load_mw"] - totals["shunt_mw"] - totals["losses_mw"]
    # Without voltage a load draws nothing; what is lost is its scheduled demand.
    totals["unsupplied_load_mw"] = float((fixed_p[~known].sum() + _nominal_drawn(snapshot, ~known)) * base)
    return {"terminals": terminals, "branches": branches, "sources": sources, "totals": totals}


def _nominal_drawn(snapshot, mask):
    """Voltage-dependent demand that is lost, at its nominal value."""
    return sum(p0 for node, p0, *_ in snapshot.load_terms if mask[node])


def _finite(value):
    return float(value) if math.isfinite(value) else None


def _branches(snapshot, voltage, flows):
    """One row per element; the three legs of a three-winding transformer share a row."""
    terminal = {}
    for name, i in snapshot.terminal_to_node.items():
        terminal.setdefault(i, name)
    rows = {}
    for branch in snapshot.branches:
        row = rows.setdefault(branch.element, {"element_id": branch.element, "kind": branch.kind, "sides": [], "loss_mw": 0.0, "loading_percent": None})
        flow = flows.get(branch.id)
        ends = [("from", branch.i), ("to", branch.j)]
        names = SIDES.get(branch.kind) or (branch.id.rsplit("#", 1)[1],)
        for name, (key, node), rated in zip(names, ends, branch.rated_ka, strict=False):
            side = {"side": name, "terminal_id": terminal[node], "p_mw": None, "q_mvar": None, "i_ka": None, "loading_percent": None}
            if flow:
                power = complex(flow[f"{key}_mw"], flow[f"{key}_mvar"])
                current = abs(power) / (math.sqrt(3) * abs(voltage[node]) * snapshot.nominal_kv[node])
                side.update(p_mw=power.real, q_mvar=power.imag, i_ka=float(current),
                            loading_percent=float(100 * current / rated) if rated else None)
            row["sides"].append(side)
        row["loss_mw"] = row["loss_mw"] + flow["loss_mw"] if flow and row["loss_mw"] is not None else None
    for row in rows.values():
        loadings = [side["loading_percent"] for side in row["sides"] if side["loading_percent"] is not None]
        row["loading_percent"] = max(loadings, default=None)
    return list(rows.values())


def without_supply(model, tables):
    """Loads and motors in service at a terminal without supply, as exceeded limits. The limit for lost load is zero."""
    dead = {row["terminal_id"] for row in tables["terminals"] if not row["supplied"]}
    return [{"kind": "no_supply", "element_id": row["id"], "value": float(row["p_mw"]), "limit": 0.0, "unit": "MW"}
            for kind in ("loads", "asynchronous_machines") for row in model[kind] if not row.get("out_of_service") and row["bus"]["terminal"] in dead]


def violations(model, tables, limits, monitored=None):
    """Overloads and voltages outside limits. A terminal's own limits come before the study band."""
    found = []

    def check(kind, identifier, value, limit, unit, bad):
        if bad and (monitored is None or identifier in monitored):
            found.append({"kind": kind, "element_id": identifier, "value": value, "limit": limit, "unit": unit})

    for row in tables["branches"]:
        value = row["loading_percent"]
        if value is not None:
            check("overload", row["element_id"], value, limits["loading_percent"], "percent", above(value, limits["loading_percent"]))
    own = {row["id"]: row for row in model["terminals"]}
    for row in tables["terminals"]:
        value, terminal = row["vm_pu"], own[row["terminal_id"]]
        if value is None:
            continue
        low, high = terminal.get("v_min_pu", limits["v_min_pu"]), terminal.get("v_max_pu", limits["v_max_pu"])
        check("undervoltage", row["terminal_id"], value, low, "pu", below(value, low))
        check("overvoltage", row["terminal_id"], value, high, "pu", above(value, high))
    return found
