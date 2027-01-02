"""Validation of the automation project (CC-22, CC-25), diagram and capability profile."""
from __future__ import annotations

import json
import math
from functools import lru_cache

import pint
from jsonschema import Draft202012Validator

from qe_core.plc_contracts import LANGUAGE, RESERVED
from qe_core.units import _REGISTRY
from qe_core.validation import contract_root, diagnostic

from .ladder import RUNS_RUNGS, check_rungs, elements
from .profiles import available_profiles, load_profile
from .types import (
    BITS,
    ELEMENTARY,
    MAX_ELEMENTS,
    MAX_TYPE_NESTING,
    NUMERIC,
    STRING_LENGTH,
    elementary_fault,
)

VERSIONS = {"project": ("1.0.0", "1.1.0"), "diagram": ("1.0.0",), "capability-profile": ("1.0.0",)}
ANALOG = ("scaling", "limits", "filter_ms", "deadband", "stale_after_ms", "quality_tag_id")
SECTIONS = {
    "program": {"input", "output", "in_out", "internal", "temporary", "external"},
    "function_block": {"input", "output", "in_out", "internal", "temporary", "external"},
    "function": {"input", "output", "in_out", "temporary"},
}
KEYWORDS = frozenset(
    """PROGRAM END_PROGRAM FUNCTION END_FUNCTION FUNCTION_BLOCK END_FUNCTION_BLOCK VAR VAR_INPUT VAR_OUTPUT
    VAR_IN_OUT VAR_TEMP VAR_EXTERNAL VAR_GLOBAL END_VAR CONSTANT RETAIN NON_RETAIN TYPE END_TYPE STRUCT END_STRUCT
    ARRAY OF AT IF THEN ELSIF ELSE END_IF CASE END_CASE FOR TO BY DO END_FOR WHILE END_WHILE REPEAT UNTIL
    END_REPEAT EXIT CONTINUE RETURN AND OR XOR NOT MOD TRUE FALSE POINTER REF_TO JMP""".split()
) | ELEMENTARY | RESERVED


@lru_cache(maxsize=8)
def _validator(root, name):
    return Draft202012Validator(json.loads((root / "automation" / f"{name}.schema.json").read_text(encoding="utf-8")))


def _where(doc, path, name):
    """The nearest object on the path that has an ID, and the field below it."""
    kind, identifier, start = name, "$", 0
    if isinstance(doc, dict):
        identifier = doc.get("project_id", doc.get("profile_id", "$"))
    node = doc
    for position, part in enumerate(path):
        try:
            node = node[part]
        except (KeyError, IndexError, TypeError):
            break
        if isinstance(node, dict) and isinstance(node.get("id"), str):
            group = [p for p in path[: position + 1] if isinstance(p, str)]
            # An element of a rung lies in groups of groups; all of them are elements to the reader.
            kind = "elements" if "rungs" in group and group[-1] != "rungs" else group[-1] if group else name
            identifier, start = node["id"], position + 1
    return kind, identifier, ".".join(str(p) for p in path[start:]) or "$"


def _nearest(error):
    """When a value fits none of several forms, the mistake inside the form that it follows furthest, if there is one."""
    while error.validator == "oneOf" and error.context:
        forms = {}
        for inner in error.context:
            forms.setdefault(inner.schema_path[0], []).append(inner)
        best = max(forms.values(), key=lambda found: (min(len(e.path) for e in found), -len(found)))
        if min(len(e.path) for e in best) == 0:
            return error
        error = best[0]
    return error


def _structure(doc, name):
    """Version, finite numbers and schema. Later checks may rely on the shape when this is empty."""
    version = doc.get("schema_version") if isinstance(doc, dict) else None
    if isinstance(version, str) and version not in VERSIONS[name]:
        return [diagnostic("SCHEMA_VERSION", f"Version {version[:40]} is not supported; supported: "
                           + ", ".join(VERSIONS[name]), *_where(doc, (), name)[:2], "schema_version")]
    errors = []
    stack = [((), doc)]
    while stack:
        path, node = stack.pop()
        if len(path) > 64:
            return [diagnostic("NESTING", "The document is nested too deeply", *_where(doc, path[:4], name))]
        if isinstance(node, float) and not math.isfinite(node):
            errors.append(diagnostic("NONFINITE", "Numbers must be finite", *_where(doc, path, name)))
        elif isinstance(node, dict):
            stack.extend(((*path, k), v) for k, v in node.items())
        elif isinstance(node, list):
            stack.extend(((*path, i), v) for i, v in enumerate(node))
    for error in _validator(contract_root(), name).iter_errors(doc):
        if "body" in error.path:
            error = _nearest(error)
        path = list(error.absolute_path)
        if error.validator == "required":
            path.append(next(k for k in error.validator_value if k not in error.instance))
        errors.append(diagnostic("SCHEMA_INVALID", error.message[:300], *_where(doc, path, name)))
    return errors


class _Scope:
    """Names that must differ inside one scope. Structured Text ignores case (Bolton p. 169)."""

    def __init__(self, errors, reserved):
        self.errors, self.reserved, self.seen = errors, reserved, {}

    def add(self, kind, identifier, name, field="name"):
        key = name.upper()
        if key in self.reserved:
            self.errors.append(diagnostic("RESERVED_NAME", f"{name} is a reserved word", kind, identifier, field))
        elif key in self.seen:
            self.errors.append(diagnostic("DUPLICATE_NAME", f"{name} is already used as {self.seen[key]}"
                                          " (names are not case sensitive)", kind, identifier, field))
        self.seen.setdefault(key, name)


class _Types:
    """Resolves type references of a project and checks values against them."""

    def __init__(self, doc):
        chosen = [load_profile(**c["profile"]) for c in doc["controllers"]]
        if not chosen or None in chosen:
            chosen = [load_profile(*key) for key in available_profiles()]
        # A project for the CC-6 subset alone keeps the shorter word list of that subset, so an old
        # program with a variable named DO or OF still migrates.
        ids = {c["profile"]["profile_id"] for c in doc["controllers"]}
        self.reserved = RESERVED if ids == {LANGUAGE} else KEYWORDS
        self.declared = {t["name"].upper(): t for t in doc["data_types"]}
        self.blocks = {u["name"].upper(): u for u in doc["program_units"] if u["kind"] == "function_block"}
        self.library = {b.upper() for profile in chosen for b in profile["library"]["blocks"]}

    def exists(self, reference):
        if isinstance(reference, dict):
            return "of" not in reference or self.exists(reference["of"])
        name = reference.upper()
        return name in ELEMENTARY or name in self.declared or name in self.blocks or name in self.library

    def is_block(self, reference):
        """True when the type is, or an array or alias of it leads to, a function block."""
        for _ in range(MAX_TYPE_NESTING):
            if isinstance(reference, dict):
                if "of" not in reference:
                    return False
                reference = reference["of"]
                continue
            name = reference.upper()
            if name in self.blocks or name in self.library and name not in self.declared:
                return True
            row = self.declared.get(name)
            if row is None or row["kind"] != "alias":
                return False
            reference = row["type"]
        return False

    def parts(self, reference):
        """Type references directly inside a reference."""
        if isinstance(reference, dict):
            return [reference["of"]] if "of" in reference else []
        name = reference.upper()
        row = self.declared.get(name)
        if row:
            return [row["type"]] if row["kind"] == "alias" else [f["type"] for f in row.get("fields", [])]
        if name in self.blocks:
            return [v["type"] for v in self.blocks[name]["variables"] if v["section"] not in ("in_out", "external")]
        return []

    def measure(self, reference, path=(), known=None):
        """(nesting, elements) of a type. Raises ValueError when it contains itself or is too large."""
        known = {} if known is None else known
        key = reference.upper() if isinstance(reference, str) else None
        if key in known:
            return known[key]
        if key is not None and key in path:
            raise ValueError(f"{reference} contains itself")
        if len(path) > MAX_TYPE_NESTING:
            raise ValueError(f"Types are nested more than {MAX_TYPE_NESTING} deep")
        inner = [self.measure(p, (*path, key), known) for p in self.parts(reference)]
        depth, size = 1 + max((d for d, _ in inner), default=0), sum(s for _, s in inner) or 1
        if isinstance(reference, dict) and "array" in reference:
            for bound in reference["array"]:
                size *= max(0, bound["high"] - bound["low"] + 1)
        if size > MAX_ELEMENTS:
            raise ValueError(f"The type holds more than {MAX_ELEMENTS} elements")
        if key is not None:
            known[key] = depth, size
        return depth, size

    def base(self, reference):
        """Elementary name behind a reference, or None."""
        for _ in range(MAX_TYPE_NESTING):
            if isinstance(reference, dict):
                return "STRING" if "string_length" in reference else None
            if reference.upper() in ELEMENTARY:
                return reference.upper()
            row = self.declared.get(reference.upper())
            if row is None or row["kind"] != "alias":
                return None
            reference = row["type"]
        return None

    def fault(self, value, reference):
        """Why a value does not fit a type, or None. Only for types that measure() accepts."""
        if isinstance(reference, dict):
            if "string_length" in reference:
                return elementary_fault(value, "STRING", reference["string_length"])
            size = math.prod(b["high"] - b["low"] + 1 for b in reference["array"])
            if not isinstance(value, list) or len(value) != size:
                return f"must be a list of {size} values"
            return next((f"item {i} {f}" for i, v in enumerate(value) if (f := self.fault(v, reference["of"]))), None)
        name = reference.upper()
        if name in ELEMENTARY:
            return elementary_fault(value, name, STRING_LENGTH)
        row = self.declared.get(name)
        if row is None:
            return "is not allowed: a function block takes no initial value"
        if row["kind"] == "alias":
            return self.fault(value, row["type"])
        if row["kind"] == "enumeration":
            good = isinstance(value, str) and value.upper() in {v.upper() for v in row["values"]}
            return None if good else f"must be a value of {row['name']}"
        if not isinstance(value, dict):
            return "must be an object with the fields of " + row["name"]
        fields = {f["name"].upper(): f for f in row["fields"]}
        for key, item in value.items():
            if key.upper() not in fields:
                return f"has the unknown field {key}"
            problem = self.fault(item, fields[key.upper()]["type"])
            if problem:
                return f"field {key} {problem}"
        return None

    def same(self, left, right):
        """Same type after aliases are followed. Names ignore case."""
        def plain(reference):
            for _ in range(MAX_TYPE_NESTING):
                if isinstance(reference, dict):
                    if "string_length" in reference:
                        return ("STRING", reference["string_length"])
                    return (tuple((b["low"], b["high"]) for b in reference["array"]), plain(reference["of"]))
                row = self.declared.get(reference.upper())
                if row is None or row["kind"] != "alias":
                    return ("STRING", STRING_LENGTH) if reference.upper() == "STRING" else reference.upper()
                reference = row["type"]
            return None
        return plain(left) == plain(right)


def _unit_known(text):
    try:
        _REGISTRY.parse_units(text)
        return True
    except (pint.errors.PintError, ValueError, TypeError, AttributeError, KeyError):
        return False


def _identified(doc):
    """Every object with an ID, with the name of the list that holds it."""
    stack = [("project", doc)]
    while stack:
        kind, node = stack.pop()
        if isinstance(node, dict):
            if kind != "project":
                yield kind, node
            if kind == "program_units" and "rungs" in node["body"]:
                for rung in node["body"]["rungs"]:
                    yield "rungs", rung
                    yield from (("elements", element) for element in elements(rung))
            for key, child in node.items():
                if isinstance(child, list):
                    stack.extend((key, item) for item in reversed(child) if isinstance(item, dict) and "id" in item)


def _declaration(kind, row, types, errors):
    """Checks shared by variables, tags, structure fields and aliases."""
    identifier = row.get("id", row.get("name"))
    if not types.exists(row["type"]):
        errors.append(diagnostic("UNKNOWN_TYPE", "The type is not declared", kind, identifier, "type"))
        return False
    for bound in row["type"].get("array", []) if isinstance(row["type"], dict) else []:
        if bound["low"] > bound["high"]:
            errors.append(diagnostic("ARRAY_BOUNDS", "The low bound is above the high bound", kind, identifier, "type"))
            return False
    if "unit" in row:
        if not _unit_known(row["unit"]):
            errors.append(diagnostic("UNKNOWN_UNIT", f"Unit {row['unit']} is not known", kind, identifier, "unit"))
        reference = row["type"]["of"] if isinstance(row["type"], dict) and "of" in row["type"] else row["type"]
        if types.base(reference) not in NUMERIC:
            errors.append(diagnostic("UNIT_ON_TYPE", "Only integer and real values carry a unit", kind, identifier, "unit"))
    return True


def _initial(kind, row, types, errors):
    if "initial" in row and (fault := types.fault(row["initial"], row["type"])):
        errors.append(diagnostic("INITIAL_VALUE", "The initial value " + fault, kind, row.get("id", row.get("name")), "initial"))


def _data_types(doc, types, errors):
    good = True
    for row in doc["data_types"]:
        if row["kind"] == "enumeration":
            scope = _Scope(errors, types.reserved)
            for i, value in enumerate(row["values"]):
                scope.add("data_types", row["id"], value, f"values.{i}")
            if "initial" in row and row["initial"].upper() not in scope.seen:
                errors.append(diagnostic("INITIAL_VALUE", "The initial value is not in the list", "data_types", row["id"], "initial"))
        rows = row["fields"] if row["kind"] == "structure" else [row] if row["kind"] == "alias" else []
        scope = _Scope(errors, types.reserved)
        for part in rows:
            part = {**part, "id": row["id"]}
            if row["kind"] == "structure":
                scope.add("data_types", row["id"], part["name"], f"fields.{part['name']}")
            good &= _declaration("data_types", part, types, errors)
            if types.is_block(part["type"]):
                errors.append(diagnostic("BLOCK_IN_TYPE", "A data type cannot hold a function block", "data_types", row["id"], "type"))
    if not good:
        return False
    known = {}
    for kind, rows in (("data_types", doc["data_types"]), ("program_units", types.blocks.values())):
        for row in rows:
            try:
                types.measure(row["name"], (), known)
            except ValueError as exc:
                errors.append(diagnostic("TYPE_STRUCTURE", str(exc), kind, row["id"], "type"))
                return False
    for row in doc["data_types"]:
        for part in row["fields"] if row["kind"] == "structure" else [row] if row["kind"] == "alias" else []:
            _initial("data_types", {**part, "id": row["id"]}, types, errors)
    return True


def _program_units(doc, types, errors):
    good = True
    for unit in doc["program_units"]:
        if unit["body"]["language"] == "ld":
            errors.extend(check_rungs(unit))
        if (unit["kind"] == "function") != ("return_type" in unit):
            errors.append(diagnostic("RETURN_TYPE", "A function needs a return type; other program units have none",
                                     "program_units", unit["id"], "return_type"))
        elif "return_type" in unit and (not types.exists(unit["return_type"]) or types.is_block(unit["return_type"])):
            errors.append(diagnostic("UNKNOWN_TYPE", "The return type is not a data type", "program_units", unit["id"], "return_type"))
        scope = _Scope(errors, types.reserved)
        if unit["kind"] == "function":
            scope.seen[unit["name"].upper()] = unit["name"]  # the name of a function is its result
        for row in unit["variables"]:
            def issue(code, field, message, row=row):
                errors.append(diagnostic(code, message, "variables", row["id"], field))
            scope.add("variables", row["id"], row["name"])
            section = row["section"]
            if section not in SECTIONS[unit["kind"]]:
                issue("VARIABLE_SECTION", "section", f"A {unit['kind']} has no {section} variables")
            if not _declaration("variables", row, types, errors):
                good = False
                continue
            if types.is_block(row["type"]) and section != "internal":
                issue("BLOCK_SECTION", "section", "A function block instance is an internal variable")
            if "initial" in row and section in ("in_out", "external"):
                issue("INITIAL_VALUE", "initial", f"An {section} variable refers to a value that lives elsewhere")
            if row.get("constant") and (section not in ("internal", "temporary") or "initial" not in row):
                issue("CONSTANT", "constant", "A constant is an internal or temporary variable with an initial value")
            if row.get("retain") and (row.get("constant") or section not in ("internal", "output", "input") or unit["kind"] == "function"):
                issue("RETAIN", "retain", "This variable cannot be retained")
    return good


def _controllers(doc, index, types, errors):
    owners = {}
    checked = []
    for controller in doc["controllers"]:
        key = controller["profile"]["profile_id"], controller["profile"]["version"]
        profile = load_profile(*key)
        if profile is None:
            errors.append(diagnostic("UNKNOWN_PROFILE", f"Profile {key[0]} version {key[1]} is not installed",
                                     "controllers", controller["id"], "profile"))
        local = {}
        for resource in controller["resources"]:
            scope = _Scope(errors, types.reserved)
            tags = {t["id"]: t for t in resource["tags"]}
            local |= tags
            for tag in resource["tags"]:
                scope.add("tags", tag["id"], tag["name"])
                if _declaration("tags", tag, types, errors):
                    if types.is_block(tag["type"]):
                        errors.append(diagnostic("BLOCK_SECTION", "A tag cannot be a function block", "tags", tag["id"], "type"))
                    else:
                        _initial("tags", tag, types, errors)
            tasks = {t["id"] for t in resource["tasks"]}
            for task in resource["tasks"]:
                if task["kind"] == "event":
                    trigger = tags.get(task["trigger_tag_id"])
                    if trigger is None or types.base(trigger["type"]) != "BOOL":
                        errors.append(diagnostic("MISSING_LINK", "The trigger must be a BOOL tag of this resource",
                                                 "tasks", task["id"], "trigger_tag_id"))
            writers = {}
            for instance in resource["program_instances"]:
                scope.add("program_instances", instance["id"], instance["name"])
                _instance(instance, tags, tasks, index, types, profile, writers, errors)
        for module in controller["io_modules"]:
            for channel in module["channels"]:
                checked.append((channel, local))
                if channel["tag_id"] is None:
                    continue
                def issue(code, message, channel=channel):
                    errors.append(diagnostic(code, message, "channels", channel["id"], "tag_id"))
                tag = local.get(channel["tag_id"])
                if tag is None:
                    issue("MISSING_LINK", "The channel must name a tag of this controller")
                    continue
                base = types.base(tag["type"])
                if channel["signal"] == "digital" and base != "BOOL" or channel["signal"] == "analog" and base not in NUMERIC | set(BITS):
                    issue("CHANNEL_TYPE", f"A {channel['signal']} channel does not match the type of tag {tag['name']}")
                if tag["id"] in owners:
                    issue("DUPLICATE_LINK", f"Tag {tag['name']} already belongs to channel {owners[tag['id']]}")
                owners.setdefault(tag["id"], channel["id"])
    for channel, local in checked:  # after all tags have their channel
        _analog(channel, local, owners, types, errors)


def _analog(channel, tags, owners, types, errors):
    """The parts of CC-25 that say how the raw number of an analog channel becomes a value."""
    def issue(code, field, message):
        errors.append(diagnostic(code, message, "channels", channel["id"], field))

    given = [part for part in ANALOG if part in channel]
    if channel["signal"] != "analog":
        for part in given:
            issue("CHANNEL_PART", part, "Only an analog channel has this")
        return
    if channel["direction"] != "input":
        for part in given:
            if part != "scaling":
                issue("CHANNEL_PART", part, "Only an input has this. An analog output has a scaling only")
    tag, scaling, limits = tags.get(channel["tag_id"]), channel.get("scaling"), channel.get("limits")
    if scaling:
        if scaling["raw_low"] == scaling["raw_high"]:
            issue("CHANNEL_RANGE", "scaling.raw_high", "The two raw values must differ, or the line through them is not defined")
        if scaling["low"] == scaling["high"]:
            issue("CHANNEL_RANGE", "scaling.high", "The two values must differ")
        if "unit" in scaling and not _unit_known(scaling["unit"]):
            issue("UNKNOWN_UNIT", "scaling.unit", f"Unit {scaling['unit']} is not known")
        if tag and types.base(tag["type"]) not in ("REAL", "LREAL"):
            issue("CHANNEL_TYPE", "scaling", f"A scaled value has decimals, so tag {tag['name']} must be REAL or LREAL")
        elif tag:
            for end in ("low", "high"):
                if fault := types.fault(scaling[end], tag["type"]):
                    issue("CHANNEL_RANGE", f"scaling.{end}", f"The {end} value " + fault)
            if scaling.get("unit") != tag.get("unit"):
                issue("CHANNEL_UNIT", "scaling.unit", f"The scaling has {scaling.get('unit', 'no unit')}, tag {tag['name']} has "
                      f"{tag.get('unit', 'no unit')}. Both must say the same")
    for part in ("filter_ms", "deadband"):  # a filtered value has decimals, and a word of bits has no small change
        if part in channel and tag and types.base(tag["type"]) not in (("REAL", "LREAL") if part == "filter_ms" else NUMERIC):
            issue("CHANNEL_TYPE", part, f"Tag {tag['name']} must be " + ("REAL or LREAL" if part == "filter_ms" else "a number"))
    if limits:
        if "under" not in limits and "over" not in limits:
            issue("CHANNEL_RANGE", "limits", "Give a lower limit, an upper limit or both")
        if "under" in limits and "over" in limits and limits["under"] >= limits["over"]:
            issue("CHANNEL_RANGE", "limits.over", "The upper limit must be above the lower one")
        if (limits["answer"] == "value") != ("value" in limits):
            issue("CHANNEL_RANGE", "limits.value", "The answer value, and only that, needs a value")
        elif "value" in limits and tag and (fault := types.fault(limits["value"], tag["type"])):
            issue("CHANNEL_RANGE", "limits.value", "The value " + fault)
        if limits["answer"] in ("low", "high") and not scaling:
            issue("CHANNEL_RANGE", "limits.answer", f"The answer {limits['answer']} is an end of the scaling, and this channel has none")
    if "quality_tag_id" in channel:
        quality = tags.get(channel["quality_tag_id"])
        if quality is None:
            issue("MISSING_LINK", "quality_tag_id", "The channel must name a tag of this controller")
        elif types.base(quality["type"]) != "BOOL":
            issue("CHANNEL_TYPE", "quality_tag_id", f"Tag {quality['name']} must be BOOL")
        elif quality["id"] in owners:
            issue("DUPLICATE_LINK", "quality_tag_id", f"Tag {quality['name']} already belongs to channel {owners[quality['id']]}")
        owners.setdefault(channel["quality_tag_id"], channel["id"])


def _instance(instance, tags, tasks, index, types, profile, writers, errors):
    def issue(code, field, message, severity="error"):
        found = diagnostic(code, message, "program_instances", instance["id"], field)
        errors.append(found if severity == "error" else type(found)(code, message, found.element_ref, severity))
    if instance["task_id"] not in tasks:
        issue("MISSING_LINK", "task_id", "The task must belong to the same resource")
    kind, unit = index.get(instance["unit_id"], (None, None))
    if kind != "program_units" or unit["kind"] != "program":
        issue("MISSING_LINK", "unit_id", "The program unit must be a program of this project")
        return
    variables, used = {v["id"]: v for v in unit["variables"]}, set()
    for i, link in enumerate(instance["connections"]):
        field = f"connections.{i}"
        variable, tag = variables.get(link["variable_id"]), tags.get(link["tag_id"])
        if variable is None or variable["section"] not in ("input", "output", "in_out"):
            issue("MISSING_LINK", field + ".variable_id", "Must name an input, output or in-out variable of the program")
        elif tag is None:
            issue("MISSING_LINK", field + ".tag_id", "Must name a tag of the same resource")
        else:
            if variable["id"] in used:
                issue("DUPLICATE_LINK", field + ".variable_id", f"{variable['name']} is connected twice")
            used.add(variable["id"])
            if not types.same(variable["type"], tag["type"]):
                issue("CONNECTION_TYPE", field, f"{variable['name']} and tag {tag['name']} have different types")
            if variable["section"] == "output":
                if tag["id"] in writers:
                    issue("SEVERAL_WRITERS", field, f"Tag {tag['name']} is also written by {writers[tag['id']]}; the last one to run wins", "warning")
                writers.setdefault(tag["id"], instance["name"])
    for variable in unit["variables"]:
        if variable["section"] == "in_out" and variable["id"] not in used:
            issue("MISSING_LINK", "connections", f"In-out variable {variable['name']} needs a tag")
        if variable["section"] == "external":
            tag = next((t for t in tags.values() if t["name"].upper() == variable["name"].upper()), None)
            if tag is None or not types.same(variable["type"], tag["type"]):
                issue("MISSING_LINK", "unit_id", f"External variable {variable['name']} needs a tag of the same name and type")
    if profile:
        for code, message in _unsupported(unit, types, profile, set()):
            issue(code, "unit_id", message)


def _unsupported(unit, types, profile, seen):
    """What a program needs, directly or through its data types and blocks, that the profile lacks."""
    if unit["kind"] not in profile["program_unit_kinds"]:
        yield "PROFILE_UNIT", f"Profile {profile['profile_id']} does not support a {unit['kind']} ({unit['name']})"
    allowed, blocks = set(profile["types"]), {b.upper() for b in profile["library"]["blocks"]}
    language = unit["body"]["language"]
    if language not in profile["languages"] and not (language == "ld" and profile["profile_id"] in RUNS_RUNGS):
        yield "PROFILE_LANGUAGE", f"Profile {profile['profile_id']} does not support this language"
    queue = [v["type"] for v in unit["variables"]] + ([unit["return_type"]] if "return_type" in unit else [])
    while queue:
        reference = queue.pop()
        if isinstance(reference, dict):
            name, needed = None, "array" if "of" in reference else None
            if needed is None and "STRING" not in allowed:
                yield "PROFILE_TYPE", f"Profile {profile['profile_id']} does not support STRING"
        else:
            name = reference.upper()
            if name in seen:
                continue
            seen.add(name)
            row = types.declared.get(name)
            needed = row["kind"] if row else None
            if name in types.blocks:
                yield from _unsupported(types.blocks[name], types, profile, seen)
                continue
            if row is None and name not in allowed and name not in blocks:
                yield "PROFILE_TYPE", f"Profile {profile['profile_id']} does not support {reference}"
        if needed and needed not in profile["derived_types"]:
            yield "PROFILE_TYPE", f"Profile {profile['profile_id']} does not support {needed} types"
        queue.extend(types.parts(reference))


def _plant(doc, index, types, errors):
    owners = {}

    def bool_tag(kind, row, field, identifier):
        group, tag = index.get(identifier, (None, None))
        if group != "tags":
            errors.append(diagnostic("MISSING_LINK", "Must name a tag", kind, row["id"], field))
            return None
        return tag

    for device in doc["devices"]:
        for i, identifier in enumerate(device["tag_ids"]):
            if bool_tag("devices", device, f"tag_ids.{i}", identifier) is None:
                continue
            if identifier in owners:
                errors.append(diagnostic("DUPLICATE_LINK", f"The tag already belongs to device {owners[identifier]}",
                                         "devices", device["id"], f"tag_ids.{i}"))
            owners.setdefault(identifier, device["id"])
    for process in doc["processes"]:
        wiring = process["wiring"]
        for port in ("coil", "contactor_feedback", "overload_ok"):
            tag = bool_tag("processes", process, f"wiring.{port}", wiring[port])
            if tag is not None and types.base(tag["type"]) != "BOOL":
                errors.append(diagnostic("WIRING_TYPE", "The tag must be BOOL", "processes", process["id"], f"wiring.{port}"))
        if len(set(wiring.values())) != 3:
            errors.append(diagnostic("DUPLICATE_LINK", "Coil, feedback and overload need three different tags",
                                     "processes", process["id"], "wiring"))


def newer_parts(doc):
    """Every part that version 1.0.0 does not have: (kind, ID, field)."""
    for unit in doc["program_units"]:
        if unit["body"]["language"] == "ld":
            yield "program_units", unit["id"], "body"
    for controller in doc["controllers"]:
        for module in controller["io_modules"]:
            for channel in module["channels"]:
                yield from (("channels", channel["id"], part) for part in ANALOG if part in channel)


def validate_project(doc):
    """Diagnostics of an automation project; empty when it is valid. The document is not changed."""
    errors = _structure(doc, "project")
    if errors:
        return errors
    if doc["schema_version"] == "1.0.0" and (part := next(newer_parts(doc), None)):
        kind, identifier, field = part
        return [diagnostic("SCHEMA_VERSION", "This needs schema_version 1.1.0", kind, identifier, field)]
    index = {}
    for kind, row in _identified(doc):
        if row["id"] in index:
            errors.append(diagnostic("DUPLICATE_ID", f"The ID is already used in {index[row['id']][0]}", kind, row["id"], "id"))
        index.setdefault(row["id"], (kind, row))
    types = _Types(doc)
    names = _Scope(errors, types.reserved)
    for kind in ("data_types", "program_units"):
        for row in doc[kind]:
            names.add(kind, row["id"], row["name"])
    if errors:
        return errors
    for name in names.seen:
        if name in types.library:
            kind, row = next((k, r) for k in ("data_types", "program_units") for r in doc[k] if r["name"].upper() == name)
            errors.append(diagnostic("RESERVED_NAME", f"{row['name']} is a library block", kind, row["id"], "name"))
    units_good = _program_units(doc, types, errors)
    if not _data_types(doc, types, errors) or not units_good or errors:
        return errors
    for unit in doc["program_units"]:
        for row in unit["variables"]:
            try:
                types.measure(row["type"])
            except ValueError as exc:
                errors.append(diagnostic("TYPE_STRUCTURE", str(exc), "variables", row["id"], "type"))
                continue
            _initial("variables", row, types, errors)
    _controllers(doc, index, types, errors)
    _plant(doc, index, types, errors)
    return errors


def validate_diagram(doc, project=None):
    """Diagnostics of a diagram document, with its links checked when the project is given."""
    errors = _structure(doc, "diagram")
    if errors:
        return errors
    elements = None
    if project is not None:
        elements = {row["id"]: kind for kind, row in _identified(project)} | {project["project_id"]: "project"}
        if doc["project_id"] != project["project_id"]:
            errors.append(diagnostic("MISSING_LINK", "The diagram belongs to another project", "diagram", doc["project_id"], "project_id"))
    seen = set()
    for kind, row in _identified(doc):
        if row["id"] in seen:
            errors.append(diagnostic("DUPLICATE_ID", "The ID is already used", kind, row["id"], "id"))
        seen.add(row["id"])
    for diagram in doc["diagrams"]:
        if (diagram["kind"] == "program_unit") != ("unit_id" in diagram):
            errors.append(diagnostic("MISSING_LINK", "A program unit diagram, and only that, names its unit", "diagrams", diagram["id"], "unit_id"))
        elif elements is not None and "unit_id" in diagram and elements.get(diagram["unit_id"]) != "program_units":
            errors.append(diagnostic("MISSING_LINK", "The program unit does not exist", "diagrams", diagram["id"], "unit_id"))
        symbols = {s["id"] for s in diagram["symbols"]}
        for symbol in diagram["symbols"]:
            if elements is not None and symbol["element_id"] not in elements:
                errors.append(diagnostic("MISSING_LINK", "The element does not exist", "symbols", symbol["id"], "element_id"))
        for link in diagram["connections"]:
            for side in ("from", "to"):
                if link[side]["symbol_id"] not in symbols:
                    errors.append(diagnostic("MISSING_LINK", "The symbol is not in this diagram", "connections", link["id"], side + ".symbol_id"))
    return errors


def validate_profile(doc):
    return _structure(doc, "capability-profile")
