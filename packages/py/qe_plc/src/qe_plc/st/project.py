"""Build a program of a CC-22 automation project. Declarations come as data, only the body is text."""
from __future__ import annotations

from types import SimpleNamespace

from qe_core import Diagnostic
from qe_core.automation import fingerprint, load_profile, validate_project
from qe_core.automation.ladder import elements
from qe_core.automation.project import newer_parts
from qe_core.validation import Outcome, diagnostic

from ..errors import PlcError
from .build import LANGUAGE, assemble
from .ladder import compile_rungs, missing
from .parser import Node, Parser

HERE = [1, 1, 1, 1]  # a declaration is data and has no place in a text


def _type(reference):
    if isinstance(reference, str):
        return Node("named", HERE, key=reference.upper(), name=reference)
    if "string_length" in reference:
        return Node("string", HERE, length=reference["string_length"])
    return Node("array", HERE, bounds=[(b["low"], b["high"]) for b in reference["array"]], of=_type(reference["of"]))


def _initial(row):
    return Node("stored", HERE, value=row["initial"]) if "initial" in row else None


def _name(text):
    return SimpleNamespace(text=text, value=text.upper(), line=1, column=1)


def _declared(row):
    fields = {"name": row["name"], "key": row["name"].upper(), "initial": _initial(row)}
    if row["kind"] == "enumeration":
        return Node("enumeration", HERE, values=[_name(v) for v in row["values"]], **fields)
    if row["kind"] == "structure":
        fields["initial"] = None
        return Node("structure", HERE, **fields, fields=[Node("variable", HERE, name=f["name"], key=f["name"].upper(), type=_type(f["type"]),
                                                              initial=_initial(f)) for f in row["fields"]])
    return Node("alias", HERE, type=_type(row["type"]), **fields)


def _unit(row):
    variables = [Node("variable", HERE, name=v["name"], key=v["name"].upper(), section=v["section"], type=_type(v["type"]),
                      initial=_initial(v), constant=v.get("constant", False), retain=v.get("retain", False)) for v in row["variables"]]
    remarks = ()
    try:
        if row["body"]["language"] == "ld":
            body, temporaries, remarks = compile_rungs(row["body"]["rungs"])
            variables += temporaries
        else:
            body = Parser(row["body"]["text"]).body()
    except PlcError as error:
        error.unit = row["name"].upper()
        raise
    return Node(row["kind"], HERE, name=row["name"], key=row["name"].upper(), variables=variables, body=body, remarks=remarks,
                result=_type(row["return_type"]) if "return_type" in row else None)


def locate(error: PlcError, project) -> Diagnostic:
    """The diagnostic of a build error or a fault, with the ID of its program unit and the place in its body."""
    unit = next((u for u in project["program_units"] if u["name"].upper() == getattr(error, "unit", None)), None)
    if unit and unit["body"]["language"] == "ld" and (found := _element(unit, error)):
        return diagnostic(error.code, f"rung {error.line}, element {error.column}: {error.message}", "elements", found, "$")
    kind, identifier = ("program_units", unit["id"]) if unit else ("project", project["project_id"])
    return diagnostic(error.code, f"line {error.line}, column {error.column}: {error.message}", kind, identifier,
                      f"body:{error.line}:{error.column}")


def _element(unit, error):
    """The ID of the ladder element at a place."""
    rungs = unit["body"]["rungs"]
    rows = list(elements(rungs[error.line - 1])) if 0 < error.line <= len(rungs) else []
    return rows[error.column - 1]["id"] if 0 < error.column <= len(rows) else None


def _unfinished(unit, project):
    """All the places that are not filled in yet, and not only the first one."""
    for rung, element, text in missing(unit):
        error = PlcError("INCOMPLETE", text, rung, element)
        error.unit = unit["name"].upper()
        yield locate(error, project)


def _warning(row, project):
    error = PlcError(row["code"], row["message"], *row["span"][:2])
    error.unit = row["unit"]
    found = locate(error, project)
    if row["code"] == "BLOCK_NOT_CALLED" and found.element_ref["element_type"] == "elements":  # it belongs to a declaration, which is at no rung
        unit = next(u for u in project["program_units"] if u["name"].upper() == row["unit"])
        name = row["message"].split(" ", 1)[0]
        found = diagnostic(row["code"], row["message"], "variables", next(v["id"] for v in unit["variables"] if v["name"] == name), "name")
    return Diagnostic(found.code, found.message, found.element_ref, "warning")


def build_project(project, instance_id, checked=False) -> Outcome:
    """IR of the program behind a program instance, with the profile of its controller. `checked`: the caller knows that the project is valid."""
    errors = [] if checked else [d for d in validate_project(project) if d.severity == "error"]
    if errors:
        return Outcome(diagnostics=errors)
    found = next(((c, i) for c in project["controllers"] for r in c["resources"] for i in r["program_instances"] if i["id"] == instance_id), None)
    if found is None:
        return Outcome(diagnostics=[diagnostic("MISSING_LINK", "The program instance does not exist", "program_instances", instance_id, "id")])
    controller, instance = found
    if controller["profile"]["profile_id"] != LANGUAGE:
        return Outcome(diagnostics=[diagnostic("PROFILE_LANGUAGE", f"This front end builds {LANGUAGE} only", "controllers", controller["id"], "profile")])
    if part := next((p for p in newer_parts(project) if p[0] == "channels"), None):
        return Outcome(diagnostics=[diagnostic("CHANNEL_PART", "This part of an analog channel can be stored, but no run uses it yet", *part)])
    return build_units(project, instance["unit_id"], load_profile(**controller["profile"]))


def build_units(project, program_id, profile) -> Outcome:
    """IR of a program of a valid project with everything that it can use."""
    if empty := [d for u in project["program_units"] if u["body"]["language"] == "ld" for d in _unfinished(u, project)]:
        return Outcome(diagnostics=empty)
    try:
        units = [_unit(u) for u in project["program_units"]]
        program = units[next(k for k, u in enumerate(project["program_units"]) if u["id"] == program_id)]
        document = assemble([_declared(t) for t in project["data_types"]], units, program, profile,
                            fingerprint([project["data_types"], project["program_units"]]))
        return Outcome(document, [_warning(row, project) for row in document["warnings"]])
    except PlcError as error:
        return Outcome(diagnostics=[locate(error, project)])
