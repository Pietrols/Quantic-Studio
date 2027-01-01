"""Differential zones (WP-3.66): what flows in must flow out.

    for every phase     difference = | sum of the currents into the zone |        bias = half the sum of their sizes
    trips when          difference > pickup   and   difference > slope 1 x bias                                   below the corner
                                                    difference > slope 1 x corner + slope 2 x (bias - corner)     above it

Alstom Grid, Network Protection and Automation Guide (May 2011), section 13.3.3, printed page 13-7, for the two quantities and the bias; section 17.5.1,
printed page 17-4, for the second slope.

A transformer changes size and angle of a current and stops the zero sequence of a star or delta. So every current is first taken to the HV side:

    I1' = I1 (Vn / Vn,hv) e^(+j shift)     I2' = I2 (Vn / Vn,hv) e^(-j shift)     I0' = 0
"""
import cmath
import math

import numpy as np

from qe_power.native.core.equipment import phase_shifts, resolve
from qe_power.native.core.network import CONNECTIONS
from qe_power.native.fault import PHASES

from .anywhere import active_rows

BREAKERS = ("lines", "series_reactors", "switches", "transformers_2w", "transformers_3w", "external_grids", "synchronous_machines", "static_generators")
SHIFTS = {"transformers_2w": ["phase_shift_degree"], "transformers_3w": ["phase_shift_lv_degree", "phase_shift_tv_degree"]}


def ends_of(model, zone, grid_ids=None):
    """One device per breaker of the zone. They share one timer, so all of them open."""
    name, found, active = zone["element_id"], [], active_rows(model, grid_ids)
    for kind in BREAKERS:
        for row in active[kind]:
            if not row.get("closed", True):
                continue
            for side in CONNECTIONS[kind]:
                if row["id"] == name or row[side]["terminal"] == name:
                    found.append((row, side))
    return [{"id": f"{zone['id']}~{row['id']}~{side}", "name": zone["name"], "element_id": row["id"], "side": side, "curve": None, "pickup_a": None, "time_setting": None,
             "instantaneous_a": None, "breaker_s": zone["breaker_s"], "zone": zone} for row, side in found]


def inside(zone, fault):
    return zone["element_id"] == fault["element_id"]


def quantities(place, zone, opened=frozenset()):
    """(difference, bias) in A for the phases a, b, c on the from or HV side."""
    through, currents = place.at(opened)[1], []
    if any(t["id"] == zone["element_id"] for t in place.model["terminals"]):
        # Everything that is connected takes current out of the busbar, earthing transformers and shunts as well.
        for kind, sides in {**CONNECTIONS, "earthing_transformers": ("bus",)}.items():
            for row in place.model[kind]:
                currents += [-through[place.outer(row["id"], side)] for side in sides if row[side]["terminal"] == zone["element_id"] and place.outer(row["id"], side) in through]
    else:
        kind, row = next((kind, row) for kind in ("lines", "transformers_2w", "transformers_3w") for row in place.original[kind] if row["id"] == zone["element_id"])
        data, sides = resolve(place.original, kind, row), CONNECTIONS[kind]
        shifts = [0.0, *(phase_shifts(data, SHIFTS[kind]) if kind in SHIFTS else [0.0])]
        for side, shift in zip(sides, shifts, strict=True):
            current = through.get((row["id"], side))
            if current is None:
                continue
            if kind in SHIFTS:
                turn = cmath.exp(1j * math.radians(shift))
                current = np.array([0, current[1] * turn, current[2] / turn]) * data[f"vn_{side}_kv"] / data["vn_hv_kv"]
            currents.append(current)
    phases = np.array([PHASES @ c for c in currents]) if currents else np.zeros((1, 3))
    return np.abs(phases.sum(axis=0)) * 1000, np.abs(phases).sum(axis=0) / 2 * 1000


def threshold(zone, bias):
    """Difference current in A that trips at this bias current."""
    corner, first, second = zone["corner_a"], zone["slope_1_percent"] / 100, zone["slope_2_percent"] / 100
    return max(zone["pickup_a"], first * min(bias, corner) + second * max(bias - corner, 0))


def trips(place, zone, opened=frozenset()):
    return any(d > threshold(zone, b) for d, b in zip(*quantities(place, zone, opened), strict=True))
