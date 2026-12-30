"""The intermediate representation (IR): one checked, language-neutral form of a PLC program.

An IR document is plain data (docs/specs/automation-ir.md). A front end writes it, `load_ir` checks it and
`Machine` runs it. The check is complete: every operation, type and name is verified again, so a damaged or
newer document is refused and an unknown operation is never skipped.
"""
from __future__ import annotations

import hashlib
import json

from qe_core.automation.types import BITS, INTEGERS, MAX_ELEMENTS, MAX_TYPE_NESTING, REALS

from .. import values as T
from ..errors import PlcError
from ..library import blocks as library
from ..library.functions import result_type
from ..parser import BLOCKS

IR_VERSION = "2.2.0"
# Nested nodes along the deepest chain of calls: 200 operators, 64 statements and their lists, with a margin. The
# machine uses about two interpreter frames for a node, so a program below the limit cannot exhaust the stack.
MAX_DEPTH = 330
MAX_MEMORY = 2**20  # single values in one program, with all its instances
ARITHMETIC = {"add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "MOD", "pow": "**"}
TIMES = {"mul_time": "*", "div_time": "/"}
COMPARE = {"eq": "=", "ne": "<>", "lt": "<", "gt": ">", "le": "<=", "ge": ">="}
LOGIC = {"and": "AND", "or": "OR", "xor": "XOR"}
SYMBOLS = {**ARITHMETIC, **TIMES, **COMPARE, **LOGIC, "neg": "-", "not": "NOT"}
SECTIONS = {"program": ("input", "output", "internal", "temporary"),
            "function_block": ("input", "output", "in_out", "internal", "temporary"),
            "function": ("input", "output", "in_out", "temporary", "result")}
SUBSET_LIBRARY = "quantic-0.1"
# Each library: its blocks, and what an input that a call does not give becomes.
LIBRARIES = {SUBSET_LIBRARY: (BLOCKS, "default_value"), library.LIBRARY: (library.BLOCKS, "previous_value")}


class IrError(PlcError):
    """The document is not a valid IR. The position is 0:0 when the node has none."""


def digest(document) -> str:
    """SHA-256 of the canonical text. Equal programs have equal digests."""
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def number(document):
    """Give every node its ID: the path to it. Spaces and comments do not change a path."""
    stack = [(unit["name"], unit["body"]) for unit in document["units"].values()]
    while stack:
        path, node = stack.pop()
        if isinstance(node, list):
            stack.extend((f"{path}/{i}", child) for i, child in enumerate(node))
        elif isinstance(node, dict):
            if "op" in node:
                node["id"] = path
            stack.extend((f"{path}/{key}", child) for key, child in node.items() if key != "type" and isinstance(child, (dict, list)))
    return document


def _fail(node, message):
    span = node.get("span") if isinstance(node, dict) else None
    line, column = span[:2] if isinstance(span, list) and len(span) == 4 and all(type(n) is int for n in span) else (0, 0)
    where = f" at node {str(node.get('id'))[:120]}" if isinstance(node, dict) and "id" in node else ""
    raise IrError("IR_INVALID", message + where, line, column)


class Check:
    """Verifies a whole document. Each expression method returns the type of its node."""

    def __init__(self, document):
        self.document, self.ids = document, set()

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
        self.keys(doc, "ir_version", "profile", "source_sha256", "step_limit", "types", "units", "entry", "warnings")
        for row in doc["warnings"]:
            self.keys(row, "code", "message", "unit", "span")
        self.keys(doc["profile"], "profile_id", "version")
        if doc["step_limit"] is not None and not (type(doc["step_limit"]) is int and doc["step_limit"] > 0):
            _fail(doc, "The step limit is not valid")
        self.types = doc["types"]
        for key in self.types:
            self.declared(key, ())
        for key, unit in self.types.items():
            self.starts(key, unit)
        self.units = units = doc["units"]
        if doc["entry"] not in units or units[doc["entry"]]["kind"] != "program":
            _fail(doc, "The entry must be a program")
        for key, unit in units.items():
            self.header(key, unit)
        for key in units:
            self.contents(key, ())
        known = {}
        for key, unit in units.items():
            if T.elements({"unit": key}, self.types, units, known) > MAX_MEMORY:
                _fail(unit, "The program unit needs too much memory")
        self.deepest, self.calls = dict.fromkeys(units, 0), {key: [] for key in units}
        for key, unit in units.items():
            self.unit, self.key, self.loops, self.control = unit, key, 0, []
            self.variables = {v["key"]: v for v in unit["variables"]}
            self.statements(unit["body"], 0)
        self.chains = {}
        for key in units:
            self.chain(key, ())

    def contents(self, key, open_units):
        """A function block does not contain itself."""
        if key in open_units or len(open_units) > MAX_TYPE_NESTING:
            _fail(self.units[key], "The function block contains itself or is nested too deeply")
        for row in self.units[key]["variables"]:
            kind = row["type"]
            kind = kind["of"] if isinstance(kind, dict) and "array" in kind else kind
            if isinstance(kind, dict) and "unit" in kind:
                self.contents(kind["unit"], (*open_units, key))

    def chain(self, key, open_units):
        """Nodes along the deepest chain of calls that starts in a unit. No unit calls itself."""
        if key not in self.chains:
            self.chains[key] = self.deepest[key]
            for depth, callee, where in self.calls[key]:
                if callee in (*open_units, key):
                    raise IrError("RECURSION", f"{self.units[callee]['name']} calls itself", *where)
                total = depth + self.chain(callee, (*open_units, key))
                if total > MAX_DEPTH:
                    raise IrError("NESTING_LIMIT", f"The calls below {self.units[callee]['name']} are nested too deeply", *where)
                self.chains[key] = max(self.chains[key], total)
        return self.chains[key]

    # types
    def name(self, row, key):
        if not isinstance(row["name"], str) or key != row["name"].upper():
            _fail(row, "A key is the name in capitals")

    def declared(self, key, open_types):
        """A declared type is complete and does not contain itself."""
        if key in open_types or len(open_types) > MAX_TYPE_NESTING:
            _fail(self.document, f"Type {str(key)[:64]} contains itself or is nested too deeply")
        row = self.types[key]
        self.name(row, key)
        if row["kind"] == "enumeration":
            self.keys(row, "kind", "name", "values", "initial")
            if row["initial"] not in row["values"] or not all(isinstance(v, str) for v in row["values"]) or \
                    len({v.upper() for v in row["values"]}) != len(row["values"]):
                _fail(row, "The enumeration is not valid")
        elif row["kind"] == "structure":
            self.keys(row, "kind", "name", "fields")
            if not row["fields"] or len({f["key"] for f in row["fields"]}) != len(row["fields"]):
                _fail(row, "The structure is not valid")
            for f in row["fields"]:
                self.keys(f, "key", "name", "type", "initial")
                self.name(f, f["key"])
                self.type(f["type"], row, (*open_types, key))
        else:
            _fail(row, "The type is not known")

    def starts(self, key, row):
        for f in row.get("fields", ()):
            if not T.fits(f["initial"], f["type"], self.types):
                _fail(row, f"Field {f['name']} has a wrong initial value")
        if "fields" in row and T.elements({"structure": key}, self.types) > MAX_ELEMENTS:
            _fail(row, "The structure is too large")

    def type(self, kind, row, open_types=()):
        """A type reference that a value can have."""
        if isinstance(kind, str):
            if kind not in T.SCALARS:
                _fail(row, f"Type {kind[:64]} is not known")
        elif not isinstance(kind, dict):
            _fail(row, "A type is a name or an object")
        elif set(kind) == {"string"} and type(kind["string"]) is int and 1 <= kind["string"] <= 1024:
            pass
        elif set(kind) == {"array", "of"} and isinstance(kind["array"], list) and 1 <= len(kind["array"]) <= 3:
            for bound in kind["array"]:
                if not (len(bound) == 2 and all(type(n) is int for n in bound) and bound[0] <= bound[1]):
                    _fail(row, "The array bounds are not valid")
            if isinstance(kind["of"], dict) and "array" in kind["of"]:
                _fail(row, "An array of arrays needs a declared type")
            if T.is_block(kind["of"]):
                self.instance(kind["of"], row)
            else:
                self.type(kind["of"], row, open_types)
        elif set(kind) in ({"enumeration"}, {"structure"}) and self.types[next(iter(kind.values()))]["kind"] == next(iter(kind)):
            if "structure" in kind:
                self.declared(kind["structure"], open_types)
        else:
            _fail(row, "The type is not known")
        return kind

    # units
    def header(self, key, unit):
        self.keys(unit, "name", "kind", "variables", "body")
        self.name(unit, key)
        if unit["kind"] not in SECTIONS:
            _fail(unit, "The kind of the program unit is not known")
        results = [row["key"] for row in unit["variables"] if row["section"] == "result"]
        if results != ([key] if unit["kind"] == "function" else []):
            _fail(unit, "A function, and only a function, has one result with its own name")
        seen = set()
        for row in unit["variables"]:
            self.variable(row, unit)
            if row["key"] in seen:
                _fail(row, "The variable name is used twice")
            seen.add(row["key"])

    def variable(self, row, unit):
        self.keys(row, "key", "name", "section", "type", "constant", "retain", "initial", "span")
        self.name(row, row["key"])
        if row["section"] not in SECTIONS[unit["kind"]] or not isinstance(row["constant"], bool) or not isinstance(row["retain"], bool):
            _fail(row, "The variable is not valid")
        inner = row["type"]["of"] if isinstance(row["type"], dict) and "array" in row["type"] else row["type"]
        if T.is_block(inner):
            self.instance(inner, row)
            if inner is not row["type"]:
                self.type(row["type"], row)
            if row["initial"] is not None or row["section"] != "internal":
                _fail(row, "The function block instance is not valid")
            return
        self.type(row["type"], row)
        if row["section"] == "in_out":
            if row["initial"] is not None or row["constant"]:
                _fail(row, "An in-out variable has no value of its own")
            return
        if T.elements(row["type"], self.types) > MAX_ELEMENTS or not T.fits(row["initial"], row["type"], self.types):
            _fail(row, "The initial value does not fit the type")

    def instance(self, kind, row):
        if set(kind) == {"unit"}:
            if self.units[kind["unit"]]["kind"] != "function_block":
                _fail(row, "The type is not a function block")
            return
        self.keys(kind, "block", "library")
        if kind["library"] not in LIBRARIES or kind["block"] not in LIBRARIES[kind["library"]][0]:
            _fail(row, "The function block is not known")

    def interface(self, kind):
        """(inputs, outputs, in-outs) of a block type, each name with its type."""
        return (*LIBRARIES[kind["library"]][0][kind["block"]], {}) if "block" in kind else self.ports(kind["unit"])

    def ports(self, key):
        rows = self.units[key]["variables"]
        return tuple({r["key"]: r["type"] for r in rows if r["section"] == s} for s in ("input", "output", "in_out"))

    # statements
    def statements(self, body, depth):
        if not isinstance(body, list):
            _fail(self.document, "A body must be a list")
        for node in body:
            self.dispatch("do_", node, depth)

    def dispatch(self, prefix, node, depth):
        if depth > MAX_DEPTH:
            raise IrError("IR_INVALID", "The document is nested too deeply", 0, 0)
        self.deepest[self.key] = max(self.deepest[self.key], depth)
        op = node.get("op") if isinstance(node, dict) else None
        handler = getattr(self, prefix + op, None) if isinstance(op, str) else None
        if handler is None:
            span = node.get("span") if isinstance(node, dict) else None
            line, column = span[:2] if isinstance(span, list) and len(span) == 4 else (0, 0)
            raise IrError("IR_UNKNOWN_OPERATION", f"Operation {str(op)[:60]} is not known; the program is not run", line, column)
        return handler(node, depth + 1)

    def do_assign(self, node, depth):
        self.node(node, "target", "value", "text")
        target = self.target(node["target"], depth)
        if self.expression(node["value"], depth) != target:
            _fail(node, "The value has another type than the target")

    def target(self, place, depth):
        """Type of a place that the program may write."""
        kind = self.place(place, depth)
        root = place
        while root["op"] != "variable":
            root = root["base"]
            if T.is_block(root["type"]):
                _fail(place, "The inside of a function block cannot be written")
        row = self.variables[root["variable"]]
        if row["section"] == "input" or row["constant"] or root["variable"] in self.control or self.holds_block(kind):
            _fail(place, "The target cannot be written")
        return kind

    @staticmethod
    def holds_block(kind):
        return T.is_block(kind) or isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"])

    def do_if(self, node, depth):
        self.node(node, "branches", "otherwise")
        if not isinstance(node["branches"], list) or not node["branches"]:
            _fail(node, "An IF needs a branch")
        for branch in node["branches"]:
            self.keys(branch, "condition", "text", "body")
            self.condition(branch["condition"], depth)
            self.statements(branch["body"], depth)
        if node["otherwise"] is not None:
            self.statements(node["otherwise"], depth)

    def condition(self, node, depth):
        if self.expression(node, depth) != "BOOL":
            _fail(node, "A condition must be BOOL")

    def do_case(self, node, depth):
        self.node(node, "selector", "text", "branches", "otherwise")
        kind = self.expression(node["selector"], depth)
        names = self.types[kind["enumeration"]]["values"] if T.is_enumeration(kind) else None
        if names is None and kind not in tuple(INTEGERS) or not node["branches"]:
            _fail(node, "A CASE selects by a whole number or an enumeration")
        for branch in node["branches"]:
            self.keys(branch, "labels", "body")
            for label in branch["labels"]:
                if not (label in names if names else len(label) == 2 and all(type(n) is int for n in label) and label[0] <= label[1]):
                    _fail(node, "A label is not valid")
            self.statements(branch["body"], depth)
        if node["otherwise"] is not None:
            self.statements(node["otherwise"], depth)

    def loop(self, body, depth):
        self.loops += 1
        self.statements(body, depth)
        self.loops -= 1

    def do_for(self, node, depth):
        self.node(node, "target", "start", "end", "step", "text", "body")
        kind = self.target(node["target"], depth)
        if node["target"]["op"] != "variable" or kind not in tuple(INTEGERS) or self.variables[node["target"]["variable"]]["section"] == "in_out":
            _fail(node, "The loop variable is a whole number of this program unit")
        if self.expression(node["start"], depth) != kind or self.expression(node["end"], depth) != kind or \
                node["step"] is not None and self.expression(node["step"], depth) not in tuple(INTEGERS):
            _fail(node, "The bounds of the loop have another type")
        self.control.append(node["target"]["variable"])
        self.loop(node["body"], depth)
        self.control.pop()

    def do_while(self, node, depth):
        self.node(node, "condition", "text", "body")
        self.condition(node["condition"], depth)
        self.loop(node["body"], depth)

    do_repeat = do_while

    def do_exit(self, node, depth):
        self.node(node)
        if not self.loops:
            _fail(node, "This belongs inside a loop")

    do_continue = do_exit

    def do_return(self, node, depth):
        self.node(node)

    def do_evaluate(self, node, depth):
        self.node(node, "value", "text")
        if not isinstance(node["value"], dict) or node["value"].get("op") != "call":
            _fail(node, "Only a function call can stand alone")
        self.expression(node["value"], depth)

    def do_call_block(self, node, depth):
        self.node(node, "instance", "inputs", "omitted", "in_outs", "outputs", "text")
        kind = self.place(node["instance"], depth)
        if not T.is_block(kind):
            _fail(node, "The instance is not a function block")
        self.arguments(node, self.interface(kind), LIBRARIES[kind["library"]][1] if "block" in kind else "previous_value", depth)
        if "unit" in kind:
            self.calls[self.key].append((depth, kind["unit"], node["span"][:2]))

    def arguments(self, node, interface, rule, depth):
        """Every input is either given, with its type, or listed as omitted with the rule for it."""
        inputs, outputs, in_outs = interface
        names = []
        for given in node["inputs"]:
            self.keys(given, "name", "value")
            names.append(given["name"])
            if given["name"] not in inputs or self.expression(given["value"], depth) != inputs[given["name"]]:
                _fail(node, "An input is not valid")
        for missing in node["omitted"]:
            self.keys(missing, "name", "rule")
            names.append(missing["name"])
            if missing["rule"] != rule:
                _fail(node, "The rule for an omitted input is not known")
        if sorted(names) != sorted(inputs):
            _fail(node, "Every input is either given or listed as omitted")
        if sorted(row["name"] for row in node["in_outs"]) != sorted(in_outs):
            _fail(node, "Every in-out variable is given once")
        for row in node["in_outs"]:
            self.keys(row, "name", "place")
            if self.target(row["place"], depth) != in_outs[row["name"]]:
                _fail(node, "An in-out variable has another type")
        for row in node["outputs"]:
            self.keys(row, "name", "target")
            if row["name"] not in outputs or not T.widens(outputs[row["name"]], self.target(row["target"], depth)):
                _fail(node, "An output does not fit its target")

    # places
    def place(self, node, depth):
        op = node.get("op") if isinstance(node, dict) else None
        if op not in ("variable", "index", "field"):
            _fail(node, "Expected a variable, an element or a field")
        kind = self.dispatch("at_", node, depth)
        if node["type"] != kind:
            _fail(node, "The place has another type than it says")
        return kind

    def at_variable(self, node, depth):
        self.node(node, "type", "variable")
        if node["variable"] not in self.variables:
            _fail(node, "The variable does not exist")
        return self.variables[node["variable"]]["type"]

    def at_index(self, node, depth):
        self.node(node, "type", "base", "indices")
        kind = self.place(node["base"], depth)
        if not (isinstance(kind, dict) and "array" in kind) or len(kind["array"]) != len(node["indices"]):
            _fail(node, "The index does not fit the array")
        for index in node["indices"]:
            if self.expression(index, depth) not in tuple(INTEGERS):
                _fail(node, "An index is a whole number")
        return kind["of"]

    def at_field(self, node, depth):
        self.node(node, "type", "base", "field")
        kind = self.place(node["base"], depth)
        if T.is_block(kind):
            outputs = self.interface(kind)[1]
            if node["field"] in outputs:
                return outputs[node["field"]]
        elif isinstance(kind, dict) and "structure" in kind:
            for f in self.types[kind["structure"]]["fields"]:
                if f["key"] == node["field"]:
                    return f["type"]
        _fail(node, "The field does not exist")

    # expressions
    def expression(self, node, depth):
        op = node.get("op") if isinstance(node, dict) else None
        if isinstance(op, str) and op in SYMBOLS and op not in ("neg", "not"):
            return self.binary(node, op, depth + 1)
        found = self.dispatch("ex_", node, depth)
        if node["type"] != found:
            _fail(node, "The node has another type than it says")
        return found

    def ex_const(self, node, depth):
        self.node(node, "type", "value")
        self.type(node["type"], node)
        if not T.fits(node["value"], node["type"], self.types):
            _fail(node, "The constant does not fit its type")
        return node["type"]

    def ex_load(self, node, depth):
        self.node(node, "type", "place")
        kind = self.place(node["place"], depth)
        if T.is_block(kind):
            _fail(node, "A function block is not a value")
        return kind

    def ex_call(self, node, depth):
        self.node(node, "type", "unit", "inputs", "omitted", "in_outs", "outputs")
        unit = self.units[node["unit"]]
        if unit["kind"] != "function":
            _fail(node, "Only a function has a value")
        self.arguments(node, self.ports(node["unit"]), "initial_value", depth)
        self.calls[self.key].append((depth, node["unit"], node["span"][:2]))
        return next(r["type"] for r in unit["variables"] if r["section"] == "result")

    def ex_function(self, node, depth):
        self.node(node, "type", "name", "arguments")
        found = result_type(node["name"], [self.expression(a, depth) for a in node["arguments"]])
        if found is None:
            _fail(node, "The library has no such function for these values")
        return found

    def ex_convert(self, node, depth):
        self.node(node, "type", "value")
        source, target = self.expression(node["value"], depth), self.type(node["type"], node)
        if not (T.widens(source, target) or T.converts(source, target) or T.is_string(source) and T.is_string(target)):
            _fail(node, f"{T.text(source)} cannot become {T.text(target)}")
        return target

    def ex_neg(self, node, depth):
        self.node(node, "type", "value")
        kind = self.expression(node["value"], depth)
        if not isinstance(kind, str) or kind == "BOOL" or kind in BITS or kind in INTEGERS and kind.startswith("U"):
            _fail(node, "The value has no sign")
        return kind

    def ex_not(self, node, depth):
        self.node(node, "type", "value")
        kind = self.expression(node["value"], depth)
        if kind != "BOOL" and not (isinstance(kind, str) and kind in BITS):
            _fail(node, "NOT needs a BOOL or a bit string")
        return kind

    def binary(self, node, op, depth):
        if depth > MAX_DEPTH:
            raise IrError("IR_INVALID", "The document is nested too deeply", 0, 0)
        self.deepest[self.key] = max(self.deepest[self.key], depth)
        self.node(node, "type", "left", "right")
        left, right = self.expression(node["left"], depth), self.expression(node["right"], depth)
        if op in TIMES:
            if left != "TIME" or right not in tuple(INTEGERS) or node["type"] != "TIME":
                _fail(node, "TIME is scaled by a whole number")
            return "TIME"
        name = left if isinstance(left, str) else ""
        same = left == right or T.is_string(left) and T.is_string(right) and op in COMPARE
        if op in LOGIC:
            good, kind = name == "BOOL" or name in BITS, left
        elif op in COMPARE:
            good, kind = bool(name) or T.is_string(left) or T.is_enumeration(left) and op in ("eq", "ne"), "BOOL"
            good = good and (name != "BOOL" or op in ("eq", "ne"))
        elif op == "mod":
            good, kind = name in INTEGERS, left
        elif op == "pow":
            good, kind = name in REALS, left
        else:
            good, kind = name in INTEGERS or name in REALS or name == "TIME" and op in ("add", "sub"), left
        if not good or not same or node["type"] != kind:
            _fail(node, f"{SYMBOLS[op]} cannot combine {T.text(left)} and {T.text(right)} into {T.text(node['type']) if node['type'] else '?'}")
        return kind


def load_ir(document):
    """The document itself after a full check. Raises IrError; never changes the document."""
    try:
        Check(document).run()
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, StopIteration, RecursionError) as exc:
        raise IrError("IR_INVALID", f"The document does not have the shape of an IR ({type(exc).__name__})", 0, 0) from exc
    return document
