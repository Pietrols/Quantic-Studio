import copy
import json
from pathlib import Path

import pytest
from qe_core.results import ResultStore, study_input_hash


def fixture():
    network = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    case = {"id":"case","scenario_id":"s1","grid_ids":["g1"],"command_ids":["c"]}
    command = {"id":"c","method":"newton_raphson"}
    envelope = {"schema_version":"1.0.0","run_id":"run","project_id":"p","model_revision":"rev",
                "study_case_id":"case","command_id":"c","input_hash":study_input_hash(network,case,command),
                "engine":"native","engine_version":"0.1","lifecycle":"completed","convergence":"converged",
                "limit_assessment":"not_evaluated","diagnostics":[],"trace_ref":"run.trace.json","valid_result":True}
    return network, case, command, envelope


def test_result_immutable_and_stale_on_engineering_edit(tmp_path):
    network, case, command, envelope = fixture()
    store = ResultStore(tmp_path)
    store.save(envelope, {"status":"solved"}, {"iteration":1})
    assert store.get("case","run",envelope["input_hash"])["freshness"] == "current"
    edited = copy.deepcopy(network)
    edited["lines"][0]["length_km"] = 2
    assert store.list("case",study_input_hash(edited,case,command))[0]["freshness"] == "stale"
    assert store.get("case","run",envelope["input_hash"])["result"] == {"status":"solved"}
    with pytest.raises(FileExistsError):
        store.save(envelope,{}, {})
    with pytest.raises(ValueError):
        store.get("../outside","run",envelope["input_hash"])
