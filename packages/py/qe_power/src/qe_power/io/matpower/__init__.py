"""MATPOWER case files (.m), versions 1 and 2, to network v1.

Columns: caseformat.m of MATPOWER (BSD licence). The file is read as text and never run. A case that calculates its matrices
in later statements is refused, because the numbers in the text are then not those of the case.
"""
import math
import re

from qe_power.io.build import Builder, ImportProblem, whole_number

NEEDED = {"bus": 13, "gen": 10, "branch": 11}
MATRIX = re.compile(r"^[ \t]*(?:mpc[ \t]*\.[ \t]*)?(\w+)\s*=\s*\[", re.MULTILINE)
SCALAR = re.compile(r"^[ \t]*(?:mpc[ \t]*\.[ \t]*)?baseMVA\s*=\s*([^;\s]+)\s*;?\s*$", re.MULTILINE)
CHANGED = re.compile(r"^[ \t]*(?:mpc[ \t]*\.[ \t]*)?(bus|gen|branch|baseMVA)\s*(?:\(|=(?!=)(?!\s*\[))", re.MULTILINE)
WORDS = {"inf": math.inf, "+inf": math.inf, "-inf": -math.inf}


def _without_comments(text):
    """Comments blanked out, so line numbers stay right. A percent sign inside quotes is text."""
    out = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        inside = False
        for k, c in enumerate(line):
            if c == "'":
                inside = not inside
            elif c == "%" and not inside:
                line = line[:k]
                break
        out.append(line)
    return "\n".join(out)


def _matrix(name, text, start, line):
    end = text.find("]", start)
    if end < 0:
        raise ImportProblem(f"line {line}: the matrix {name} has no closing bracket")
    rows = []
    for k, part in enumerate(re.sub(r"\.\.\.[^\n]*\n", lambda _: " ", text[start:end]).split("\n")):
        for piece in part.split(";"):
            values = piece.replace(",", " ").split()
            if not values:
                continue
            try:
                row = [WORDS[v.lower()] if v.lower() in WORDS else float(v) for v in values]
            except ValueError as exc:
                raise ImportProblem(f"line {line + k}: {name} holds something that is not a number: {piece.strip()[:60]}") from exc
            if any(math.isnan(v) for v in row):
                raise ImportProblem(f"line {line + k}: {name} holds NaN")
            rows.append(row)
    if len({len(r) for r in rows}) > 1:
        raise ImportProblem(f"line {line}: the rows of {name} have different lengths")
    if rows and len(rows[0]) < NEEDED.get(name, 1):
        raise ImportProblem(f"line {line}: {name} has {len(rows[0])} columns, at least {NEEDED[name]} are needed")
    return rows, end


def parse(text):
    """{'baseMVA': number, 'bus': rows, 'gen': rows, 'branch': rows, ...}"""
    clean, found, blank = _without_comments(text), {}, []
    for match in MATRIX.finditer(clean):
        name, line = match.group(1), clean.count("\n", 0, match.start(1)) + 1
        if name in ("bus", "gen", "branch", "gencost", "dcline"):
            if name in found:
                raise ImportProblem(f"line {line}: {name} is defined twice")
            found[name], end = _matrix(name, clean, match.end(), line)
            blank.append((match.start(1), end + 1))
    rest = list(clean)  # the matrices are taken out, their line breaks stay
    for a, b in blank:
        rest[a:b] = [c if c == "\n" else "" for c in rest[a:b]]
    rest = "".join(rest)
    scalar = SCALAR.search(rest)
    if scalar is None:
        raise ImportProblem("there is no baseMVA, so this is no MATPOWER case")
    try:
        found["baseMVA"] = float(scalar.group(1))
    except ValueError as exc:
        raise ImportProblem(f"baseMVA is not a number: {scalar.group(1)}") from exc
    changed = CHANGED.search(rest[:scalar.start()] + " " * (scalar.end() - scalar.start()) + rest[scalar.end():])
    if changed:
        line = rest.count("\n", 0, changed.start(1)) + 1
        raise ImportProblem(f"line {line}: the case calculates {changed.group(1)} by program. Load it in MATPOWER, save it with savecase, and import that file")
    missing = [n for n in ("bus", "gen", "branch") if not found.get(n)]
    if missing:
        raise ImportProblem(f"the case has no {' and no '.join(missing)} data")
    return found


def read_matpower(text, name, frequency_hz=50):
    case = parse(text)
    build = Builder(name, case["baseMVA"], frequency_hz)
    build.note("ASSUMED", f"MATPOWER cases have no frequency; {frequency_hz} Hz is used")
    kinds = {}
    for row in case["bus"]:
        number, kind = whole_number(row[0], "A bus number"), whole_number(row[1], "A bus type")
        kinds[number] = kind
        build.terminal(number, "", row[9], row[7], row[8], row[12], row[11], kind == 4)
        build.load(f"load-{number}", number, "constant_power", row[2], row[3])
        build.shunt(f"shunt-{number}", number, row[4], row[5])
    if 3 not in kinds.values():
        build.note("SIMPLIFIED", "The case has no reference bus. The load flow chooses the largest machine")
    pairs = {}
    for row in case["branch"]:
        i, j = (whole_number(v, "A bus number of a branch") for v in row[:2])
        pairs[i, j] = pairs.get((i, j), 0) + 1
        ratio, shift = row[8], row[9]
        transformer = bool(ratio or shift)
        build.branch(f"{'transformer' if transformer else 'line'}-{i}-{j}-{pairs[i, j]}", i, j, complex(row[2], row[3]), row[4], ratio or 1.0, shift, row[5], row[10] <= 0, transformer=transformer)
        if len(row) > 12 and ((row[11] > -360 and row[11] != 0) or (row[12] < 360 and row[12] != 0)):
            build.note("NOT_IMPORTED", "Limits of the angle across a branch", f"{i}-{j}")
    plants, count = {}, {}
    for row in case["gen"]:
        number = whole_number(row[0], "The bus number of a generator")
        count[number] = count.get(number, 0) + 1
        plants.setdefault(number, []).append({"name": f"generator-{number}-{count[number]}", "p": row[1], "q": row[2], "high": row[3], "low": row[4], "v": row[5], "sn": row[6], "off": row[7] <= 0, "p_high": row[8], "p_low": row[9]})
    for number, rows in plants.items():
        build.machines(number, {2: "voltage", 3: "slack"}.get(kinds.get(number), "pq"), rows)
    if case.get("gencost"):
        build.note("NOT_IMPORTED", f"Generator costs ({len(case['gencost'])} rows). Enter them in the optimal power flow command")
    if case.get("dcline"):
        build.note("NOT_IMPORTED", f"DC lines ({len(case['dcline'])}). Their power is missing at both ends")
    return build.finish()


__all__ = ["parse", "read_matpower"]
