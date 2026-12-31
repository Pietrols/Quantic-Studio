"""Lexer and parser. Nothing is executed: the result is a tree of tuples (kind, position, ...).

Grammar, loosest first: ||, &&, |, &, comparison, a:b:c, + -, * / \\ .* ./ .\\, unary + - ~, ^ .^, postfix ' .' (...).
Inside [ ] a blank separates elements, so [1 -2] has two elements and [1 - 2] has one. This is the usual matrix notation.
"""
from __future__ import annotations

import re

from qe_circuit.errors import CircuitError

MAX_TEXT, MAX_DEPTH = 200_000, 60
TOKEN = re.compile(r"""
    (?P<blank>[ \t]+|\.\.\.[^\n]*\n) | (?P<comment>[%#][^\n]*) | (?P<newline>\n)
  | (?P<number>(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)[ij]?(?![A-Za-z_0-9]))
  | (?P<name>[A-Za-z][A-Za-z0-9_]*)
  | (?P<string>"(?:[^"\n]|"")*")
  | (?P<op>\.\*|\./|\.\\|\.\^|\.'|==|~=|!=|<=|>=|&&|\|\||[-+*/\\^'()\[\],;:=<>&|~.!@])
""", re.VERBOSE)
KEYWORDS = {"if", "elseif", "else", "end", "for", "while", "break", "continue", "function", "return"}
BINARY = [["||"], ["&&"], ["|"], ["&"], ["==", "~=", "<", "<=", ">", ">="], [":"], ["+", "-"], ["*", "/", "\\", ".*", "./", ".\\"]]


class LanguageError(CircuitError):
    def __init__(self, message, position=(1, 1), code="LANGUAGE"):
        super().__init__(code, f"{message} (line {position[0]}, column {position[1]})")
        self.position = position


def tokenize(text):
    if len(text) > MAX_TEXT:
        raise LanguageError(f"The text is longer than {MAX_TEXT} characters")
    out, i, line, start, blank = [], 0, 1, 0, False
    while i < len(text):
        here = (line, i - start + 1)
        # A quote after a value is a transpose, anywhere else it opens a text.
        if text[i] == "'" and not (out and not blank and _ends_value(out[-1])):
            match = re.compile(r"'((?:[^'\n]|'')*)'").match(text, i)
            if not match:
                raise LanguageError("The text has no closing quote", here)
            out.append(("string", match[1].replace("''", "'"), here, blank))
            i, blank = match.end(), False
            continue
        match = TOKEN.match(text, i)
        if not match:
            raise LanguageError(f"Unexpected character {text[i]!r}", here)
        kind, value = match.lastgroup, match[0]
        if kind == "blank":
            blank = True
            if "\n" in value:
                line, start = line + 1, match.end()
        elif kind == "newline":
            out.append(("newline", "\n", here, blank))
            line, start, blank = line + 1, match.end(), False
        elif kind != "comment":
            if kind == "name" and value in KEYWORDS:
                kind = "keyword"
            elif kind == "string":
                value = value[1:-1].replace('""', '"')
            elif value == "!=":
                value = "~="
            elif value == "!":
                value = "~"
            out.append((kind, value, here, blank))
            blank = False
        i = match.end()
    out.append(("eof", "", (line, i - start + 1), blank))
    return out


def _ends_value(token):
    return token[0] in ("number", "name", "string") or token[1] in (")", "]", "'", ".'", "end")


class Parser:
    def __init__(self, text):
        self.tokens, self.i, self.depth = tokenize(text), 0, 0
        self.matrix, self.index = 0, 0   # inside [ ] a blank separates; inside ( ) `end` is a value

    @property
    def token(self):
        return self.tokens[self.i]

    def take(self):
        token = self.tokens[self.i]
        self.i += 1
        return token

    def at(self, *values):
        return self.token[1] in values and self.token[0] in ("op", "keyword", "newline")

    def expect(self, value):
        if not self.at(value):
            found = {"eof": "the end", "newline": "the end of the line"}.get(self.token[0], repr(self.token[1]))
            raise LanguageError(f"Expected {value!r}, found {found}", self.token[2])
        return self.take()

    def _separates(self):
        """Inside [ ]: `a -b` starts a new element, `a - b` and `a-b` do not."""
        token, after = self.token, self.tokens[min(self.i + 1, len(self.tokens) - 1)]
        return self.matrix > 0 and token[3] and token[1] in ("+", "-") and not after[3]

    def expression(self, level=0):
        self.depth += 1
        if self.depth > MAX_DEPTH * len(BINARY):
            raise LanguageError("The expression is nested too deeply", self.token[2])
        try:
            if level == len(BINARY):
                return self.unary()
            left = self.expression(level + 1)
            if BINARY[level] == [":"]:
                return self._range(left, level)
            while self.at(*BINARY[level]) and not self._separates():
                op = self.take()
                left = ("binary", op[2], op[1], left, self.expression(level + 1))
            return left
        finally:
            self.depth -= 1

    def _range(self, first, level):
        parts = [first]
        position = self.token[2]
        while len(parts) < 3 and self.at(":") and self.tokens[self.i + 1][1] not in (")", ","):
            self.take()
            parts.append(self.expression(level + 1))
        if len(parts) == 1:
            return first
        return ("range", position, parts[0], parts[1] if len(parts) == 3 else None, parts[-1])

    def unary(self):
        if self.at("+", "-", "~"):
            op = self.take()
            return ("unary", op[2], op[1], self.unary())
        return self.power()

    def power(self):
        left = self.postfix()
        while self.at("^", ".^"):
            op = self.take()
            # -2^-1 is -(2^(-1)): a sign may follow the operator.
            right = ("unary", self.token[2], self.take()[1], self.postfix()) if self.at("+", "-", "~") else self.postfix()
            left = ("binary", op[2], op[1], left, right)
        return left

    def postfix(self):
        value = self.primary()
        while True:
            if self.at("(") and not (self.matrix and self.token[3]) and value[0] in ("name", "call", "field"):
                position = self.take()[2]
                value = ("call", position, value, self.arguments(")"))
            elif self.at("'", ".'") and not (self.matrix and self.token[3]):
                op = self.take()
                value = ("transpose", op[2], op[1], value)
            elif self.at(".") and self.tokens[self.i + 1][0] == "name" and value[0] in ("name", "call", "field"):
                position = self.take()[2]
                value = ("field", position, value, self.take()[1])
            else:
                return value

    def arguments(self, close):
        matrix, self.matrix = self.matrix, 0
        self.index += 1
        out = []
        self.skip()
        while not self.at(close):
            if self.at(":") and self.tokens[self.i + 1][1] in (",", close):
                out.append(("colon", self.take()[2]))
            else:
                out.append(self.expression())
            self.skip()
            if not self.at(close):
                self.expect(",")
                self.skip()
        self.expect(close)
        self.matrix, self.index = matrix, self.index - 1
        return out

    def skip(self):
        while self.at("\n"):
            self.take()

    def primary(self):
        kind, value, position, _ = self.token
        if kind == "number":
            self.take()
            return ("number", position, complex(0, float(value[:-1])) if value[-1] in "ij" else float(value))
        if kind == "string":
            self.take()
            return ("string", position, value)
        if kind == "name":
            self.take()
            return ("name", position, value)
        if value == "end" and self.index:
            self.take()
            return ("end", position)
        if self.at("("):
            self.take()
            matrix, self.matrix = self.matrix, 0
            inner = self.expression()
            self.expect(")")
            self.matrix = matrix
            return ("group", position, inner)
        if self.at("["):
            return self.matrix_literal()
        if self.at("@"):
            return self.handle()
        found = {"eof": "the end of the text", "newline": "the end of the line"}.get(kind, repr(value))
        raise LanguageError(f"Expected a value, found {found}", position)

    def handle(self):
        """@name, or @(x, y) expression with the variables of this moment."""
        position = self.expect("@")[2]
        if self.token[0] == "name":
            return ("handle", position, None, self.take()[1])
        self.expect("(")
        names = []
        while not self.at(")"):
            if self.token[0] != "name":
                raise LanguageError("Expected a name", self.token[2])
            names.append(self.take()[1])
            if not self.at(")"):
                self.expect(",")
        self.expect(")")
        matrix, self.matrix = self.matrix, 0
        body = self.expression()
        self.matrix = matrix
        return ("handle", position, tuple(names), body)

    def matrix_literal(self):
        position = self.expect("[")[2]
        self.matrix += 1
        rows, row = [], []
        while not self.at("]"):
            if self.at(";", "\n"):
                self.take()
                if row:
                    rows.append(row)
                row = []
            elif self.at(","):
                if not row:
                    raise LanguageError("Expected a value, found ','", self.token[2])
                self.take()
            else:
                row.append(self.expression())
        if row:
            rows.append(row)
        self.expect("]")
        self.matrix -= 1
        return ("matrix", position, rows)


MAX_TREE = 200


def shallow(tree):
    """Refuses a tree that is too deep to walk. A long sum is deep as well: each + holds all that stands before it."""
    work = [(tree, 1, (1, 1))]
    while work:
        node, depth, position = work.pop()
        if isinstance(node, tuple) and len(node) > 1 and isinstance(node[1], tuple) and len(node[1]) == 2:
            position = node[1]
        if depth > MAX_TREE:
            raise LanguageError(f"The expression has more than {MAX_TREE} operations inside each other or in one row; split it with a named value", position)
        if isinstance(node, tuple):
            work += [(child, depth + 1, position) for child in node[2:] if isinstance(child, (tuple, list))]
        elif isinstance(node, list):
            work += [(child, depth, position) for child in node if isinstance(child, (tuple, list))]
    return tree


def parse_expression(text):
    try:
        return shallow(_parse_expression(text))
    except RecursionError:
        raise LanguageError("The expression is nested too deeply") from None


def _parse_expression(text):
    parser = Parser(text)
    tree = parser.expression()
    if parser.token[0] != "eof":
        raise LanguageError(f"Unexpected {parser.token[1]!r} after the expression", parser.token[2])
    return tree
