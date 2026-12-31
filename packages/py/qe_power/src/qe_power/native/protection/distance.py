"""Distance element: six loops, mho zones and the direction of the fault (WP-3.65).

    phase loop ab    Z = (Va - Vb) / (Ia - Ib)
    earth loop a     Z = Va / (Ia + k0 3 I0),   k0 = (Z0 - Z1) / (3 Z1)

For a bolted fault on a line fed from one end every loop that contains the fault measures the positive-sequence impedance up to it.
Residual compensation: Alstom Grid, Network Protection and Automation Guide (May 2011), section 11.9, printed page 11-17.

    mho zone with reach R at the line angle:   |Z - R/2| <= |R|/2, a circle through the relay and the reach

At the relay itself Z is zero for a fault in front of it and for one behind it. The voltage before the fault tells them apart, as the memory
of a real relay does:  forward when the current lags that voltage as it would on the line.

That alone is not enough for faults that are not equal in all phases. With an earth fault behind the relay the loops of the healthy phases carry
part of the residual current, and one of them can look like a fault in front. The negative sequence decides then, as the only source of
it is the fault itself:   fault in front   V2 = -Z2 I2 of the network behind the relay,   fault behind   V2 = +Z2 I2 of everything in front.
Comparing them is described in the same guide, section 9.17.3, printed page 9-18. Both signs have to agree; a loop for which they do not has no direction and starts no zone.
"""
import cmath
import math

import numpy as np

from qe_power.native.fault import PHASES

LOOPS = {"ab": (1, -1, 0), "bc": (0, 1, -1), "ca": (-1, 0, 1), "a-earth": (1, 0, 0), "b-earth": (0, 1, 0), "c-earth": (0, 0, 1)}
EDGE = 1e-9  # a point on the circle belongs to the zone
SILENT = 1e-6  # kA; without current there is nothing to measure


def loops(current, voltage, before, element):
    """{loop: (Z in ohm, True for a fault in front, False for one behind, None when it cannot be told)}. current: (I0, I1, I2) in kA; voltage: the same in kV to earth."""
    k0 = cmath.rect(element["k0_magnitude"], math.radians(element["k0_degree"]))
    i, v = PHASES @ current, PHASES @ voltage
    healthy, replica = PHASES @ np.array([0, before, 0]), cmath.exp(1j * math.radians(element["line_angle_degree"]))
    unequal = None if abs(current[2]) <= SILENT else bool((voltage[2] * np.conj(current[2] * replica)).real < 0)
    found = {}
    for name, share in LOOPS.items():
        weight = np.array(share)
        amperes = weight @ i + (3 * k0 * current[0] if name.endswith("earth") else 0)
        if abs(amperes) > SILENT:
            forward = bool(((weight @ healthy) * np.conj(amperes * replica)).real > 0)
            found[name] = complex(weight @ v / amperes), forward if unequal in (None, forward) else None
    return found


def sees(zone, element, impedance, forward):
    """Is this impedance inside the zone?"""
    if forward is not (zone["direction"] == "forward"):
        return False
    reach = cmath.rect(zone["reach_ohm"], math.radians(element["line_angle_degree"])) * (1 if zone["direction"] == "forward" else -1)
    return abs(impedance - reach / 2) <= abs(reach) / 2 * (1 + EDGE)


def started(element, measured):
    """Numbers of the zones, from 0, that see any loop."""
    return [n for n, zone in enumerate(element["zones"]) if any(sees(zone, element, z, forward) for z, forward in measured.values())]


def shown(element, measured):
    """(loop, Z, forward, number of the first zone or None): the loop with the smallest impedance among those that a zone sees, else among all."""
    if not measured:
        return None
    zones = started(element, measured)
    inside = {k: m for k, m in measured.items() if zones and sees(element["zones"][zones[0]], element, *m)} or measured
    name = min(inside, key=lambda k: (round(abs(inside[k][0]), 9), list(LOOPS).index(k)))
    return name, *inside[name], zones[0] if zones else None


def circle(zone, element, points=72):
    """The mho circle as (R, X) values."""
    reach = cmath.rect(zone["reach_ohm"], math.radians(element["line_angle_degree"])) * (1 if zone["direction"] == "forward" else -1)
    values = [reach / 2 * (1 + cmath.exp(2j * math.pi * k / points)) for k in range(points + 1)]
    return [z.real for z in values], [z.imag for z in values]
