"""Statements of the command window: assignment, if, for, while, functions. Again only a tree, nothing runs here.

    ("assign", position, targets, expression, quiet)     targets: ("name", n) | ("index", n, arguments) | ("skip",)
    ("show", position, expression, quiet)
    ("if", position, [(condition or None, body), ...])   ("while", position, condition, body)
    ("for", position, name, expression, body)            ("break" | "continue" | "return", position)
    ("function", position, name, inputs, outputs, body)
"""
from __future__ import annotations

from .parser import LanguageError, Parser

MAX_BLOCKS = 40


class Program(Parser):
    def __init__(self, text):
        super().__init__(text)
        self.blocks = 0

    def program(self):
        body = self.body(())
        if self.token[0] != "eof":
            raise LanguageError(f"{self.token[1]!r} without a beginning", self.token[2])
        return body

    def body(self, stops):
        self.blocks += 1
        if self.blocks > MAX_BLOCKS:
            raise LanguageError("The statements are nested too deeply", self.token[2])
        out = []
        while True:
            while self.at("\n", ";", ","):
                self.take()
            if self.token[0] == "eof" or self.at(*stops):
                self.blocks -= 1
                return out
            if self.token[0] == "keyword" and self.token[1] in ("end", "else", "elseif"):
                raise LanguageError(f"{self.token[1]!r} without a beginning", self.token[2])
            out.append(self.statement())

    def close(self, opened, what):
        if not self.at("end"):
            raise LanguageError(f"The {what} of line {opened[0]} has no end", self.token[2])
        self.take()

    def quiet(self):
        """After a statement: a semicolon keeps the result from being shown."""
        if self.at(";"):
            self.take()
            return True
        if not (self.at("\n", ",") or self.token[0] == "eof" or self.at("end", "else", "elseif")):
            raise LanguageError(f"Unexpected {self.token[1]!r} after the statement", self.token[2])
        return False

    def statement(self):
        kind, value, position, _ = self.token
        if kind == "keyword":
            self.take()
            if value == "if":
                return self.condition(position)
            if value == "while":
                test = self.expression()
                body = self.body(("end",))
                self.close(position, "while")
                return ("while", position, test, body)
            if value == "for":
                bracket = self.at("(") and self.take()
                if self.token[0] != "name":
                    raise LanguageError("Expected the name of the loop variable", self.token[2])
                name = self.take()[1]
                self.expect("=")
                over = self.expression()
                if bracket:
                    self.expect(")")
                body = self.body(("end",))
                self.close(position, "for")
                return ("for", position, name, over, body)
            if value == "function":
                return self.function(position)
            return (value, position)
        targets = self.targets()
        expression = self.expression()
        return ("assign", position, targets, expression, self.quiet()) if targets else ("show", position, expression, self.quiet())

    def condition(self, position):
        branches = [(self.expression(), self.body(("elseif", "else", "end")))]
        while not self.at("end"):
            if self.at("elseif"):
                self.take()
                branches.append((self.expression(), self.body(("elseif", "else", "end"))))
            elif self.at("else"):
                self.take()
                branches.append((None, self.body(("end",))))
                break
            else:
                break
        self.close(position, "if")
        return ("if", position, branches)

    def function(self, position):
        outputs = []
        start = self.i
        if self.at("["):
            self.take()
            while not self.at("]"):
                if self.token[0] != "name":
                    raise LanguageError("Expected the name of an output", self.token[2])
                outputs.append(self.take()[1])
                if self.at(","):
                    self.take()
            self.take()
            self.expect("=")
        elif self.tokens[self.i + 1][1] == "=":
            outputs.append(self.take()[1])
            self.take()
        else:
            self.i = start
        if self.token[0] != "name":
            raise LanguageError("Expected the name of the function", self.token[2])
        name, inputs = self.take()[1], []
        if self.at("("):
            self.take()
            while not self.at(")"):
                if self.token[0] != "name":
                    raise LanguageError("Expected the name of an input", self.token[2])
                inputs.append(self.take()[1])
                if not self.at(")"):
                    self.expect(",")
            self.take()
        body = self.body(("end", "function"))
        if self.at("end"):
            self.take()
        return ("function", position, name, tuple(inputs), tuple(outputs), body)

    def targets(self):
        """Looks ahead for `name =`, `name(...) =` or `[a, b] =`; otherwise nothing is consumed."""
        start = self.i
        if self.token[0] == "name":
            name = self.take()[1]
            if self.at("="):
                self.take()
                return [("name", name)]
            if self.at("("):
                depth, k = 0, self.i
                while k < len(self.tokens):
                    text = self.tokens[k][1]
                    depth += (text == "(") - (text == ")")
                    k += 1
                    if depth == 0 or self.tokens[k - 1][0] in ("eof", "newline"):
                        break
                if depth == 0 and self.tokens[k][1] == "=":
                    self.take()
                    arguments = self.arguments(")")
                    self.expect("=")
                    return [("index", name, arguments)]
        elif self.at("["):
            k, names = self.i + 1, []
            while self.tokens[k][0] == "name" or self.tokens[k][1] in (",", "~"):
                if self.tokens[k][1] != ",":
                    names.append(("skip",) if self.tokens[k][1] == "~" else ("name", self.tokens[k][1]))
                k += 1
            if names and self.tokens[k][1] == "]" and self.tokens[k + 1][1] == "=":
                self.i = k + 2
                return names
        self.i = start
        return []


def parse_program(text):
    return Program(text).program()
