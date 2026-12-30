"""From light to direct current at the inverter.

One hour, one string: every module has one bypass diode for each group of cells. A group gives current as its worst cell allows. When the
string carries more current than that, the diode takes over and the group costs a little voltage instead of giving some.

    voltage of a string at current I = sum over its groups of  max(voltage of the group at I, -voltage of the diode)

Strings on one input share the voltage, so their currents add at equal voltage. The input then looks for the best power between the
limits of its tracking range. A shaded string has several peaks; the input takes the highest inside the range.
"""
import numpy as np

from qe_pv.adapters.pvlib.models import best_point, diode, voltage

# V: forward voltage of a bypass diode for solar modules, typical value at its rated 15 A and 25 degC.
# Vishay data sheet 89487 (VSB1545S), 11-Sep-13, page 2, electrical characteristics. A hot one has less: 0.38 V at 125 degC.
DIODE = 0.48
STEPS = np.concatenate([np.linspace(0, 0.8, 9), np.linspace(0.82, 1.06, 33)])  # current as a part of the light current
KNEE = np.array([0.88, 0.93, 0.96, 0.98, 1.0])  # the best points of a shaded string lie just below the light current of its shaded groups
LEVELS = np.linspace(0, 1, 11)  # shaded part of the worst cell


class Curves:
    """Voltages of one group of cells, for some hours and eleven depths of shade: [hours, levels, currents]."""

    def __init__(self, model, groups, direct, rest, cell_c):
        """`direct` is the light that a shadow takes away and `rest` the light that stays, both in W/m2 behind the glass."""
        full = np.maximum(direct + rest, 1e-3)
        self.top = diode(model, full, cell_c)[0]
        knees = ((rest[:, None] + direct[:, None] * (1 - LEVELS[1:])) / full[:, None])[:, :, None] * KNEE
        steps = np.sort(np.concatenate([np.broadcast_to(STEPS, (len(full), len(STEPS))), knees.reshape(len(full), -1)], axis=1), axis=1)
        # Two equal currents would break the parabola around the peak.
        self.current = self.top[:, None] * (steps + np.arange(steps.shape[1]) * 1e-7)
        light = np.maximum(rest[:, None] + direct[:, None] * (1 - LEVELS), 0.5)
        numbers = [np.broadcast_to(np.asarray(x)[..., None], (*light.shape, steps.shape[1])) for x in diode(model, light, np.broadcast_to(cell_c[:, None], light.shape))]
        shape = (len(full), len(LEVELS), steps.shape[1])
        volts = voltage(numbers, np.broadcast_to(self.current[:, None, :], shape)) / groups
        self.volts = np.maximum(np.nan_to_num(volts, nan=-DIODE, posinf=-DIODE, neginf=-DIODE), -DIODE)

    def string(self, counts):
        """[hours, currents]: voltage of a string. `counts[hours, levels]` says how many groups lie at each depth of shade."""
        return np.einsum("hl,hlc->hc", counts, self.volts)


def depths(worst, weight):
    """Spreads groups over the eleven levels, so that the mean shade is kept. worst [hours, groups], weight [groups] -> [hours, levels]."""
    at = np.clip(worst, 0, 1) * (len(LEVELS) - 1)
    low = np.minimum(np.floor(at).astype(int), len(LEVELS) - 2)
    part = at - low
    out = np.zeros((len(worst), len(LEVELS)))
    hours = np.broadcast_to(np.arange(len(worst))[:, None], at.shape)
    np.add.at(out, (hours, low), (1 - part) * weight)
    np.add.at(out, (hours, low + 1), part * weight)
    return out


def peak(current, volts, low=0.0, high=np.inf):
    """(power, voltage) at the best point of curves [hours, points] with falling voltage, inside a range of voltage."""
    power = current * volts
    power = np.where((volts >= low) & (volts <= high), power, -1.0)
    k = np.argmax(power, axis=1)
    rows = np.arange(len(power))
    best, at = power[rows, k], volts[rows, k]
    # A parabola through the three points around the top removes the error of the grid.
    inner = (k > 0) & (k < power.shape[1] - 1)
    a, b, c = power[rows, np.maximum(k - 1, 0)], best, power[rows, np.minimum(k + 1, power.shape[1] - 1)]
    x0, x1, x2 = current[rows, np.maximum(k - 1, 0)], current[rows, k], current[rows, np.minimum(k + 1, power.shape[1] - 1)]
    with np.errstate(divide="ignore", invalid="ignore"):
        s1, s2 = (b - a) / (x1 - x0), (c - b) / (x2 - x1)
        bend = (s2 - s1) / (x2 - x0)
        top = (x0 + x1) / 2 - s1 / (2 * bend)
        value = a + s1 * (top - x0) + bend * (top - x0) * (top - x1)
        good = inner & (a > 0) & (c > 0) & (bend < 0) & (top > x0) & (top < x2) & (value < 1.02 * b)
    best = np.where(good, np.maximum(best, value), best)
    # The range of the input can end between two points of the curve: take the power at its edge.
    for edge in (low, high):
        if 0 < edge < np.inf:
            power_edge = edge * _where(current, volts, edge)
            better = power_edge > best
            best, at = np.where(better, power_edge, best), np.where(better, edge, at)
    return np.maximum(best, 0.0), np.maximum(at, 0.0)


def _where(current, volts, wanted):
    """Current of each curve at one voltage."""
    rows = np.arange(len(volts))
    k = np.clip(np.sum(volts >= wanted, axis=1), 1, volts.shape[1] - 1)  # the first point below the wanted voltage
    v0, v1, i0, i1 = volts[rows, k - 1], volts[rows, k], current[rows, k - 1], current[rows, k]
    part = np.divide(v0 - wanted, v0 - v1, out=np.zeros(len(volts)), where=v0 > v1)
    return np.where(volts[:, 0] >= wanted, i0 + (i1 - i0) * np.clip(part, 0, 1), 0.0)


def _at_voltage(current, volts, wanted):
    """Current of each curve at the wanted voltages [hours, n]. Above open circuit nothing flows."""
    out = np.zeros(wanted.shape)
    for h in range(len(volts)):
        out[h] = np.interp(wanted[h], volts[h, ::-1], current[h, ::-1], right=0.0)
    return out


def side_by_side(curves, counts, points=140):
    """(voltage [hours, n], current [hours, n]) of strings on one input: curves = [(current, volts)], counts = how many of each."""
    top = np.max([v.max(axis=1) for _, v in curves], axis=0)
    grid = top[:, None] * np.linspace(0.0, 1.0, points)[::-1]
    total = sum(n * _at_voltage(i, v, grid) for (i, v), n in zip(curves, counts, strict=True))
    return grid, total


STANDARD = ((1000.0, 25.0, 1.0),)  # light W/m2, cell degC, weight: the point of the data sheet


def energy_points(light, cell_c, power, hours, count=5):
    """[(light, cell temperature, part of the energy)]: the intervals of this study in classes that each carry the same energy."""
    order = np.argsort(light)
    energy = (power * hours)[order]
    if energy.sum() <= 0:
        return STANDARD
    group = np.minimum((np.cumsum(energy) - energy / 2) / energy.sum() * count, count - 1).astype(int)
    parts = np.bincount(group, energy, count)
    mean = lambda x: np.bincount(group, energy * x[order], count) / np.where(parts > 0, parts, 1)  # noqa: E731
    return [(float(g), float(t), float(w)) for g, t, w in zip(mean(light), mean(cell_c), parts / parts.sum(), strict=True) if w > 0]


def spread_loss(model, size, strings, settings, seed, points=STANDARD, ageing=0.0):
    """Part of the energy that is lost because no two modules are alike.

    `points` say in which light and heat the energy is made: (light, cell temperature, part of the energy). `energy_points` takes them from
    the study itself. Each module gets its own light (normal spread), its own temperature (even spread) and its own current (even spread within the
    tolerance). `ageing` is the standard deviation of what the years have taken from each module. One input is then solved twice: module by module each at its own best point, and all together with their real wiring.
    """
    rng = np.random.default_rng(seed)
    strings = min(strings, 24)
    n = size * strings
    light = np.maximum(0.05, 1 + rng.normal(0, settings["light_spread_percent"] / 100, n))
    heat = rng.uniform(-0.5, 0.5, n) * settings["temperature_spread_k"]
    low, high = settings["tolerance_percent"]
    rated = 1 + rng.uniform(low, high, n) / 100
    if ageing:
        rated = rated * np.maximum(0.05, 1 + rng.normal(0, ageing, n))
    lost, whole = 0.0, 0.0
    for level, cell, weight in points:
        g, t = level * light * rated, cell + heat
        alone = best_point(model, g, t)[0].sum()
        numbers = [np.asarray(x)[:, None] for x in diode(model, g, t)]
        current = float(np.max(numbers[0])) * np.concatenate([np.linspace(0, 0.75, 20), np.linspace(0.755, 1.03, 280)])
        volts = np.maximum(np.nan_to_num(voltage(numbers, np.broadcast_to(current, (n, len(current)))), nan=-DIODE, neginf=-DIODE, posinf=-DIODE), -DIODE * 3)
        curves = [(current[None, :], volts[k * size:(k + 1) * size].sum(axis=0)[None, :]) for k in range(strings)]
        grid, total = side_by_side(curves, [1] * strings, 1200)
        together = float(peak(total, grid)[0][0])
        even = float(best_point(model, level, cell)[0])
        curve = np.maximum(voltage([np.asarray(x)[..., None] for x in diode(model, np.array([level]), np.array([cell]))], current[None, :]), -DIODE * 3)
        exact = float(peak(np.broadcast_to(current, curve.shape), curve)[0][0]) / even  # what the grid itself gets wrong
        lost += weight * (alone - together / exact) / alone  # each point stands for its part of the energy
        whole += weight
    return max(0.0, lost / whole)
