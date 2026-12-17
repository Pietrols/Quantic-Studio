"""Compare independently supplied references without relaxing tolerances."""
from dataclasses import dataclass
from time import perf_counter

import numpy as np


@dataclass(frozen=True)
class Comparison:
    voltage_pu: float
    angle_degree: float
    p_mw: float
    q_mvar: float
    passed: bool


def compare(actual, reference, tolerances):
    """Inputs are mappings of stable IDs to named numerical quantities."""
    if not actual or actual.keys() != reference.keys():
        raise ValueError("Actual and reference IDs must match and be nonempty")
    quantities = ("voltage_pu", "angle_degree", "p_mw", "q_mvar")
    errors = []
    for quantity in quantities:
        differences = []
        for identifier, row in reference.items():
            if quantity not in row:
                continue
            left, right = actual[identifier].get(quantity), row[quantity]
            if left is None or not np.isfinite(left) or not np.isfinite(right):
                raise ValueError(f"Missing or non-finite {quantity} for {identifier}")
            difference = left - right
            if quantity == "angle_degree":
                difference = (difference + 180) % 360 - 180
            differences.append(abs(difference))
        errors.append(max(differences, default=0.0))
    passed = all(error <= tolerances[key] for error, key in zip(errors, quantities, strict=True))
    return Comparison(*errors, passed)


def timed(solver, repetitions):
    """Return raw elapsed wall times; no capacity guarantee."""
    if repetitions < 1:
        raise ValueError("At least one repetition required")
    samples = []
    results = []
    for _ in range(repetitions):
        start = perf_counter()
        results.append(solver())
        samples.append(perf_counter() - start)
    return results, samples
