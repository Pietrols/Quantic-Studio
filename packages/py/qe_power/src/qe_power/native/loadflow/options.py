"""Load flow command options for the native methods, with the contract's defaults."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Options:
    tolerance_mva: float
    max_iterations_inner: int
    nr_max_voltage_step_pu: float | None = None
    consider_q_limits: bool = False
    max_iterations_outer: int = 20
    load_voltage_dependency: bool = True
    automatic_tap_adjustment: str = "off"  # or "stepped", "continuous"
    automatic_shunt_adjustment: bool = False
    distributed_slack: str = "none"  # or "by_generation", "by_load"
    automatic_reference: bool = False  # let the largest regulating machine hold an island without a slack

    def problem(self):
        """The first reason these options cannot be used, or None."""
        cap = self.nr_max_voltage_step_pu
        if not math.isfinite(self.tolerance_mva) or self.tolerance_mva <= 0:
            return "tolerance_mva must be positive"
        if self.max_iterations_inner < 1 or self.max_iterations_outer < 1:
            return "Iteration limits must be at least 1"
        if cap is not None and (not math.isfinite(cap) or cap <= 0):
            return "nr_max_voltage_step_pu must be positive"
        if self.automatic_tap_adjustment not in ("off", "stepped", "continuous"):
            return f"Unknown tap adjustment {self.automatic_tap_adjustment}"
        if self.distributed_slack not in ("none", "by_generation", "by_load"):
            return f"Unknown distributed slack mode {self.distributed_slack}"
        return None
