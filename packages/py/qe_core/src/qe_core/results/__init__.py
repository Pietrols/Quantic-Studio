"""Immutable study snapshots and local result storage (WP-3.7 candidate)."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
from pathlib import Path

from qe_core.power import apply_scenario
from qe_core.studies import canonical_input_hash, validate_study

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
# partial: every part with supply is solved
SOLVED = ("converged", "partial")
_FIELDS = {"transformers_2w": {"tap_position"}, "transformers_3w": {"tap_position"}, "shunts": {"steps_on"},
           "synchronous_machines": {"q_mvar"}, "static_generators": {"q_mvar"}}


def study_input_hash(network, case, command):
    """Only engineering data, case and command are hashed, not diagram/layout."""
    effective, diagnostics = apply_scenario(network, case.get("scenario_id"))
    if diagnostics:
        raise ValueError("Invalid network or scenario: " + "; ".join(d.message for d in diagnostics))
    effective.pop("scenarios", None)
    # Renaming a case or adding another command to it does not change what this study solves.
    selection = {key: case.get(key) for key in ("id", "grid_ids", "scenario_id", "study_time")}
    return canonical_input_hash({"effective_network": effective, "study_case": selection, "command": command})


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value) or value in (".", ".."):
        raise ValueError("Run and case IDs must be confined file-name components")
    return value


class ResultStore:
    """A result file is the commit marker; results and traces are never overwritten."""

    def __init__(self, project):
        self.project = Path(project).resolve(strict=True)
        if not self.project.is_dir():
            raise ValueError("Project must be a directory")

    def _case(self, case, create=False):
        root = self.project / "results"
        path = root / _identifier(case)
        for item in (root, path):
            if item.is_symlink():
                raise ValueError("Result storage must not follow symlinks")
            if create:
                item.mkdir(exist_ok=True)
        return path

    @staticmethod
    def _write_once(path, value, indent=2):
        data = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, indent=indent)
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            # Atomic no-replace publication; never truncate another run.
            os.link(temporary, path)
        finally:
            os.unlink(temporary)

    def save(self, envelope, result, trace):
        errors = validate_study(envelope, "run")
        if errors:
            raise ValueError("Invalid run envelope: " + "; ".join(d.message for d in errors))
        if envelope["lifecycle"] not in {"completed","failed","cancelled"}:
            raise ValueError("Only terminal runs may be persisted")
        if envelope["valid_result"] and (envelope["lifecycle"] != "completed" or envelope["convergence"] not in SOLVED):
            raise ValueError("Only converged completed runs may declare a valid result")
        path = self._case(envelope["study_case_id"], create=True)
        run = _identifier(envelope["run_id"])
        target, trace_path = path / (run+".json"), path / (run+".trace.json")
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        # A trace can hold a year of hours. With one number in each line it would be several times larger.
        self._write_once(trace_path, trace, None if isinstance(trace, dict) else 2)
        try:
            self._write_once(target, {"envelope": envelope, "result": result})
        except Exception:
            trace_path.unlink(missing_ok=True)
            raise

    def get(self, case, run, current_hash):
        run = _identifier(run)
        path = self._case(case) / (run+".json")
        trace_path = path.with_name(run+".trace.json")
        if path.is_symlink() or trace_path.is_symlink():
            raise ValueError("Result storage must not follow symlinks")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["trace"] = json.loads(trace_path.read_text(encoding="utf-8"))
        data["freshness"] = "current" if data["envelope"]["input_hash"] == current_hash else "stale"
        return data

    def list(self, case, current_hash):
        entries = []
        for path in sorted(self._case(case).glob("*.json")):
            if path.name.endswith(".trace.json"):
                continue
            if path.is_symlink():
                raise ValueError("Result storage must not follow symlinks")
            # The trace can be large and nobody asks for it in a list.
            data = json.loads(path.read_text(encoding="utf-8"))
            entry = {"envelope": data["envelope"], "freshness": "current" if data["envelope"]["input_hash"] == current_hash else "stale"}
            if data["result"] and "plant" in data["result"] and "totals" in data["result"]:
                entry["totals"] = data["result"]["totals"] | {"dc_kw": data["result"]["plant"]["dc_kw"]}
            entries.append(entry)
        return entries


def preview_model_update(network, case, command, envelope, operating_values):
    """Return a copied model with explicit allowed scenario updates and an exact diff.

    Operating values must come from a qualified result adapter, not arbitrary fields.
    Caller presents the diff to the user before persisting the returned model.
    """
    if not envelope.get("valid_result") or envelope.get("lifecycle") != "completed" or envelope.get("convergence") not in SOLVED:
        raise ValueError("Only converged completed results may update a model")
    if envelope.get("input_hash") != study_input_hash(network, case, command):
        raise ValueError("Stale result cannot update current model")
    scenario_id = case.get("scenario_id")
    if scenario_id is None:
        raise ValueError("Select an active scenario before updating operating values")
    model = copy.deepcopy(network)
    scenario = next(s for s in model["scenarios"] if s["id"] == scenario_id)
    targets = {row["id"]:(kind,row) for kind in _FIELDS for row in model[kind]}
    overrides = {row["element_id"]:row for row in scenario["overrides"]}
    diff = []
    for element, fields in operating_values.items():
        if element not in targets:
            raise ValueError(f"Unsupported result update target: {element}")
        kind, row = targets[element]
        for field, value in fields.items():
            if field not in _FIELDS[kind] or isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
                raise ValueError(f"Unsupported result update field: {element}.{field}")
            if field in ("tap_position", "steps_on") and not isinstance(value,int):
                raise ValueError(f"{field} must be an integer")
            entry = overrides.get(element)
            if entry is None:
                entry = {"element_id":element,"fields":{}}
                scenario["overrides"].append(entry)
                overrides[element] = entry
            before = entry["fields"].get(field,row.get(field))
            if before != value:
                entry["fields"][field] = value
                diff.append({"element_id":element,"field":field,"before":before,"after":value})
    _, diagnostics = apply_scenario(model, scenario_id)
    if diagnostics:
        raise ValueError("Invalid scenario update: " + "; ".join(d.message for d in diagnostics))
    return model, diff
