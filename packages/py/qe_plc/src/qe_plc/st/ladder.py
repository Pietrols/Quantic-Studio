"""Ladder rungs (CC-25) to the tree that the parser makes of Structured Text. Rules: docs/specs/plc-ladder.md.

Each element of a rung becomes one statement, in the order of execution: from left to right, branches from top to bottom, outputs
last. What an element lets pass is kept in a temporary of its own, so the working and the debugger show where the power ends:

    --[ Start ]--+--[/ Stop ]--( Coil )--        power 1:1 := Start;
    --[ Coil  ]--+                               power 1:2 := Coil;
                                                 power 1:3 := (power 1:1 OR power 1:2) AND NOT Stop;
                                                 Coil      := power 1:3;

Line and column of a place are the number of the rung and of the element in it, both from 1.
"""
from __future__ import annotations

from types import SimpleNamespace

from qe_core.automation.ladder import elements

from ..errors import PlcError
from .parser import Node, Parser

EMPTY = "?"  # what stands at an element that the user has not filled in yet
POWER = "power "  # no name of a user has a space, so these temporaries cannot be met by a program
FIELDS = {"operand": "operand", "left": "left side", "right": "right side", "block": "function block", "calculate": "target", "value": "value"}


def hidden(row) -> bool:
    """True for a variable that the compiler made."""
    return row["name"].startswith(POWER)


def lit(rows, values):
    """The places [rung, element] whose element lets power pass. A ladder program whose rungs are all unconditional has no
    temporaries and gives an empty list; whether a unit is a ladder program at all is told by its language, not by this list."""
    names = [key for key, row in rows.items() if hidden(row)]
    return [[int(n) for n in key[len(POWER):].split(":")] for key in names if values[key] and key[-1:].isdigit()]


def missing(unit):
    """(rung, element, text) of every place of a ladder program that is not filled in yet."""
    for r, rung in enumerate(unit["body"]["rungs"], 1):
        for e, element in enumerate(elements(rung), 1):
            for field, name in FIELDS.items():
                if element.get(field, "").strip() == EMPTY:
                    yield r, e, f"The {name} is not filled in yet"
            for name, value in element.get("arguments", {}).items():
                if value.strip() == EMPTY:
                    yield r, e, f"Input {name} is not filled in yet"


class _Words(Parser):
    """The text at one element. Every place in it is the place of the element."""

    def __init__(self, text, where):
        self.at_element = where
        try:
            super().__init__(text)
        except PlcError as error:
            raise PlcError(error.code, error.message, *where) from None

    def span(self, first, last=None):
        return [*self.at_element, *self.at_element]

    def fail(self, message, token=None, code="SYNTAX"):
        raise PlcError(code, message, *self.at_element)

    def whole(self, rule):
        """The complete text by one rule of the grammar."""
        node = rule()
        if self.peek().kind != "END":
            self.fail(f"Unexpected {self.peek().text} in {self.source.strip()[:60]}")
        return node


class _Rungs:
    def __init__(self):
        self.statements, self.temporaries, self.written = [], [], []
        self.rung = self.element = 0

    # parts of the tree
    @property
    def where(self):
        return self.rung, self.element

    def node(self, kind, **fields):
        return Node(kind, [*self.where, *self.where], **fields)

    def expression(self, text):
        words = _Words(text, self.where)
        return words.whole(words.expression)

    def target(self, text):
        words = _Words(text, self.where)
        node = words.whole(words.postfix)
        if node.kind not in ("name", "field", "index"):
            words.fail(f"{text.strip()[:60]} is not a variable")
        return node

    def read(self, power):
        """The tree of a power at the present element: TRUE behind the left rail, else one of the names is enough."""
        if power is None:
            return self.node("bool", value=True)
        parts = [self.node("name", key=name.upper(), name=name) for name in power]
        while len(parts) > 1:  # as flat as possible
            parts = [parts[i] if i + 1 == len(parts) else self.node("binary", op="OR", left=parts[i], right=parts[i + 1]) for i in range(0, len(parts), 2)]
        return parts[0]

    def keep(self, value, text, name=None):
        """Stores a power in a temporary of this element, and gives the power that it is."""
        name = f"{POWER}{self.rung}:{name or self.element}"
        self.temporaries.append(name)
        self.statements.append(self.node("assign", target=self.read((name,)), value=value, text=text))
        return (name,)

    def once(self, power):
        """A power that several parts use is calculated once."""
        if power is None or len(power) == 1:
            return power
        self.element += 1  # it belongs to the element that comes next
        found = self.keep(self.read(power), "the branches before", f"{self.element}a")
        self.element -= 1
        return found

    # The condition: power that arrives -> power that leaves. A power is a tuple of temporaries of which one is enough, or None: always on.
    def condition(self, node, power):
        if "series" in node:
            for part in node["series"]:
                power = self.condition(part, power)
            return power
        if "parallel" in node:
            power = self.once(power)
            ways = [self.condition(part, power) for part in node["parallel"]]
            return None if None in ways else tuple(dict.fromkeys(name for way in ways for name in way))
        self.element += 1
        if "block" in node:
            return self.block(node, power)
        if "contact" in node:
            value = self.node("contact", operand=self.expression(node["operand"]))
            if node["contact"] == "closed":
                value = self.node("unary", op="NOT", value=value)
            text = ("NOT " if node["contact"] == "closed" else "") + node["operand"].strip()
        else:
            value = self.node("binary", op=node["compare"], left=self.expression(node["left"]), right=self.expression(node["right"]))
            text = f"{node['left'].strip()} {node['compare']} {node['right'].strip()}"
        return self.keep(value if power is None else self.node("binary", op="AND", left=self.read(power), right=value), text[:300])

    def block(self, node, power):
        name = f"{POWER}{self.rung}:{self.element}"
        self.temporaries.append(name)

        def argument(port, way, value):
            return self.node("argument", name=SimpleNamespace(value=port.upper(), text=port), way=way, value=value)
        rows = [argument(node["power_in"], ":=", self.read(power))]
        rows += [argument(port, None, self.expression(text)) for port, text in node["arguments"].items()]
        rows.append(argument(node["power_out"], "=>", self.read((name,))))
        call = self.node("call", target=self.target(node["block"]), arguments=rows)
        self.statements.append(self.node("run", call=call, text=f"{node['block'].strip()}({node['power_in']} := power)"[:300]))
        return (name,)

    # the outputs
    def output(self, row, power):
        self.element += 1
        if "calculate" in row:
            target, text = self.target(row["calculate"]), row["value"].strip()[:300]
            body = self.node("assign", target=target, value=self.expression(row["value"]), text=text)
            self.write(row["calculate"], "calculation")
        else:
            kind, target = row["coil"], self.target(row["operand"])
            self.write(row["operand"], kind)
            if kind in ("normal", "negated"):
                value = self.node("contact", operand=self.read(power), coil=target)
                if kind == "negated":
                    value = self.node("unary", op="NOT", value=value)
                self.statements.append(self.node("assign", target=target, value=value, text="NOT power" if kind == "negated" else "power"))
                return
            body = self.node("assign", target=target, value=self.node("contact", operand=self.node("bool", value=kind == "set"), coil=target),
                             text=f"{kind} coil")
        self.statements.append(body if power is None else self.node("if", branches=[(self.read(power), "power", [body])], otherwise=None))

    def write(self, text, kind):
        self.written.append(("".join(text.split()).upper(), text.strip(), kind, self.where))

    def run(self, rungs):
        for number, rung in enumerate(rungs, 1):
            self.rung, self.element = number, 0
            power = self.condition(rung["condition"], None)
            if len(rung["outputs"]) > 1:
                power = self.once(power)
            for row in rung["outputs"]:
                self.output(row, power)
        return self

    def remarks(self):
        """A target that a coil writes in every scan, and something else too: only the last one counts."""
        places = {}
        for key, text, kind, where in self.written:
            places.setdefault(key, []).append((text, kind, where))
        for rows in places.values():
            steady = [row for row in rows if row[1] in ("normal", "negated")]
            if len(rows) > 1 and steady:
                others = ", ".join(f"rung {r} element {e}" for _, _, (r, e) in rows[:-1][:5])
                yield "DUPLICATE_OUTPUT", f"{rows[-1][0]} is also written at {others}. In every scan the last one that runs decides", [*rows[-1][2], *rows[-1][2]]


def compile_rungs(rungs):
    """(statements, hidden temporaries, remarks) of a ladder body whose form is valid. Raises PlcError with rung and element."""
    found = _Rungs().run(rungs)
    bool_type = Node("named", [1, 1, 1, 1], key="BOOL", name="BOOL")
    variables = [Node("variable", [1, 1, 1, 1], name=name, key=name.upper(), section="temporary", type=bool_type, initial=None, constant=False, retain=False)
                 for name in found.temporaries]
    return found.statements, variables, list(found.remarks())
