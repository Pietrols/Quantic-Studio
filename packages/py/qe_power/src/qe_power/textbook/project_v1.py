"""Explicit projection at the textbook solver boundary."""
from qe_core.migrate import project_v1_to_v02
from qe_core.validation import Outcome

from .solver import run_loadflow


def solve_v1(network, request, input_hash, scenario_id=None):
    legacy, diagnostics = project_v1_to_v02(network, scenario_id)
    if diagnostics:
        return Outcome(diagnostics=diagnostics)
    return Outcome(value=run_loadflow(legacy, request, input_hash))
