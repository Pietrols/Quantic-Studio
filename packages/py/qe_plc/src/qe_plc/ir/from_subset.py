"""Front end for quantic-st-0.1: the checked tree of the existing parser becomes IR.

The subset rule "calculate REAL in binary64, round to binary32 when stored" is written out as conversion
nodes, so the machine needs no language switch. The tree is read, never changed.
"""
from __future__ import annotations

import hashlib

from ..parser import BLOCKS, Assign, Binary, If, Literal, Member, Name, Unary, parse
from ..values import round32
from .model import IR_VERSION, SUBSET_LIBRARY, load_ir, number

PROFILE = {"profile_id": "quantic-st-0.1", "version": "0.1.0"}
OPERATIONS = {"+": "add", "-": "sub", "*": "mul", "/": "div", "MOD": "mod", "**": "pow", "=": "eq", "<>": "ne",
              "<": "lt", ">": "gt", "<=": "le", ">=": "ge", "AND": "and", "&": "and", "OR": "or", "XOR": "xor"}
SECTIONS = {"input": "input", "output": "output", "var": "internal"}


def _span(node):
    return [node.line, node.column, node.line, node.column]


def _as(kind, value, span=None):
    if value["type"] == kind:
        return value
    return {"op": "convert", "span": span or value["span"], "type": kind, "value": value}


def _variable(key, kind, span):
    return {"op": "variable", "span": list(span), "type": kind, "variable": key}


def _expression(node, declarations):
    span = _span(node)
    if isinstance(node, Literal):
        real = node.type == "REAL"
        return {"op": "const", "span": span, "type": "LREAL" if real else node.type,
                "value": float(node.value) if real else node.value}
    if isinstance(node, Name):
        return _wide({"op": "load", "span": span, "type": node.type, "place": _variable(node.key, node.type, span)})
    if isinstance(node, Member):
        block = _variable(node.instance, {"block": declarations[node.instance].type, "library": SUBSET_LIBRARY}, span)
        return {"op": "load", "span": span, "type": node.type,
                "place": {"op": "field", "span": list(span), "type": node.type, "base": block, "field": node.field}}
    if isinstance(node, Unary):
        if node.op == "-" and isinstance(node.operand, Literal) and node.operand.type == "INT":
            return {"op": "const", "span": span, "type": "INT", "value": -node.operand.value}
        value = _expression(node.operand, declarations)
        return {"op": "not" if node.op == "NOT" else "neg", "span": span, "type": value["type"], "value": value}
    assert isinstance(node, Binary)
    left, right = _expression(node.left, declarations), _expression(node.right, declarations)
    if node.op == "**" or {left["type"], right["type"]} == {"INT", "LREAL"}:
        left, right = _as("LREAL", left), _as("LREAL", right)
    op = OPERATIONS[node.op]
    return {"op": op, "span": span, "type": "BOOL" if node.type == "BOOL" else left["type"], "left": left, "right": right}


def _wide(value):
    return _as("LREAL", value) if value["type"] == "REAL" else value


def _statements(body, declarations):
    found = []
    for item in body:
        span = _span(item)
        if isinstance(item, Assign):
            value, kind = _expression(item.expr, declarations), declarations[item.target].type
            if kind == "REAL":
                value = _as("REAL", _as("LREAL", value), span)  # a value that REAL cannot hold faults at the statement
            found.append({"op": "assign", "span": span, "target": _variable(item.target, kind, span), "value": value, "text": item.text})
        elif isinstance(item, If):
            found.append({"op": "if", "span": span,
                          "branches": [{"condition": _expression(c, declarations), "text": text, "body": _statements(b, declarations)}
                                       for c, text, b in item.branches],
                          "otherwise": None if item.otherwise is None else _statements(item.otherwise, declarations)})
        else:
            given = [{"name": name, "value": _expression(expr, declarations)} for name, expr, _, _ in item.params]
            names = {row["name"] for row in given}
            found.append({"op": "call_block", "span": span, "text": declarations[item.instance].name, "inputs": given, "in_outs": [], "outputs": [],
                          "instance": _variable(item.instance, {"block": declarations[item.instance].type, "library": SUBSET_LIBRARY}, span),
                          "omitted": [{"name": n, "rule": "default_value"} for n in BLOCKS[declarations[item.instance].type][0]
                                      if n not in names]})
    return found


def build_subset(source: str) -> dict:
    """IR of a quantic-st-0.1 program. Raises PlcError with line and column, exactly like `parse`."""
    program = parse(source)
    variables = [{"key": d.key, "name": d.name, "section": SECTIONS[d.section], "span": _span(d),
                  "type": {"block": d.type, "library": SUBSET_LIBRARY} if d.type in BLOCKS else d.type,
                  "constant": False, "retain": False,
                  "initial": round32(float(d.initial)) if d.type == "REAL" else d.initial} for d in program.decls.values()]
    document = {"ir_version": IR_VERSION, "profile": dict(PROFILE), "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "step_limit": None, "warnings": [], "types": {}, "entry": program.name.upper(),
                "units": {program.name.upper(): {"name": program.name, "kind": "program", "variables": variables,
                                                 "body": _statements(program.body, program.decls)}}}
    return load_ir(number(document))
