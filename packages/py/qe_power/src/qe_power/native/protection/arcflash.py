"""Incident energy of an arc (WP-3.25).

Equations and constants: Das, Arc Flash Hazard Analysis and Mitigation, 2nd ed (2021), equations 1.10 to 1.16, printed
pages 18 to 20, and the distance exponents of Table 1.7, page 20. Read on the page images. These are the IEEE 1584
equations of 2002. The 2018 edition replaced them; its coefficients come from a standard we do not own (decision D18).
"""
import math

from qe_power.native.study import StudyError, column, table

from .curves import operating_time
from .through import ThroughFault

# Distance exponent by voltage class (up to 1 kV, up to 5 kV, up to 15 kV). None: the table has no entry.
EXPONENT = {"open_air": (2.0, 2.0, 2.0), "switchgear": (1.473, 0.973, 0.973), "mcc_panel": (1.641, None, None), "cable": (2.0, 2.0, 2.0)}
WHOLE = 0.95  # share of the fault current above which one device is taken to clear the arc on its own
WARNING = "IEEE 1584 of 2002 was replaced in 2018. Use these values to compare options, not to choose protective clothing or to print warning labels"


def arcing_current(bolted_ka, kv, gap_mm, box):
    """Equations 1.10 (below 1 kV) and 1.11."""
    lg = math.log10(bolted_ka)
    if kv >= 1:
        return 10 ** (0.00402 + 0.983 * lg)
    return 10 ** ((-0.097 if box else -0.153) + 0.662 * lg + 0.0966 * kv + 0.000526 * gap_mm + 0.5588 * kv * lg - 0.00304 * gap_mm * lg)


def normalised_energy(arc_ka, gap_mm, box, earthed):
    """J/cm2 at 610 mm after 0.2 s, equation 1.12."""
    return 10 ** ((-0.555 if box else -0.792) + (-0.113 if earthed else 0) + 1.081 * math.log10(arc_ka) + 0.0011 * gap_mm)


def scale(kv):
    """4.184 Cf of equation 1.13."""
    return 4.184 * (1.0 if kv > 1 else 1.5)


def incident_energy(normalised, kv, seconds, distance_mm, exponent):
    return scale(kv) * normalised * seconds / 0.2 * (610 / distance_mm) ** exponent


def boundary(normalised, kv, seconds, limit, exponent):
    """Equation 1.15: distance in mm where the energy falls to the limit."""
    return 610 * (scale(kv) * normalised * seconds / 0.2 / limit) ** (1 / exponent)


def lee_energy(kv, bolted_ka, seconds, distance_mm):
    """Equation 1.14, for any voltage."""
    return 2.142e6 * kv * bolted_ka * seconds / distance_mm ** 2


def _range_problem(kv, bolted, place):
    if not 0.208 <= kv <= 15:
        return f"{kv:g} kV is outside 0.208 to 15 kV"
    if not 0.7 <= bolted <= 106:
        return f"{bolted:.2f} kA is outside 0.7 to 106 kA"
    if not 13 <= place["gap_mm"] <= 152:
        return f"a gap of {place['gap_mm']:g} mm is outside 13 to 152 mm"
    if _exponent(place, kv) is None:
        return f"there is no distance exponent for {place['equipment']} at {kv:g} kV; choose switchgear"
    return None


def _exponent(place, kv):
    return EXPONENT[place["equipment"]][0 if kv <= 1 else 1 if kv <= 5 else 2]


def arc_flash_study(model, command, grid_ids, progress):
    faults, devices = ThroughFault(model, command, grid_ids), {d["id"]: d for d in command["devices"]}
    nominal = {t["id"]: t["nominal_kv"] for t in model["terminals"]}
    lee, limit, edge = command["method"] == "lee", command["limit_j_cm2"], command["boundary_j_cm2"]
    hertz = {g["id"]: g["frequency_hz"] for g in model["grids"]}
    cycle = {t["id"]: 1 / hertz[t["grid_id"]] for t in model["terminals"]}
    rows, steps, violations, partial = [], [], [], []
    for k, place in enumerate(command["locations"], 1):
        name, kv = place["terminal_id"], nominal[place["terminal_id"]]
        bolted, through = faults.at(name)
        if bolted == 0:
            raise StudyError(f"No source reaches {name}")
        problem = None if lee else _range_problem(kv, bolted, place)
        if problem:
            raise StudyError(f"{name}: {problem}. Lee's method has no such limits")
        box, exponent = place["equipment"] != "open_air", 2.0 if lee else _exponent(place, kv)
        arc = bolted if lee else arcing_current(bolted, kv, place["gap_mm"], box)
        device, worst, silent = devices.get(place["device_id"]), None, False
        if device is not None:
            share = through.get((device["element_id"], device["side"]), 0) * faults.level(device, model) / (bolted * kv)
            if share < WHOLE:
                partial.append(f"{name}: {device['name']} carries only {100 * share:.0f} % of the fault current. The other sources keep feeding the arc until their own devices open, so the energy can be higher than shown. Choose the device that opens last")
        # A weaker arc releases less energy per second but may burn longer, so 85 % is tried as well (page 18).
        for share in (1.0,) if lee else (1.0, 0.85):
            current = share * arc
            seen = None if device is None else through.get((device["element_id"], device["side"]), 0) * 1000 * current / bolted
            relay = place["clearing_s"] if device is None else operating_time(device, seen)
            if device is not None and relay is not None:
                relay = max(relay, cycle[name]) + device["breaker_s"]  # at least one cycle: private study notes, arc flash engine
            seconds = relay
            energy = distance = None
            if seconds is None:
                silent = True
            elif lee:
                energy, distance = lee_energy(kv, bolted, seconds, place["working_distance_mm"]), math.sqrt(2.142e6 * kv * bolted * seconds / edge)
            else:
                base = normalised_energy(current, place["gap_mm"], box, place["earthing"] == "earthed")
                energy = incident_energy(base, kv, seconds, place["working_distance_mm"], exponent)
                distance = boundary(base, kv, seconds, edge, exponent)
            steps.append((name, [name, 100 * share, current, seen, seconds, energy, distance]))
            if energy is not None and (worst is None or energy > worst[0]):
                worst = energy, distance, seconds, current
        if silent:  # one of the two arcs never clears, so no finite energy is on the safe side
            worst = None
            violations.append({"element_id": name, "kind": f"arc not cleared by {device['name']}", "value": None, "limit": limit or edge, "unit": "J/cm2"})
        elif limit is not None and worst[0] > limit:
            violations.append({"element_id": name, "kind": "incident energy", "value": worst[0], "limit": limit, "unit": "J/cm2"})
        energy, distance, seconds, arc = worst or (None,) * 4
        rows.append((name, [name, kv, bolted, arc, seconds, place["working_distance_mm"], energy, None if energy is None else energy / 4.184, distance, "not cleared" if silent else ""]))
        progress(k, len(command["locations"]), name)
    return {
        "method": command["method"], "limits_checked": limit is not None or bool(violations), "violations": violations,
        "messages": partial + ([] if lee else [WARNING]),
        "tables": [
            table("Incident energy", [column("Terminal"), column("U", "kV", 2), column("Bolted fault", "kA"), column("Arc", "kA"), column("Arcing time", "s"), column("Working distance", "mm", 0),
                                      column("Energy", "J/cm2", 1), column("Energy", "cal/cm2", 1), column("Arc flash boundary", "mm", 0), column("Remark")], rows, f"The boundary is where the energy falls to {edge:g} J/cm2."),
            table("Both arcs", [column("Terminal"), column("Share of the arcing current", "%", 0), column("Arc", "kA"), column("Through the device", "A", 0), column("Arcing time", "s"),
                                column("Energy", "J/cm2", 1), column("Boundary", "mm", 0)], steps, "The larger energy counts."),
        ],
        "working": ["E = 2.142e6 V Ibf t / D^2"] if lee else
                   ["Below 1 kV: lg Ia = K + 0.662 lg Ibf + 0.0966 V + 0.000526 G + 0.5588 V lg Ibf - 0.00304 G lg Ibf", "1 kV and above: lg Ia = 0.00402 + 0.983 lg Ibf", "lg En = K1 + K2 + 1.081 lg Ia + 0.0011 G", "E = 4.184 Cf En (t / 0.2) (610 / D)^x"],
        "assumptions": ["A relay needs at least one cycle, also when its instantaneous element picks up", "Three-phase arc fed at the full calculated current until the device clears it; the decay of motors and generators is ignored",
                        "The device sees the arcing current in the same proportion as the bolted fault current", *([] if lee else [WARNING])],
    }, faults.notes
