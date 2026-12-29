"""Run the bounded CC-6 scan engine using the validated snapshot."""

from qe_plc import run_scan_study

from ..responses import study_response


def execute(payload):
    result, diagnostics = run_scan_study(
        payload["model"], payload["request"], payload["series"],
        input_files=payload["input_files"],
    )
    if result is None:
        return {"error": True, "diagnostics": diagnostics}
    return study_response(payload, result)
