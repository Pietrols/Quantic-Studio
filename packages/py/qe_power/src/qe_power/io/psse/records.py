"""Raw data text to records: free format, fields between commas or blanks, defaults for empty fields, sections ended by 0."""
import math
import re

from qe_power.io.build import ImportProblem, whole_number

ORDER = ("BUS", "LOAD", "FIXED SHUNT", "GENERATOR", "BRANCH", "TRANSFORMER", "AREA", "TWO-TERMINAL DC", "VOLTAGE SOURCE CONVERTER", "IMPEDANCE CORRECTION", "MULTI-TERMINAL DC",
         "MULTI-SECTION LINE", "ZONE", "INTER-AREA TRANSFER", "OWNER", "FACTS", "SWITCHED SHUNT", "GNE", "INDUCTION MACHINE")


class Record:
    def __init__(self, fields, line):
        self.fields, self.line = fields, line

    def text(self, k, default=""):
        value = self.fields[k].strip() if k < len(self.fields) else ""
        return value or default

    def number(self, k, default):
        value = self.text(k)
        if not value:
            return default
        try:
            number = float(re.sub("[dD]", "E", value))
        except ValueError as exc:
            raise ImportProblem(f"line {self.line}: field {k + 1} should be a number, not {value[:30]}") from exc
        if not math.isfinite(number):
            raise ImportProblem(f"line {self.line}: field {k + 1} should be a finite number, not {value[:30]}")
        return number

    def whole(self, k, default=None):
        value = self.number(k, default)
        if value is None:
            raise ImportProblem(f"line {self.line}: field {k + 1} is empty")
        return whole_number(value, f"line {self.line}: field {k + 1}")


TOKEN = re.compile(r"\s*(?:'([^']*)'|([^\s,'/]+))?\s*(,|/|(?=[^\s,/])|$)")
END = re.compile(r"\s*0\s*(?:/|$|[A-Za-z])")


def fields_of(line):
    """Fields of one line, between commas or blanks. Quoted text may hold both, and slashes; elsewhere a slash starts a comment."""
    fields, k = [], 0
    while True:
        match = TOKEN.match(line, k)
        if match is None or (match.end() == k and k < len(line)):
            raise ImportProblem("a quoted text does not end")
        quoted, plain, separator = match.groups()
        fields.append(quoted if quoted is not None else plain or "")
        k = match.end()
        if separator == "/" or (separator == "" and k >= len(line)):
            return [] if fields == [""] else fields


def sections(text):
    """(record of the first line, {section: records})."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) < 4:
        raise ImportProblem("the file is too short for raw data")
    found, place = {name: [] for name in ORDER}, 0
    head = Record(fields_of(lines[0]), 1)
    for number, line in enumerate(lines[3:], 4):
        if not line.strip():
            continue
        if END.match(line):
            place += 1
            if place == len(ORDER):
                break
            continue
        try:
            fields = fields_of(line)
        except ImportProblem as problem:
            raise ImportProblem(f"line {number}: {problem}") from problem
        if len(fields) == 1 and fields[0].upper() == "Q":
            break
        if fields:
            found[ORDER[place]].append(Record(fields, number))
    if not found["BUS"]:
        raise ImportProblem("there are no buses, so this is no raw data of a complete case")
    if place < ORDER.index("TRANSFORMER"):
        raise ImportProblem("the file ends before the transformer data")
    return head, found


__all__ = ["ORDER", "Record", "fields_of", "sections"]
