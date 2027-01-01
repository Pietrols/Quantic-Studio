"""Shafts, loads and rotating machines (WP-6.33).

A shaft is a node like any other: its speed in rad/s stands for the voltage and torque for the current, so inertia is a capacitor,
friction a conductance and a gearbox a transformer. A torque counts as positive when it flows from the shaft into the part, so a motor
that drives has a negative one.

Three-phase machines are written in two axes that stand still (alpha, beta), with amplitudes kept: the torque then has the factor 3/2.
Magnetic circuits are linear, fields are sinusoidal, iron losses are left out.
"""
from __future__ import annotations

import cmath
import math

import numpy as np

from qe_circuit.base import P, register, show

from .coupling import SHAFT
from .devices import Device
from .parts import Part, known

ROOT3 = math.sqrt(3)
ABC = {"a": "electrical", "b": "electrical", "c": "electrical", **SHAFT}
PLAIN = "rotating machine: linear magnetic circuit, sinusoidal field, no iron losses"


class Smooth(Device):
    """A device written once: `law` gives currents and charges, and the slopes come from a tiny imaginary step, which is exact to rounding.

    So the slopes cannot disagree with the law. `law` may use only operations that also hold for complex numbers.
    """
    stores, steep = True, False

    def prepare(self, temperature, vt, gmin):
        pass

    def law(self, v):
        raise NotImplementedError

    def load(self, v, old, gmin):
        i, q = self.law(v)
        n = len(v)
        g, c = np.empty((n, n)), np.empty((n, n))
        for k in range(n):
            moved = [complex(x) for x in v]
            moved[k] += 1e-30j
            di, dq = self.law(moved)
            g[:, k] = [x.imag * 1e30 if isinstance(x, complex) else 0.0 for x in di]
            c[:, k] = [x.imag * 1e30 if isinstance(x, complex) else 0.0 for x in dq]
        return tuple(i), g.ravel().tolist(), tuple(q), c.ravel().tolist(), None, False

    def current(self, now):
        return self.terminal_current(now)[0]


def cos(x):
    return cmath.cos(x) if isinstance(x, complex) else math.cos(x)


def sin(x):
    return cmath.sin(x) if isinstance(x, complex) else math.sin(x)


# ---- shaft and loads -----------------------------------------------------------------------------------------------------------------


@register
class Inertia(Part):
    type, title, equation = "inertia", "Inertia", "J dw/dt = sum of torques"
    terminals = SHAFT
    P = {"inertia": P(unit="kg*m**2", above=0), "initial_speed": P(math.nan, "rad/s", help="At the start of a run that begins from given values. Without a value: 0, or what the rest of the shaft gives")}

    def stamp(self, m):
        m.capacitance("shaft", "ground", self.p["inertia"])

    def begin_voltages(self):
        return [("shaft", "ground", self.p["initial_speed"], "initial_speed")]

    def current(self, now):
        return self.p["inertia"] * now.rate("shaft", "ground")


@register
class Friction(Part):
    type, title, equation = "friction", "Viscous friction", "torque = B w"
    terminals = SHAFT
    P = {"coefficient": P(unit="N*m*s", above=0)}
    conducts = (("shaft", "ground"),)

    def stamp(self, m):
        m.conductance("shaft", "ground", self.p["coefficient"])

    def current(self, now):
        return self.p["coefficient"] * now.v("shaft")


@register
class LoadTorque(Part):
    type, title, equation = "load_torque", "Constant load torque", "torque against positive rotation = T, also at rest"
    terminals = SHAFT
    P = {"torque": P(unit="N*m")}
    fidelity = "constant torque: it also acts at rest, as a hoist does, and does not turn round with the speed"

    def stamp(self, m):
        m.source("shaft", self, 1.0)

    def check(self):
        value = self.p["torque"]

        class Steady:
            kind = "constant"

            @staticmethod
            def value(t, after=True):
                return value

            corner = staticmethod(lambda t: None)
            longest_step = staticmethod(lambda: None)
            rhythm = staticmethod(lambda: None)
        self.shape_ = Steady

    def phasor(self):
        return 0.0

    def current(self, now):
        return now.source(self)


@register
class FanLoad(Device):
    type, title, equation = "fan_load", "Fan or pump", "torque = T0 + Tn (w / wn) |w / wn|"
    terminals = SHAFT
    pins = ("shaft",)
    P = {"rated_torque": P(unit="N*m", low=0), "rated_speed": P(unit="rad/s", above=0), "breakaway": P(0.0, "N*m", low=0, help="Friction torque, rounded within 0.1 % of the rated speed")}
    conducts = (("shaft", "ground"),)

    def prepare(self, temperature, vt, gmin):
        pass

    def load(self, v, old, gmin):
        x = v[0] / self.p["rated_speed"]
        t = math.tanh(x / 1e-3) if abs(x) < 0.05 else math.copysign(1.0, x)
        torque = self.p["rated_torque"] * x * abs(x) + self.p["breakaway"] * t
        slope = (2 * self.p["rated_torque"] * abs(x) + self.p["breakaway"] * (1 - t * t) / 1e-3) / self.p["rated_speed"]
        return (torque,), (slope,), None, None, None, False

    def explain(self, now):
        w = now.v("shaft")
        return self.equation, f"w = {show(w)} rad/s", f"torque = {show(self.load((w,), None, 0.0)[0][0])} N m"


@register
class Gearbox(Part):
    type, title, equation = "gearbox", "Gearbox", "w(fast) = n w(slow), torque(slow) = n torque(fast) efficiency-free"
    fidelity = "gearbox: rigid, without losses and without backlash"
    terminals = {"fast": "rotational", "slow": "rotational"}
    P = {"ratio": P(help="Turns of the fast shaft per turn of the slow one")}
    branches = ("t",)
    conducts = (("fast", "ground"), ("slow", "ground"), ("fast", "slow"))

    def check(self):
        if self.p["ratio"] == 0:
            self.fail("ratio", "must not be 0")

    def stamp(self, m):
        n = self.p["ratio"]
        m.inject("fast", "t", 1.0)
        m.inject("slow", "t", -n)
        m.row("t", "fast", 1.0)
        m.row("t", "slow", -n)

    def current(self, now):
        return now.x("t")


@register
class ElasticShaft(Part):
    type, title, equation = "elastic_shaft", "Elastic shaft", "torque = K twist + D (w1 - w2), d twist/dt = w1 - w2"
    terminals = {"one": "rotational", "two": "rotational"}
    P = {"stiffness": P(unit="N*m/rad", above=0), "damping": P(0.0, "N*m*s", low=0), "initial_twist": P(0.0, "rad")}
    branches = ("t",)               # torque of the spring
    conducts = (("one", "two"),)

    def stamp(self, m):
        m.branch("t", "one", "two")
        m.flux("t", "t", 1 / self.p["stiffness"])
        if self.p["damping"]:
            m.conductance("one", "two", self.p["damping"])

    def begin(self):
        return {"t": self.p["stiffness"] * self.p["initial_twist"]}

    def current(self, now):
        return now.x("t") + self.p["damping"] * now.v("one", "two")


# ---- machines ---------------------------------------------------------------------------------------------------------------------------


@register
class DCMachine(Part):
    type, title, equation = "dc_machine", "DC machine with constant field", "v = R i + L di/dt + k w, torque = k i"
    terminals = {"p": "electrical", "n": "electrical", **SHAFT}
    P = {"resistance": P(unit="ohm", above=0), "inductance": P(unit="henry", above=0), "constant": P(unit="V*s", help="k in V per rad/s, the same number in N m per A"), "initial_current": P(0.0, "ampere")}
    branches = ("i",)
    conducts = (("p", "n"), ("shaft", "ground"))
    fidelity = "DC machine: constant field, no brush drop, no armature reaction, no iron losses"

    def stamp(self, m):
        k = self.p["constant"]
        m.branch("i", "p", "n")
        m.row("i", "i", -self.p["resistance"])
        m.flux("i", "i", self.p["inductance"])
        m.row("i", "shaft", -k)
        m.inject("shaft", "i", -k)

    def begin(self):
        return {"i": self.p["initial_current"]}

    def current(self, now):
        return now.x("i")

    def readings(self, now):
        i, w = now.x("i"), now.v("shaft")
        return {"current_a": i, "speed_rad_s": w, "speed_rpm": w * 30 / math.pi, "torque_nm": self.p["constant"] * i, "back_emf_v": self.p["constant"] * w}

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"v = {show(now.v('p', 'n'))} V, w = {show(r['speed_rad_s'])} rad/s", f"i = {show(r['current_a'])} A, torque = {show(r['torque_nm'])} N m"


@register
class WoundDCMachine(Smooth):
    type, title, equation = "dc_machine_wound", "DC machine with field winding", "v = R i + L di/dt + M if w, vf = Rf if + Lf dif/dt, torque = M if i"
    terminals = {"p": "electrical", "n": "electrical", "fp": "electrical", "fn": "electrical", **SHAFT}
    P = {"resistance": P(unit="ohm", above=0), "inductance": P(unit="henry", above=0), "field_resistance": P(unit="ohm", above=0), "field_inductance": P(unit="henry", above=0),
         "mutual": P(unit="henry", help="M: back EMF per ampere of field and rad/s"), "initial_current": P(0.0, "ampere"), "initial_field_current": P(0.0, "ampere")}
    branches = ("i", "f")
    pins = ("p", "n", "fp", "fn", "shaft", "i", "f")
    conducts = (("p", "n"), ("fp", "fn"), ("shaft", "ground"))
    fidelity = "DC machine: no saturation, no brush drop, no armature reaction, no iron losses"

    def law(self, v):
        p, n, fp, fn, w, i, f = v
        d = self.p
        return ((i, -i, f, -f, -d["mutual"] * f * i, p - n - d["resistance"] * i - d["mutual"] * f * w, fp - fn - d["field_resistance"] * f),
                (0.0, 0.0, 0.0, 0.0, 0.0, -d["inductance"] * i, -d["field_inductance"] * f))

    def begin(self):
        return {"i": self.p["initial_current"], "f": self.p["initial_field_current"]}

    def current(self, now):
        return now.x("i")

    def readings(self, now):
        i, f, w = now.x("i"), now.x("f"), now.v("shaft")
        return {"current_a": i, "field_current_a": f, "speed_rad_s": w, "torque_nm": self.p["mutual"] * f * i, "back_emf_v": self.p["mutual"] * f * w}


def to_axes(a, b, c):
    """(alpha, beta) of three values; a common part of all three drops out."""
    return (2 * a - b - c) / 3, (b - c) / ROOT3


def from_axes(x, y):
    return x, (-x + ROOT3 * y) / 2, (-x - ROOT3 * y) / 2


@register
class InductionMachine(Smooth):
    """Star without neutral. Rotor values are referred to the stator. Krause, chapter 3, in the frame that stands still."""
    type, title = "induction_machine", "Induction machine"
    equation = "vs = Rs is + dLs/dt, 0 = Rr ir + dLr/dt - j wr Lr, Ls = Lls is + Lm (is + ir), torque = 3/2 pairs (Lsa isb - Lsb isa)"
    fidelity = PLAIN + ", star winding without neutral"
    terminals = ABC
    P = {"stator_resistance": P(unit="ohm", above=0), "rotor_resistance": P(unit="ohm", above=0), "stator_leakage": P(unit="henry", above=0), "rotor_leakage": P(unit="henry", above=0),
         "magnetising": P(unit="henry", above=0, help="Lm per phase of the equivalent circuit"), "pole_pairs": P(2, kind="integer", above=0)}
    branches = ("sa", "sb", "ra", "rb")
    pins = ("a", "b", "c", "shaft", "sa", "sb", "ra", "rb")
    conducts = (("a", "b"), ("b", "c"), ("shaft", "ground"))

    def linkages(self, sa, sb, ra, rb):
        d = self.p
        m = d["magnetising"]
        return (d["stator_leakage"] * sa + m * (sa + ra), d["stator_leakage"] * sb + m * (sb + rb), d["rotor_leakage"] * ra + m * (sa + ra), d["rotor_leakage"] * rb + m * (sb + rb))

    def law(self, v):
        a, b, c, w, sa, sb, ra, rb = v
        d, pairs = self.p, self.p["pole_pairs"]
        va, vb = to_axes(a, b, c)
        ia, ib, ic = from_axes(sa, sb)
        la, lb, ka, kb = self.linkages(sa, sb, ra, rb)
        torque = 1.5 * pairs * (la * sb - lb * sa)
        return ((ia, ib, ic, -torque, va - d["stator_resistance"] * sa, vb - d["stator_resistance"] * sb,
                 -d["rotor_resistance"] * ra - pairs * w * kb, -d["rotor_resistance"] * rb + pairs * w * ka),
                (0.0, 0.0, 0.0, 0.0, -la, -lb, -ka, -kb))

    def begin(self):
        return dict.fromkeys(self.branches, 0.0)

    def readings(self, now):
        sa, sb, ra, rb = (now.x(k) for k in self.branches)
        la, lb, _, _ = self.linkages(sa, sb, ra, rb)
        w = now.v("shaft")
        return {"current_peak_a": math.hypot(sa, sb), "speed_rad_s": w, "speed_rpm": w * 30 / math.pi, "torque_nm": 1.5 * self.p["pole_pairs"] * (la * sb - lb * sa)}

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"|is| = {show(r['current_peak_a'])} A, w = {show(r['speed_rad_s'])} rad/s", f"torque = {show(r['torque_nm'])} N m"

    def steady_torque(self, voltage_rms, frequency, speed):
        """Torque from the equivalent circuit at one speed, for a phase voltage in V rms: the answer that a long run must reach."""
        d, we = self.p, 2 * math.pi * frequency
        ws = we / d["pole_pairs"]
        slip = (ws - speed) / ws
        if slip == 0:
            return 0.0
        zr = d["rotor_resistance"] / slip + 1j * we * d["rotor_leakage"]
        zm = 1j * we * d["magnetising"]
        zs = d["stator_resistance"] + 1j * we * d["stator_leakage"]
        i = voltage_rms / (zs + zm * zr / (zm + zr)) * zm / (zm + zr)
        return 3 * abs(i) ** 2 * d["rotor_resistance"] / slip / ws


@register
class SynchronousMachine(Smooth):
    """Permanent magnets on or in the rotor; the d axis is that of the magnets. Star without neutral, no damper winding."""
    type, title = "pm_machine", "Permanent magnet synchronous machine"
    equation = "vd = R id + dLd id/dt - we Lq iq, vq = R iq + dLq iq/dt + we (Ld id + F), torque = 3/2 pairs (F iq + (Ld - Lq) id iq)"
    fidelity = PLAIN + ", star winding without neutral, no damper winding"
    terminals = ABC
    P = {"resistance": P(unit="ohm", above=0), "inductance_d": P(unit="henry", above=0), "inductance_q": P(unit="henry", above=0), "flux": P(unit="weber", above=0, help="Peak flux of the magnets in one phase"),
         "pole_pairs": P(4, kind="integer", above=0), "initial_angle": P(0.0, "rad", help="Mechanical angle of the d axis from phase a")}
    branches = ("d", "q", "angle")
    pins = ("a", "b", "c", "shaft", "d", "q", "angle")
    conducts = (("a", "b"), ("b", "c"), ("shaft", "ground"))
    outputs = ()

    def law(self, v):
        a, b, c, w, d, q, angle = v
        p, pairs = self.p, self.p["pole_pairs"]
        e = pairs * angle
        co, si = cos(e), sin(e)
        x, y = to_axes(a, b, c)
        vd, vq = co * x + si * y, -si * x + co * y
        ia, ib, ic = from_axes(co * d - si * q, si * d + co * q)
        ld, lq = p["inductance_d"] * d + p["flux"], p["inductance_q"] * q
        torque = 1.5 * pairs * (ld * q - lq * d)
        return ((ia, ib, ic, -torque, vd - p["resistance"] * d + pairs * w * lq, vq - p["resistance"] * q - pairs * w * ld, -w),
                (0.0, 0.0, 0.0, 0.0, -p["inductance_d"] * d, -lq, angle))

    def begin(self):
        return {"d": 0.0, "q": 0.0, "angle": known(self.p["initial_angle"])}

    def resting(self):
        return {"angle": self.p["initial_angle"]}

    def readings(self, now):
        d, q, w = now.x("d"), now.x("q"), now.v("shaft")
        p = self.p
        return {"id_a": d, "iq_a": q, "speed_rad_s": w, "speed_rpm": w * 30 / math.pi, "angle_rad": now.x("angle"),
                "torque_nm": 1.5 * p["pole_pairs"] * ((p["inductance_d"] * d + p["flux"]) * q - p["inductance_q"] * q * d)}

    def explain(self, now):
        r = self.readings(now)
        return self.equation, f"id = {show(r['id_a'])} A, iq = {show(r['iq_a'])} A, w = {show(r['speed_rad_s'])} rad/s", f"torque = {show(r['torque_nm'])} N m"
