"""Worker side of a v1 run: native engine only, no fallback, no project files."""
import json
import sys

from qe_power.native.contingency import run_contingencies
from qe_power.native.fault import run_short_circuit
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.study import run_plant_study

from .store import study_of

PROGRESS = "@progress "


def _progress(done, total, name):
    print(PROGRESS + json.dumps({"done": done, "total": total, "text": name}), file=sys.stderr, flush=True)


def execute(payload):
    network, case, command = payload["network"], payload["case"], payload["command"]
    where = case["scenario_id"], case["grid_ids"]
    study = study_of(command)
    if study == "load_flow":
        result, diagnostics = run_load_flow(network, command, *where)
    else:
        engine = {"contingency": run_contingencies, "short_circuit": run_short_circuit}.get(study, run_plant_study)
        result, diagnostics = engine(network, command, *where, progress=_progress)
    notes = [d.to_dict() for d in diagnostics]
    if result is None:
        return {"error": True, "diagnostics": notes}
    return {"result": result, "diagnostics": notes}
