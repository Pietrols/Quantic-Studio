"""Execute the offline fixed-tilt PV study on its validated local input snapshot."""
from qe_pv.adapters.pvlib import run_yield_study

from ..responses import study_response


def execute(payload):
    result, diagnostics = run_yield_study(
        payload["model"], payload["request"], payload["series"], input_files=payload["input_files"],
    )
    if result is None:
        return {"error": True, "diagnostics": diagnostics}
    return study_response(payload, result)
