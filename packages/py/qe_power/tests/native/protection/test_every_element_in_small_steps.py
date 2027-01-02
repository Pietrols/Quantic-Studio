"""Curves, fuses, distance zones and directional relays together, against the same rules in fixed small steps (WP-3.68)."""
import random

import pytest
from qe_power.native.protection.anywhere import FaultPlace
from qe_power.native.protection.curves import with_settings
from qe_power.native.protection.operation import _arc, run, times
from test_curves_from_points import fuse
from test_direction_and_zones import WAY
from test_distance import distance
from test_distance import zone as mho
from test_relay_operation import KINDS, command, fault, radial, relay

STEP, END = 0.0005, 6.0


def small_steps(place, devices):
    """No events: every step adds its share, and a breaker opens when its time has come."""
    share, trips, opened, now = {}, {}, set(), 0.0
    while now < END:
        state = frozenset(opened)
        if place.at(state)[0] < 1e-9:
            return trips
        for d in devices:
            if d["id"] in trips:
                if now >= trips[d["id"]][2] - 1e-12:
                    opened.add((d["element_id"], d["side"]))
                continue
            for stage, seconds in times(place, d, state).items():
                key = d["id"], stage
                share[key] = 0 if seconds is None else share.get(key, 0) + STEP / max(seconds, 1e-9)
                if share[key] >= 1 and d["id"] not in trips:
                    trips[d["id"]] = stage, now + STEP, now + STEP + _arc(place, d, stage, state) + d["breaker_s"]
        now += STEP
    return trips


@pytest.mark.parametrize("seed", range(10))
def test_events_agree_with_small_steps(seed):
    draw = random.Random(seed)
    network, devices = radial(3, ("a", "d"), draw.random() < 0.3), []
    for line in ("ab", "bc", "cd"):
        for side in ("from", "to"):
            name, kind = f"{line}-{side}", draw.random()
            if kind < 0.3:
                device = distance(name, line, side, [mho(0.8, 0.05), mho(1.2, 0.4), mho(3, 1)])
            elif kind < 0.5:
                device = with_settings(fuse(name, line, side))
            else:
                device = relay(name, line, side, draw.uniform(100, 600), draw.uniform(0.05, 0.3)) | ({"direction": WAY} if kind > 0.75 else {})
            devices.append(device | {"breaker_s": 0.06})
    asked = fault("bc", draw.uniform(3, 97), draw.choice(KINDS)) if draw.random() < 0.7 else fault(draw.choice("bc"), None, draw.choice(KINDS))
    place = FaultPlace(network, command([], []), asked, None)
    events, steps = ({name: trip for name, trip in found.items() if trip[1] < END - 0.1} for found in (run(place, devices)[0], small_steps(place, devices)))
    assert events.keys() == steps.keys()
    for name, (stage, seconds, _) in events.items():
        assert steps[name][0] == stage and steps[name][1] == pytest.approx(seconds, rel=2e-3, abs=4e-3), name
