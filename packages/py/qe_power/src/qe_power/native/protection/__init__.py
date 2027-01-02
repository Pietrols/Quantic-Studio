"""Overcurrent coordination (WP-3.25): operating times, grading margins and time-current curves.

for every pair (primary, backup, fault place):
    current through each device for a three-phase fault at the place
    margin at that current = t_backup - t_primary
    smallest margin at any lower current, with both currents falling together
Two curves can grade at the largest fault current and still cross at a smaller one, so one point is not enough.
"""
import numpy as np
from scipy.optimize import minimize_scalar

from qe_power.native.core.equipment import resolve
from qe_power.native.guard import below
from qe_power.native.study import axis, chart, column, table

from .anywhere import amperes, with_relay_switches
from .curves import operating_time, slowest_time, with_settings
from .differential import ends_of, quantities, threshold
from .distance import circle, shown
from .operation import measure, operate
from .through import ThroughFault

POINTS = 200  # currents tried inside each region between two settings
ASSUMPTIONS = ["Grading of pairs: three-phase faults only; load current is neglected and the current transformers are ideal",
               "The margin is between relay times. It must cover breaker opening, overshoot, relay and transformer errors, and safety",
               "Curves are the standard equations. Compare with the maker's data before a setting is applied"]


def _regions(primary, backup, through_primary, through_backup):
    """Shares of the fault current between which no device starts, stops or changes from its curve to its instantaneous element."""
    edges = {1.0}
    for device, through in ((primary, through_primary), (backup, through_backup)):
        for setting in (device["pickup_a"], device["instantaneous_a"], *((p["amperes"] for p in [*device["points"], *(device.get("clearing_points") or [])]) if device["curve"] == "points" else ())):
            if setting is not None and through > setting:
                edges.add(setting / through)
    edges = sorted(edges)
    return list(zip(edges, edges[1:], strict=False))


def smallest_margin(primary, backup, through_primary, through_backup):
    """(seconds, primary current in A, end of the region in A) over all fault levels up to the calculated one.

    Whether each device operates can only change at a setting. So the settings cut the range into regions, one look inside
    a region decides it, and no region is too narrow to be found. Minus infinity: the backup trips where the primary does
    not, between the two currents. None: the backup never operates.
    """
    worst = None

    def margin(share):
        return operating_time(backup, share * through_backup) - slowest_time(primary, share * through_primary)

    def consider(value, low, high):
        nonlocal worst
        if worst is None or value < worst[0]:
            worst = float(value), float(low * through_primary), float(high * through_primary)

    for low, high in _regions(primary, backup, through_primary, through_backup):
        middle = (low + high) / 2
        first, second = slowest_time(primary, middle * through_primary), operating_time(backup, middle * through_backup)
        if second is None:
            continue  # the backup does not see these faults, so it cannot trip first
        if first is None:
            if worst is None or worst[0] > -np.inf:
                consider(-np.inf, low, high)
            else:  # neighbouring regions with the same fault are one range
                worst = worst[0], min(worst[1], float(low * through_primary)), max(worst[2], float(high * through_primary))
            continue
        # Inside a region both curves are smooth. The ends are approached from inside, because a setting belongs to one side only.
        inset = (high - low) * 1e-9
        shares = np.geomspace(low + inset, high - inset, POINTS)
        margins = [margin(share) for share in shares]
        k = int(np.argmin(margins))
        consider(margins[k], shares[k], shares[k])
        if 0 < k < POINTS - 1:
            best = minimize_scalar(margin, bounds=(shares[k - 1], shares[k + 1]), method="bounded", options={"xatol": 1e-12})
            consider(best.fun, best.x, best.x)
    first, second = slowest_time(primary, through_primary), operating_time(backup, through_backup)
    if second is not None:  # the calculated fault itself, where a setting may be met exactly
        consider(-np.inf if first is None else second - first, 1.0, 1.0)
    return worst


WINDINGS = ("hv", "lv", "tv")
VERDICTS = {"selective": "only the nearest relays open", "margin_short": "the next relay follows too soon", "not_selective": "a relay farther away opens",
            "not_cleared": "the fault is not cleared", "no_current": "no current"}
KINDS = {"three_phase": "three-phase", "phase_to_phase": "phase to phase", "phase_to_earth": "phase to earth", "two_phase_to_earth": "two phases to earth"}
OPERATION = ["Order of tripping: load current is neglected, current transformers are ideal, and a relay falls back at once when its current drops below the setting",
             "Order of tripping: motors no longer feed the fault, because their current dies away before a relay with time delay acts. An instantaneous element can see more than given here",
             "Order of tripping: a breaker interrupts at the end of its opening time"]
DISTANCE = ["Distance elements: mho circles through the relay; all six loops measure at the same time, without phase selection",
            "Distance elements: the voltage before the fault gives the direction, as the memory of a relay does, and for unequal phases the negative sequence as well. Reach is in ohm on the primary side. The line in the R-X diagram is drawn at 20 degC",
            "Distance elements: load, errors of transformers and line data, power swings and the coupling of parallel lines are left out. The 15 to 20 % margin of zone 1 has to cover them"]


DIRECTION = ["Directional elements: phase currents against the voltage between the other two phases; below 1 % the voltage before the fault is used. The smallest voltage that a real relay needs is left out",
             "Directional elements: the grading of pairs compares curves only and does not know about direction. Use faults for that"]
DIFFERENTIAL = ["Differential zones: current transformer errors, inrush and compensation of the charging current are left out. A tap changer away from its middle position gives a real difference current"]
HEAT = ["Thermal limits: all heat stays in the conductor, which is true for short times and on the safe side for long ones"]


POINTS_NOTE = ["Curves from points: straight lines on logarithmic scales between the points of the data sheet. Temperature and load before the fault are left out",
               "Curves from points: a current-limiting fuse lets less heat through than its current and time say. Below the shortest time of the data this is not known, so the heat given here is on the safe side",
               "Grading with a slow edge: the latest time of the near device against the earliest of the far one"]
PASS = ["Currents that must pass: each point alone, without what flowed before. A directional element sees a load with a lag of 0 to 90 degrees in its direction of flow",
        "Currents that must pass: whether a zone holds during an inrush rests on the statement that its relay has a harmonic restraint. The restraint is not calculated"]


def _passing(command, faults, model, violations):
    """(tables, open checks): does anything of the same element trip for a current that is no fault? What the data cannot answer stays open."""
    rows, unsure = [], {}

    def judge(load, element, name, part, amperes, lasts, acts, answer, missing=None):
        rows.append((element, [load["name"], name, part, amperes, lasts, acts, answer]))
        if answer == "no":
            violations.append({"element_id": element, "kind": f"{name} trips during {load['name']}", "value": acts, "limit": lasts, "unit": "s"})
        if missing:
            unsure.setdefault(f"Not verified: {name} during {load['name']}, {missing}", None)

    for load in command.get("must_pass", []):
        level = faults.level({"id": load["name"], **load}, model)
        for d in [d for d in command["devices"] if d["element_id"] == load["element_id"]]:
            ratio, same = level / faults.level(d, model), d["side"] == load["side"]  # the same power at the voltage of the device
            if not same and load.get("other_side") == "nothing":
                continue  # no current, nothing to judge
            inward = None if load.get("flows") is None else (load["flows"] == "in") == same

            def answer(stage, amperes, lasts):
                """(seconds, answer, what is missing)"""
                acts = operating_time(stage, amperes)
                if acts is None or acts > lasts:
                    return acts, "yes", None
                if not stage.get("direction"):
                    return acts, "no", None
                if stage.get("curve_of") == "earth":
                    return acts, "open", "the direction of its residual current is not known"
                if inward is None:
                    return acts, "open", "no direction of flow is given"
                if stage["direction"]["angle_degree"] < 0:
                    return acts, "open", "its characteristic angle is below 0 degrees"
                return acts, "no" if inward == (stage["direction"]["looks"] == "forward") else "yes, flows the other way", None

            for point in load["points"]:
                if d["curve"] is not None:
                    acts, text, missing = answer(d, point["amperes"] * ratio, point["seconds"])
                    judge(load, d["element_id"], d["name"], "phase", point["amperes"] * ratio, point["seconds"], acts, text, missing)
                if d.get("earth"):
                    residual = load.get("residual_a")
                    # The windings of a transformer need not pass on a residual current, whatever their voltages (Codex, review of PR 129).
                    # A line or cable carries the same one at both ends.
                    if residual is None or (residual > 0 and not same and d["side"] in WINDINGS):
                        judge(load, d["element_id"], d["name"], "earth", None, point["seconds"], None, "open", "no residual current is given" if residual is None else "its residual current at the other winding is not known")
                    else:
                        acts, text, missing = answer({**d["earth"], "curve_of": "earth"}, residual, point["seconds"])
                        judge(load, d["element_id"], d["name"], "earth", residual, point["seconds"], acts, text, missing)
                if d.get("distance"):
                    judge(load, d["element_id"], d["name"], "distance", point["amperes"] * ratio, point["seconds"], None, "open", "the impedance of a load is not checked against the zones")
        for zone in [zone for zone in command.get("differentials", []) if zone["element_id"] == load["element_id"]]:
            reference = faults.level({"id": zone["id"], "element_id": zone["element_id"], "side": "hv" if load["side"] in ("hv", "lv", "tv") else "from"}, model)
            for point in load["points"]:
                amperes = point["amperes"] * level / reference
                if load.get("other_side") is None:
                    judge(load, zone["element_id"], zone["name"], "differential", amperes, point["seconds"], None, "open", "it is not said what leaves at the other side")
                elif load["other_side"] == "same_power" or amperes <= threshold(zone, amperes / 2) or zone["time_s"] > point["seconds"]:
                    judge(load, zone["element_id"], zone["name"], "differential", amperes, point["seconds"], None, "yes")
                else:  # everything is difference, and half of it is bias
                    judge(load, zone["element_id"], zone["name"], "differential", amperes, point["seconds"], zone["time_s"], "yes, by its restraint" if zone.get("inrush_restraint") else "no")
    return [table("Currents that must pass", [column("Current"), column("Device"), column("Element of it"), column("At the device", "A", 0), column("Lasts", "s"), column("Would act after", "s"), column("Passes")], rows,
                  "A dash means that it never acts at this current. Open: the command does not say enough, see the messages.")] if rows else [], list(unsure)


def _gaps(operations, devices):
    """Devices that act at a current for which nothing in their data says that it stops."""
    return list(dict.fromkeys(f"Not verified: {o['fault']['name']}, {_name(devices[name])} acts, but its slow edge starts at a larger current, so nothing assures that it clears"
                              for o in operations for trips in o["orders"] for name, (_, _, opened) in trips.items() if opened is None))


def _beyond(command, operations):
    """Currents above the last point of a data sheet curve."""
    found = []
    for d in command["devices"]:
        for stage, k in ((d, 0), (d.get("earth"), 1)):
            if stage and stage["curve"] == "points":
                most = max((amperes(o["through"].get((d["element_id"], d["side"]), np.zeros(3)))[k] for o in operations if o["verdict"] != "no_current"), default=0)
                if most > stage["points"][-1]["amperes"] * (1 + 1e-9):
                    found.append(f"{d['name']}: {most:.0f} A is beyond the last point of its curve, so its last time is used")
    return found


def protection_study(model, command, grid_ids, progress):
    command = command | {"devices": [with_settings(d) for d in command["devices"]]}
    everyone = [*command["devices"], *(end for zone in command.get("differentials", []) for end in ends_of(model, zone, grid_ids))]
    model = with_relay_switches(model, everyone)
    # Motors count for the grading of pairs only. Without pairs nobody needs their short-circuit data.
    feeding = model if command["pairs"] else model | {"asynchronous_machines": [motor | {"out_of_service": True} for motor in model["asynchronous_machines"]]}
    faults, devices = ThroughFault(feeding, command, grid_ids), {d["id"]: d for d in everyone}
    times, grading, violations, solved = [], [], [], {}
    places = list(dict.fromkeys(pair["fault_terminal_id"] for pair in command["pairs"]))
    for k, place in enumerate(places, 1):
        solved[place] = faults.at(place)
        for d in [d for d in command["devices"] if d["curve"] is not None]:
            amperes = solved[place][1].get((d["element_id"], d["side"]), 0.0) * 1000
            relay = operating_time(d, amperes)
            times.append((d["element_id"], [d["name"], place, solved[place][0], amperes, amperes / d["pickup_a"], relay, None if relay is None or (done := slowest_time(d, amperes)) is None else done + d["breaker_s"]]))
        progress(k, len(places) + len(command.get("faults", [])), place)
    for pair in command["pairs"]:
        first, second = devices[pair["primary_id"]], devices[pair["backup_id"]]
        currents = [solved[pair["fault_terminal_id"]][1].get((d["element_id"], d["side"]), 0.0) * 1000 for d in (first, second)]
        t1, t2 = slowest_time(first, currents[0]), operating_time(second, currents[1])
        worst, needed, name = smallest_margin(first, second, *currents), command["margin_s"], f"{first['id']} / {second['id']}"
        if t1 is None or t2 is None:
            silent = first if t1 is None else second
            gap = t1 is None and operating_time(first, currents[0]) is not None  # between both edges
            verdict = f"{silent['name']} acts, but nothing assures that it clears" if gap else f"{silent['name']} does not operate"
            violations.append({"element_id": silent["element_id"], "kind": f"{'clearing is not assured' if gap else 'does not operate'}: {name}", "value": None, "limit": needed, "unit": "s"})
        elif below(worst[0], needed):
            crossed = worst[0] == -np.inf
            verdict = f"backup alone operates from {worst[1]:.4g} to {worst[2]:.4g} A in the primary" if crossed else "margin too short"
            violations.append({"element_id": second["element_id"], "kind": f"grading margin: {name}", "value": None if crossed else worst[0], "limit": needed, "unit": "s"})
        else:
            verdict = "graded"
        least = (None, None) if worst is None else (worst[0] if np.isfinite(worst[0]) else None, worst[1])
        grading.append((first["element_id"], [first["name"], second["name"], pair["fault_terminal_id"], t1, t2, None if None in (t1, t2) else t2 - t1, *least, needed, verdict]))
    operations, notes = [], list(faults.notes)
    for k, fault in enumerate(command.get("faults", []), len(places) + 1):
        operations.append(operate(model, command, fault, grid_ids, everyone))
        notes += [n for n in operations[-1]["notes"] if n not in notes]
        progress(k, len(places) + len(command["faults"]), fault["name"])
    passing, unsure = _passing(command, faults, model, violations)
    unsure = [*_gaps(operations, devices), *unsure]
    order = _operation_tables(command, devices, operations, violations) if operations else []
    return {
        "method": "iec60255_ieee_curves", "limits_checked": bool(command["pairs"] or operations or passing) and not unsure, "violations": violations,
        **({"relay_operations": [_operation(o, devices) for o in operations], } if operations else {}),
        "messages": [*unsure, *_messages(operations, devices), *_only_with_first(command, operations), *_beyond(command, operations)],
        "tables": [*order, *passing, *([
            table("Grading", [column("Primary"), column("Backup"), column("Fault at"), column("Primary relay", "s"), column("Backup relay", "s"), column("Margin at the fault current", "s"),
                              column("Smallest margin", "s"), column("at primary current", "A", 0), column("Needed", "s"), column("Verdict")], grading,
                  "The smallest margin is searched over all fault levels up to the calculated one, separately between every two settings."),
            table("Operating times", [column("Device"), column("Fault at"), column("Fault current", "kA"), column("Through the device", "A", 0), column("Multiple of setting", "", 2),
                                      column("Relay time", "s"), column("With breaker", "s")], times, "A dash means that the device does not operate, or in the last column that nothing assures its clearing."),
        ] if command["pairs"] or not (operations or passing) else [])],
        "charts": [*([_curves(faults, model, command, solved)] if command.get("withstands") or command.get("must_pass") or any(d["curve"] is not None for d in command["devices"]) else []), *([_curves(faults, model, command, {}, True)] if any(d.get("earth") for d in command["devices"]) else []), *_planes(model, command, operations)],
        "working": ["IEC curves: t = TMS k / ((I / Is)^p - 1)", "North American curves: t = TD / 7 (A / ((I / Is)^p - 1) + B)",
                    *(["Phase loop: Z = (Va - Vb) / (Ia - Ib)", "Earth loop: Z = Va / (Ia + k0 3 I0), k0 = (Z0 - Z1) / (3 Z1)", "Mho zone: |Z - R/2| <= |R|/2"] if any(d.get("distance") for d in command["devices"]) else []),
                    *(["Differential zone: difference = |sum of I|, bias = half the sum of |I|, for every phase"] if command.get("differentials") else []),
                    *(["Heat: sum of I^2 x time over the steps until the fault is cleared, against ka^2 x seconds"] if command.get("withstands") else [])], "assumptions": [*ASSUMPTIONS, *(OPERATION if operations else []), *(DISTANCE if any(d.get("distance") for d in command["devices"]) else []),
                        *(DIRECTION if any(d.get("direction") or (d.get("earth") or {}).get("direction") for d in command["devices"]) else []),
                        *(DIFFERENTIAL if command.get("differentials") else []), *(HEAT if command.get("withstands") else []),
                        *(POINTS_NOTE if any("points" in (d["curve"], (d.get("earth") or {}).get("curve")) for d in command["devices"]) else []), *(PASS if command.get("must_pass") else [])],
    }, notes


def _place(fault):
    if fault.get("side"):
        return f"{fault['element_id']}, {fault['side'].upper()} terminals"
    return fault["element_id"] if fault["position_percent"] is None else f"{fault['element_id']}, {fault['position_percent']:g} %"


def _operation_tables(command, devices, operations, violations):
    """The verdict of each fault and the relays in the order in which they open. Adds what is wrong to the violations."""
    verdicts, rows, needed = [], [], command["margin_s"]
    for o in operations:
        fault, least = o["fault"], min(o["margins"], key=lambda m: m[2], default=None)
        verdicts.append((fault["element_id"], [fault["name"], _place(fault), KINDS[fault["fault_type"]], o["ka"], o["cleared"], None if least is None else least[2], needed, VERDICTS[o["verdict"]]]))
        for number, trips in enumerate(o["orders"], 1):
            for name, (stage, relay, opened) in sorted(trips.items(), key=lambda item: item[1][1]):
                d = devices[name]
                phase, earth = amperes(o["through"].get((d["element_id"], d["side"]), np.zeros(3)))
                rows.append((d["element_id"], [fault["name"], str(number), _name(d), stage.replace("_", " "), earth if stage == "earth" else phase, relay, opened, "yes" if name in o["nearest"] else "no"]))
        for limit, can, normal, backup in _heats(o):
            if normal is not None and normal > can:
                violations.append({"element_id": limit["element_id"], "kind": f"{fault['name']}: heat in {limit['element_id']} until the fault is cleared", "value": normal, "limit": can, "unit": "kA2 s"})
            if limit.get("with_backup") and not _survives(backup, can) and _survives(normal, can):
                violations.append({"element_id": limit["element_id"], "kind": f"{fault['name']}: heat in {limit['element_id']} when a first device fails{' has no end' if backup is None else ''}", "value": backup, "limit": can, "unit": "kA2 s"})
        if o["verdict"] == "not_cleared":
            violations.append({"element_id": fault["element_id"], "kind": f"{fault['name']}: not cleared", "value": None, "limit": needed, "unit": "s"})
        for name in o["orders"][0] if o["orders"] else ():
            if name not in o["nearest"]:
                violations.append({"element_id": devices[name]["element_id"], "kind": f"{fault['name']}: {_name(devices[name])} opens although it is not the nearest", "value": None, "limit": needed, "unit": "s"})
        for first, behind, margin in o["margins"]:
            if below(margin, needed):
                violations.append({"element_id": devices[behind]["element_id"], "kind": f"{fault['name']}: margin of {devices[behind]['name']} behind {devices[first]['name']}", "value": margin, "limit": needed, "unit": "s"})
    measured = [(d["element_id"], [o["fault"]["name"], d["name"], *_seen(d, o)]) for o in operations if o["verdict"] != "no_current" for d in command["devices"] if d.get("distance")]
    return [
        table("Verdict for each fault", [column("Fault"), column("Place"), column("Type"), column("Fault current", "kA"), column("Cleared after", "s"), column("Smallest margin", "s"), column("Needed", "s"), column("Verdict")], verdicts,
              "The margin is the time between a relay and the next one behind it, if the first one fails."),
        table("Order of tripping", [column("Fault"), column("Order"), column("Relay"), column("Element"), column("Current at the start", "A", 0), column("Relay time", "s"), column("Breaker open", "s"), column("Nearest")], rows,
              "Order 1 opens for this fault. Order 2 opens when the relays of order 1 fail, order 3 when those of order 2 fail as well."),
        *([table("What the distance relays measure", [column("Fault"), column("Relay"), column("Loop"), column("R", "ohm"), column("X", "ohm"), column("Z", "ohm"), column("Direction"), column("Zone"), column("Zone time", "s")], measured,
                 "At the start of the fault, with every breaker closed. The loop is the one with the smallest impedance inside the first zone that sees the fault, or the smallest of all.")] if measured else []),
        *_zone_table(command, operations), *_heat_table(command, operations),
    ]


def _name(device):
    return f"{device['name']}, {device['element_id']} {device['side'].upper()}" if device.get("zone") else device["name"]


def _zone_table(command, operations):
    rows = []
    for o in operations:
        for zone in command.get("differentials", []) if o["verdict"] != "no_current" else ():
            difference, bias = quantities(o["place"], zone)
            k = max(range(3), key=lambda n: difference[n] / threshold(zone, bias[n]))
            rows.append((zone["element_id"], [o["fault"]["name"], zone["name"], "abc"[k], float(difference[k]), float(bias[k]), threshold(zone, bias[k]), "yes" if difference[k] > threshold(zone, bias[k]) else "no"]))
    return [table("What the differential zones measure", [column("Fault"), column("Zone"), column("Phase"), column("Difference", "A", 0), column("Bias", "A", 0), column("Needed to trip", "A", 0), column("Trips")], rows,
                  "At the start of the fault, in the phase that is closest to a trip. Currents of a transformer are taken to the HV side, without the zero sequence.")] if rows else []


def _heats(operation):
    """(limit, what it can take, heat as planned, heat when one of the first devices fails) in kA2 s. None: the current never stops."""
    return [(limit, limit["ka"] ** 2 * limit["seconds"], planned, backup) for limit, planned, backup in operation["heat"]]


def _survives(heat, can):
    return heat is not None and heat <= can


def _heat_table(command, operations):
    rows = []
    for o in operations:
        for limit, can, normal, backup in _heats(o):
            say = ["not cleared" if h is None else "yes" if h <= can else "no" for h in (normal, backup)]
            rows.append((limit["element_id"], [o["fault"]["name"], limit["element_id"], normal, backup, can, None if normal is None else 100 * normal / can, *say]))
    return [table("Heat until the fault is cleared", [column("Fault"), column("Element"), column("I2t", "kA2 s"), column("If a first device fails", "kA2 s"), column("Can take", "kA2 s"), column("Used", "%", 0), column("Survives"), column("Survives a failure")], rows,
                  "The largest phase current, step by step while breakers open. A dash means that the current never stops. The failure: one of the devices that open first, the one that is worst for the element. All ends of a zone fail together.")] if rows else []


def _only_with_first(command, operations):
    """Elements that the command does not ask to survive a failure, and that would not."""
    return [f"{o['fault']['name']}: {limit['element_id']} survives only if every device that opens first works" for o in operations for limit, can, normal, backup in _heats(o)
            if not limit.get("with_backup") and _survives(normal, can) and not _survives(backup, can)]  # no end is the worst heat (Codex, review of PR 135)


def _seen(device, operation):
    found = shown(device["distance"], measure(operation["place"], device))
    if found is None:
        return ["no current", None, None, None, "", "none", None]
    loop, z, forward, zone = found
    return [loop, z.real, z.imag, abs(z), {True: "forward", False: "reverse", None: "not clear"}[forward], "none" if zone is None else str(zone + 1), None if zone is None else device["distance"]["zones"][zone]["time_s"]]


def _planes(model, command, operations):
    """One R-X diagram per distance relay: its zones, the line it protects, and what it measures for each fault."""
    charts = []
    for d in command["devices"]:
        element = d.get("distance")
        if not element:
            continue
        series = [(f"Zone {n}", *circle(zone, element)) for n, zone in enumerate(element["zones"], 1)]
        line = next((row for row in model["lines"] if row["id"] == d["element_id"]), None)
        if line is not None:
            data = resolve(model, "lines", line)
            if data.get("r_pu") is not None:  # imported lines have no length that means anything
                level = next(t["nominal_kv"] for t in model["terminals"] if t["id"] == line["from"]["terminal"])
                z = complex(data["r_pu"], data["x_pu"]) * level ** 2 / model["base_mva"]
            else:
                z = complex(data["r_ohm_per_km"], data["x_ohm_per_km"]) * data["length_km"]
            z /= data.get("parallel", 1)
            series.append((f"Line {line['name']}", [0, z.real], [0, z.imag]))
        plane = chart(f"R-X diagram of {d['name']}", axis("Resistance", "ohm"), axis("Reactance", "ohm"), series) | {"equal": True}
        for o in operations:
            found = shown(element, measure(o["place"], d)) if o["verdict"] != "no_current" else None
            if found:
                plane["series"].append({"name": o["fault"]["name"], "x": [found[1].real], "y": [found[1].imag], "points": True})
        charts.append(plane)
    return charts


def _operation(o, devices):
    fault = o["fault"]
    return {"fault_id": fault["id"], **({"side": fault["side"]} if fault.get("side") else {}), **{k: fault[k] for k in ("name", "element_id", "position_percent", "fault_type")}, "verdict": o["verdict"], "fault_ka": o["ka"], "cleared_s": o["cleared"],
            "trips": [{"device_id": devices[name]["zone"]["id"] if devices[name].get("zone") else name, "element_id": devices[name]["element_id"], "side": devices[name]["side"], "order": number, "stage": stage, "relay_s": float(relay), "open_s": None if opened is None else float(opened), "nearest": name in o["nearest"]}
                      for number, trips in enumerate(o["orders"], 1) for name, (stage, relay, opened) in sorted(trips.items(), key=lambda item: item[1][1])]}


def _messages(operations, devices):
    found = []
    for o in operations:
        name = o["fault"]["name"]
        if o["bare"]:
            found.append(f"{name}: no relay stands between the fault and {', '.join(o['bare'])}")
        acted = {(devices[d]["element_id"], devices[d]["side"]) for d in (o["orders"][0] if o["orders"] else ())}
        # Either end of an element is enough, except on the one with the fault in it, where both ends feed it.
        split, waiting = o["fault"]["element_id"] if o["fault"]["position_percent"] is not None or o["fault"].get("side") else None, {}
        for d in sorted(o["nearest"], key=lambda d: devices[d]["name"]):
            element, side = devices[d]["element_id"], devices[d]["side"]
            if (element, side) not in acted and (element == split or not any(element == other for other, _ in acted)):
                waiting.setdefault((element, side if element == split else None), []).append(_name(devices[d]))
        silent = [" or ".join(names) for names in waiting.values()]
        # A source without any relay already explains why the fault goes on; which other relay should act then has no answer.
        if silent and not o["bare"] and o["verdict"] == "not_cleared":
            found.append(f"{name}: {', '.join(silent)} should open and does not")
        found += [f"{name}: nothing clears the fault if {devices[d]['name']} fails" for d in o["alone"]]
        if o["live"]:
            found.append(f"{name}: the current has stopped, but the place is still under voltage")
    return found


def _curves(faults, model, command, solved, earth=False):
    """Every curve on one voltage, up to the largest current any device sees."""
    # The earth element is a device of its own: nothing of the phase settings, such as a slow edge, belongs to it (Codex, review of PR 129).
    chosen = [{k: d[k] for k in ("id", "name", "element_id", "side")} | d["earth"] for d in command["devices"] if d.get("earth")] if earth else [d for d in command["devices"] if d["curve"] is not None]
    limits = [] if earth else [{"id": f"limit {n}", "limit": w, **w} for n, w in enumerate(command.get("withstands", []))]
    passing = [] if earth else [{"id": f"pass {n}", **load} for n, load in enumerate(command.get("must_pass", []))]
    levels = {d["id"]: faults.level(d, model) for d in [*chosen, *limits, *passing]}
    reference = min(levels.values())
    series = []
    for d in chosen:
        largest = max([ka[1].get((d["element_id"], d["side"]), 0) * 1000 for ka in solved.values()] + [20 * d["pickup_a"]])
        currents, fast = list(np.geomspace(1.05 * d["pickup_a"], largest, 120)), d["instantaneous_a"]
        if fast is not None and fast < largest:  # the step to the instantaneous element is upright
            currents = sorted([*currents, fast * (1 - 1e-9), fast])
        if d["curve"] == "points":
            edges = [d["points"], *([d["clearing_points"]] if d.get("clearing_points") else [])]
            for name, edge in zip((d["name"], f"{d['name']}, cleared"), edges, strict=False):
                line = [(p["amperes"], p["seconds"]) for p in edge] + ([(largest, edge[-1]["seconds"])] if largest > edge[-1]["amperes"] else [])
                series.append((name, [i * levels[d["id"]] / reference for i, _ in line], [t for _, t in line]))
            continue
        points = [(i, operating_time(d, i)) for i in currents]
        shown = [(i * levels[d["id"]] / reference, max(t, 0.01)) for i, t in points if t is not None and t <= 1000]
        series.append((d["name"], [i for i, _ in shown], [t for _, t in shown]))
    for w in limits:  # what the element can take: I2t is constant
        spans = np.geomspace(0.01, 100, 60)[::-1]
        series.append((f"Limit of {w['element_id']}", [float(1000 * w["ka"] * np.sqrt(w["seconds"] / t) * levels[w["id"]] / reference) for t in spans], [float(t) for t in spans]))
    drawn = chart("Time-current curves of the earth elements" if earth else "Time-current curves", axis(f"Current at {reference:g} kV", "A", True), axis("Relay time", "s", True), series)
    for load in passing:
        drawn["series"].append({"name": load["name"], "x": [p["amperes"] * levels[load["id"]] / reference for p in load["points"]], "y": [p["seconds"] for p in load["points"]], "points": True})
    return drawn
