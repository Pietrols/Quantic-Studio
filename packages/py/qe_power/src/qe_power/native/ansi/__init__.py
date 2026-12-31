"""ANSI/IEEE fault duties (WP-3.27).

    for each of three networks: first cycle, interrupting, 30 cycles
        multiply the impedance of every rotating machine by the factor of that network
        E/Z       from the complex network
        X/R       from two separate networks, one of resistances and one of reactances
    first cycle    peak = sqrt(2) (1 + sin(phi) exp(-(phi + pi/2) R/X)) E/Z,  phi = atan(X/R)
    interrupting   duty = MF E/Z,  MF = sqrt(1 + 2 exp(-4 pi C / (X/R))) / S,  not below 1
    low voltage    duty = MF E/Z of the first cycle,  MF = peak factor of the network over that of the breaker test

Sources: Das (2021), Table 5.1 (page 135), section 5.5 and equation 5.7 (pages 136 to 138), Tables 7.7 and 7.8 (pages 233
and 234) for the test X/R of low-voltage breakers. Das (2002), equations 7.1, 7.4 to 7.6, sections 5.2 (ratio S), 7.5.6 and
7.11. The factors for faults close to generators are printed only as curves. The factor for remote sources used here is
never smaller, because it leaves out the decay of the alternating current.
"""
import math
from dataclasses import replace

from qe_core.validation import diagnostic

from qe_power.native.core.equipment import need, resolve
from qe_power.native.guard import above
from qe_power.native.protection.through import ThroughFault
from qe_power.native.study import StudyError, column, table

# (first cycle, interrupting) for motors by size class; None: does not feed that network. Das (2021) Table 5.1.
MOTOR = {"large": (1.0, 1.5), "medium": (1.2, 3.0), "small": (1.67, None)}
# Rated interrupting time in cycles: (contact parting time in cycles, S). Das (2002) section 5.2.
BREAKER = {2: (1.5, 1.3), 3: (2.0, 1.2), 5: (3.0, 1.1), 8: (4.0, 1.0)}
# X/R of the test circuit of low-voltage breakers. Das (2021) pages 233 and 234.
TEST_XR = {"power": 6.59, "molded_above_20ka": 4.9, "molded_10_to_20ka": 3.18, "molded_below_10ka": 1.73}
HORSEPOWER_MW = 0.0007457  # by definition 550 foot-pounds per second, which is 745.7 W
ASSUMPTIONS = [
    "Three-phase faults. Every motor element counts as one machine; give a class where one element stands for a group of small motors",
    "Interrupting factors are those of remote sources. Close to generators the real factor is smaller, so the duty is on the safe side",
    "Generators keep their subtransient reactance after 30 cycles, because the network has no transient reactance. The real current is smaller",
    "Converters feed their limit current in the first two networks and do not enter X/R",
]


def peak_factor(xr):
    """Crest of the first cycle over the symmetrical rms current, Das (2002) equation 7.5."""
    if math.isinf(xr):
        return 2 * math.sqrt(2)
    angle = math.atan(xr)
    return math.sqrt(2) * (1 + math.sin(angle) * math.exp(-(angle + math.pi / 2) / xr)) if xr > 0 else math.sqrt(2)


def interrupting_factor(xr, cycles):
    parting, s = BREAKER[cycles]
    return max(1.0, math.sqrt(1 + 2 * math.exp(-4 * math.pi * parting / xr)) / s) if xr > 0 else 1.0


def low_voltage_factor(xr, kind):
    """Peak of the network over peak of the test, with the usual short form 1 + exp(-pi / (X/R))."""
    crest = [1 + math.exp(-math.pi / v) if v > 0 else 1.0 for v in (xr, TEST_XR[kind])]
    return max(1.0, crest[0] / crest[1])


def motor_class(data):
    """Size class from rating and speed. Two-pole motors move up a class at 250 hp, all others at 1000 hp."""
    mw, pairs = need(data, "rated_p_mw", "pole_pairs")
    horsepower = mw / HORSEPOWER_MW
    if horsepower < 50:
        return "small"
    return "large" if horsepower > (250 if pairs == 1 else 1000) else "medium"


def _factors(model, command):
    """{machine id: (first cycle, interrupting, 30 cycles)}, with an error per motor that cannot be classed."""
    given, found, errors = {m["motor_id"]: m["size"] for m in command["motor_classes"]}, {}, []
    for row in model["asynchronous_machines"]:
        if row.get("out_of_service"):
            continue
        try:
            size = given.get(row["id"]) or motor_class(resolve(model, "asynchronous_machines", row))
            found[row["id"]] = (*MOTOR[size], None)
        except ValueError as exc:
            errors.append(diagnostic("MISSING_FAULT_DATA", f"{row['id']}: {exc}. Give its data, or its class in the command", "asynchronous_machines", row["id"], "short_circuit"))
    for row in model["synchronous_machines"]:
        # A machine that draws power is a synchronous motor.
        found[row["id"]] = (1.0, 1.5, None) if (row.get("p_mw") or 0) < 0 else (1.0, 1.0, 1.0)
    return found, errors


def _network(model, command, grid_ids, factors, stage):
    def adjust(sources):
        kept = []
        for s in sources:
            factor = factors.get(s.id, (1.0, 1.0, 1.0))[stage]
            if s.kind == "static_generators":
                factor = 1.0 if stage < 2 else None
            if factor is not None:
                kept.append(s if s.z1 is None else replace(s, z1=s.z1 * factor, z2=s.z2 * factor))
        return kept
    return ThroughFault(model, command, grid_ids, adjust)


def ansi_study(model, command, grid_ids, progress):
    factors, errors = _factors(model, command)
    if errors:
        raise StudyError(diagnostics=errors)
    networks = [_network(model, command, grid_ids, factors, stage) for stage in range(3)]
    shot, cycles = networks[0].snapshot, command["breaker_cycles"]
    kv = {t: float(shot.nominal_kv[k]) for t, k in shot.terminal_to_node.items()}
    unknown = [t for t in command["terminal_ids"] or [] if t not in kv]
    if unknown:
        raise StudyError(f"Not in service in this study: {', '.join(unknown)}")
    rows, late, duties, notes = [], [], {}, []
    places = command["terminal_ids"] or list(kv)
    for number, name in enumerate(places, 1):
        (first, _), (later, _), (last, _) = (n.at(name) for n in networks)
        if first == 0:
            notes.append(f"No source reaches {name}")
            continue
        ratio, ratio_later = networks[0].x_over_r(name), networks[1].x_over_r(name) if later else None
        crest = peak_factor(ratio)
        duty = {"symmetrical": first, "peak": crest * first, "xr": ratio, "interrupting": None}
        factor = None
        if kv[name] > 1 and later:
            factor = interrupting_factor(ratio_later, cycles)
            duty["interrupting"] = factor * later
        duties[name] = duty
        rows.append((name, [name, kv[name], first, ratio, crest, duty["peak"], later if kv[name] > 1 else None, ratio_later if kv[name] > 1 else None, factor, duty["interrupting"]]))
        late.append((name, [name, last or None]))
        progress(number, len(places), name)
    checks, violations = _ratings(command, kv, duties)
    return {
        "method": "ansi_c37", "limits_checked": bool(command["breakers"]), "violations": violations, "messages": notes, "assumptions": ASSUMPTIONS,
        "tables": [
            table("Fault duties", [column("Terminal"), column("U", "kV", 2), column("First cycle E/Z", "kA"), column("X/R", "", 1), column("Peak factor"), column("Close and latch, peak", "kA"),
                                   column("Interrupting E/Z", "kA"), column("X/R interrupting", "", 1), column("Factor"), column("Interrupting duty", "kA")], rows,
                  f"Interrupting duty for breakers with {cycles} cycles interrupting time, above 1 kV. Low-voltage breakers are judged by the first cycle."),
            table("Breakers", [column("Breaker"), column("Terminal"), column("Check"), column("Duty", "kA"), column("Rating", "kA"), column("Used", "%", 1), column("Verdict")], checks),
            table("Currents after 30 cycles", [column("Terminal"), column("Current", "kA")], late, "For relays with time delay: motors are gone and the direct component has decayed."),
            table("Impedance factors", [column("Machine"), column("First cycle", "", 2), column("Interrupting", "", 2), column("30 cycles", "", 2)], [(k, [k, *v]) for k, v in factors.items()], "A dash means that the machine does not feed that network."),
        ],
        "working": ["Peak = sqrt(2) (1 + sin(phi) exp(-(phi + pi/2) R/X)) E/Z, phi = atan(X/R)", "Interrupting factor = sqrt(1 + 2 exp(-4 pi C / (X/R))) / S, at least 1",
                    f"Contact parting time C = {BREAKER[cycles][0]:g} cycles and S = {BREAKER[cycles][1]:g} for a {cycles}-cycle breaker",
                    "Low-voltage factor = (1 + exp(-pi / (X/R))) / (1 + exp(-pi / (X/R of the test))), at least 1"],
    }, networks[0].notes


def _ratings(command, kv, duties):
    checks, violations = [], []
    for b in command["breakers"]:
        duty = duties.get(b["terminal_id"])
        if duty is None:
            raise StudyError(f"{b['name']}: {b['terminal_id']} has no fault duty in this study; include the terminal")
        low = kv[b["terminal_id"]] <= 1
        if low != (b["low_voltage_kind"] is not None):
            raise StudyError(f"{b['name']}: choose a low-voltage kind for a breaker up to 1 kV, and none above")
        if low:
            compared = [("interrupting", low_voltage_factor(duty["xr"], b["low_voltage_kind"]) * duty["symmetrical"], b["interrupting_ka"])]
        else:
            compared = [("interrupting", duty["interrupting"], b["interrupting_ka"])]
            if b["close_latch_peak_ka"] is not None:
                compared.append(("close and latch, peak", duty["peak"], b["close_latch_peak_ka"]))
        for name, value, rating in compared:
            over = above(value, rating)
            checks.append((b["terminal_id"], [b["name"], b["terminal_id"], name, value, rating, 100 * value / rating, "too small" if over else "sufficient"]))
            if over:
                violations.append({"element_id": b["terminal_id"], "kind": f"{b['name']}: {name}", "value": float(value), "limit": rating, "unit": "kA"})
    return checks, violations
