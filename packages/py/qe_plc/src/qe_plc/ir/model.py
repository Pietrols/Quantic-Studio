"""The intermediate representation (IR): one checked, language-neutral form of a PLC program.

An IR document is plain JSON data (docs/specs/automation-ir.md). A front end writes it, `load_ir` checks
it and `Machine` runs it. The check is complete: every operation, type and name is verified again, so a
damaged or newer document is refused and an unknown operation is never skipped.
"""
from __future__ import annotations

import hashlib
import json
import math

from qe_core.automation.types import RANGES, REALS, integer

from ..errors import PlcError
from ..parser import BLOCKS

IR_VERSION = "1.0.0"
MAX_DEPTH = 330  # nested nodes: 200 operators, 64 IF statements and their lists, with a margin
ARITHMETIC = {"add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "MOD", "pow": "**"}
COMPARE = {"eq": "=", "ne": "<>", "lt": "<", "gt": ">", "le": "<=", "ge": ">="}
LOGIC = {"and": "AND", "or": "OR", "xor": "XOR"}
SYMBOLS = {**ARITHMETIC, **COMPARE, **LOGIC, "neg": "-", "not": "NOT"}
SECTIONS = ("input", "output", "internal")
TYPES = ("BOOL", "INT", "REAL", "TIME", "LREAL")
# (from, to) pairs that a "convert" node may use in this version.
CONVERSIONS = {("INT", "LREAL"), ("REAL", "LREAL"), ("LREAL", "REAL")}


class IrError(PlcError):
    """The document is not a valid IR. The position is 0:0 when the node has none."""


def digest(document) -> str:
    """SHA-256 of the canonical text. Equal programs have equal digests."""
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def number(document):
    """Give every node its ID: the path to it. Spaces and comments do not change a path."""
    stack = [(document["unit"]["name"], document["unit"]["body"])]
    while stack:
        path, node = stack.pop()
        if isinstance(node, list):
            stack.extend((f"{path}/{i}", child) for i, child in enumerate(node))
        elif isinstance(node, dict):
            if "op" in node:
                node["id"] = path
            stack.extend((f"{path}/{key}", child) for key, child in node.items() if isinstance(child, (dict, list)))
    return document


def _fail(node, message):
    span = node.get("span") if isinstance(node, dict) else None
    line, column = span[:2] if isinstance(span, list) and len(span) == 4 and all(type(n) is int for n in span) else (0, 0)
    where = f" at node {str(node.get('id'))[:120]}" if isinstance(node, dict) and "id" in node else ""
    raise IrError("IR_INVALID", message + where, line, column)


class _Check:
    def __init__(self, document):
        self.document = document
        self.ids = set()

    def keys(self, node, *names):
        if not isinstance(node, dict):
            _fail(self.document, "A node must be an object")
        if set(node) != set(names):
            _fail(node, f"Expected the fields {', '.join(sorted(names))}")

    def node(self, node, *names):
        self.keys(node, "op", "id", "span", *names)
        span = node["span"]
        if not (isinstance(span, list) and len(span) == 4 and all(type(n) is int and n > 0 for n in span) and span[:2] <= span[2:]):
            _fail(node, "The source span is not valid")
        if not isinstance(node["id"], str) or node["id"] in self.ids:
            _fail(node, "The node ID is missing or used twice")
        self.ids.add(node["id"])

    def run(self):
        doc = self.document
        if not isinstance(doc, dict):
            raise IrError("IR_INVALID", "The document must be an object", 0, 0)
        if doc.get("ir_version") != IR_VERSION:
            raise IrError("IR_VERSION", f"Version {str(doc.get('ir_version'))[:40]} is not supported; supported: {IR_VERSION}", 0, 0)
        self.keys(doc, "ir_version", "profile", "source_sha256", "unit")
        self.keys(doc["profile"], "profile_id", "version")
        unit = doc["unit"]
        self.keys(unit, "name", "kind", "variables", "body")
        if unit["kind"] != "program" or not isinstance(unit["name"], str) or not isinstance(unit["variables"], list):
            _fail(unit, "The program unit is not valid")
        self.variables = {}
        for row in unit["variables"]:
            self.variable(row)
        self.statements(unit["body"], 0)

    def variable(self, row):
        self.keys(row, "key", "name", "section", "type", "initial", "span")
        if not isinstance(row["name"], str) or row["key"] != row["name"].upper() or row["key"] in self.variables:
            _fail(row, "The variable name is not valid or is used twice")
        kind = row["type"]
        if isinstance(kind, dict):
            self.keys(kind, "block", "library")
            if kind["block"] not in BLOCKS or kind["library"] != "quantic-0.1" or row["initial"] is not None or row["section"] != "internal":
                _fail(row, "The function block instance is not valid")
        elif kind not in TYPES or not self.fits(row["initial"], kind) or row["section"] not in SECTIONS:
            _fail(row, "The variable is not valid")
        self.variables[row["key"]] = row

    @staticmethod
    def fits(value, kind):
        if kind == "BOOL":
            return isinstance(value, bool)
        if kind in RANGES:
            return integer(value, kind) is not None and not isinstance(value, str)
        return isinstance(value, float) and math.isfinite(value)

    def statements(self, body, depth):
        if not isinstance(body, list):
            _fail(self.document, "A body must be a list")
        if depth > MAX_DEPTH:
            raise IrError("IR_INVALID", "The document is nested too deeply", 0, 0)
        for node in body:
            op = node.get("op") if isinstance(node, dict) else None
            handler = getattr(self, f"do_{op}", None) if isinstance(op, str) else None
            if handler is None:
                self.unknown(node, op)
            handler(node, depth + 1)

    def unknown(self, node, op):
        span = node.get("span") if isinstance(node, dict) else None
        line, column = span[:2] if isinstance(span, list) and len(span) == 4 else (0, 0)
        raise IrError("IR_UNKNOWN_OPERATION", f"Operation {str(op)[:60]} is not known; the program is not run", line, column)

    def do_assign(self, node, depth):
        self.node(node, "target", "value", "text")
        target = self.variables.get(node["target"])
        if target is None or isinstance(target["type"], dict) or target["section"] == "input":
            _fail(node, "The target cannot be written")
        if self.expression(node["value"], depth) != target["type"]:
            _fail(node, "The value has another type than the target")

    def do_if(self, node, depth):
        self.node(node, "branches", "otherwise")
        if not isinstance(node["branches"], list) or not node["branches"]:
            _fail(node, "An IF needs a branch")
        for branch in node["branches"]:
            self.keys(branch, "condition", "text", "body")
            if self.expression(branch["condition"], depth) != "BOOL":
                _fail(node, "A condition must be BOOL")
            self.statements(branch["body"], depth)
        if node["otherwise"] is not None:
            self.statements(node["otherwise"], depth)

    def do_call_block(self, node, depth):
        self.node(node, "instance", "inputs", "omitted")
        row = self.variables.get(node["instance"])
        if row is None or not isinstance(row["type"], dict):
            _fail(node, "The instance is not a function block")
        known = BLOCKS[row["type"]["block"]][0]
        names = []
        for given in node["inputs"]:
            self.keys(given, "name", "value")
            names.append(given["name"])
            if given["name"] not in known or self.expression(given["value"], depth) != known[given["name"]]:
                _fail(node, "A block input is not valid")
        for missing in node["omitted"]:
            self.keys(missing, "name", "rule")
            names.append(missing["name"])
            if missing["rule"] != "default_value":
                _fail(node, "The rule for an omitted input is not known")
        if sorted(names) != sorted(known):
            _fail(node, "Every block input is either given or listed as omitted")

    # expressions: each returns its type
    def expression(self, node, depth):
        if depth > MAX_DEPTH:
            raise IrError("IR_INVALID", "The document is nested too deeply", 0, 0)
        op = node.get("op") if isinstance(node, dict) else None
        if op in ARITHMETIC or op in COMPARE or op in LOGIC:
            return self.binary(node, op, depth + 1)
        handler = getattr(self, f"ex_{op}", None) if isinstance(op, str) else None
        if handler is None:
            self.unknown(node, op)
        found = handler(node, depth + 1)
        if node["type"] != found:
            _fail(node, f"The node says {node['type']} but its value is {found}")
        return found

    def ex_const(self, node, depth):
        self.node(node, "type", "value")
        if node["type"] not in TYPES or not self.fits(node["value"], node["type"]):
            _fail(node, "The constant does not fit its type")
        return node["type"]

    def ex_load(self, node, depth):
        self.node(node, "type", "variable")
        row = self.variables.get(node["variable"])
        if row is None or isinstance(row["type"], dict):
            _fail(node, "The variable cannot be read")
        return row["type"]

    def ex_output(self, node, depth):
        self.node(node, "type", "instance", "output")
        row = self.variables.get(node["instance"])
        outputs = BLOCKS[row["type"]["block"]][1] if row and isinstance(row["type"], dict) else {}
        if node["output"] not in outputs:
            _fail(node, "The block has no such output")
        return outputs[node["output"]]

    def ex_convert(self, node, depth):
        self.node(node, "type", "value")
        source = self.expression(node["value"], depth)
        if (source, node["type"]) not in CONVERSIONS:
            _fail(node, f"{source} cannot become {node['type']}")
        return node["type"]

    def ex_neg(self, node, depth):
        self.node(node, "type", "value")
        kind = self.expression(node["value"], depth)
        if kind not in ("INT", "LREAL", "TIME"):
            _fail(node, f"{kind} has no sign")
        return kind

    def ex_not(self, node, depth):
        self.node(node, "type", "value")
        if self.expression(node["value"], depth) != "BOOL":
            _fail(node, "NOT needs a BOOL")
        return "BOOL"

    def binary(self, node, op, depth):
        self.node(node, "type", "left", "right")
        left, right = self.expression(node["left"], depth), self.expression(node["right"], depth)
        if left != right:
            _fail(node, f"{SYMBOLS[op]} has operands of the types {left} and {right}")
        if op in LOGIC:
            good, kind = left == "BOOL", "BOOL"
        elif op in COMPARE:
            good, kind = op in ("eq", "ne") or left != "BOOL", "BOOL"
        elif op == "mod":
            good, kind = left == "INT", left
        elif op == "pow":
            good, kind = left == "LREAL", left
        else:
            good, kind = left in ("INT", "LREAL") or left == "TIME" and op in ("add", "sub"), left
        if left in REALS and left != "LREAL" or not good or node["type"] != kind:
            _fail(node, f"{SYMBOLS[op]} cannot combine {left} values into {node['type']}")
        return kind


def load_ir(document):
    """The document itself after a full check. Raises IrError; never changes the document."""
    try:
        _Check(document).run()
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise IrError("IR_INVALID", f"The document does not have the shape of an IR ({type(exc).__name__})", 0, 0) from exc
    return document
