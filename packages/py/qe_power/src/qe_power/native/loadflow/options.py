"""Explicit options for the currently supported native NR subset."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Options:
    tolerance_mva: float
    max_iterations_inner: int
    nr_max_voltage_step_pu: float | None = None
    consider_q_limits: bool = False
