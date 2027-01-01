"""Directional overcurrent elements (WP-3.66): from which side does the fault current come?

    phase a    compares Ia with Vbc turned by 90 degrees minus the characteristic angle, the 90 degree connection
    earth      compares I0 with -V0 (residual voltage), or I2 with -V2 (negative sequence)

Both answer "forward" when the current lags its voltage by the characteristic angle, give or take 90 degrees. Alstom Grid, Network Protection
and Automation Guide (May 2011), sections 9.14.2, 9.17.2 and 9.17.3, printed pages 9-12, 9-13 and 9-18. The minus sign: a fault
in front of the relay draws I0 and I2 through the network behind it, so there the voltage is -Z times the current.

The 90 degree connection alone can be wrong for a healthy phase during an earth fault, whose current is only a by-product of the
fault: in 1500 random networks half of the earth faults behind the relay sent some healthy phase current that looked like a fault in front.
The guide names these cases too. So the negative sequence has to agree whenever the phases are not equal.
"""
import cmath
import math

import numpy as np

from qe_power.native.fault import PHASES

SILENT = 1e-6  # kA; without current there is nothing to compare
DEAD = 0.01  # share of the voltage before the fault. Below it the relay goes on with the voltage it remembers


def in_front(current, voltage, angle_degree):
    """What the negative sequence says: True for a fault in front, False for one behind, None when all phases are equal."""
    if abs(current[2]) <= SILENT:
        return None
    return bool((voltage[2] * np.conj(current[2] * cmath.exp(1j * math.radians(angle_degree)))).real < 0)


def phase_current(current, voltage, before, direction):
    """Largest phase current in kA among the phases whose element sees the fault in the wanted direction."""
    if in_front(current, voltage, direction["angle_degree"]) not in (None, direction["looks"] == "forward"):
        return 0.0
    i, v, healthy = PHASES @ current, PHASES @ voltage, PHASES @ np.array([0, before, 0])
    turn, largest = cmath.exp(1j * math.radians(90 - direction["angle_degree"])), 0.0
    for k in range(3):
        across, remembered = v[(k + 1) % 3] - v[(k + 2) % 3], healthy[(k + 1) % 3] - healthy[(k + 2) % 3]
        if abs(across) < DEAD * abs(remembered):
            across = remembered
        if _agrees(i[k], across * turn, direction):
            largest = max(largest, float(abs(i[k])))
    return largest


def earth_current(current, voltage, direction):
    """3 I0 in kA, or 0 when the fault is in the other direction."""
    k = 0 if direction["polarised_by"] == "residual_voltage" else 2
    lag = cmath.exp(-1j * math.radians(direction["angle_degree"]))
    return float(3 * abs(current[0])) if _agrees(current[k], -voltage[k] * lag, direction) else 0.0


def _agrees(current, reference, direction):
    torque = (current * np.conj(reference)).real
    return torque > 0 if direction["looks"] == "forward" else torque < 0
