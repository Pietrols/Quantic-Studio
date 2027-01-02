"""Which relay trips first, second and third for a fault (WP-3.64).

    time = 0, every breaker closed
    repeat
        solve the network for the fault with the breakers that are open now
        each element of a relay adds  dt / t  to its share: t(I) of its curve, or the time of a distance zone that sees the fault.
            below its setting, or outside of the zone, the share falls to 0
        next event = the first relay whose share reaches 1, or the first breaker that has finished opening
    until nothing flows into the fault, or no relay acts

A relay belongs to order 1 when it trips in this run, to order 2 when it trips after all of order 1 failed, and so on.
"""
from .anywhere import TINY, WINDING, FaultPlace, active_rows, amperes
from .curves import arcing_time, operating_time
from .differential import inside
from .differential import trips as zone_trips
from .direction import earth_current, phase_current
from .distance import loops, started

LONGEST = 1000.0  # seconds; a relay that needs longer does not protect anything
ORDERS = 3
SOURCES = ("external_grids", "synchronous_machines", "static_generators")
JOINING = {"lines": ("from", "to"), "series_reactors": ("from", "to"), "switches": ("from", "to"), "transformers_2w": ("hv", "lv"), "transformers_3w": ("hv", "lv", "tv")}


def _stages(device):
    if device.get("zone"):
        return ["differential"]
    zones = device["distance"]["zones"] if device.get("distance") else []
    return ["phase"] * (device["curve"] is not None) + ["earth"] * bool(device.get("earth")) + [f"zone_{n}" for n in range(1, len(zones) + 1)]


def measure(place, device, opened=frozenset()):
    """The loops of a distance relay with these breakers open; nothing without current or voltage."""
    end = device["element_id"], device["side"]
    current, voltage = place.at(opened)[1].get(end), place.voltage_at(*end, opened)
    return {} if current is None or voltage is None else loops(current, *voltage, device["distance"])


def seen(place, device, opened=frozenset()):
    """(phase current, 3 I0) in A that the overcurrent elements act on. A directional element acts on nothing from the other side."""
    end = device["element_id"], device["side"]
    current, voltage = place.at(opened)[1][end], place.voltage_at(*end, opened)
    phase, earth = amperes(current)
    if device.get("direction"):
        phase = 0.0 if voltage is None else 1000 * phase_current(current, *voltage, device["direction"])
    if device.get("earth") and device["earth"].get("direction"):
        earth = 0.0 if voltage is None else 1000 * earth_current(current, voltage[0], device["earth"]["direction"])
    return phase, earth


def times(place, device, opened):
    """{element: seconds it needs from here, or None when it does not see the fault}."""
    if device.get("zone"):
        return {"differential": device["zone"]["time_s"] if zone_trips(place, device["zone"], opened) else None}
    end, found = (device["element_id"], device["side"]), {}
    phase, earth = seen(place, device, opened) if end in place.at(opened)[1] else (0.0, 0.0)
    if device["curve"] is not None:
        found["phase"] = operating_time(device, phase)
    if device.get("earth"):
        found["earth"] = operating_time(device["earth"], earth)
    if device.get("distance"):
        active = started(device["distance"], measure(place, device, opened))
        found |= {f"zone_{n + 1}": zone["time_s"] if n in active else None for n, zone in enumerate(device["distance"]["zones"])}
    return found


def _arc(place, device, stage, opened):
    """Seconds between the fast and the slow edge of a curve of points, at the current that made it act. None when clearing is not assured."""
    if stage not in ("phase", "earth"):
        return 0.0
    return arcing_time(device if stage == "phase" else device["earth"], seen(place, device, opened)[stage == "earth"])


def run(place, devices, failed=frozenset()):
    """({device id: (stage, relay time, opening time or None when it is not assured)}, clearing time or None, [(seconds, breakers open meanwhile)]). failed: relays that do nothing."""
    share = {(d["id"], stage): 0.0 for d in devices for stage in _stages(d)}
    trips, opening, opened, now, cleared, steps = {}, {}, frozenset(), 0.0, None, []
    while True:
        total = place.at(opened)[0]
        flows = total > TINY
        if not flows and cleared is None:
            cleared = now
        needed = {}
        for d in devices if flows else ():
            if d["id"] in trips or d["id"] in failed:
                continue
            for stage, seconds in times(place, d, opened).items():
                if seconds is None:
                    share[d["id"], stage] = 0.0
                else:
                    needed[d["id"], stage] = seconds
        ahead = [((1 - share[key]) * seconds, key) for key, seconds in needed.items()]
        wait = min([w for w, _ in ahead] + [t - now for t in opening.values()], default=None)
        if wait is None or now + wait > LONGEST:
            return trips, cleared, steps
        wait = max(wait, 0.0)
        now += wait
        if flows:
            steps.append((wait, opened))
        for remaining, (name, stage) in sorted(ahead):
            if remaining <= wait * (1 + 1e-12) and name not in trips:
                device = next(d for d in devices if d["id"] == name)
                arc = _arc(place, device, stage, opened)
                trips[name] = stage, now, None if arc is None else now + arc + device["breaker_s"]
                if arc is not None:
                    opening[name] = trips[name][2]
            elif needed[name, stage] > 0:
                share[name, stage] += wait / needed[name, stage]
        done = [name for name, t in opening.items() if t <= now + 1e-12]
        for name in done:
            del opening[name]
            device = next(d for d in devices if d["id"] == name)
            opened |= {(device["element_id"], device["side"])}


def nearest(place, devices):
    """(relays that must open: the first ones on every way from the fault to a source, sources without any relay on the way).

    First the zone around the fault is found: everything that no relay can separate from it. A relay at the edge of the zone must open
    when a source stands behind it. A relay with the zone on both of its sides separates nothing, so opening it is never needed.
    The relay at the other end of the same line or two-winding transformer does as well: it switches off
    the same element and nothing else.
    That one is often the right one, as a relay that looks into its line
    does not see a fault at the busbar beside it.
    """
    place.at()  # tells which sources feed a fault at all
    model, at = place.model, {}
    for d in devices:  # several relays may trip the same breaker
        _, row, side = place.row(d["element_id"], d["side"])
        at.setdefault((row["id"], side), set()).add(d["id"])
    # The same selection as the calculation: nothing in other grids, and nothing that touches a terminal out of service.
    joined, feeding, active = {}, {}, active_rows(model, place.grid_ids)
    for kind, sides in JOINING.items():
        for row in active[kind]:
            if row.get("closed", True):
                for side in sides:
                    joined.setdefault(row[side]["terminal"], []).append((row["id"], side, [(s, row[s]["terminal"]) for s in sides if s != side]))
    for kind in SOURCES:
        for row in active[kind]:
            if (kind, row["id"]) in place.feeding:
                feeding.setdefault(row["bus"]["terminal"], []).append(row["id"])

    def supplied(start, without):
        """Does a source stand behind this terminal, without going back into the zone or through the same element?"""
        seen, todo = zone | {start}, [start]
        while todo:
            terminal = todo.pop()
            if feeding.get(terminal):
                return True
            for element, _, others in joined.get(terminal, ()):
                for _, other in others:
                    if other not in seen and element != without:
                        seen.add(other)
                        todo.append(other)
        return False

    first, edge, bare, zone, todo = set(), [], set(), {place.terminal}, [place.terminal]
    while todo:
        terminal = todo.pop()
        for source in feeding.get(terminal, ()):
            if (source, "bus") in at:
                first |= at[source, "bus"]
            else:
                bare.add(source)
        for element, side, others in joined.get(terminal, ()):
            for far, other in others:
                relay = at.get((element, side), set()) | at.get((element, far), set()) if len(others) == 1 else at.get((element, side)) or at.get((element, far))
                if relay:
                    edge.append((relay, element, other))
                elif other not in zone:
                    zone.add(other)
                    todo.append(other)
    for relay, element, other in edge:
        if other not in zone and supplied(other, element):
            first |= relay
    return first, sorted(bare)


def heat(place, limit, devices, trips, cleared, steps):
    """I2t in kA2 s of the largest phase current that the element carried until it stopped, or None when it never does."""
    sides = ("from", "to") if limit["side"] in ("from", "to") else (limit["side"],)
    if (limit["element_id"], limit["side"] + WINDING) in place.at()[1]:
        sides = (limit["side"] + WINDING,)  # what flows to a fault at the terminals does not heat the winding

    def carries(opened):
        through = place.at(opened)[1]
        return max((amperes(through[end])[0] / 1000 for end in ((limit["element_id"], side) for side in sides) if end in through), default=0.0)

    # A breaker still opening when the run stops has not opened yet (Codex, review of PR 135).
    if cleared is None and carries(_opened(devices, trips, sum(seconds for seconds, _ in steps))) > TINY:
        return None
    return sum(seconds * carries(opened) ** 2 for seconds, opened in steps)


def _opened(devices, trips, until=None):
    """Every breaker that is open in the end, or by this time."""
    return frozenset((d["element_id"], d["side"]) for d in devices if d["id"] in trips and trips[d["id"]][2] is not None and (until is None or trips[d["id"]][2] <= until + 1e-12))


def _worst(cases):
    """For every thermal limit the largest heat of all single failures. None, a heat without an end, is larger than all."""
    return [None if None in found else max(found) for found in zip(*cases, strict=True)] if cases else []


def operate(model, command, fault, grid_ids, devices):
    """Everything the study says about one fault. devices: the relays, and one device for every breaker of a differential zone."""
    place, limits = FaultPlace(model, command, fault, grid_ids), command.get("withstands", [])
    group = {d["id"]: {e["id"] for e in devices if e.get("zone") is d["zone"]} if d.get("zone") else {d["id"]} for d in devices}  # what fails together
    total, through, _ = place.at()
    found = {"fault": fault, "ka": total, "notes": place.notes, "through": through, "place": place, "orders": [], "cleared": None, "margins": [], "alone": [], "bare": [], "live": False, "heat": []}
    if total <= TINY:
        return found | {"verdict": "no_current", "nearest": set()}
    # A differential zone is asked for faults inside it only, and then every end of it belongs to the answer.
    must, bare = nearest(place, [d for d in devices if not d.get("zone") or inside(d["zone"], fault)])
    must |= {d["id"] for d in devices if d.get("zone") and inside(d["zone"], fault)}
    failed, planned, backup = frozenset(), [], []  # heat as planned, and with one failure each
    for order in range(ORDERS):
        trips, cleared, steps = run(place, devices, failed)
        fresh = {name: trip for name, trip in trips.items() if name not in failed}
        if order == 0:
            planned = [heat(place, limit, devices, trips, cleared, steps) for limit in limits]
            found["cleared"] = cleared
            found["live"] = cleared is not None and place.at(_opened(devices, trips))[2]
        if not fresh:
            break
        found["orders"].append(fresh)
        failed |= set(fresh)
    first = found["orders"][0] if found["orders"] else {}
    for name in {min(group[n]) if group[n] <= set(first) else n: None for n in first}:
        done = first[name][2]
        trips, cleared, steps = run(place, devices, frozenset(group[name]))
        backup.append([heat(place, limit, devices, trips, cleared, steps) for limit in limits])
        behind = {n: t for n, t in trips.items() if n not in first and n not in must}  # only these switch off more than needed
        if cleared is None and found["cleared"] is not None:
            found["alone"].append(name)
        if behind and done is not None:  # without an assured end there is no margin
            seconds = done - next(d for d in devices if d["id"] == name)["breaker_s"]  # a fuse is finished when it has cleared
            follower = min(behind, key=lambda n: behind[n][1])
            found["margins"].append((name, follower, behind[follower][1] - seconds))
    found["heat"] = list(zip(limits, planned, _worst(backup) or [None] * len(limits), strict=True))
    if found["cleared"] is None:
        verdict = "not_cleared"
    elif set(first) - must:
        verdict = "not_selective"
    else:
        verdict = "margin_short" if any(m < command["margin_s"] * (1 - 1e-9) for _, _, m in found["margins"]) else "selective"
    return found | {"verdict": verdict, "nearest": must, "bare": bare}
