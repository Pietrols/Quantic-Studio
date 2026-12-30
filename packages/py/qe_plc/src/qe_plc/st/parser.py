"""Grammar of quantic-st-1.0: words to a tree. Types and names are checked later, in build.py.

Operator precedence as in Bolton, Programmable Logic Controllers, 6th ed (Newnes, 2015), Table 6.3, p. 168.
"""
from __future__ import annotations

from ..errors import PlcError
from .lexer import tokenize

LEVEL = {"OR": 1, "XOR": 2, "AND": 3, "&": 3, "=": 4, "<>": 4, "<": 5, ">": 5, "<=": 5, ">=": 5,
         "+": 6, "-": 6, "*": 7, "/": 7, "MOD": 7}
POWER = 9  # above the sign: -2 ** 2 is -(2 ** 2)
SECTIONS = {"VAR": "internal", "VAR_INPUT": "input", "VAR_OUTPUT": "output", "VAR_IN_OUT": "in_out",
            "VAR_TEMP": "temporary", "VAR_EXTERNAL": "external"}
MAX_NESTING = 64  # statements inside one another
MAX_EXPRESSION_NESTING = 40  # parentheses, signs, calls and indices inside one another
MAX_EXPRESSION_DEPTH = 200  # operators that depend on one another


class Node:
    """A part of the program with its place in the text."""

    def __init__(self, kind, span, **fields):
        self.kind, self.span, self.depth = kind, span, 1
        self.__dict__.update(fields)

    @property
    def where(self):
        return self.span[0], self.span[1]


class Parser:
    def __init__(self, source: str):
        self.source, self.tokens, self.i = source, tokenize(source), 0
        self.nesting = self.level = 0

    # words
    def peek(self, offset=0):
        return self.tokens[min(self.i + offset, len(self.tokens) - 1)]

    def at(self, text, offset=0):
        token = self.peek(offset)
        return token.text == text and token.kind in ("KEYWORD", "OP")

    def take(self):
        token = self.peek()
        self.i += 1
        return token

    def accept(self, text):
        return self.take() if self.at(text) else None

    def fail(self, message, token=None, code="SYNTAX"):
        token = token or self.peek()
        raise PlcError(code, message, token.line, token.column)

    def expect(self, text):
        if not self.at(text):
            token = self.peek()
            self.fail(f"Expected {text} but found {token.text or 'the end of the text'}")
        return self.take()

    def name(self):
        if self.peek().kind != "NAME":
            self.fail(f"Expected a name but found {self.peek().text or 'the end of the text'}")
        return self.take()

    def span(self, first, last=None):
        return [first.line, first.column, *(last or self.tokens[self.i - 1]).last]

    def words(self, first):
        """The program text from a word up to the last word taken, on one line."""
        return " ".join(self.source[first.start:self.tokens[self.i - 1].end].split())[:300]

    # declarations
    def file(self):
        """All type declarations and program units of a text."""
        types, units = [], []
        while self.peek().kind != "END":
            if self.at("TYPE"):
                types += self.types()
            elif self.peek().text in ("PROGRAM", "FUNCTION", "FUNCTION_BLOCK") and self.peek().kind == "KEYWORD":
                units.append(self.unit())
            else:
                self.fail(f"Expected TYPE, FUNCTION, FUNCTION_BLOCK or PROGRAM but found {self.peek().text}")
        return types, units

    def types(self):
        self.expect("TYPE")
        found = []
        while not self.accept("END_TYPE"):
            name = self.name()
            self.expect(":")
            row = Node("alias", None, name=name.text, key=name.value, initial=None)
            if self.accept("("):
                row.kind, row.values = "enumeration", [self.name()]
                while self.accept(","):
                    row.values.append(self.name())
                self.expect(")")
                row.initial = self.initial()
            elif self.accept("STRUCT"):
                row.kind, row.fields = "structure", []
                while not self.accept("END_STRUCT"):
                    row.fields += self.declaration()
                if not row.fields:
                    self.fail("A structure needs a field")
            else:
                row.type, row.initial = self.type(), self.initial()
            row.span = self.span(name)
            self.expect(";")
            found.append(row)
        return found

    def type(self):
        first = self.peek()
        if self.accept("ARRAY"):
            self.expect("[")
            bounds = [self.bounds()]
            while self.accept(","):
                bounds.append(self.bounds())
            self.expect("]")
            self.expect("OF")
            if self.at("ARRAY"):
                self.fail("An array of arrays needs a named type or several bounds, as in ARRAY[1..3, 1..4]", code="UNSUPPORTED_SYNTAX")
            element = self.type()
            return Node("array", self.span(first), bounds=bounds, of=element)
        name = self.name()
        if name.value == "STRING" and (self.at("[") or self.at("(")):
            close = {"[": "]", "(": ")"}[self.take().text]
            length = self.take()
            if length.kind != "INTEGER" or not 1 <= length.value <= 1024:
                self.fail("The length of a STRING is a number from 1 to 1024", length)
            self.expect(close)
            return Node("string", self.span(first), length=length.value)
        return Node("named", self.span(first), key=name.value, name=name.text)

    def bounds(self):
        low = self.bound()
        self.expect("..")
        first, high = self.peek(), self.bound()
        if low > high:
            self.fail("The low bound is above the high bound", first, "ARRAY_BOUNDS")
        return low, high

    def bound(self):
        sign, token = -1 if self.accept("-") else 1, self.take()
        if token.kind != "INTEGER" or token.value > 2**31 - 1:
            self.fail("A bound is a whole number in the range of DINT", token)
        return sign * token.value

    def initial(self):
        return self.constant() if self.accept(":=") else None

    def constant(self):
        """An initial value: a literal, [..] for an array or (field := value, ..) for a structure."""
        first = self.peek()
        self.enter(first)
        if self.accept("["):
            items = []
            while True:
                if self.peek().kind == "INTEGER" and self.at("(", 1):
                    count = self.take()
                    self.expect("(")
                    items.append((count, self.constant()))
                    self.expect(")")
                else:
                    items.append((None, self.constant()))
                if not self.accept(","):
                    break
            self.expect("]")
            node = Node("list", self.span(first), items=items)
        elif self.at("(") and self.peek(1).kind == "NAME" and self.at(":=", 2):
            self.take()
            fields = []
            while True:
                name = self.name()
                self.expect(":=")
                fields.append((name, self.constant()))
                if not self.accept(","):
                    break
            self.expect(")")
            node = Node("fields", self.span(first), fields=fields)
        else:
            node = self.expression()
        self.nesting -= 1
        return node

    def declaration(self):
        names = [self.name()]
        while self.accept(","):
            names.append(self.name())
        self.expect(":")
        kind, initial = self.type(), self.initial()
        self.expect(";")
        return [Node("variable", self.span(n, n), name=n.text, key=n.value, type=kind, initial=initial) for n in names]

    def unit(self):
        first = self.take()
        kind, name = first.text.lower(), self.name()
        result = None
        if kind == "function":
            self.expect(":")
            result = self.type()
        row = Node(kind, self.span(first), name=name.text, key=name.value, result=result, variables=[])
        while self.peek().kind == "KEYWORD" and self.peek().text in SECTIONS:
            row.variables += self.section()
        end = "END_" + first.text
        row.body = self.statements({end})
        self.expect(end)
        return row

    def section(self):
        section = SECTIONS[self.take().text]
        constant = retain = False
        while self.at("CONSTANT") or self.at("RETAIN"):
            if self.take().text == "CONSTANT":
                constant = True
            else:
                retain = True
        found = []
        while not self.accept("END_VAR"):
            for row in self.declaration():
                row.section, row.constant, row.retain = section, constant, retain
                found.append(row)
        return found

    def body(self):
        """Statements only, up to the end of the text: the body of a stored program unit."""
        found = self.statements(())
        if self.peek().kind != "END":
            self.fail(f"Unexpected {self.peek().text}")
        return found

    # statements
    def statements(self, stops, labels=False):
        """Statements up to a stop word. With `labels`, a CASE label also stops the list."""
        found = []
        while True:
            token = self.peek()
            if token.kind == "END":
                if stops:
                    self.fail("The text ended before " + " or ".join(sorted(stops)))
                return found
            if token.kind == "KEYWORD" and token.text in stops or labels and self.label_ahead():
                return found
            if self.accept(";"):
                continue
            found.append(self.statement())

    def statement(self):
        token = self.peek()
        if token.kind == "NAME":
            return self.assignment()
        handler = getattr(self, "st_" + token.text.lower(), None) if token.kind == "KEYWORD" else None
        if handler is None:
            self.fail(f"Unexpected {token.text}: expected a statement")
        self.level += 1
        if self.level > MAX_NESTING:
            self.fail(f"More than {MAX_NESTING} statements inside one another", code="NESTING_LIMIT")
        node = handler()
        self.level -= 1
        return node

    def label_ahead(self):
        """No statement starts with a number or a sign, and none has , : .. or # behind its first name."""
        token, after = self.peek(), self.peek(1)
        return token.kind == "INTEGER" or self.at("-") or token.kind == "NAME" and after.kind == "OP" and after.text in (",", ":", "..", "#")

    def assignment(self):
        first = self.peek()
        target = self.postfix()
        if self.accept(":="):
            start = self.peek()
            value = self.expression()
            node = Node("assign", self.span(first), target=target, value=value, text=self.words(start))
        elif target.kind == "call":
            node = Node("run", self.span(first), call=target, text=self.words(first))
        else:
            self.fail(f"Expected := but found {self.peek().text or 'the end of the text'}")
        self.expect(";")
        return node

    def st_if(self):
        first = self.take()
        branches = []
        while True:
            start = self.peek()
            condition = self.expression()
            text = self.words(start)
            self.expect("THEN")
            branches.append((condition, text, self.statements({"ELSIF", "ELSE", "END_IF"})))
            if not self.accept("ELSIF"):
                break
        otherwise = self.statements({"END_IF"}) if self.accept("ELSE") else None
        self.expect("END_IF")
        self.expect(";")
        return Node("if", self.span(first), branches=branches, otherwise=otherwise)

    def st_case(self):
        first = self.take()
        start = self.peek()
        selector = self.expression()
        text = self.words(start)
        self.expect("OF")
        branches = []
        while self.label_ahead():
            labels = [self.label()]
            while self.accept(","):
                labels.append(self.label())
            self.expect(":")
            branches.append((labels, self.statements({"ELSE", "END_CASE"}, labels=True)))
        if not branches:
            self.fail("A CASE needs a label")
        otherwise = self.statements({"END_CASE"}) if self.accept("ELSE") else None
        self.expect("END_CASE")
        self.expect(";")
        return Node("case", self.span(first), selector=selector, text=text, branches=branches, otherwise=otherwise)

    def label(self):
        first = self.peek()
        low = self.unary()
        high = self.unary() if self.accept("..") else None
        return Node("label", self.span(first), low=low, high=high)

    def st_for(self):
        first = self.take()
        name, start = self.name(), self.peek()
        self.expect(":=")
        low = self.expression()
        self.expect("TO")
        high = self.expression()
        step = self.expression() if self.accept("BY") else None
        text = f"{name.text} {self.words(start)}"
        self.expect("DO")
        body = self.statements({"END_FOR"})
        self.expect("END_FOR")
        self.expect(";")
        variable = Node("name", self.span(name, name), key=name.value, name=name.text)
        return Node("for", self.span(first), variable=variable, low=low, high=high, step=step, text=text, body=body)

    def st_while(self):
        first, start = self.take(), self.peek()
        condition = self.expression()
        text = self.words(start)
        self.expect("DO")
        body = self.statements({"END_WHILE"})
        self.expect("END_WHILE")
        self.expect(";")
        return Node("while", self.span(first), condition=condition, text=text, body=body)

    def st_repeat(self):
        first = self.take()
        body = self.statements({"UNTIL"})
        self.expect("UNTIL")
        start = self.peek()
        condition = self.expression()
        text = self.words(start)
        self.accept(";")  # both forms are in use before END_REPEAT
        self.expect("END_REPEAT")
        self.expect(";")
        return Node("repeat", self.span(first), condition=condition, text=text, body=body)

    def jump(self):
        first = self.take()
        self.expect(";")
        return Node(first.text.lower(), self.span(first, first))

    st_exit = st_continue = st_return = jump

    # expressions
    def enter(self, token):
        self.nesting += 1
        if self.nesting > MAX_EXPRESSION_NESTING:
            self.fail(f"More than {MAX_EXPRESSION_NESTING} parts inside one another", token, "NESTING_LIMIT")

    def deepen(self, node, token, *parts):
        node.depth = 1 + max(p.depth for p in parts)
        if node.depth > MAX_EXPRESSION_DEPTH:
            self.fail(f"More than {MAX_EXPRESSION_DEPTH - 1} operators depend on one another", token, "EXPRESSION_LIMIT")
        return node

    def expression(self, lowest=1):
        left = self.unary()
        while True:
            token = self.peek()
            level = LEVEL.get(token.text) if token.kind in ("KEYWORD", "OP") else None
            if level is None or level < lowest:
                return left
            self.take()
            right = self.expression(level + 1)  # equal levels associate to the left
            left = self.deepen(Node("binary", self.span(token, token), op=token.text, left=left, right=right), token, left, right)

    def unary(self):
        token = self.peek()
        if not (self.at("-") or self.at("+") or self.at("NOT")):
            return self.power()
        self.take()
        self.enter(token)
        value = self.unary()
        self.nesting -= 1
        return self.deepen(Node("unary", self.span(token, token), op=token.text, value=value), token, value)

    def power(self):
        left = self.postfix()
        while self.at("**"):
            token = self.take()
            right = self.postfix()
            left = self.deepen(Node("binary", self.span(token, token), op="**", left=left, right=right), token, left, right)
        return left

    def postfix(self):
        first, node = self.peek(), self.primary()
        while True:
            token = self.peek()
            if node.kind in ("name", "index", "field") and self.accept("["):
                self.enter(token)
                indices = [self.expression()]
                while self.accept(","):
                    indices.append(self.expression())
                self.nesting -= 1
                self.expect("]")
                node = self.deepen(Node("index", self.span(first), base=node, indices=indices), token, node, *indices)
            elif node.kind in ("name", "index", "field") and self.accept("."):
                name = self.peek()
                if name.kind == "INTEGER":
                    self.fail("Access to one bit of a word is not supported; use a bit operation", name, "UNSUPPORTED_SYNTAX")
                self.name()
                node = self.deepen(Node("field", self.span(first), base=node, key=name.value, name=name.text), token, node)
            elif node.kind in ("name", "index", "field") and self.accept("("):
                self.enter(token)
                arguments = self.arguments()
                self.nesting -= 1
                node = self.deepen(Node("call", self.span(first), target=node, arguments=arguments), token, node,
                                   *(a.value for a in arguments))
            else:
                return node

    def arguments(self):
        found = []
        if self.accept(")"):
            return found
        while True:
            token, name, way = self.peek(), None, ":="
            if token.kind == "NAME" and (self.at(":=", 1) or self.at("=>", 1)):
                name, way = self.take(), self.take().text
            value = self.expression()
            found.append(Node("argument", self.span(token), name=name, way=way, value=value))
            if self.accept(")"):
                return found
            self.expect(",")

    def primary(self):
        token = self.take()
        if token.kind == "NAME":
            if self.accept("#"):
                return self.typed(token)
            return Node("name", self.span(token), key=token.value, name=token.text)
        if token.kind in ("INTEGER", "REAL", "TIME", "TEXT"):
            return Node(token.kind.lower(), self.span(token), value=token.value)
        if token.kind == "KEYWORD" and token.text in ("TRUE", "FALSE"):
            return Node("bool", self.span(token), value=token.text == "TRUE")
        if token.kind == "OP" and token.text == "(":
            self.enter(token)
            node = self.expression()
            self.nesting -= 1
            self.expect(")")
            return node
        self.fail(f"Expected a value but found {token.text or 'the end of the text'}", token)

    def typed(self, prefix):
        """INT#5, WORD#16#FF, REAL#1.5, BOOL#TRUE or Mode#Auto."""
        sign = self.accept("-")
        token = self.take()
        if token.kind == "NAME" and not sign:
            return Node("member", self.span(prefix), type=prefix.value, type_name=prefix.text, key=token.value, name=token.text)
        if token.kind in ("INTEGER", "REAL") or token.text in ("TRUE", "FALSE") and token.kind == "KEYWORD" and not sign:
            value = token.text == "TRUE" if token.kind == "KEYWORD" else -token.value if sign else token.value
            return Node("typed", self.span(prefix), type=prefix.value, type_name=prefix.text, value=value)
        self.fail(f"Expected a value after {prefix.text}#", token)
