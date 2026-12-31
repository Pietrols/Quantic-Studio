"""Where signals and circuits meet (WP-6.29).

A sensor gives a voltage, current, speed or angle to the signal side. A controlled source, a switch or a machine takes signals.
Both sides are solved together: the states of the signals and every line between the sides are unknowns of the same equations. So a
controller sees the voltage of this step and not that of the last one, and a loop through both sides needs no invented delay.
"""
from __future__ import annotations

import numpy as np

from qe_circuit.base import P, register, show
from qe_circuit.engine import Engine

from .devices import Device
from .parts import Part, TwoTerminal

SHAFT = {"shaft": "rotational"}


class Signals:
    """The whole signal side as one device: its pins are the states x, the readings y and the lines u to the parts.

        dx/dt = f(t, x, y)        u = g(t, x, y)

    The slopes of f and g are measured by small changes and kept while the search converges well.
    """
    stores, steep, settled = True, False, None
    REFRESH = (2, 5, 9, 14, 20, 30)

    def __init__(self, ir, system):
        self.engine = Engine(ir, system.blocks)
        self.system, self.path = system, "signals"
        first = system.unknowns.index(next((u for u in system.unknowns if u[0] == "x"), None)) if self.engine.size else 0
        n = self.engine.size
        inputs, outputs = [], []
        self.lines = []
        for item, part in zip(ir["parts"], system.parts, strict=True):
            index = system.index[part.path]
            inputs += [index[k] for k in part.inputs]
            outputs += [index[k] for k in part.outputs]
            self.lines += item["inputs"]
        self.n, self.y = n, len(outputs)
        self.rows = [*range(first, first + n), *outputs, *inputs]
        self.x_rows = np.arange(first, first + n)
        self.y_rows, self.u_rows = np.array(outputs, dtype=int), np.array(inputs, dtype=int)
        self.state = self.engine.initial(0.0)
        self.slopes, self.for_modes = None, None
        self.values = None

    def evaluate(self, x, y):
        """(f, u) at the time of the system."""
        e, s = self.engine, self.state
        e.reading = y
        t = self.system.time
        signals = e.signals(s, t, x)
        out = []
        for der, xs, xe, index, ins in e.slopes:
            if e.guarded and not e.runs(e.blocks[index], s.d):
                out += [0.0] * (xe - xs)
            else:
                out += der(t, x[xs:xe].tolist(), s.d[index], [signals[i] for i in ins])
        self.values = signals
        return np.array(out + [signals[i] for i in self.lines], dtype=float)

    def load(self, v, old, gmin):
        n, m = self.n, self.n + self.y
        v = np.asarray(v, dtype=float)
        x, y = v[:n], v[n:m].tolist()
        turn = 0 if old is None else old + 1
        now = self.evaluate(x, y)
        modes = (self.state.d, self.system.mode)
        if self.slopes is None or turn in self.REFRESH or self.for_modes != id(self.state.d):
            jac = np.zeros((len(now), m))
            for k in range(m):
                step = 1e-7 * max(1.0, abs(v[k]))
                moved = v[:m].copy()
                moved[k] += step
                jac[:, k] = (self.evaluate(moved[:n], moved[n:].tolist()) - now) / step
            self.evaluate(x, y)
            self.slopes, self.for_modes = jac, id(modes[0])
        size = len(self.rows)
        i, g = np.zeros(size), np.zeros((size, size))
        i[:n] = -now[:n]
        i[m:] = v[m:] - now[n:]
        g[:n, :m], g[m:, :m] = -self.slopes[:n], -self.slopes[n:]
        g[m:, m:] = np.eye(size - m)
        q, c = np.zeros(size), np.zeros((size, size))
        q[:n] = x
        c[:n, :n] = np.eye(n)
        return i.tolist(), g.ravel().tolist(), q.tolist(), c.ravel().tolist(), turn, False

    def look(self, z):
        """All signals for the unknowns z, at the time of the system."""
        e = self.engine
        e.reading = z[self.y_rows].tolist()
        return e.signals(self.state, self.system.time, z[self.x_rows])


# ---- sensors ------------------------------------------------------------------------------------------------------------------------


class Sensor(Part):
    outputs = ("out",)


@register
class VoltageSensor(Sensor):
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
    type, title, equation = "current_sensor", "Current sensor", "out = i from p to n, v = 0"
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
    type, title, equation = "speed_sensor", "Speed sensor", "out = speed of the shaft in rad/s"
    terminals = SHAFT
    P = {}

    def sense(self, m):
        m.g("out", "out", 1.0)
        m.g("out", "shaft", -1.0)


@register
class AngleSensor(Sensor):
    type, title, equation = "angle_sensor", "Angle sensor", "d out/dt = speed of the shaft"
    terminals = SHAFT
    P = {"initial": P(0.0, "rad")}

    def sense(self, m):
        m.c("out", "out", 1.0)
        m.g("out", "shaft", -1.0)

    def begin(self):
        return {"out": self.p["initial"]}

    resting = begin


# ---- sources that follow a signal ------------------------------------------------------------------------------------------------------


@register
class ControlledVoltage(TwoTerminal):
    type, title, equation = "controlled_voltage", "Voltage source that follows a signal", "v(p, n) = u"
    P = {}
    inputs = ("u",)
    branches = ("i",)
    conducts = fixes = (("p", "n"),)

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
