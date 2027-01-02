"""The commissioning trace: a run as a table, and a run against a table that was written before it (docs/specs/automation-studies.md)."""
from __future__ import annotations

import csv
import io
import json
import math

TIME, NOTE = "time_ms", "note"
SKIP = "-"  # from here on the signal is not checked
MOST_ROWS, MOST_TEXT = 100_000, 20_000_000


class TableError(ValueError):
    """Why a text is no expected sequence, with its line."""


def _text(value):
    return ("TRUE" if value else "FALSE") if isinstance(value, bool) else value if isinstance(value, str) else json.dumps(value)


def trace_table(trace) -> str:
    """CSV with one row for each time at which a signal changed and one column for each signal. A cell is empty where the run kept no more changes."""
    signals = trace["signals"]
    names = [s["name"] for s in signals]
    heads = [f"{s['name']} ({s['role']})" if names.count(s["name"]) > 1 else s["name"] for s in signals]
    moments = {}
    for number, signal in enumerate(signals):
        for time, value in signal["changes"]:
            moments.setdefault(time, {})[number] = _text(value)
    out = io.StringIO()
    lines = csv.writer(out, lineterminator="\n")
    lines.writerow([TIME, *heads])
    now = [""] * len(signals)
    for time in sorted(moments):
        for number, value in moments[time].items():
            now[number] = value
        lines.writerow([_number(time), *("" if s["kept_to_ms"] is not None and time > s["kept_to_ms"] else v for s, v in zip(signals, now))])
    return out.getvalue()


def _number(time):
    return int(time) if float(time).is_integer() else time


def read_expected(text):
    """(signal names, [(time, {name: cell})]) of an expected sequence. An empty cell stays as above, `-` is not checked, `#` starts a remark line."""
    if len(text) > MOST_TEXT:
        raise TableError("The table is too large")
    lines = _records(text.lstrip("\ufeff"))
    if not lines:
        raise TableError("The table is empty")
    sign = ";" if ";" in lines[0][1][0] and "," not in lines[0][1][0] else ","  # some spreadsheets write semicolons

    def cells(number, record):
        try:
            return [c.strip() for c in next(csv.reader(record, delimiter=sign, strict=True))]
        except (csv.Error, StopIteration) as error:
            raise TableError(f"Line {number} cannot be read: {error or 'unexpected end of data'}") from None
    head = cells(*lines[0])
    if head[0] != TIME or len(head) < 2:
        raise TableError(f"Line {lines[0][0]}: the first column is {TIME}, and the others are names of signals")
    twice = next((h for h in head if head.count(h) > 1), None)
    if twice is not None or "" in head:
        raise TableError(f"Line {lines[0][0]}: " + (f"column {twice} stands twice" if twice else "a column has no name"))
    if len(lines) > MOST_ROWS:
        raise TableError(f"At most {MOST_ROWS} rows")
    rows = []
    for number, line in lines[1:]:
        row = cells(number, line)
        if len(row) != len(head):
            raise TableError(f"Line {number} has {len(row)} cells, the first line has {len(head)}")
        try:
            time = float(row[0])
        except ValueError:
            time = math.nan
        if not math.isfinite(time) or time < 0:
            raise TableError(f"Line {number}: {row[0][:40] or 'an empty cell'} is no time in milliseconds")
        if rows and time <= rows[-1][0]:
            raise TableError(f"Line {number}: the times must rise")
        rows.append((time, {name: cell for name, cell in zip(head[1:], row[1:]) if name != NOTE and cell}))
    if not rows:
        raise TableError("The table has no row with a time")
    return [h for h in head[1:] if h != NOTE], rows


def _records(text):
    """(first line, physical lines) of each record. A quoted cell may hold a line break, as the trace writes a STRING with one; a record
    goes on while it has an odd number of quotes (CSV doubles a quote inside a cell). Empty and `#` lines count only between records."""
    found, record, first = [], [], 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        if not record and (not line.strip() or line.lstrip().startswith("#")):
            continue
        first = first if record else number
        record.append(line)
        if sum(part.count('"') for part in record) % 2 == 0:
            found.append((first, record))
            record = []
    if record:  # a quote that is never closed
        found.append((first, record))
    return found


def _same(cell, value):
    """Whether a cell says this value. Reals agree within the seven digits that REAL has."""
    if isinstance(value, bool):
        return cell.upper() == _text(value)
    if isinstance(value, (int, float)):
        try:
            return int(cell) == value if isinstance(value, int) else math.isclose(float(cell), value, rel_tol=1e-6)
        except (ValueError, OverflowError):
            return False
    return cell == _text(value)


def compare(trace, text, end_ms):
    """What is different between a run and an expected sequence: one sentence for the first difference of each signal. Empty: all agree.
    An expected value holds until the next one, so a change that the table does not have is a difference too."""
    names, rows = read_expected(text)
    signals = {}
    for signal in trace["signals"]:
        signals.setdefault(signal["name"], signal)
    found = [f"The run has no signal {name}" for name in names if name not in signals]
    if rows[-1][0] > end_ms:
        found.append(f"The table goes to {_number(rows[-1][0])} ms, the run ended at {_number(end_ms)} ms")
    for name in names:
        if name in signals and (fault := _first(signals[name], [(time, cells[name]) for time, cells in rows if name in cells], end_ms)):
            found.append(fault)
    return found


def _first(signal, expected, end_ms):
    changes, name = signal["changes"], signal["name"]
    if not expected:
        return f"{name}: the table gives no value"
    last = end_ms if signal["kept_to_ms"] is None else signal["kept_to_ms"]
    times = sorted({t for t, _ in changes} | {t for t, _ in expected})
    actual = cell = None
    k = j = 0
    for time in times:
        while k < len(changes) and changes[k][0] <= time:
            actual = changes[k][1]
            k += 1
        while j < len(expected) and expected[j][0] <= time:
            cell = expected[j][1]
            j += 1
        if cell is None or cell == SKIP:
            continue
        if time > last:
            return f"{name}: the run keeps its changes only until {_number(last)} ms" if signal["kept_to_ms"] is not None else None
        if not _same(cell, actual):
            return f"{name} at {_number(time)} ms: expected {cell}, found {_text(actual)}"
    # A value holds until the next one. Where it still holds after the last kept change, the rest of the run is not checked,
    # so the table cannot be said to agree: only "-" before that time leaves it out.
    if signal["kept_to_ms"] is not None and last < end_ms and (held := [c for t, c in expected if t <= last]) and held[-1] != SKIP:
        return f"{name}: the run keeps its changes only until {_number(last)} ms"
    return None
