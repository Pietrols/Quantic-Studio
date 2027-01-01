"""Parts where signals and circuit meet (WP-6.29): sensors, and sources that follow a signal. Both sides are solved together, see signals.py."""
from __future__ import annotations

from qe_circuit.base import P, register, show

from .devices import Device
from .parts import Part, TwoTerminal

SHAFT = {"shaft": "rotational"}


# ---- sensors ------------------------------------------------------------------------------------------------------------------------


class Sensor(Part):
    outputs = ("out",)


@register
class VoltageSensor(Sensor):
    output_units = {"out": "V"}
    type, title, equation = "voltage_sensor", "Voltage sensor", "out = v(p) - v(n), i = 0"
    terminals = {"p": "electrical", "n": "electrical"}
    P = {}

    def sense(self, m):
        m.g("out", "out", 1.0)
        m.g("out", "p", -1.0)
        m.g("out", "n", 1.0)

    def current(self, now):
        return 0.0


@register
class CurrentSensor(Sensor):
    output_units = {"out": "A"}
    type, title, equation = "current_sensor", "Current sensor", "out = i from p to n, v = 0"
    wires = (("p", "n"),)
    terminals = {"p": "electrical", "n": "electrical"}
    P = {}
    branches = ("i",)
    conducts = fixes = (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")

    def sense(self, m):
        m.g("out", "out", 1.0)
        m.g("out", "i", -1.0)

    def current(self, now):
        return now.x("i")


@register
class SpeedSensor(Sensor):
    output_units = {"out": "rad/s"}
    type, title, equation = "speed_sensor", "Speed sensor", "out = speed of the shaft in rad/s"
    terminals = SHAFT
    P = {}

    def sense(self, m):
        m.g("out", "out", 1.0)
        m.g("out", "shaft", -1.0)

    def current(self, now):
        return 0.0


@register
class AngleSensor(Sensor):
    output_units = {"out": "rad"}
    type, title, equation = "angle_sensor", "Angle sensor", "d out/dt = speed of the shaft"
    terminals = SHAFT
    P = {"initial": P(0.0, "rad")}

    def sense(self, m):
        m.c("out", "out", 1.0)
        m.g("out", "shaft", -1.0)

    def current(self, now):
        return 0.0

    def begin(self):
        return {"out": self.p["initial"]}

    resting = begin


# ---- sources that follow a signal ------------------------------------------------------------------------------------------------------


@register
class ControlledVoltage(TwoTerminal):
    type, title, equation = "controlled_voltage", "Voltage source that follows a signal", "v(p, n) = u"
    source_of = (("p", "n"),)
    P = {}
    inputs = ("u",)
    branches = ("i",)
    conducts = follows = (("p", "n"),)

    def stamp(self, m):
        m.branch("i", "p", "n")
        m.row("i", "u", -1.0)

    def sense(self, m):
        pass

    def current(self, now):
        return now.x("i")


@register
class ControlledCurrent(TwoTerminal):
    type, title, equation = "controlled_current", "Current source that follows a signal", "i from p through the source to n = u"
    P = {}
    inputs = ("u",)

    def stamp(self, m):
        m.inject("p", "u", 1.0)
        m.inject("n", "u", -1.0)

    def sense(self, m):
        pass

    def current(self, now):
        return now.x("u")


@register
class ControlledTorque(Part):
    type, title, equation = "controlled_torque", "Torque that follows a signal", "torque on the shaft = u"
    terminals, P, inputs = SHAFT, {}, ("u",)

    def stamp(self, m):
        m.inject("shaft", "u", -1.0)

    def sense(self, m):
        pass

    def current(self, now):
        return -now.x("u")                 # into the part, as for every other


@register
class AveragedLeg(Device):
    """One leg of a converter without its switching: the mean values over one period of the carrier."""
    type, title, equation = "averaged_leg", "Averaged converter leg", "v(out, n) = d v(p, n), i(p) = d i(out)"
    fidelity = "averaged leg: mean values over a switching period, so no ripple; valid while the current flows all the time, no losses"
    terminals = {"p": "electrical", "n": "electrical", "out": "electrical"}
    P = {"inductance": P(0.0, "henry", low=0, help="Coil at the leg, only to tell whether the averages hold; 0 is not checked"),
         "frequency": P(0.0, "hertz", low=0, help="Switching frequency, for the same check")}
    inputs = ("duty",)
    branches = ("i",)              # out of the leg into the node `out`
    pins = ("p", "n", "out", "duty", "i")
    conducts = (("p", "out"), ("n", "out"))
    stores = steep = False

    def stamp(self, m):
        m.inject("out", "i", -1.0)

    def sense(self, m):
        pass

    def prepare(self, temperature, vt, gmin):
        pass

    def load(self, v, old, gmin):
        p, n, out, d, i = v
        return ((d * i, (1 - d) * i, 0.0, 0.0, out - n - d * (p - n)),
                (0, 0, 0, i, d,
                 0, 0, 0, -i, 1 - d,
                 0, 0, 0, 0, 0,
                 0, 0, 0, 0, 0,
                 -d, d - 1, 1.0, -(p - n), 0.0), None, None, None, False)

    def current(self, now):
        return now.x("duty") * now.x("i")

    def explain(self, now):
        return self.equation, f"d = {show(now.x('duty'))}, v(p, n) = {show(now.v('p', 'n'))} V, i = {show(now.x('i'))} A", f"v(out, n) = {show(now.v('out', 'n'))} V"


    def remark(self, now):
        """A real leg with one diode stops conducting when its current reaches zero within a period; mean values do not show that."""
        length, f = self.p["inductance"], self.p["frequency"]
        if not length or not f:
            return None
        d, mean = now.x("duty"), abs(now.x("i"))
        ripple = d * (1 - d) * abs(now.v("p", "n")) / (length * f)
        if mean < ripple / 2 * (1 - 1e-6):
            return ("AVERAGE_NOT_VALID", f"The mean current {show(mean)} A is below half the ripple {show(ripple)} A, so the current of the real converter stops within each period. "
                    "The averaged model does not hold there; use the switched one.")
        return None
