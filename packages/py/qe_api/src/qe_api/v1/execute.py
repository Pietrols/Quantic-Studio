"""Worker side of a v1 run: native engine only, no fallback, no project files."""
import json
import sys

from qe_power.native.contingency import run_contingencies
from qe_power.native.loadflow.register import run_load_flow

PROGRESS = "@progress "


def _progress(done, total, name):
    print(PROGRESS + json.dumps({"done": done, "total": total, "text": name}), file=sys.stderr, flush=True)


def execute(payload):
    network, case, command = payload["network"], payload["case"], payload["command"]
    where = case["scenario_id"], case["grid_ids"]
    if "load_flow" in command:
        result, diagnostics = run_contingencies(network, command, *where, progress=_progress)
    else:
        result, diagnostics = run_load_flow(network, command, *where)
    notes = [d.to_dict() for d in diagnostics]
    if result is None:
        return {"error": True, "diagnostics": notes}
    return {"result": result, "diagnostics": notes}
