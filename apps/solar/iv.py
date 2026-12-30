"""Tabulated module I-V interpolation and analytic piecewise-linear MPP search."""

import itertools

import numpy as np
from pydantic import Field, model_validator

from .resources import Record


class IV(Record):
    source: str
    voltages_v: list[float] = Field(min_length=2, max_length=200)
    # Each row: irradiance W/m2, cell temperature C, currents A at listed voltages.
    curves: list[list[float]] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_grid(self):
        v = self.voltages_v
        if v[0] != 0 or any(a >= b for a, b in itertools.pairwise(v)):
            raise ValueError("IV voltage grid must increase from zero")
        keys = set()
        for row in self.curves:
            if len(row) != len(v) + 2 or row[0] <= 0:
                raise ValueError(
                    "IV row must contain positive irradiance, temperature and one current per voltage"
                )
            current = row[2:]
            if (
                current[-1] != 0
                or any(a < b for a, b in itertools.pairwise(current))
                or min(current) < 0
            ):
                raise ValueError(
                    "IV currents must be nonnegative and nonincreasing, ending at zero"
                )
            key = tuple(row[:2])
            if key in keys:
                raise ValueError("Duplicate IV condition")
            keys.add(key)
        if len(keys) != len({g for g, t in keys}) * len({t for g, t in keys}):
            raise ValueError(
                "IV conditions must form a complete irradiance-temperature grid"
            )
        return self


def interpolate(config, effective, cell):
    g = sorted({r[0] for r in config.curves})
    t = sorted({r[1] for r in config.curves})
    grid = {tuple(row[:2]): np.array(row[2:]) for row in config.curves}
    voltages = np.array(config.voltages_v)
    result = np.zeros((len(effective), 3))

    def brackets(values, value):
        if value < values[0] or value > values[-1]:
            raise ValueError("I-V operating condition outside supplied curve grid")
        i = int(np.searchsorted(values, value, side="right"))
        a, b = values[i - 1], values[min(i, len(values) - 1)]
        return a, b, (value - a) / (b - a) if b != a else 0

    for i, (irr, temp) in enumerate(zip(effective, cell, strict=True)):
        if irr <= 0:
            continue
        ga, gb, fg = brackets(g, irr)
        ta, tb, ft = brackets(t, temp)
        low = grid[ga, ta] * (1 - ft) + grid[ga, tb] * ft
        high = grid[gb, ta] * (1 - ft) + grid[gb, tb] * ft
        currents = low * (1 - fg) + high * fg
        slope = np.diff(currents) / np.diff(voltages)
        intercept = currents[:-1] - slope * voltages[:-1]
        stationary = np.clip(
            -intercept / np.where(slope != 0, 2 * slope, -1),
            voltages[:-1],
            voltages[1:],
        )
        candidates = np.concatenate([voltages, stationary])
        amps = np.interp(candidates, voltages, currents)
        best = int(np.argmax(candidates * amps))
        # P, V, I at the maximum of the piecewise-linear I-V model.
        result[i] = [candidates[best] * amps[best], candidates[best], amps[best]]
    return result.T
