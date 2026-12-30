"""Validation of version-one study objects independent of solver execution."""
import hashlib
import json

from jsonschema import Draft202012Validator, FormatChecker

from qe_core.validation import contract_root, diagnostic

PATHS = {"diagram": "project/diagram", "case": "studies/study-case",
         "command": "studies/load-flow-command", "run": "studies/run-envelope"}
TRANSITIONS = {"queued": {"running", "cancelled", "failed"},
               "running": {"completed", "failed", "cancelled"},
               "completed": set(), "failed": set(), "cancelled": set()}


def canonical_input_hash(value):
    """Hash immutable JSON inputs; reject NaN and infinity."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def transition_allowed(before, after):
    return after in TRANSITIONS.get(before, set())


def validate_study(doc, kind, network=None):
    schema = json.loads((contract_root() / (PATHS[kind] + ".schema.json")).read_text())
    identifier = doc.get("id", doc.get("run_id", kind)) if isinstance(doc, dict) else kind
    errors = [
        diagnostic("SCHEMA_INVALID", e.message, kind, identifier, ".".join(map(str, e.path)) or "$")
        for e in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(doc)
    ]
    if errors:
        return errors
    if kind == "case" and network is not None:
        if doc["scenario_id"] is not None and doc["scenario_id"] not in {s["id"] for s in network["scenarios"]}:
            errors.append(diagnostic("UNKNOWN_SCENARIO", "Unknown scenario", kind, identifier, "scenario_id"))
        if set(doc["grid_ids"]) - {g["id"] for g in network["grids"]}:
            errors.append(diagnostic("UNKNOWN_GRID", "Unknown grid", kind, identifier, "grid_ids"))
    if kind == "diagram":
        for diagram in doc["diagrams"]:
            ids = [symbol["id"] for symbol in diagram["symbols"]]
            if len(set(ids)) != len(ids):
                errors.append(diagnostic("DUPLICATE_SYMBOL", "Duplicate symbol identity", kind, diagram["id"], "symbols"))
            for wire in diagram["connections"]:
                if {wire["from_symbol_id"], wire["to_symbol_id"]} - set(ids):
                    errors.append(diagnostic("UNKNOWN_SYMBOL", "Connection references unknown symbol", kind, wire["id"], "connections"))
    return errors
