"""Induction motor from its nameplate, as an impedance and a torque that depend on slip.

    Z(s) = R1 + R2(s) / s + j X(s)            air-gap power P = I^2 R2(s) / s,  torque T = P / w_sync

Torque: Fitzgerald, Electric Machinery, 6th ed, equation 6.25, page 319. The current at standstill crowds into the top of
the rotor bars, so R2 is larger and X smaller than at speed (section 6.7.2, page 343). Both change here in a straight line
with slip between standstill and synchronous speed; that shape is our assumption. The magnetising current is neglected.

What fixes the numbers:
    standstill      locked-rotor current and R/X give Z(1); the starting torque splits its resistance into R1 and R2(1)
    running         rated torque at rated speed, and the breakdown torque, give R2(0) and X(0)
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from qe_power.native.core.equipment import need
from qe_power.native.study import StudyError

SLIPS = np.geomspace(1e-4, 1, 1500)


@dataclass(frozen=True)
class Motor:
    """Impedances per unit of the motor's own rating; powers per unit of its MVA."""

    id: str
    rated_mva: float
    rated_kv: float
    rated_mw: float
    synchronous: float  # rad/s
    rated_slip: float
    r1: float
    r2: tuple[float, float]  # at synchronous speed, at standstill
    x: tuple[float, float]

    def r2_at(self, slip):
        return self.r2[0] + (self.r2[1] - self.r2[0]) * slip

    def impedance(self, slip):
        return self.r1 + self.r2_at(slip) / slip + 1j * (self.x[0] + (self.x[1] - self.x[0]) * slip)

    def airgap_power(self, slip, voltage):
        """Per unit; the torque is this over the synchronous speed."""
        return (voltage / abs(self.impedance(slip))) ** 2 * self.r2_at(slip) / slip

    @property
    def rated_torque(self):
        """Shaft torque as air-gap power per unit: P / (1 - s)."""
        return self.rated_mw / self.rated_mva / (1 - self.rated_slip)


def motor_from(data, command, frequency_hz):
    kv, ratio, rx, pairs, mw = need(data, "vn_kv", "locked_rotor_current_ratio", "locked_rotor_rx", "pole_pairs", "rated_p_mw")
    mva = data.get("sn_mva")
    if mva is None:
        efficiency, cos_phi = need(data, "rated_efficiency", "cos_phi")
        mva = mw / efficiency / cos_phi
    rpm = 60 * frequency_hz / pairs
    slip = 1 - command["rated_speed_rpm"] / rpm
    if not 0 < slip < 0.2:
        raise StudyError(f"{data['id']}: rated speed {command['rated_speed_rpm']:g} rpm does not fit {pairs} pole pairs at {frequency_hz:g} Hz (synchronous speed {rpm:g} rpm)")
    rated = mw / mva / (1 - slip)
    locked = complex(rx, 1) / math.hypot(1, rx) / ratio
    r2_start = command["locked_rotor_torque_percent"] / 100 * rated / ratio ** 2
    if r2_start > locked.real:
        raise StudyError(f"{data['id']}: the starting torque needs a resistance of {r2_start:.4f} pu, but the locked-rotor data give only {locked.real:.4f} pu in total. Check locked_rotor_rx")
    r1, wanted = locked.real - r2_start, command["breakdown_torque_percent"] / 100 * rated

    def build(x_run):
        """The rotor resistance that gives rated torque at rated slip, on the stable side of the curve."""
        def torque(r2_run):
            return Motor(data["id"], mva, kv, mw, 0, slip, r1, (r2_run, r2_start), (x_run, locked.imag)).airgap_power(slip, 1) - rated
        grid = np.geomspace(slip * 1e3, slip * 1e-3, 400)
        for high, low in zip(grid, grid[1:], strict=False):
            if torque(high) < 0 <= torque(low):
                r2_run = brentq(torque, low, high, xtol=1e-15)
                return Motor(data["id"], mva, kv, mw, 2 * math.pi * frequency_hz / pairs, slip, r1, (r2_run, r2_start), (x_run, locked.imag))
        return None

    def excess(x_run):
        motor = build(x_run)
        return -wanted if motor is None else float(np.max(motor.airgap_power(SLIPS, 1))) - wanted

    tried = np.geomspace(locked.imag * 0.05, locked.imag * 20, 60)
    values = [excess(x) for x in tried]
    for a, b, high, low in zip(tried, tried[1:], values, values[1:], strict=False):
        if high >= 0 > low:
            # Where the rated point itself becomes unreachable the torque jumps, and the search ends beside the jump.
            motor = build(brentq(excess, a, b, xtol=1e-12))
            if motor is not None and abs(float(np.max(motor.airgap_power(SLIPS, 1))) - wanted) <= 1e-3 * wanted:
                return motor
    raise StudyError(f"{data['id']}: no motor has both this starting torque and a breakdown torque of {command['breakdown_torque_percent']:g} %. "
                     f"Reachable: about {100 * (min(values) + wanted) / rated:.0f} to {100 * (max(values) + wanted) / rated:.0f} %")
