"""Explicit projection at the pandapower adapter boundary."""
from qe_core.migrate import project_v1_to_v02
from qe_core.validation import Outcome

from .solver import solve


def solve_v1(network, request, scenario_id=None):
    legacy, diagnostics = project_v1_to_v02(network, scenario_id)
    if diagnostics:
        return Outcome(diagnostics=diagnostics)
    return solve(legacy, request)
