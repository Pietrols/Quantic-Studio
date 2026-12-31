"""Validation and identity of the CC-24 simulation model.

The schema checks the shape. This module checks what a schema cannot: identities, links, kinds of ports and hierarchy. What
ports an element type has is not known here: the caller passes `describe`, the catalogue of its engine.
"""
from __future__ import annotations

import json
import math
import sys
from functools import lru_cache

import pint
from jsonschema import Draft202012Validator

from qe_core.provenance import hash_inputs
from qe_core.units import _REGISTRY
from qe_core.validation import contract_root, diagnostic

VERSIONS = ("1.0.0",)
MAX_DEPTH = 50


@lru_cache(maxsize=8)
def _validator(name):
    return Draft202012Validator(json.loads((contract_root() / "simulation" / f"{name}.schema.json").read_text(encoding="utf-8")))


def to_unit(value, unit, target):
    """A number given in `unit`, expressed in `target`. Raises ValueError when the two measure different things."""
    try:
        result = _REGISTRY.Quantity(value, unit).to(target).magnitude
    except (pint.errors.PintError, AttributeError, TypeError, ValueError, AssertionError) as exc:
        raise ValueError(f"unit {unit!r} does not convert to {target!r}: {exc}") from exc
    return result


def _nonfinite(value, path=()):
    if (isinstance(value, float) and not math.isfinite(value)) or (type(value) is int and abs(value) > sys.float_info.max):
        yield path
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from _nonfinite(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _nonfinite(child, (*path, index))


def _where(doc, path, name):
    """The nearest object on the path that has an ID, and the field below it."""
    kind, identifier, start, node = name, str(doc.get("model_id", "$")) if isinstance(doc, dict) else "$", 0, doc
    for position, part in enumerate(path):
        try:
            node = node[part]
        except (KeyError, IndexError, TypeError):
            break
        if isinstance(node, dict) and isinstance(node.get("id"), str):
            group = [p for p in path[: position + 1] if isinstance(p, str)]
            kind, identifier, start = group[-1] if group else name, node["id"], position + 1
    return kind, identifier, ".".join(str(p) for p in path[start:]) or "$"


def _shape(doc, name):
    if not isinstance(doc, dict):
        return [diagnostic("SCHEMA_INVALID", "Expected an object", name, "$", "$")]
    if doc.get("schema_version") not in VERSIONS:
        return [diagnostic("SCHEMA_VERSION", f"Supported versions: {', '.join(VERSIONS)}", name, name, "schema_version")]
    found = [diagnostic("NONFINITE", "Numbers must be finite", *_where(doc, p, name)) for p in _nonfinite(doc)]
    for error in _validator(name).iter_errors(doc):
        path = list(error.absolute_path)
        if error.validator == "required":
            path.append(next((k for k in error.validator_value if k not in error.instance), "$"))
        found.append(diagnostic("SCHEMA_INVALID", error.message[:500], *_where(doc, path, name)))
    return found


def _duplicates(items, kind, out):
    seen = set()
    for item in items:
        if item["id"] in seen:
            out.append(diagnostic("DUPLICATE_ID", f"{kind} {item['id']!r} exists twice", kind, item["id"], "id"))
        seen.add(item["id"])
    return seen


def _names(parameters, owner, out):
    seen = set()
    for item in parameters:
        if item["name"] in seen:
            out.append(diagnostic("DUPLICATE_NAME", f"Parameter {item['name']!r} is defined twice", "parameters", owner, item["name"]))
        seen.add(item["name"])
        if item.get("unit"):
            try:
                _REGISTRY.Unit(item["unit"])
            except (pint.errors.PintError, ValueError, TypeError, AttributeError, AssertionError):
                out.append(diagnostic("UNIT_UNKNOWN", f"Unknown unit {item['unit']!r}", "parameters", owner, item["name"]))


def _hierarchy(systems, root, out):
    """Every system that is reached, refusing one that contains itself."""
    state = {}

    def visit(identifier, trail):
        if identifier in trail or len(trail) > MAX_DEPTH:
            out.append(diagnostic("RECURSIVE_SYSTEM", "A system contains itself: " + " > ".join([*trail, identifier]),
                                  "systems", identifier, "elements"))
            return
        if identifier in state:
            return
        for element in systems[identifier]["elements"]:
            inner = element.get("system")
            if inner is not None and inner in systems:
                visit(inner, [*trail, identifier])
        state[identifier] = True

    visit(root, [])


def _links(system, describe, model, out):
    elements = {e["id"]: e for e in system["elements"]}
    ports = {}
    if describe:
        for identifier, element in elements.items():
            try:
                ports[identifier] = describe(element, model)
            except ValueError as exc:
                out.append(diagnostic(getattr(exc, "code", "ELEMENT_TYPE"), str(exc), "elements", identifier,
                                      getattr(exc, "field", "type")))

    def check(end, role, link, group):
        """True when the end exists and has the wanted role."""
        if end["element"] not in elements:
            out.append(diagnostic("MISSING_LINK", f"{group[:-1]} {link!r} refers to missing element {end['element']!r}", group, link, role))
            return False
        known = ports.get(end["element"])
        if known is None:
            return not describe
        kind = known.get(end["port"])
        if kind is None:
            out.append(diagnostic("MISSING_PORT", f"Element {end['element']!r} has no port {end['port']!r}; it has: "
                                  + ", ".join(known), group, link, role))
        elif kind != role:
            out.append(diagnostic("PORT_KIND", f"Port {end['port']!r} of {end['element']!r} is {_article(kind)}, not {_article(role)}",
                                  group, link, role))
        return kind == role

    driven, joined = {}, {}
    for line in system.get("lines", []):
        check(line["from"], "output", line["id"], "lines")
        for end in line["to"]:
            check(end, "input", line["id"], "lines")
            key = (end["element"], end["port"])
            if key in driven:
                out.append(diagnostic("INPUT_DRIVEN_TWICE", f"Input {end['port']!r} of {end['element']!r} already has line "
                                      f"{driven[key]!r}", "lines", line["id"], "to"))
            driven[key] = line["id"]
    for node in system.get("nodes", []):
        for end in node["terminals"]:
            check(end, node["kind"], node["id"], "nodes")
            key = (end["element"], end["port"])
            if key in joined:
                out.append(diagnostic("TERMINAL_JOINED_TWICE", f"Terminal {end['port']!r} of {end['element']!r} is already in node "
                                      f"{joined[key]!r}", "nodes", node["id"], "terminals"))
            joined[key] = node["id"]


def _article(kind):
    return {"input": "a signal input", "output": "a signal output"}.get(kind, f"{'an' if kind[0] in 'aeiou' else 'a'} {kind} terminal")


def validate_model(model, describe=None):
    """Diagnostics of a model. `describe(element, model)` gives {port: 'input' | 'output' | node kind}, or raises ValueError."""
    out = _shape(model, "model")
    if out:
        return out
    systems = {s["id"]: s for s in model["systems"]}
    _duplicates(model["systems"], "systems", out)
    _names(model.get("parameters", []), model["model_id"], out)
    if model["root_system"] not in systems:
        out.append(diagnostic("MISSING_LINK", f"Root system {model['root_system']!r} does not exist", "model", model["model_id"], "root_system"))
    for system in model["systems"]:
        _duplicates(system["elements"], "elements", out)
        _duplicates([*system.get("lines", []), *system.get("nodes", [])], "connections", out)
        _names(system.get("parameters", []), system["id"], out)
        for element in system["elements"]:
            if element.get("system") is not None and element["system"] not in systems:
                out.append(diagnostic("MISSING_LINK", f"System {element['system']!r} does not exist", "elements", element["id"], "system"))
    solver = model["solver"]
    if solver["stop_s"] <= solver.get("start_s", 0.0):
        out.append(diagnostic("TIME_RANGE", "The stop time must be later than the start time", "solver", model["model_id"], "stop_s"))
    if not any(d.code in ("DUPLICATE_ID", "MISSING_LINK") for d in out):
        _hierarchy(systems, model["root_system"], out)
    if not any(d.code == "RECURSIVE_SYSTEM" for d in out):
        for system in model["systems"]:
            _links(system, describe, model, out)
    return out


def validate_diagram(diagram, model=None):
    out = _shape(diagram, "diagram")
    if out or model is None:
        return out
    if diagram["model_id"] != model["model_id"]:
        out.append(diagnostic("MISSING_LINK", "The drawing belongs to another model", "diagram", diagram["model_id"], "model_id"))
    systems = {s["id"]: s for s in model["systems"]}
    for sheet in diagram["sheets"]:
        system = systems.get(sheet["system"])
        if system is None:
            out.append(diagnostic("MISSING_LINK", f"System {sheet['system']!r} does not exist", "sheets", sheet["system"], "system"))
            continue
        elements = {e["id"] for e in system["elements"]}
        links = {c["id"] for c in [*system.get("lines", []), *system.get("nodes", [])]}
        for symbol in sheet["symbols"]:
            if symbol["element"] not in elements:
                out.append(diagnostic("MISSING_LINK", f"Element {symbol['element']!r} does not exist", "symbols", symbol["element"], "element"))
        for route in sheet.get("routes", []):
            if route["connection"] not in links:
                out.append(diagnostic("MISSING_LINK", f"Connection {route['connection']!r} does not exist", "routes", route["connection"], "connection"))
    return out


def validate_result(result):
    return _shape(result, "result")


def validate_waveform_header(header):
    return _shape(header, "waveform-header")


def _engineering(value):
    """The model without display text, and with lists of identified things in a fixed order."""
    if isinstance(value, dict):
        named = "value" in value and "name" in value   # a parameter: here the name is engineering
        return {k: _engineering(v) for k, v in value.items() if k != "description" and (k != "name" or named)}
    if isinstance(value, list):
        items = [_engineering(v) for v in value]
        if items and all(isinstance(v, dict) and "id" in v for v in items):
            return sorted(items, key=lambda v: v["id"])
        if items and all(isinstance(v, dict) and set(v) == {"element", "port"} for v in items):
            return sorted(items, key=lambda v: (v["element"], v["port"]))
        return items
    return value


def fingerprint(model):
    """SHA-256 of what the engine uses. Display names, descriptions and the order of lists do not count."""
    return hash_inputs(_engineering(model))
