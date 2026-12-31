"""DGS text to tables: one table per class, one dict per object, references resolved on request.

The format is the one described in DIgSILENT's DGS interface documentation (version 007, 2014): a line `$$Class;name(type);...`
opens a table, fields are separated by semicolons, text with a semicolon stands in double quotes, and lines with * are comments.
Versions 6 and 7 call the first column FID instead of ID. Some systems write a decimal comma.
"""
import csv
import math
import re

from qe_power.io.build import ImportProblem, whole_number

HEAD = re.compile(r"\s*([^()\s]+)\s*\(\s*([a-zA-Z]+)(?::\d+)?\s*\)\s*")


class Thing:
    """One object of the file. Missing and empty fields answer with the default."""

    def __init__(self, kind, values, line, world):
        self.kind, self.values, self.line, self.world = kind, values, line, world
        self.key = values.get("ID") or values.get("FID") or ""

    @property
    def name(self):
        return self.text("loc_name") or f"{self.kind}-{self.key}"

    def has(self, field):
        return self.values.get(field, "") != ""

    def text(self, field, default=""):
        return self.values.get(field, "").strip() or default

    def number(self, field, default=0.0):
        value = self.text(field)
        if not value:
            return default
        try:
            number = float(value.replace(",", ".") if "." not in value else value)
        except ValueError as exc:
            raise ImportProblem(f"line {self.line}: {field} of {self.name} should be a number, not {value[:30]}") from exc
        if not math.isfinite(number):
            raise ImportProblem(f"line {self.line}: {field} of {self.name} should be a finite number, not {value[:30]}")
        return number

    def whole(self, field, default=0):
        return whole_number(self.number(field, default), f"line {self.line}: {field} of {self.name}")

    def ref(self, field):
        """The object this field points at, by ID or, after ##, by foreign key. None when it is empty or not in the file."""
        value = self.text(field)
        return self.world.by_key.get(value) or self.world.by_foreign.get(value.removeprefix("##")) if value else None


class World:
    def __init__(self):
        self.tables, self.by_key, self.by_foreign = {}, {}, {}

    def __getitem__(self, kind):
        return self.tables.get(kind, [])


def read_tables(text):
    world, kind, names = World(), None, []
    for number, line in enumerate(text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("$$"):
            kind, *columns = line[2:].split(";")
            names = []
            for column in columns:
                if not column.strip():
                    continue
                match = HEAD.fullmatch(column)
                if match is None:
                    raise ImportProblem(f"line {number}: {column[:40]} is no column definition")
                names.append(match.group(1))
            kind = kind.strip()
            world.tables.setdefault(kind, [])
            continue
        if kind is None:
            raise ImportProblem(f"line {number}: data before the first table. This is no DGS text file")
        fields = [f.strip() for f in next(csv.reader([line], delimiter=";", skipinitialspace=True))]
        if len(fields) < len(names) or any(fields[len(names):]):
            raise ImportProblem(f"line {number}: {len(fields)} fields, but {kind} has {len(names)} columns")
        thing = Thing(kind, dict(zip(names, fields, strict=False)), number, world)
        if not thing.key:
            raise ImportProblem(f"line {number}: an object of {kind} has no ID")
        if thing.key in world.by_key:
            raise ImportProblem(f"line {number}: ID {thing.key} appears twice")
        world.tables[kind].append(thing)
        world.by_key[thing.key] = thing
        if thing.text("for_name"):
            world.by_foreign.setdefault(thing.text("for_name"), thing)
    if "General" not in world.tables:
        raise ImportProblem("there is no table General, so this is no DGS file")
    version = next((g.text("Val") for g in world["General"] if g.text("Descr") == "Version"), "")
    if version.split(".")[0] not in ("5", "6", "7"):
        raise ImportProblem(f"DGS version {version or 'unknown'} is not supported. Export version 5, 6 or 7 as ASCII text")
    return world
