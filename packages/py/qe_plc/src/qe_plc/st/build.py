"""From the tree of quantic-st-1.0 to IR: names, types and the rules that can be checked before a run.

Rules and their sources: docs/specs/structured-text-1.0.md. The principle for numbers is that nothing changes
silently: a value widens by itself only when no value can be lost, every other change is written in the program.
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from qe_core.automation import load_profile
from qe_core.automation.types import (
    BITS,
    INTEGERS,
    MAX_ELEMENTS,
    MAX_TYPE_NESTING,
    RANGES,
    REALS,
    STRING_LENGTH,
    fits_real,
)

from .. import values as T
from ..errors import PlcError
from ..ir.model import IR_VERSION, LIBRARIES, MAX_MEMORY, load_ir, number
from ..library import functions
from .parser import Parser

LANGUAGE = "quantic-st-1.0"
VERSION = "1.0.0"
OPERATIONS = {"+": "add", "-": "sub", "*": "mul", "/": "div", "MOD": "mod", "**": "pow", "=": "eq", "<>": "ne",
              "<": "lt", ">": "gt", "<=": "le", ">=": "ge", "AND": "and", "&": "and", "OR": "or", "XOR": "xor"}
INT, REAL = "any integer", "any real"  # a literal that has not met a typed value yet
UNTYPED = (INT, REAL)
STATEMENTS = {"assign": "assignment", "run": "block_call", "if": "IF", "case": "CASE", "for": "FOR", "while": "WHILE",
              "repeat": "REPEAT", "exit": "EXIT", "continue": "CONTINUE", "return": "RETURN"}
MAX_PORTS = 4096  # single values in the inputs and outputs of the program, which every scan reports


def fail(node, code, message):
    raise PlcError(code, message, *(node.where if hasattr(node, "where") else node["span"][:2]))


class Names:
    """Data types of a program: declared names to IR types."""

    def __init__(self, declared, profile, units=()):
        self.profile, self.table, self.rows = profile, {}, {}
        self.units = {u.key: u for u in units}
        for u in units:
            source, _, target = u.key.partition("_TO_")
            library = profile["library"]
            if source in profile["types"] and target in profile["types"] or u.key in library["blocks"] or u.key in library["functions"]:
                fail(u, "RESERVED_NAME", f"{u.name} belongs to the language or its library")
        self.values = {}  # enumeration value -> types that have it
        for row in declared:
            if row.key in self.rows or row.key in self.units:
                fail(row, "DUPLICATE_NAME", f"{row.name} is declared twice")
            if row.key in RANGES or row.key in REALS or row.key in ("BOOL", "STRING") or row.key in profile["library"]["blocks"]:
                fail(row, "RESERVED_NAME", f"{row.name} is the name of a type of the language or its library")
            self.rows[row.key] = row
        self.open = []
        for row in declared:
            self.declare(row)

    def declare(self, row):
        """IR type of a declared data type. Declares the types it uses first, so order does not matter."""
        if row.key in self.table:
            return self.table[row.key]
        if row.key in self.open:
            fail(row, "TYPE_STRUCTURE", f"{row.name} contains itself")
        if len(self.open) >= MAX_TYPE_NESTING:
            fail(row, "TYPE_STRUCTURE", f"Types are nested more than {MAX_TYPE_NESTING} deep")
        self.open.append(row.key)
        self.allowed(row, row.kind)
        if row.kind == "enumeration":
            keys = [v.value for v in row.values]
            for token in row.values:
                if keys.count(token.value) > 1:
                    raise PlcError("DUPLICATE_NAME", f"{token.text} is listed twice", token.line, token.column)
                self.values.setdefault(token.value, []).append(row.key)
            kind = {"enumeration": row.key}
            entry = {"kind": "enumeration", "name": row.name, "values": [v.text for v in row.values], "initial": row.values[0].text}
            self.table[row.key], self.entries[row.key] = kind, entry
            if row.initial is not None:
                entry["initial"] = self.constant(row.initial, kind)
        elif row.kind == "structure":
            fields, seen = [], set()
            for f in row.fields:
                if f.key in seen:
                    fail(f, "DUPLICATE_NAME", f"{f.name} is declared twice")
                seen.add(f.key)
                fkind = self.type(f.type)
                if T.is_block(fkind):
                    fail(f, "TYPE_MISMATCH", "A structure cannot hold a function block")
                fields.append({"key": f.key, "name": f.name, "type": fkind, "initial": self.value(f.initial, fkind, f)})
            entry = {"kind": "structure", "name": row.name, "fields": fields}
            kind = {"structure": row.key}
            self.table[row.key], self.entries[row.key] = kind, entry
            self.measure(kind, row)
        else:
            kind = self.type(row.type)
            if T.is_block(kind):
                fail(row, "TYPE_MISMATCH", "A data type cannot be a function block")
            self.table[row.key] = kind
            self.starts[row.key] = self.value(row.initial, kind, row) if row.initial is not None else self.starts.get(getattr(row.type, "key", None))
        self.open.pop()
        return self.table[row.key]

    @property
    def entries(self):
        return self.__dict__.setdefault("_entries", {})

    @property
    def starts(self):
        """Initial values that belong to an alias."""
        return self.__dict__.setdefault("_starts", {})

    def allowed(self, node, derived=None, name=None):
        if derived and derived not in self.profile["derived_types"] or name and name not in self.profile["types"]:
            fail(node, "UNSUPPORTED_SYNTAX", f"The profile {self.profile['profile_id']} has no {name or derived} type")

    def type(self, node):
        """IR type of a type written in the program."""
        if node.kind == "string":
            self.allowed(node, name="STRING")
            return {"string": node.length}
        if node.kind == "array":
            self.allowed(node, "array")
            kind = {"array": [list(b) for b in node.bounds], "of": self.type(node.of)}
            if len(node.bounds) > 3:
                fail(node, "UNSUPPORTED_SYNTAX", "An array has at most three dimensions")
            self.measure(kind, node)
            return kind
        key = node.key
        if key in self.rows:
            return self.declare(self.rows[key])
        if key == "STRING":
            self.allowed(node, name=key)
            return {"string": STRING_LENGTH}
        if key in RANGES or key in REALS or key == "BOOL":
            self.allowed(node, name=key)
            return key
        return self.block(node, key)

    def block(self, node, key):
        """IR type of a function block instance."""
        if key in self.units:
            if self.units[key].kind != "function_block":
                fail(node, "TYPE_MISMATCH", f"{node.name} is a {self.units[key].kind}, not a type")
            return {"unit": key}
        if key in self.profile["library"]["blocks"]:
            return {"block": key, "library": self.profile["library"]["library_id"]}
        fail(node, "UNKNOWN_TYPE", f"Type {node.name} is not declared")

    def measure(self, kind, node):
        def count(k):
            if isinstance(k, dict) and "array" in k:
                return T.size(k) * count(k["of"])
            if isinstance(k, dict) and "structure" in k and k["structure"] in self.entries:
                return sum(count(f["type"]) for f in self.entries[k["structure"]]["fields"])
            return 1
        if count(kind) > MAX_ELEMENTS:
            fail(node, "TYPE_STRUCTURE", f"The type holds more than {MAX_ELEMENTS} elements")

    def value(self, node, kind, declaration):
        """Start value of a declaration: its own, that of its type, or zero."""
        if node is not None:
            return self.constant(node, kind)
        if T.is_block(kind) or isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"]):
            return None
        written = declaration.type if hasattr(declaration, "type") else None
        if written is not None and written.kind == "named" and self.starts.get(written.key) is not None:
            return T.copy(self.starts[written.key])
        return T.start(kind, self.entries)

    def stored(self, value, kind):
        """A value of the CC-22 contract, already checked there, as a complete value of the engine."""
        return T.given(value, kind, self.entries)

    def constant(self, node, kind):
        """The value of a constant written in a declaration, complete and in the range of its type."""
        if node.kind == "stored":
            return self.stored(node.value, kind)
        if T.is_block(kind) or isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"]):
            fail(node, "TYPE_MISMATCH", "A function block takes no initial value")
        if isinstance(kind, dict) and "array" in kind:
            if node.kind != "list":
                fail(node, "TYPE_MISMATCH", "An array starts with a list, as in [1, 2, 3]")
            found = []
            for count, item in node.items:
                value = self.constant(item, kind["of"])
                times = 1 if count is None else count.value
                if len(found) + times > T.size(kind):
                    fail(item, "ARRAY_BOUNDS", f"The array holds {T.size(kind)} values")
                found += [T.copy(value) for _ in range(times)]
            return found + [T.start(kind["of"], self.entries) for _ in range(T.size(kind) - len(found))]
        if isinstance(kind, dict) and "structure" in kind:
            if node.kind != "fields":
                fail(node, "TYPE_MISMATCH", "A structure starts with its fields, as in (Low := 1.0)")
            found, fields = T.start(kind, self.entries), {f["key"]: f for f in self.entries[kind["structure"]]["fields"]}
            seen = set()
            for name, item in node.fields:
                if name.value not in fields or name.value in seen:
                    raise PlcError("UNKNOWN_NAME" if name.value not in fields else "DUPLICATE_NAME", f"Field {name.text}", name.line, name.column)
                seen.add(name.value)
                found[name.value] = self.constant(item, fields[name.value]["type"])
            return found
        if node.kind in ("list", "fields"):
            fail(node, "TYPE_MISMATCH", f"This does not fit {T.text(kind)}")
        value = Expressions(self, {}).to(Expressions(self, {}).value(node), kind, node)
        if value["op"] != "const":
            fail(node, "NOT_CONSTANT", "An initial value is a literal")
        return value["value"]


class Expressions:
    """Typed expressions of one program unit."""

    def __init__(self, names, variables, unit=None):
        self.names, self.variables, self.unit = names, variables, unit

    # literals without a type
    def natural(self, node):
        """Type that an untyped expression takes when nothing else decides."""
        if node["type"] == REAL:
            return "LREAL"
        found = "INT"
        for value in self.literals(node):
            while found and not RANGES[found][0] <= value <= RANGES[found][1]:
                found = {"INT": "DINT", "DINT": "LINT", "LINT": "ULINT"}.get(found)
        return found or "ULINT"

    def literals(self, node):
        stack = [node]
        while stack:
            item = stack.pop()
            if item["op"] == "const":
                yield item["value"]
            stack += [item[k] for k in ("value", "left", "right") if isinstance(item.get(k), dict)]

    def fits(self, node, kind):
        """True when every literal of an untyped expression is a value of `kind`."""
        if kind in REALS:
            return node["type"] == REAL or all(abs(v) <= T.EXACT[kind] for v in self.literals(node))
        return node["type"] == INT and kind in RANGES and kind != "TIME" and all(
            RANGES[kind][0] <= v <= RANGES[kind][1] for v in self.literals(node))

    def settle(self, node, kind):
        """Give an untyped expression a type."""
        if node["type"] not in UNTYPED:
            return node if node["type"] == kind else self.widen(node, kind)
        if node["op"] == "const":
            value = node["value"]
            if kind in REALS:
                try:
                    value = float(value)
                except OverflowError:
                    value = float("inf")
                if value - value != 0 or kind == "REAL" and not fits_real(value):
                    fail(node, "REAL_RANGE", f"The literal is outside {kind}")
                if kind == "REAL":
                    value = T.round32(value)
            elif not (type(value) is int and kind in RANGES and RANGES[kind][0] <= value <= RANGES[kind][1]):
                fail(node, "INT_OVERFLOW", f"{value} is outside {T.text(kind)}")
            return {**node, "type": kind, "value": value}
        return {**node, "type": kind, **{k: self.settle(node[k], kind) for k in ("value", "left", "right") if k in node}}

    def widen(self, node, kind):
        return {"op": "convert", "span": node["span"], "type": kind, "value": node}

    def to(self, node, kind, where):
        """The value as `kind`, if that cannot lose anything. A text must also fit when the program runs."""
        source = node["type"]
        if source in UNTYPED:
            if isinstance(kind, str) and (kind in REALS or source == INT and kind in RANGES and kind != "TIME"):
                return self.settle(node, kind)
            fail(where, "TYPE_MISMATCH", f"A number cannot become {T.text(kind)}")
        if source == kind:
            return node
        if T.is_string(source) and T.is_string(kind):
            if node["op"] == "const" and len(node["value"]) > kind["string"]:
                fail(where, "STRING_LENGTH", f"The text is longer than {T.text(kind)}")
            return {**node, "type": kind} if node["op"] == "const" else self.widen(node, kind)
        if T.widens(source, kind):
            return self.widen(node, kind)
        hint = f"; use {source}_TO_{kind}" if T.converts(source, kind) else ""
        fail(where, "TYPE_MISMATCH", f"{T.text(source)} cannot become {T.text(kind)} without a conversion{hint}")

    def pair(self, node, left, right, want=None):
        """Both operands in the smallest type that holds them."""
        a, b = left["type"], right["type"]
        if a in UNTYPED and b in UNTYPED:
            kind = REAL if REAL in (a, b) else INT
            return kind, {**left}, {**right}
        if a in UNTYPED or b in UNTYPED:
            free, typed = (left, b) if a in UNTYPED else (right, a)
            if not isinstance(typed, str):
                fail(node, "TYPE_MISMATCH", f"{node.op} cannot combine {T.text(typed)} with a number")
            if free["type"] == REAL and typed in INTEGERS:
                kind = T.common(typed, "LREAL" if want == "LREAL" else "REAL")
            elif self.fits(free, typed):
                kind = typed
            else:
                kind = T.common(typed, self.natural(free)) if free["type"] == INT else None
            if kind is None:
                fail(node, "TYPE_MISMATCH", f"{node.op} cannot combine {typed} with this number")
        else:
            kind = T.common(a, b)
            if kind is None:
                fail(node, "TYPE_MISMATCH", f"{node.op} cannot combine {T.text(a)} and {T.text(b)} without a conversion")
        return kind, self.settle(left, kind), self.settle(right, kind)

    # nodes of the tree
    def value(self, node, want=None):
        """IR of an expression. Its type may still be open when it holds only literals."""
        return getattr(self, "ex_" + node.kind)(node, want)

    def typed_value(self, node, want=None):
        value = self.value(node, want)
        return self.settle(value, self.natural(value)) if value["type"] in UNTYPED else value

    def ex_integer(self, node, want):
        return {"op": "const", "span": node.span, "type": INT, "value": node.value}

    def ex_real(self, node, want):
        return {"op": "const", "span": node.span, "type": REAL, "value": node.value}

    def ex_bool(self, node, want):
        return {"op": "const", "span": node.span, "type": "BOOL", "value": node.value}

    def ex_time(self, node, want):
        self.names.allowed(node, name="TIME")
        return {"op": "const", "span": node.span, "type": "TIME", "value": node.value}

    def ex_text(self, node, want):
        self.names.allowed(node, name="STRING")
        if len(node.value) > 1024:
            fail(node, "STRING_LENGTH", "A text has at most 1024 characters")
        return {"op": "const", "span": node.span, "type": {"string": max(len(node.value), 1)}, "value": node.value}

    def ex_typed(self, node, want):
        kind, value = node.type, node.value
        if kind not in self.names.profile["types"] or kind in ("STRING", "TIME"):
            fail(node, "UNKNOWN_TYPE", f"{node.type_name}# is not the prefix of a number type")
        if kind == "BOOL":
            if isinstance(value, bool) or value in (0, 1) and isinstance(value, int):
                return {"op": "const", "span": node.span, "type": kind, "value": bool(value)}
            fail(node, "TYPE_MISMATCH", "BOOL# takes TRUE, FALSE, 1 or 0")
        if isinstance(value, bool) or isinstance(value, float) and kind not in REALS:
            fail(node, "TYPE_MISMATCH", f"The value does not fit {kind}")
        return self.settle({"op": "const", "span": node.span, "type": REAL if isinstance(value, float) else INT, "value": value}, kind)

    def ex_member(self, node, want):
        kind = self.names.table.get(node.type)
        if not T.is_enumeration(kind):
            fail(node, "UNKNOWN_TYPE", f"{node.type_name} is not an enumeration")
        return self.enumerated(node, kind["enumeration"])

    def enumerated(self, node, key):
        found = next((v for v in self.names.entries[key]["values"] if v.upper() == node.key), None)
        if found is None:
            fail(node, "UNKNOWN_NAME", f"{self.names.entries[key]['name']} has no value {node.name}")
        return {"op": "const", "span": node.span, "type": {"enumeration": key}, "value": found}

    def ex_name(self, node, want):
        if node.key not in self.variables:
            owners = self.names.values.get(node.key, [])
            if len(owners) == 1:
                return self.enumerated(node, owners[0])
            if owners:
                fail(node, "UNKNOWN_NAME", f"{node.name} belongs to several enumerations; write {self.names.entries[owners[0]]['name']}#{node.name}")
            fail(node, "UNKNOWN_NAME", f"{node.name} is not declared")
        return self.load(node)

    def ex_index(self, node, want):
        return self.load(node)

    ex_field = ex_index

    def load(self, node):
        place = self.place(node)
        kind = place["type"]
        if T.is_block(kind) or isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"]):
            fail(node, "TYPE_MISMATCH", "This is a function block; read one of its outputs")
        return {"op": "load", "span": node.span, "type": place["type"], "place": place}

    def place(self, node):
        """Where a value lives: a variable, an array element or a field."""
        if node.kind == "name":
            row = self.variables.get(node.key)
            if row is None:
                fail(node, "UNKNOWN_NAME", f"{node.name} is not declared")
            return {"op": "variable", "span": node.span, "type": row["type"], "variable": node.key}
        if node.kind == "index":
            base = self.place(node.base)
            if not (isinstance(base["type"], dict) and "array" in base["type"]):
                fail(node, "TYPE_MISMATCH", f"{T.text(base['type'])} is not an array")
            bounds = base["type"]["array"]
            if len(bounds) != len(node.indices):
                fail(node, "TYPE_MISMATCH", f"The array has {len(bounds)} dimensions")
            indices = []
            for item, (low, high) in zip(node.indices, bounds):
                index = self.typed_value(item)
                if index["type"] not in tuple(INTEGERS):
                    fail(item, "TYPE_MISMATCH", "An index is a whole number")
                if index["op"] == "const" and not low <= index["value"] <= high:
                    fail(item, "INDEX_RANGE", f"Index {index['value']} is outside {low}..{high}")
                indices.append(index)
            return {"op": "index", "span": node.span, "type": base["type"]["of"], "base": base, "indices": indices}
        if node.kind == "field":
            base = self.place(node.base)
            return {"op": "field", "span": node.span, "type": self.field(node, base["type"]), "base": base, "field": node.key}
        fail(node, "SYNTAX", "Expected a variable")

    def field(self, node, kind):
        if isinstance(kind, dict) and "structure" in kind:
            row = next((f for f in self.names.entries[kind["structure"]]["fields"] if f["key"] == node.key), None)
            if row is not None:
                return row["type"]
        if T.is_block(kind):
            outputs = self.interface(kind)[1]
            if node.key in outputs:
                return outputs[node.key]
            fail(node, "UNKNOWN_NAME", f"{node.name} is not an output of {T.text(kind)}")
        fail(node, "UNKNOWN_NAME", f"{T.text(kind)} has no field {node.name}")

    def interface(self, kind):
        """(inputs, outputs, in-outs) of a block type."""
        if "block" in kind:
            return (*LIBRARIES[kind["library"]][0][kind["block"]], {})
        return self.names.built[kind["unit"]].ports()

    def ex_unary(self, node, want):
        value = self.value(node.value, want)
        kind = value["type"]
        name = kind if isinstance(kind, str) else ""
        if node.op == "NOT":
            if name == "BOOL" or name in BITS:
                return {"op": "not", "span": node.span, "type": kind, "value": value}
            fail(node, "TYPE_MISMATCH", f"NOT needs BOOL or a bit string, not {T.text(kind) if kind not in UNTYPED else 'a number'}")
        if name not in UNTYPED and name not in INTEGERS and name not in REALS and name != "TIME":
            fail(node, "TYPE_MISMATCH", f"{T.text(kind)} has no sign")
        if node.op == "+":
            return value
        if value["op"] == "const" and kind in UNTYPED:  # so that -32768 is one literal
            return {**value, "span": [*node.span[:2], *value["span"][2:]], "value": -value["value"]}
        if kind in RANGES and RANGES[kind][0] == 0:
            fail(node, "TYPE_MISMATCH", f"{kind} has no negative values")
        return {"op": "neg", "span": node.span, "type": kind, "value": value}

    def ex_contact(self, node, want):
        """The operand of a ladder contact, or the power at a coil. Both are BOOL, and the message says so."""
        value = self.value(node.operand)
        kind = self.place(node.coil)["type"] if hasattr(node, "coil") else value["type"]
        if kind != "BOOL":
            fail(node, "TYPE_MISMATCH", f"A {'coil writes' if hasattr(node, 'coil') else 'contact needs'} BOOL, not {T.text(kind) if kind not in UNTYPED else 'a number'}")
        return value

    def ex_binary(self, node, want):
        op = OPERATIONS[node.op]
        left, right = self.value(node.left, want), self.value(node.right, want)
        if op == "pow":
            return self.power(node, left, right, want)
        if "TIME" in (left["type"], right["type"]) and op in ("mul", "div") and left["type"] != right["type"]:
            return self.scaled_time(node, op, left, right)
        kind, left, right = self.pair(node, left, right, want)
        if kind == INT and op in ("div", "mod"):
            # 7 / 2 is 3 also where a real is expected: the operands decide, never the target.
            kind = self.natural({"op": op, "type": INT, "left": left, "right": right})
            left, right = self.settle(left, kind), self.settle(right, kind)
        return self.combine(node, op, kind, left, right)

    def combine(self, node, op, kind, left, right):
        name = kind if isinstance(kind, str) else ""  # "" for a text, an enumeration, an array or a structure
        number_kind = name in UNTYPED or name in INTEGERS or name in REALS
        if op in ("and", "or", "xor"):
            good = name == "BOOL" or name in BITS
        elif op in ("eq", "ne"):
            good = bool(name) or T.is_string(kind) or T.is_enumeration(kind)
        elif op in ("lt", "gt", "le", "ge"):
            good = name != "BOOL" and (bool(name) or T.is_string(kind))
        elif op in ("add", "sub"):
            good = number_kind or kind == "TIME"
        elif op == "mod":
            good = name == INT or name in INTEGERS
        else:
            good = number_kind
        if not good:
            fail(node, "TYPE_MISMATCH", f"{node.op} is not defined for {T.text(kind) if kind not in UNTYPED else 'numbers'}")
        if op in ("eq", "ne", "lt", "gt", "le", "ge"):
            if kind in UNTYPED:
                kind = "LREAL" if kind == REAL else self.natural({"op": "add", "type": INT, "left": left, "right": right})
                left, right = self.settle(left, kind), self.settle(right, kind)
            result = "BOOL"
        else:
            result = kind
        return {"op": op, "span": node.span, "type": result, "left": left, "right": right}

    def power(self, node, left, right, want):
        """** is always a calculation with reals: REAL unless an operand or the target needs LREAL."""
        kind = "REAL"
        for item in (left, right):
            if item["type"] not in (*UNTYPED, *INTEGERS, *REALS):
                fail(node, "TYPE_MISMATCH", f"** is not defined for {T.text(item['type'])}")
            if item["type"] not in UNTYPED:
                kind = T.common(kind, item["type"])
            elif not self.fits(item, kind or "LREAL"):
                kind = "LREAL"
            if kind is None:
                fail(node, "TYPE_MISMATCH", f"** cannot hold {item['type']} exactly; convert it")
        if want == "LREAL" or left["type"] in UNTYPED and right["type"] in UNTYPED and want != "REAL":
            kind = "LREAL"
        return {"op": "pow", "span": node.span, "type": kind, "left": self.settle(left, kind), "right": self.settle(right, kind)}

    def scaled_time(self, node, op, left, right):
        """TIME * n, n * TIME and TIME / n with a whole number n, in whole milliseconds."""
        if op == "mul" and right["type"] == "TIME":
            left, right = right, left
        if left["type"] != "TIME" or right["type"] != INT and right["type"] not in tuple(INTEGERS):
            fail(node, "TYPE_MISMATCH", "TIME can only be multiplied or divided by a whole number")
        right = self.settle(right, self.natural(right)) if right["type"] == INT else right
        return {"op": op + "_time", "span": node.span, "type": "TIME", "left": left, "right": right}

    def ex_call(self, node, want):
        """CONVERSIONS of the form SOURCE_TO_TARGET. Other functions are added by later work packages."""
        if node.target.kind == "name" and "_TO_" in node.target.key:
            source, target = node.target.key.split("_TO_", 1)
            known = self.names.profile["types"]
            if source in known and target in known and T.converts(source, target):
                if len(node.arguments) != 1 or node.arguments[0].name is not None:
                    fail(node, "TYPE_MISMATCH", f"{node.target.key} takes one value")
                value = self.to(self.value(node.arguments[0].value, source), source, node.arguments[0])
                return {"op": "convert", "span": node.span, "type": target, "value": value}
        return self.call(node, want)

    def call(self, node, want):
        """A function of the program."""
        target = node.target
        if target.kind == "name" and target.key in self.names.profile["library"]["functions"] and target.key not in self.variables:
            return self.function(node, target.key, want)
        unit = self.names.built.get(target.key) if target.kind == "name" else None
        if unit is None or unit.row.kind != "function":
            name = getattr(target, "name", "This")
            block = target.kind != "name" or target.key in self.variables
            fail(node, "TYPE_MISMATCH" if block else "UNKNOWN_NAME", f"{name} is not a function" + ("; a function block is called as a statement" if block else ""))
        result = {"op": "call", "span": node.span, "type": unit.result, "unit": target.key}
        return result | self.arguments(node, unit.ports(), "initial_value", unit.row.name)

    def function(self, node, name, want):
        """A function of the library. The arguments widen like the operands of an operator."""
        given = [a.name is not None for a in node.arguments]
        expected = functions.names(name, len(given))
        if expected is None:
            fail(node, "MISSING_ARGUMENT", f"{name} takes ({', '.join(functions.PARAMETERS[name])})")
        if any(a.way != ":=" for a in node.arguments) or any(given) and not all(given):
            fail(node, "SYNTAX", f"Name all inputs of {name} or none")
        rows = node.arguments
        if any(given):
            by_name = {a.name.value: a for a in rows}
            if sorted(by_name) != sorted(expected) or len(by_name) != len(rows):
                fail(node, "UNKNOWN_NAME", f"The inputs of {name} are {', '.join(expected)}")
            rows = [by_name[key] for key in expected]
        nodes = [a.value for a in rows]
        real = name in functions.REAL_FUNCTIONS or name == "EXPT"
        values = [self.value(n, want if name not in ("TRUNC", "LEN", "FIND") else None) for n in nodes]
        first = {"SEL": 1, "MUX": 1}.get(name, 0)
        if name in ("MAX", "MIN", "LIMIT", "SEL", "MUX") or real:
            together = values[first:]
            kind = self.together(node, name, together, want, real)
            values[first:] = [self.to(v, kind, n) for v, n in zip(together, nodes[first:])]
        values = [self.settle(v, want if name == "ABS" and want in (*REALS, *INTEGERS) and self.fits(v, want) else self.natural(v))
                  if v["type"] in UNTYPED else v for v in values]
        result = functions.result_type(name, [v["type"] for v in values])
        if result is None:
            fail(node, "TYPE_MISMATCH", f"{name} is not defined for {', '.join(T.text(v['type']) for v in values)}")
        return {"op": "function", "span": node.span, "type": result, "name": name, "arguments": values}

    def together(self, node, name, values, want, real):
        """The type in which several values meet."""
        kind = "REAL" if real else None
        for value in (v for v in values if v["type"] not in UNTYPED):
            found = value["type"] if kind is None else T.common(kind, value["type"])
            if found is None:
                fail(node, "TYPE_MISMATCH", f"{name} cannot combine {T.text(kind)} and {T.text(value['type'])} without a conversion")
            kind = found
        free = [v for v in values if v["type"] in UNTYPED]
        if len(free) == len(values):
            if real or any(v["type"] == REAL for v in free):
                return want if want in tuple(REALS) else "LREAL"
            return max((self.natural(v) for v in free), key=("INT", "DINT", "LINT", "ULINT").index)
        for value in free:
            if not isinstance(kind, str):
                fail(node, "TYPE_MISMATCH", f"{name} cannot combine {T.text(kind)} with a number")
            if value["type"] == REAL and kind in INTEGERS:
                kind = T.common(kind, "REAL")
            elif not self.fits(value, kind):
                kind = T.common(kind, self.natural(value)) if value["type"] == INT else None
            if kind is None:
                fail(node, "TYPE_MISMATCH", f"{name} cannot combine these values without a conversion")
        return kind

    def arguments(self, node, interface, rule, name):
        """The arguments of a call, in the order in which the program gives them."""
        inputs, outputs, in_outs = interface
        given = [a.name is not None for a in node.arguments]
        found = {"inputs": [], "omitted": [], "in_outs": [], "outputs": []}
        if not any(given) and given:
            if rule != "initial_value":
                fail(node, "SYNTAX", f"Name the inputs of a function block, as in {name}(IN := ..)")
            order = [k for k in self.unit_order(node) if k in inputs or k in in_outs]
            if len(order) != len(given):
                fail(node, "MISSING_ARGUMENT", f"{name} takes {len(order)} values without names, not {len(given)}")
            pairs = [(k, ":=", a.value, a) for k, a in zip(order, node.arguments)]
        else:
            if not all(given):
                fail(node, "SYNTAX", "Name all arguments or none")
            pairs = [(a.name.value, a.way, a.value, a) for a in node.arguments]
        seen = set()
        for key, way, value, where in pairs:
            if way is None:  # a ladder block names the port only
                way = "=>" if key in outputs and key not in inputs else ":="
            if key in seen:
                fail(where, "DUPLICATE_NAME", f"{key} is given twice")
            seen.add(key)
            if way == ":=" and key in inputs:
                want = inputs[key]
                found["inputs"].append({"name": key, "value": self.to(self.value(value, want if isinstance(want, str) else None), want, value)})
            elif way == ":=" and key in in_outs:
                place = self.unit.writable(value)
                if place["type"] != in_outs[key]:
                    fail(value, "TYPE_MISMATCH", f"In-out {key} needs a variable of type {T.text(in_outs[key])}, not {T.text(place['type'])}")
                found["in_outs"].append({"name": key, "place": place})
            elif way == "=>" and key in outputs:
                place = self.unit.writable(value)
                if not T.widens(outputs[key], place["type"]):
                    fail(value, "TYPE_MISMATCH", f"{T.text(outputs[key])} cannot become {T.text(place['type'])} without a conversion")
                found["outputs"].append({"name": key, "target": place})
            else:
                ways = f"; use {'=>' if way == ':=' else ':='}" if key in outputs or key in inputs or key in in_outs else ""
                fail(where, "UNKNOWN_NAME", f"{name} has no {'input' if way == ':=' else 'output'} {key}{ways}")
        for key in in_outs:
            if key not in seen:
                fail(node, "MISSING_ARGUMENT", f"In-out {key} of {name} must be given")
        found["omitted"] = [{"name": k, "rule": rule} for k in inputs if k not in seen]
        return found

    def unit_order(self, node):
        return list(self.names.built[node.target.key].variables)


class Unit:
    """One program unit: its variables and statements."""

    SECTIONS = {"program": ("input", "output", "internal", "temporary"),
                "function_block": ("input", "output", "in_out", "internal", "temporary"),
                "function": ("input", "output", "in_out", "internal", "temporary")}

    def __init__(self, row, names):
        self.row, self.names, self.variables, self.result = row, names, {}, None
        self.loops, self.control, self.called = 0, [], []
        if row.kind not in names.profile["program_unit_kinds"]:
            fail(row, "UNSUPPORTED_SYNTAX", f"The profile {names.profile['profile_id']} has no {row.kind.upper()}")
        self.expressions = Expressions(names, self.variables, self)

    def declare_all(self):
        row = self.row
        if row.kind == "function":
            self.result = self.names.type(row.result)
            if self.has_block(self.result):
                fail(row, "TYPE_MISMATCH", "A function returns a value, not a function block")
            self.variables[row.key] = {"key": row.key, "name": row.name, "section": "result", "type": self.result, "constant": False,
                                       "retain": False, "initial": self.names.value(None, self.result, SimpleNamespace(type=row.result)), "span": row.span}
        for variable in row.variables:
            self.declare(variable)

    @staticmethod
    def has_block(kind):
        return T.is_block(kind) or isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"])

    def warnings(self):
        """What the program may do, but rarely does as intended: blocks without a call, inputs that no call gives, remarks of the ladder."""
        yield from getattr(self.row, "remarks", ())
        given, first = {}, {}
        for target, place, names in self.called:
            while target.kind != "name":
                target = target.base
            given.setdefault(target.key, set()).update(names)
            first.setdefault(target.key, (target, place["type"]))
        for key, row in self.variables.items():
            if self.has_block(row["type"]) and key not in given:
                yield "BLOCK_NOT_CALLED", f"{row['name']} is never called; its outputs keep their first values", row["span"]
        for key, (target, kind) in first.items():
            for name in self.expressions.interface(kind)[0]:
                own = self.names.units[kind["unit"]] if "unit" in kind else None
                if name in given[key] or own and next(v for v in own.variables if v.key == name).initial is not None:
                    continue
                yield "INPUT_NEVER_GIVEN", f"No call gives input {name} of {target.name}; it stays at its first value", target.span

    def ports(self):
        return tuple({k: v["type"] for k, v in self.variables.items() if v["section"] == s} for s in ("input", "output", "in_out"))

    def declare(self, v):
        if v.key in self.variables:
            fail(v, "DUPLICATE_NAME", f"{v.name} is declared twice (names are not case sensitive)")
        if v.key in RANGES or v.key in REALS or v.key in ("BOOL", "STRING"):
            fail(v, "RESERVED_NAME", f"{v.name} is the name of a type")
        if v.key in self.names.units:
            fail(v, "DUPLICATE_NAME", f"{v.name} is also the name of a program unit")
        section, kind = v.section, self.row.kind
        if section == "external":
            fail(v, "UNSUPPORTED_SYNTAX", "Global variables come with the runtime; connect an input or output instead")
        if section not in self.SECTIONS[kind]:
            fail(v, "UNSUPPORTED_SYNTAX", f"A {kind} has no {section} variables")
        if v.constant and (v.initial is None or section not in ("internal", "temporary")):
            fail(v, "CONSTANT", "A constant is a VAR with an initial value")
        if v.retain and (v.constant or section not in ("input", "output", "internal") or kind == "function"):
            fail(v, "RETAIN", "This variable cannot be retained")
        found = self.names.type(v.type)
        if self.has_block(found) and (section != "internal" or kind == "function"):
            fail(v, "BLOCK_SECTION", "A function block instance is a VAR of a program or function block")
        if section == "in_out" and v.initial is not None:
            fail(v, "TYPE_MISMATCH", "An in-out variable has no value of its own")
        if kind == "function" and section == "internal":
            section = "temporary"  # a function forgets everything between two calls
        initial = None if section == "in_out" else self.names.value(v.initial, found, v)
        self.variables[v.key] = {"key": v.key, "name": v.name, "section": section, "type": found, "constant": v.constant,
                                 "retain": v.retain, "initial": initial, "span": v.span}

    def statements(self, body):
        found = []
        for node in body:
            if STATEMENTS[node.kind] not in self.names.profile["statements"]:
                fail(node, "UNSUPPORTED_SYNTAX", f"The profile {self.names.profile['profile_id']} has no {STATEMENTS[node.kind]}")
            found.append(getattr(self, "do_" + node.kind)(node))
        return found

    def writable(self, node):
        """The place of a target, if the program may write there."""
        place = root = self.expressions.place(node)
        while root["op"] != "variable":
            root = root["base"]
            if T.is_block(root["type"]):
                fail(node, "READ_ONLY", "The inside of a function block is written by its call only")
        row = self.variables[root["variable"]]
        if row["section"] == "input" or row["constant"]:
            fail(node, "READ_ONLY", f"{row['name']} is {'a constant' if row['constant'] else 'an input'}; the program cannot write it")
        if root["variable"] in self.control:
            fail(node, "LOOP_VARIABLE", f"{row['name']} counts the loop; the body cannot change it")
        if self.has_block(place["type"]):
            fail(node, "TYPE_MISMATCH", "This is a function block; call it instead")
        return place

    def do_assign(self, node):
        target = self.writable(node.target)
        value = self.expressions.to(self.expressions.value(node.value, target["type"] if isinstance(target["type"], str) else None),
                                    target["type"], node.value)
        return {"op": "assign", "span": node.span, "target": target, "value": value, "text": node.text}

    def do_run(self, node):
        """A call that stands alone: a function block, or a function whose value is not used."""
        call = node.call
        if call.target.kind == "name" and call.target.key not in self.variables:
            value = self.expressions.ex_call(call, None)
            if value["op"] != "call":
                fail(node, "SYNTAX", "The value of this function is not used")
            return {"op": "evaluate", "span": node.span, "value": value, "text": node.text}
        place = self.expressions.place(call.target)
        self.called.append((call.target, place, {a.name.value for a in call.arguments if a.name is not None}))
        if not T.is_block(place["type"]):
            fail(node, "TYPE_MISMATCH", f"{T.text(place['type'])} is not a function block")
        return {"op": "call_block", "span": node.span, "instance": place, "text": node.text} | self.expressions.arguments(
            call, self.expressions.interface(place["type"]), "previous_value", T.text(place["type"]))

    def condition(self, node):
        value = self.expressions.value(node)
        if value["type"] != "BOOL":
            fail(node, "TYPE_MISMATCH", "A condition must be BOOL")
        return value

    def do_if(self, node):
        return {"op": "if", "span": node.span,
                "branches": [{"condition": self.condition(c), "text": text, "body": self.statements(b)} for c, text, b in node.branches],
                "otherwise": None if node.otherwise is None else self.statements(node.otherwise)}

    def do_case(self, node):
        selector = self.expressions.typed_value(node.selector)
        kind = selector["type"]
        if kind not in tuple(INTEGERS) and not T.is_enumeration(kind):
            fail(node.selector, "TYPE_MISMATCH", "CASE needs a whole number or an enumeration")
        used, branches = [], []
        for labels, body in node.branches:
            found = []
            for label in labels:
                low = self.label(label.low, kind)
                high = low if label.high is None else self.label(label.high, kind)
                if T.is_enumeration(kind):
                    if label.high is not None:
                        fail(label, "CASE_LABEL", "An enumeration has no ranges")
                    order = self.names.entries[kind["enumeration"]]["values"].index(low)
                    span, value = (order, order), low
                else:
                    span, value = (low, high), [low, high]
                if span[0] > span[1]:
                    fail(label, "CASE_LABEL", "The low label is above the high label")
                if any(a <= span[1] and span[0] <= b for a, b in used):
                    fail(label, "CASE_LABEL", "This value already has a branch")
                used.append(span)
                found.append(value)
            branches.append({"labels": found, "body": self.statements(body)})
        return {"op": "case", "span": node.span, "selector": selector, "text": node.text, "branches": branches,
                "otherwise": None if node.otherwise is None else self.statements(node.otherwise)}

    def label(self, node, kind):
        value = self.expressions.to(self.expressions.value(node), kind, node)
        if value["op"] != "const":
            fail(node, "NOT_CONSTANT", "A label is a literal")
        return value["value"]

    def loop(self, body):
        self.loops += 1
        found = self.statements(body)
        self.loops -= 1
        return found

    def do_for(self, node):
        target = self.writable(node.variable)
        row, kind = self.variables[node.variable.key], target["type"]
        if kind not in tuple(INTEGERS) or row["section"] == "in_out":
            fail(node.variable, "TYPE_MISMATCH", "The loop variable is a whole number of this program unit")
        low, high = (self.expressions.to(self.expressions.value(n), kind, n) for n in (node.low, node.high))
        step = None if node.step is None else self.expressions.typed_value(node.step)
        if step is not None and step["type"] not in tuple(INTEGERS):
            fail(node.step, "TYPE_MISMATCH", "The step is a whole number")
        if step is not None and step["op"] == "const" and step["value"] == 0:
            fail(node.step, "LOOP_STEP", "A step of 0 never ends")
        self.control.append(node.variable.key)
        body = self.loop(node.body)
        self.control.pop()
        return {"op": "for", "span": node.span, "target": target, "start": low, "end": high, "step": step, "text": node.text, "body": body}

    def do_while(self, node):
        return {"op": node.kind, "span": node.span, "condition": self.condition(node.condition), "text": node.text, "body": self.loop(node.body)}

    do_repeat = do_while

    def do_exit(self, node):
        if not self.loops:
            fail(node, "NOT_IN_LOOP", f"{node.kind.upper()} belongs inside FOR, WHILE or REPEAT")
        return {"op": node.kind, "span": node.span}

    do_continue = do_exit

    def do_return(self, node):
        return {"op": "return", "span": node.span}


def no_recursion(units, built):
    """Refuses a function block inside itself, a function that calls itself, and calls that are nested too deeply."""
    def inside(key):
        for v in built[key].variables.values():
            kind = v["type"]["of"] if isinstance(v["type"], dict) and "array" in v["type"] else v["type"]
            if isinstance(kind, dict) and "unit" in kind:
                yield v, kind["unit"]

    def walk(key, open_units, edges, code, message):
        for where, other in edges(key):
            if other in open_units or len(open_units) > MAX_TYPE_NESTING:
                error = PlcError(code, message.format(units[other].name), *where["span"][:2])
                error.unit = key
                raise error
            if (other, code) not in done:
                walk(other, (*open_units, other), edges, code, message)
        done.add((key, code))

    done, calls = set(), {key: list(_calls(unit.body)) for key, unit in built.items()}
    for key in built:
        walk(key, (key,), inside, "TYPE_STRUCTURE", "{} contains itself, or blocks are nested too deeply")
        walk(key, (key,), calls.__getitem__, "RECURSION", "{} calls itself, or calls are nested too deeply")


def _calls(body):
    stack = [body]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("op") == "call":
                yield node, node["unit"]
            stack += node.values()
        elif isinstance(node, list):
            stack += node


def build(source: str, profile=None) -> dict:
    """IR of a complete quantic-st-1.0 text with one PROGRAM. Raises PlcError with line and column."""
    profile = profile or load_profile(LANGUAGE, VERSION)
    types, units = Parser(source).file()
    programs = [u for u in units if u.kind == "program"]
    if len(programs) != 1:
        where = programs[1].where if programs else (1, 1)
        raise PlcError("SYNTAX", "The text needs exactly one PROGRAM", *where)
    return assemble(types, units, programs[0], profile, hashlib.sha256(source.encode()).hexdigest())


def assemble(types, units, program, profile, fingerprint):
    names = Names(types, profile, units)
    built = names.built = {}
    try:
        for row in units:
            if row.key in built:
                fail(row, "DUPLICATE_NAME", f"{row.name} is declared twice")
            built[row.key] = Unit(row, names)
        for row in units:
            built[row.key].declare_all()
        for row in units:
            built[row.key].body = built[row.key].statements(row.body)
    except PlcError as error:
        error.unit = row.key
        raise
    no_recursion(names.units, built)
    document = {"ir_version": IR_VERSION, "profile": {"profile_id": profile["profile_id"], "version": profile["version"]},
                "source_sha256": fingerprint, "step_limit": profile["limits"]["max_steps_per_scan"], "types": names.entries,
                "warnings": [{"code": code, "message": message, "unit": key, "span": list(span)}
                             for key, unit in built.items() for code, message, span in unit.warnings()],
                "units": {key: {"name": unit.row.name, "kind": unit.row.kind, "variables": list(unit.variables.values()), "body": unit.body}
                          for key, unit in built.items()}, "entry": program.key}
    if T.elements({"unit": program.key}, names.entries, document["units"]) > MAX_MEMORY:
        fail(program, "MEMORY_LIMIT", f"The program needs more than {MAX_MEMORY} values")
    ports = sum(T.elements(v["type"], names.entries) for v in built[program.key].variables.values() if v["section"] in ("input", "output"))
    if ports > MAX_PORTS:
        fail(program, "MEMORY_LIMIT", f"The inputs and outputs of the program hold {ports} values; the limit is {MAX_PORTS}")
    return load_ir(number(document))
