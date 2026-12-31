"""An inverter as its data sheet describes it: a curve of efficiency, a range of voltage, and limits of power and current."""
import numpy as np


class Converter:
    """Output for a given input. The curve is read between its points on the output power, not on the efficiency, because that is
    nearly a straight line. Curves at three voltages are joined by a parabola in the voltage, two by a straight line."""

    def __init__(self, kind, power_factor=1.0):
        self.kind, self.power_factor = kind, power_factor
        rated = kind["p_ac_kw"]
        self.start = kind["p_dc_start_kw"]
        self.curves = []
        for curve in sorted(kind["efficiency"], key=lambda c: c["v_dc_v"] or 0):
            points = sorted((float(load) / 100 * rated, float(percent) / 100) for load, percent in curve["points"])
            # The load of a curve is the output as a part of the rated output (IEC 61683).
            dc = np.array([self.start, *(p / e for p, e in points if p / e > self.start)])
            ac = np.array([0.0, *(p for p, e in points if p / e > self.start)])
            self.curves.append((curve["v_dc_v"], dc, ac))

    def _one(self, curve, dc):
        _, x, y = curve
        out = np.interp(dc, x, y)
        # Above the last point the efficiency of that point holds.
        return np.where(dc > x[-1], dc * y[-1] / x[-1], out)

    def output(self, dc, volts):
        found = [self._one(c, dc) for c in self.curves]
        if len(found) == 1:
            return found[0]
        v = [c[0] for c in self.curves]
        volts = np.clip(volts, v[0], v[-1])
        if len(found) == 2:
            w = (volts - v[0]) / (v[1] - v[0])
            return found[0] * (1 - w) + found[1] * w
        a, b, c = v
        return (found[0] * (volts - b) * (volts - c) / ((a - b) * (a - c)) + found[1] * (volts - a) * (volts - c) / ((b - a) * (b - c))
                + found[2] * (volts - a) * (volts - b) / ((c - a) * (c - b)))

    def rating(self, air_c):
        """Largest output in kW at an air temperature, from the points of the data sheet, or the same at all temperatures.

        The heat takes its part of the largest power. The limit of the apparent power stands beside it, and the smaller of both holds."""
        most = self.kind.get("p_ac_max_kw") or self.kind["p_ac_kw"]
        ceiling = self.kind["s_ac_max_kva"] * self.power_factor if self.kind.get("s_ac_max_kva") else np.inf
        points = self.kind.get("derating")
        if not points:
            return np.full_like(np.asarray(air_c, dtype=float), min(most, ceiling))
        t, p = zip(*sorted(points), strict=True)
        return np.minimum(most * np.interp(air_c, t, np.array(p) / 100), ceiling)

    def convert(self, dc, volts, air_c, limit=np.inf):
        """(output, input taken, input below the start, input that the power limit turns away), all in kW."""
        dc = np.asarray(dc, dtype=float)
        on = dc > self.start
        most = np.minimum(self.rating(air_c), limit)
        free = np.where(on, self.output(dc, volts), 0.0)
        over = free > most
        taken = np.where(on, dc, 0.0)
        if np.any(over):  # the input moves away from the best point until the output fits
            low, high = np.zeros_like(dc), dc.copy()
            for _ in range(50):
                middle = (low + high) / 2
                more = self.output(middle, volts) > most
                high, low = np.where(more, middle, high), np.where(more, low, middle)
            taken = np.where(over, low, taken)
            free = np.where(over, most, free)
        return free, taken, np.where(on, 0.0, dc), np.where(over, dc - taken, 0.0)
