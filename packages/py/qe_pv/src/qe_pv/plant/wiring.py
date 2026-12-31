"""Turns modules into strings, strings into inverter inputs, and measures the cables on the drawing.

    how many modules in series?     cold open-circuit voltage below the limit, warm and cold working voltage inside the tracking range
    which modules?                  along the rows, or up and down between them; never across areas that look elsewhere
    which input?                    strings in order, spread evenly over all inputs; one input holds only strings that look the same way
    how long are the cables?        measured on the plan along two right angles, plus the height, out and back
"""
import math
from dataclasses import dataclass, field

import numpy as np

# Resistivity of conductors in normal service, in ohm mm2/m: IEC 60364-5-52:2009, Annex G (1.25 times the value at 20 degC).
# Read in the words of a public user guide, not in the standard: docs/sources/entries/pv-plant-engine-2026-12-30.yaml.
CONDUCTORS = {"copper": 0.0225, "aluminium": 0.036}


class WiringError(ValueError):
    def __init__(self, message, element, field):
        super().__init__(message)
        self.element, self.field = element, field


@dataclass
class String:
    zone: int
    modules: list  # indices into the list of modules, in the order of the cable
    inverter: int = -1
    input: int = -1
    combiner: int = -1
    cable_m: float = 0.0  # one conductor, both ways together


@dataclass
class Inverter:
    zone: int
    kind: str
    place: tuple = (0.0, 0.0)
    strings: list = field(default_factory=list)
    cable_m: float = 0.0  # from the inverter to the meter, one way


@dataclass
class Combiner:
    zone: int
    inverter: int
    strings: list
    place: tuple = (0.0, 0.0)
    cable_m: float = 0.0  # to the inverter, both ways together


def resistance(cable, metres):
    """Ohm of a conductor in normal service."""
    return CONDUCTORS[cable["material"]] * metres / cable["mm2"]


def series_limits(module, inverter, open_cold, best_hot, best_cold):
    """(fewest, most, {reason: number}) modules in series. Voltages are those of one module at the design temperatures."""
    limit = min(inverter["v_dc_max_v"], module["v_system_max_v"])
    most = {"cold open-circuit voltage": math.floor(limit / open_cold + 1e-9), "cold working voltage": math.floor(inverter["v_mpp_max_v"] / best_cold + 1e-9)}
    fewest = math.ceil(inverter["v_mpp_min_v"] / best_hot - 1e-9)
    return fewest, most["cold open-circuit voltage"], most


def _order(modules, chosen, strategy):
    """Module numbers along the cable: a snake through the rows, or through the columns."""
    def place(m):
        x = modules[m]
        lane = round(x.v, 3)
        if strategy == "along":
            return x.table, lane, x.u
        return x.row, x.table, round(x.u, 3), lane

    ordered = sorted(chosen, key=place)
    lanes = {}
    for m in ordered:
        x = modules[m]
        lanes.setdefault((x.row, x.table, round(x.v, 3)) if strategy == "along" else (x.row, x.table, round(x.u, 3)), []).append(m)
    snake = []
    for k, key in enumerate(sorted(lanes)):
        snake += lanes[key][::-1] if k % 2 else lanes[key]
    return snake


def _way(a, b):
    """Cable length between two points: two right angles on the plan, and the height."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs((a[2] if len(a) > 2 else 0) - (b[2] if len(b) > 2 else 0))


def bridges(modules, chain):
    """Cable inside a string, in metres. Neighbours reach each other with their own leads. Every other step needs a cable: to another
    row, over an obstacle, to another area. Two modules of one row are neighbours when no third one fits between them."""
    metres = 0.0
    for a, b in zip((modules[m] for m in chain[:-1]), (modules[m] for m in chain[1:]), strict=True):
        up = abs(a.v - b.v)
        beside = math.sqrt(max(0.0, math.dist(a.centre, b.centre) ** 2 - up ** 2))
        room = min(a.width, a.height)
        if (a.segment, a.row) != (b.segment, b.row) or beside - a.width >= room or up - a.height >= room:
            metres += _way(a.centre, b.centre)
    return metres


def connect(design, modules, volts, light=None):
    """(strings, inverters, combiners, module numbers without a string).

    `volts[zone]` = (cold open-circuit, warm best, cold best) voltage of one module of that zone.
    `light[segment]` = numbers that decide, beside the direction, how much light an area catches. Areas share strings only when these agree.
    """
    strings, inverters, combiners, idle = [], [], [], []
    kinds = {i["id"]: i for i in design["inverters"]}
    types = {m["id"]: m for m in design["modules"]}
    number = {s["id"]: k for k, s in enumerate(design["segments"])}
    used = {}
    for z, zone in enumerate(design["zones"]):
        kind = kinds[zone["inverter_id"]]
        members = [number[s] for s in zone["segment_ids"]]
        for s in members:
            if s in used:
                raise WiringError(f"{design['segments'][s]['id']} already belongs to zone {used[s]}", zone["id"], "segment_ids")
            used[s] = zone["id"]
        names = {design["segments"][s]["module_id"] for s in members}
        if len(names) > 1:
            raise WiringError("One zone holds one kind of module. Make a second zone for the other kind", zone["id"], "segment_ids")
        module = types[next(iter(names))]
        fewest, most, reasons = series_limits(module, kind, *volts[z])
        groups = {}
        for k, m in enumerate(modules):
            if m.segment in members:
                s = design["segments"][m.segment]
                groups.setdefault((s["racking"], s["azimuth_deg"], 0 if s["racking"] == "tracker" else s["tilt_deg"], k_side(m), light[m.segment] if light else ()), []).append(k)
        total = sum(map(len, groups.values()))
        size = zone.get("modules_per_string")
        if size is None:
            if fewest > most:
                raise WiringError(f"No string fits: {module['name']} needs at least {fewest} modules for the tracking range and at most {most} for the voltage limit of {kind['name']}", zone["id"], "inverter_id")
            # In the cold the inverter must still reach the best point. When no length stays inside the whole range, the shortest one leaves it least.
            most = max(fewest, min(reasons.values()))
            # Long strings need fewer cables and inputs. A string half as long is worth 5 percent of the modules left over, no more.
            size = min(range(fewest, most + 1), key=lambda n: (sum(len(g) % n for g in groups.values()) / total + 0.1 * (most - n) / most, -n)) if total >= fewest else most
        first = len(strings)
        by_look = []
        for key in sorted(groups):
            order = []
            for s in members:
                order += _order(modules, [m for m in groups[key] if modules[m].segment == s], zone["strategy"])
            count = len(order) // size
            by_look.append([String(z, order[k * size:(k + 1) * size]) for k in range(count)])
            idle += order[count * size:]
        own = [s for group in by_look for s in group]
        strings += own
        if not own:
            raise WiringError(f"{total} modules are not enough for one string of {size}", zone["id"], "modules_per_string")
        amount = zone.get("inverter_count")
        if amount is None:
            power = len(own) * size * module["p_mpp_w"] / 1000
            amount = max(1, round(power / (kind["p_ac_kw"] * zone["dc_ac_ratio"])))
        amount = min(amount, len(own))
        inputs = [(i, k) for i in range(amount) for k in range(kind["mppt_count"])]
        _spread(by_look, inputs, len(inverters))
        base = len(inverters)
        inverters += [Inverter(z, kind["id"]) for _ in range(amount)]
        for k in range(first, len(strings)):
            inverters[strings[k].inverter].strings.append(k)
        meter = zone.get("meter_at") or design["site"].get("meter_at")
        for i in range(base, len(inverters)):
            _lay(i, inverters[i], strings, combiners, modules, zone, meter)
    return strings, inverters, combiners, idle


def k_side(module):
    """East-west rows hold modules that look both ways: a and b in the key of the row."""
    row = module.key.split("/")[1]
    return row[-1] if row[-1] in "ab" else ""


def _spread(by_look, inputs, base):
    """Gives every input almost the same number of strings, and only strings that look the same way."""
    total = sum(map(len, by_look))
    if len(inputs) < len([g for g in by_look if g]):
        inputs = inputs or [(0, 0)]
        for k, string in enumerate(s for g in by_look for s in g):
            i, n = inputs[k * len(inputs) // total]
            string.inverter, string.input = base + i, n
        return
    # One input for every group, then each further input to the group whose inputs are fullest. So the sum always is the number of inputs.
    counts = [1 if g else 0 for g in by_look]
    for _ in range(len(inputs) - sum(counts)):
        counts[max((k for k, g in enumerate(by_look) if g), key=lambda k: len(by_look[k]) / counts[k])] += 1
    at = 0
    for group, count in zip(by_look, counts, strict=True):
        slots = inputs[at:at + count]
        at += count
        for k, string in enumerate(group):
            i, n = slots[k * len(slots) // len(group)]
            string.inverter, string.input = base + i, n


def _lay(number, inverter, strings, combiners, modules, zone, meter):
    ends = {k: (modules[strings[k].modules[0]].centre, modules[strings[k].modules[-1]].centre) for k in inverter.strings}
    middle = np.mean([p[:2] for pair in ends.values() for p in pair], axis=0)
    place = zone.get("inverter_at")
    # Without a place of its own an inverter stands in the middle of its strings, which gives the shortest cables.
    inverter.place = tuple(place) if place else tuple(float(c) for c in middle)
    if meter:
        inverter.cable_m = _way(inverter.place, tuple(meter))
    poles = zone.get("combiner_strings")
    if not poles:
        for k in inverter.strings:
            strings[k].cable_m = sum(_way(p, inverter.place) for p in ends[k]) + bridges(modules, strings[k].modules)
        return
    per_input = {}
    for k in inverter.strings:
        per_input.setdefault(strings[k].input, []).append(k)
    for own in per_input.values():
        for at in range(0, len(own), poles):
            part = own[at:at + poles]
            spot = tuple(float(c) for c in np.mean([p[:2] for k in part for p in ends[k]], axis=0))
            combiners.append(Combiner(inverter.zone, number, part, spot, 2 * _way(spot, inverter.place)))
            for k in part:
                strings[k].combiner = len(combiners) - 1
                strings[k].cable_m = sum(_way(p, spot) for p in ends[k]) + bridges(modules, strings[k].modules)
