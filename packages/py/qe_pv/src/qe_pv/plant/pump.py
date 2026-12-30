"""A pump, its pipe and its tank: how much water does a given power move?

    the pump at speed n            head = n^2 x curve(flow / n)            (affinity laws)
    the pipe                       head = static + friction x (flow / rated flow)^2
    both are equal at one flow     power = 9.80665 x flow x head / 3600 / efficiency         [kW, m3/h, m; water of 1000 kg/m3]

The table power -> flow is made once, for speeds from standstill to full speed. A pump with one speed knows only its last point, and
runs for a part of the interval when the tank needs less.
"""
import numpy as np

GRAVITY = 9.80665  # m/s2, standard value (CGPM 1901)


class PumpError(ValueError):
    pass


class Pump:
    def __init__(self, data):
        self.data = data
        points = sorted(data["curve"])
        q, h, e = (np.array([p[k] for p in points], dtype=float) for k in range(3))
        many, static, friction, rated = data["count"], data["static_head_m"], data["friction_head_m"], data["rated_m3_h"]
        flows, powers = [], []
        for n in np.linspace(0.02, 1, 197):
            x = np.linspace(q[0], q[-1], 2001)
            left = n ** 2 * np.interp(x, q, h) - static - friction * (many * n * x / rated) ** 2  # head that is left over at this flow
            if left[0] <= 0 or x[-1] <= 0:
                continue
            k = int(np.argmax(left <= 0))
            if left[k] > 0:  # the curve of the maker ends before the pipe slows the water enough
                if n == 1:
                    raise PumpError(f"The pump would run beyond the end of its curve ({q[-1]:g} m3/h). Its head is too large for this pipe, or the curve is too short")
                continue
            at = x[k - 1] + (x[k] - x[k - 1]) * left[k - 1] / (left[k - 1] - left[k])
            head, part = n ** 2 * np.interp(at, q, h), np.interp(at, q, e) / 100
            if at <= 0 or part <= 0:
                continue
            flows.append(many * n * at)
            powers.append(GRAVITY * many * n * at * head / 3600 / part / (data["motor_efficiency_percent"] / 100))
        if not flows:
            raise PumpError(f"The pump cannot lift the water: {h[0]:g} m of head without flow against {static:g} m")
        self.rated_flow, self.rated_power = flows[-1], powers[-1]
        # Near standstill a pump of poor efficiency can need more power for less water. Only the rising part is of use.
        keep = [k for k in range(len(powers)) if powers[k] < min(powers[k + 1:], default=np.inf)]
        self.powers, self.flows = np.array(powers)[keep], np.array(flows)[keep]
        self.fixed = data["speed"] == "fixed"

    def flow(self, power):
        """m3/h for a mean electrical power."""
        if self.fixed:
            return self.rated_flow * power / self.rated_power
        if power < self.powers[0]:
            return 0.0
        return float(np.interp(power, self.powers, self.flows))

    def power(self, flow):
        """kW for a mean flow."""
        flow = min(flow, self.rated_flow)
        if self.fixed or flow < self.flows[0]:
            return self.rated_power * flow / self.rated_flow if self.fixed else float(self.powers[0])
        return float(np.interp(flow, self.flows, self.powers))


class Tank:
    """The water beside the pump. fill: users take water. drain: water runs in and must go out."""

    def __init__(self, data, when):
        self.pump, self.size = Pump(data), data["tank_m3"]
        self.drain, self.own = data["use"] == "drain", data["own_drive"]
        self.level = self.first = self.size * data["first_percent"] / 100
        self.alarm = self.size * data["alarm_percent"] / 100
        self.other = np.array([data["flow_m3_h"][int(hour)] * data["month_factor"][month] for month, _, hour, _ in when])

    def needs(self, k, h):
        """(most power that makes sense now, whether the pump must run from any source)"""
        room = (self.level if self.drain else self.size - self.level) / h + (self.other[k])
        flow = min(self.pump.rated_flow, room)
        most = self.pump.power(flow) if flow > (0 if self.pump.fixed else self.pump.flows[0]) else 0.0
        return most, (self.level > self.alarm if self.drain else self.level < self.alarm)

    def usable(self, power, most):
        """What the pump takes when this much power is free."""
        if self.pump.fixed:  # one speed needs all of it, for a part of the time
            return most if power >= self.pump.rated_power - 1e-9 else 0.0
        return min(power, most) if min(power, most) >= self.pump.powers[0] - 1e-12 else 0.0

    def move(self, k, power, h):
        """(moved, missing, overflow) in m3/h."""
        moved, sign = self.pump.flow(power), -1 if self.drain else 1
        level = self.level + sign * (moved - self.other[k]) * h
        self.level = min(self.size, max(0.0, level))
        return moved, max(0.0, -level) / h, max(0.0, level - self.size) / h
