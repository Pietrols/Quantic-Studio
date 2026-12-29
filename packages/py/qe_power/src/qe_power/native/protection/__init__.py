"""Overcurrent coordination (WP-3.25): operating times, grading margins and time-current curves.

for every pair (primary, backup, fault place):
    current through each device for a three-phase fault at the place
    margin at that current = t_backup - t_primary
    smallest margin at any lower current, with both currents falling together
Two curves can grade at the largest fault current and still cross at a smaller one, so one point is not enough.
"""
import numpy as np

from qe_power.native.study import axis, chart, column, table

from .curves import operating_time
from .through import ThroughFault

POINTS = 400  # currents tried between the setting current and the fault current
ASSUMPTIONS = ["Three-phase faults only; load current is neglected and the current transformers are ideal",
               "The margin is between relay times. It must cover breaker opening, overshoot, relay and transformer errors, and safety",
               "Curves are the standard equations. Compare with the maker's data before a setting is applied"]


def smallest_margin(primary, backup, through_primary, through_backup):
    """(seconds, primary current in A) over all fault levels up to the calculated one. None when the backup never operates."""
    worst = None
    for share in np.geomspace(1e-3, 1, POINTS):
        first, second = operating_time(primary, share * through_primary), operating_time(backup, share * through_backup)
        if second is None:
            continue  # the backup does not see this fault, so it cannot trip first
        margin = -np.inf if first is None else second - first
        if worst is None or margin < worst[0]:
            worst = float(margin), float(share * through_primary)
    return worst


def protection_study(model, command, grid_ids, progress):
    faults, devices = ThroughFault(model, command, grid_ids), {d["id"]: d for d in command["devices"]}
    times, grading, violations, solved = [], [], [], {}
    places = list(dict.fromkeys(pair["fault_terminal_id"] for pair in command["pairs"]))
    for k, place in enumerate(places, 1):
        solved[place] = faults.at(place)
        for d in command["devices"]:
            amperes = solved[place][1].get((d["element_id"], d["side"]), 0.0) * 1000
            relay = operating_time(d, amperes)
            times.append((d["element_id"], [d["name"], place, solved[place][0], amperes, amperes / d["pickup_a"], relay, None if relay is None else relay + d["breaker_s"]]))
        progress(k, len(places), place)
    for pair in command["pairs"]:
        first, second = devices[pair["primary_id"]], devices[pair["backup_id"]]
        currents = [solved[pair["fault_terminal_id"]][1].get((d["element_id"], d["side"]), 0.0) * 1000 for d in (first, second)]
        t1, t2 = operating_time(first, currents[0]), operating_time(second, currents[1])
        worst, needed, name = smallest_margin(first, second, *currents), command["margin_s"], f"{first['id']} / {second['id']}"
        if t1 is None or t2 is None:
            silent = first if t1 is None else second
            verdict = f"{silent['name']} does not operate"
            violations.append({"element_id": silent["element_id"], "kind": f"does not operate: {name}", "value": None, "limit": needed, "unit": "s"})
        elif worst[0] < needed:
            crossed = worst[0] == -np.inf
            verdict = "backup alone operates at a lower current" if crossed else "margin too short"
            violations.append({"element_id": second["element_id"], "kind": f"grading margin: {name}", "value": None if crossed else worst[0], "limit": needed, "unit": "s"})
        else:
            verdict = "graded"
        least = worst if worst and np.isfinite(worst[0]) else (None, worst[1] if worst else None)
        grading.append((first["element_id"], [first["name"], second["name"], pair["fault_terminal_id"], t1, t2, None if None in (t1, t2) else t2 - t1, *least, needed, verdict]))
    return {
        "method": "iec60255_ieee_curves", "limits_checked": bool(command["pairs"]), "violations": violations,
        "tables": [
            table("Grading", [column("Primary"), column("Backup"), column("Fault at"), column("Primary relay", "s"), column("Backup relay", "s"), column("Margin at the fault current", "s"),
                              column("Smallest margin", "s"), column("at primary current", "A", 0), column("Needed", "s"), column("Verdict")], grading,
                  "The smallest margin is searched over all fault levels up to the calculated one."),
            table("Operating times", [column("Device"), column("Fault at"), column("Fault current", "kA"), column("Through the device", "A", 0), column("Multiple of setting", "", 2),
                                      column("Relay time", "s"), column("With breaker", "s")], times, "A dash means that the device does not operate."),
        ],
        "charts": [_curves(faults, model, command, solved)],
        "working": ["IEC curves: t = TMS k / ((I / Is)^p - 1)", "North American curves: t = TD / 7 (A / ((I / Is)^p - 1) + B)"], "assumptions": ASSUMPTIONS,
    }, faults.notes


def _curves(faults, model, command, solved):
    """Every curve on one voltage, up to the largest current any device sees."""
    levels = {d["id"]: faults.level(d, model) for d in command["devices"]}
    reference = min(levels.values())
    series = []
    for d in command["devices"]:
        largest = max([ka[1].get((d["element_id"], d["side"]), 0) * 1000 for ka in solved.values()] + [20 * d["pickup_a"]])
        points = [(i, operating_time(d, i)) for i in np.geomspace(1.05 * d["pickup_a"], largest, 120)]
        shown = [(i * levels[d["id"]] / reference, max(t, 0.01)) for i, t in points if t is not None and t <= 1000]
        series.append((d["name"], [i for i, _ in shown], [t for _, t in shown]))
    return chart("Time-current curves", axis(f"Current at {reference:g} kV", "A", True), axis("Relay time", "s", True), series)
