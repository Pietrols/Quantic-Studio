"""Voltage stability (WP-3.33): how much more load the network can carry before its voltage collapses."""
import numpy as np

from qe_power.native.guard import below
from qe_power.native.loadflow.islands import _subset
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.study import (
    StudyError,
    axis,
    chart,
    column,
    fact,
    prepared,
    table,
)
from qe_power.native.topology import find_islands

from .continuation import Curve, Point, trace

ASSUMPTIONS = [
    "The chosen loads grow together at constant power factor, and what they add is constant power whatever the voltage",
    "Tap positions and shunt steps stay where they are. Tap changers often make a collapse worse, because they keep the load up",
    "This is a sequence of steady states. Motors that stall and controls with time delay can collapse earlier",
]


def _growth(model, snapshot, command):
    """Injections added at 100 % growth, and the load that grows."""
    base, size = snapshot.base_mva, len(snapshot.node_ids)
    dp, dq, wanted = np.zeros(size), np.zeros(size), command["load_ids"]
    for row in model["loads"]:
        node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
        if row.get("out_of_service") or node is None or (wanted is not None and row["id"] not in wanted):
            continue
        dp[node] -= row["p_mw"] / base
        dq[node] -= row["q_mvar"] / base
    return dp, dq


def voltage_stability_study(model, command, grid_ids, progress):
    whole, notes = prepared(model, grid_ids)
    islands = [i for i in find_islands(whole, False) if i.status != "unsupplied"]
    if len(islands) != 1 or islands[0].status != "supplied":
        raise StudyError("The study needs exactly one part of the network with one reference source. Choose a grid, or close a coupler")
    shot = _subset(whole, islands[0])
    dp, dq = _growth(model, shot, command)
    growing = -dp.sum() * shot.base_mva
    if growing <= 0:
        raise StudyError("The chosen loads in service draw no active power, so there is nothing to grow")
    if command["generation"] == "proportional":
        share = np.maximum(shot.generation, 0)
        if share.sum() <= 0:
            raise StudyError("No generator has a schedule, so the growth cannot be shared in proportion. Choose the reference source")
        dp = dp + share / share.sum() * -dp.sum()
    base = solve_nr(shot, Options(1e-6, 50, consider_q_limits=command["consider_q_limits"], max_iterations_outer=200))
    if not base.valid:
        raise StudyError("The load flow at the present load does not converge: " + "; ".join(base.diagnostics))
    names = {name: k for k, name in enumerate(shot.node_ids)}
    limited = {names[name]: side for name, side in base.state["at_reactive_limit"].items()}
    curve = Curve(shot, dp, dq, limited, command["consider_q_limits"])
    start = curve.advance(Point(np.abs(base.voltage), np.angle(base.voltage), 0.0), curve.start(), 0.0)
    count = [0]

    def told(text):
        count[0] += 1
        progress(count[0], 0, text)

    points, nose, events = trace(curve, start, told)
    if nose is None:
        raise StudyError("The load could grow a thousandfold without a limit. Check the impedances" if points[-1][0].growth > 1000 else "The curve could not be followed to the largest load")
    return _present(model, whole, shot, command, growing, points, nose, events), notes


def _present(model, whole, shot, command, growing, points, nose, events):
    top, tangent, culprit = nose
    terminals, kv = shot.terminal_to_node, shot.nominal_kv
    magnitudes = np.array([p.magnitudes for p, _ in points])
    # Weakest where the voltage falls fastest at the nose.
    curve_nodes = {}
    before = points[max(0, next(k for k, (p, _) in enumerate(points) if p.growth >= top.growth - 1e-12) - 1)][0]
    drop = (before.magnitudes - top.magnitudes) / max(top.growth - before.growth, 1e-12)
    order = sorted(terminals, key=lambda t: -drop[terminals[t]])
    for name in command["terminal_ids"] or []:
        if name not in terminals:
            raise StudyError(f"{name} is not in service in this study")
    for name in command["terminal_ids"] or order:
        curve_nodes.setdefault(terminals[name], name)
        if command["terminal_ids"] is None and len(curve_nodes) == 5:
            break
    load = [growing * (1 + p.growth) for p, _ in points]
    margin, needed = 100 * top.growth, command["margin_percent"]
    supplied = {"terminals": [{"terminal_id": t, "supplied": t in terminals} for t in whole.terminal_to_node]}
    violations = without_supply(model, supplied)
    if needed is not None and below(margin, needed):
        violations.append({"element_id": order[0], "kind": "load margin", "value": float(margin), "limit": needed, "unit": "%"})
    cause = f"{shot.node_ids[culprit]} reaches its reactive limit" if culprit is not None else "the network cannot transfer more"
    side = {"max": "held at Qmax", "min": "held at Qmin", "free": "holds its voltage again"}
    return {
        "method": "continuation_power_flow", "limits_checked": needed is not None or bool(violations), "violations": violations,
        "summary": [fact("Largest load growth", margin, "%", 2), fact("Load now", growing, "MW"), fact("Largest load", growing * (1 + top.growth), "MW"),
                    fact("Weakest terminal", order[0]), fact("Its voltage at the largest load", float(top.magnitudes[terminals[order[0]]]), "pu", 4), fact("What sets the limit", cause)],
        "tables": [
            table("Voltages", [column("Terminal"), column("U", "kV", 2), column("Now", "pu", 4), column("At the largest load", "pu", 4), column("Fall per 1 % more load at the limit", "pu", 5)],
                  [(t, [t, float(kv[terminals[t]]), float(points[0][0].magnitudes[terminals[t]]), float(top.magnitudes[terminals[t]]), float(drop[terminals[t]] / 100)]) for t in order], "Weakest first."),
            table("Reactive limits on the way", [column("Load growth", "%", 2), column("Node"), column("Event")], [(None, [100 * p.growth, shot.node_ids[g], side[event]]) for p, g, event in events],
                  "Each machine at its limit stops supporting the voltage, and the curve gets steeper."),
        ],
        "charts": [chart("Voltage over load", axis("Load", "MW"), axis("Voltage", "pu"), [(name, load, magnitudes[:, node]) for node, name in curve_nodes.items()])],
        "messages": ["Voltages alone do not warn you: with capacitors or strong regulation they can look normal shortly before the collapse"],
        "working": ["F(x, growth) = 0 with the load S = S0 (1 + growth)", "One more equation fixes the step length along the curve, so the Jacobian stays regular at the nose"],
        "assumptions": ASSUMPTIONS,
    }


__all__ = ["voltage_stability_study"]
