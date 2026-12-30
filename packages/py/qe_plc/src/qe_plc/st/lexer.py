"""Words of quantic-st-1.0, each with its place in the text (docs/specs/structured-text-1.0.md)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import PlcError
from ..lexer import MAX_DIGITS, time_literal_ms

KEYWORDS = frozenset(
    """PROGRAM END_PROGRAM FUNCTION END_FUNCTION FUNCTION_BLOCK END_FUNCTION_BLOCK VAR VAR_INPUT VAR_OUTPUT VAR_IN_OUT
    VAR_TEMP VAR_EXTERNAL END_VAR CONSTANT RETAIN TYPE END_TYPE STRUCT END_STRUCT ARRAY OF IF THEN ELSIF ELSE END_IF CASE
    END_CASE FOR TO BY DO END_FOR WHILE END_WHILE REPEAT UNTIL END_REPEAT EXIT CONTINUE RETURN AND OR XOR NOT MOD TRUE
    FALSE""".split())
# Words of IEC languages that this language does not have. They are refused by name, never read as a variable.
UNSUPPORTED = frozenset(
    """POINTER REF_TO REF AT VAR_GLOBAL VAR_ACCESS VAR_CONFIG NON_RETAIN R_EDGE F_EDGE JMP GOTO ACTION END_ACTION STEP END_STEP
    INITIAL_STEP TRANSITION END_TRANSITION CLASS END_CLASS METHOD END_METHOD INTERFACE END_INTERFACE EXTENDS IMPLEMENTS
    NAMESPACE END_NAMESPACE CONFIGURATION END_CONFIGURATION RESOURCE END_RESOURCE TASK WSTRING CHAR WCHAR DATE LDATE TOD
    LTOD TIME_OF_DAY DT LDT DATE_AND_TIME LTIME __TRY __CATCH __NEW __DELETE""".split())


@dataclass(frozen=True)
class Token:
    kind: str  # NAME, KEYWORD, INTEGER, REAL, TIME, TEXT, OP, END
    text: str  # keywords in capitals, names as written
    value: object
    line: int
    column: int
    start: int  # offset of the first character
    end: int

    @property
    def last(self):
        """Line and column of the last character. Only a comment or white space spans lines."""
        return self.line, self.column + max(self.end - self.start, 1) - 1


_SPACE = re.compile(r"[ \t\r\n]+")
_TIME = re.compile(r"(?:T|TIME)#(-?)((?:\d+(?:\.\d+)?(?:ms|d|h|m|s)_?)+)(?![A-Za-z0-9_.])", re.I)
_BASED = re.compile(r"(2|8|16)#([0-9A-Fa-f]+(?:_[0-9A-Fa-f]+)*)(?![A-Za-z0-9_.#])")
_REAL = re.compile(r"\d+(?:_\d+)*\.\d+(?:_\d+)*(?:[eE][+-]?\d{1,4})?(?![A-Za-z0-9_#])")
_INTEGER = re.compile(r"\d+(?:_\d+)*(?![A-Za-z0-9_#])")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_OPERATOR = re.compile(r":=|=>|<=|>=|<>|\*\*|\.\.|[=<>+\-*/();:,.&\[\]#]")
_ESCAPES = {"$": "$", "'": "'", "L": "\n", "N": "\n", "P": "\f", "R": "\r", "T": "\t"}


def _text(source, i, where):
    """The value of a text literal that starts at the quote, and the offset behind it."""
    out, i = [], i + 1
    while i < len(source) and source[i] not in "\r\n":
        ch = source[i]
        if ch == "'":
            return "".join(out), i + 1
        if ch == "$":
            code = source[i + 1:i + 3]
            if code[:1].upper() in _ESCAPES and code:
                out.append(_ESCAPES[code[0].upper()])
                i += 2
            elif re.fullmatch(r"[0-9A-Fa-f]{2}", code):
                out.append(chr(int(code, 16)))
                i += 3
            else:
                raise PlcError("SYNTAX", "A $ in a text must be followed by $, ', L, N, P, R, T or two hexadecimal digits", *where)
            continue
        out.append(ch)
        i += 1
    raise PlcError("SYNTAX", "The text is not closed on its line", *where)


def _whole(digits, base, where):
    digits = digits.replace("_", "").lstrip("0") or "0"
    if len(digits) > (MAX_DIGITS if base == 10 else 64):
        raise PlcError("LITERAL_LENGTH", "The number has too many digits", *where)
    try:
        return int(digits, base)
    except ValueError:
        raise PlcError("SYNTAX", f"{digits} is not a number in base {base}", *where) from None


def tokenize(source: str) -> list[Token]:
    tokens, i, line, first = [], 0, 1, 0  # first: offset where the line starts

    def skip(end):
        nonlocal i, line, first
        lines = source.count("\n", i, end)
        if lines:
            line, first = line + lines, source.rindex("\n", i, end) + 1
        i = end

    def add(kind, end, value=None, shown=None):
        nonlocal i
        tokens.append(Token(kind, shown if shown is not None else source[i:end], value, line, i - first + 1, i, end))
        i = end

    while i < len(source):
        where = line, i - first + 1
        if match := _SPACE.match(source, i):
            skip(match.end())
        elif source.startswith("(*", i):
            end = source.find("*)", i + 2)
            if end < 0:
                raise PlcError("SYNTAX", "Comment opened with (* is never closed", *where)
            skip(end + 2)
        elif source.startswith("//", i):
            end = source.find("\n", i)
            skip(len(source) if end < 0 else end)
        elif source[i] == "'":
            value, end = _text(source, i, where)
            add("TEXT", end, value)
        elif match := _TIME.match(source, i):
            add("TIME", match.end(), time_literal_ms(match[2], match[1], *where))
        elif match := _BASED.match(source, i):
            add("INTEGER", match.end(), _whole(match[2], int(match[1]), where))
        elif match := _REAL.match(source, i):
            if len(match[0]) > 64:
                raise PlcError("LITERAL_LENGTH", "The number has too many digits", *where)
            add("REAL", match.end(), float(match[0].replace("_", "")))
        elif match := _INTEGER.match(source, i):
            add("INTEGER", match.end(), _whole(match[0], 10, where))
        elif match := _NAME.match(source, i):
            word = match[0].upper()
            if word in UNSUPPORTED:
                raise PlcError("UNSUPPORTED_SYNTAX", f"{word} is not part of quantic-st-1.0", *where)
            if len(word) > 64:
                raise PlcError("LITERAL_LENGTH", "A name has at most 64 characters", *where)
            add(*(("KEYWORD", match.end(), word, word) if word in KEYWORDS else ("NAME", match.end(), word)))
        elif match := _OPERATOR.match(source, i):
            add("OP", match.end())
        else:
            raise PlcError("SYNTAX", f"Unexpected {source[i]!r}", *where)
    tokens.append(Token("END", "", None, line, i - first + 1, i, i))
    return tokens
