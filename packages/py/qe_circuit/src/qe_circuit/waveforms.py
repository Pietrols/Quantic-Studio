"""Waveform file: rows of binary64 in chunks, a JSON header and a reduced view that never hides a spike.

A run writes `<name>.bin` and `<name>.json`. The header is replaced in one step after each chunk, so a reader sees every chunk
that is complete and nothing else. A run that stops early leaves a readable file with status `running` or `partial`.
Two rows with the same time are the values before and after a jump.
"""
from __future__ import annotations

import json
import os
import zlib
from pathlib import Path

import numpy as np
from qe_core.simulation import validate_waveform_header


class WaveformError(ValueError):
    pass


class WaveformWriter:
    def __init__(self, base, signals, chunk_rows=8192):
        self.header_path, self.data_path = Path(f"{base}.json"), Path(f"{base}.bin")
        self.header = {"schema_version": "1.0.0", "status": "running", "signals": [dict(s) for s in signals],
                       "chunk_rows": int(chunk_rows), "rows": 0, "chunks": []}
        faults = validate_waveform_header(self.header)
        if faults:
            raise WaveformError("; ".join(d.message for d in faults))
        self._buffer = np.empty((chunk_rows, len(signals) + 1), dtype="<f8")
        self._used, self._last = 0, -np.inf
        self._file = open(self.data_path, "xb")   # never replaces an earlier run
        self._publish()

    def _publish(self):
        pending = self.header_path.with_suffix(".json.pending")
        pending.write_text(json.dumps(self.header, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        os.replace(pending, self.header_path)

    def append(self, time_s, values):
        if self._file is None:
            raise WaveformError("The waveform file is closed")
        if not time_s >= self._last:
            raise WaveformError(f"Time runs backwards: {time_s} after {self._last}")
        row = self._buffer[self._used]
        row[0], row[1:] = time_s, values
        if not np.isfinite(row).all():
            raise WaveformError(f"A value at {time_s} s is not finite")
        self._last, self._used = time_s, self._used + 1
        if self._used == len(self._buffer):
            self._flush()

    def _flush(self):
        if not self._used:
            return
        rows = self._buffer[: self._used]
        data = rows.tobytes()
        self._file.write(data)
        self._file.flush()
        self.header["chunks"].append({"rows": self._used, "crc32": zlib.crc32(data), "start_s": float(rows[0, 0]),
                                      "stop_s": float(rows[-1, 0])})
        self.header["rows"] += self._used
        self._used = 0
        self._publish()

    def close(self, status="complete"):
        if self._file is None:
            return
        self._flush()
        self._file.close()
        self._file = None
        self.header["status"] = status
        self._publish()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        self.close("complete" if kind is None else "failed")


class WaveformReader:
    def __init__(self, base):
        self.data_path = Path(f"{base}.bin")
        try:
            self.header = json.loads(Path(f"{base}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise WaveformError(f"The header cannot be read: {getattr(exc, 'strerror', None) or 'it is no valid JSON'}") from exc
        faults = validate_waveform_header(self.header)
        if faults:
            raise WaveformError("; ".join(d.message for d in faults))
        chunks = self.header["chunks"]
        if sum(c["rows"] for c in chunks) != self.header["rows"] or any(c["rows"] > self.header["chunk_rows"] for c in chunks):
            raise WaveformError("The header does not agree with its chunks")
        self.labels = [s["label"] for s in self.header["signals"]]
        self._width = 8 * (len(self.labels) + 1)
        self._starts = np.cumsum([0] + [c["rows"] for c in chunks])

    def column(self, label):
        if self.labels.count(label) != 1:
            raise WaveformError(f"Signal {label!r} exists {self.labels.count(label)} times")
        return self.labels.index(label) + 1

    def chunk(self, index):
        info = self.header["chunks"][index]
        size = info["rows"] * self._width
        try:
            with open(self.data_path, "rb") as source:
                source.seek(int(self._starts[index]) * self._width)
                data = source.read(size)
        except OSError as exc:
            raise WaveformError(f"The values cannot be read: {exc.strerror or type(exc).__name__}") from exc
        if len(data) != size or zlib.crc32(data) != info["crc32"]:
            raise WaveformError(f"Chunk {index} is damaged")
        return np.frombuffer(data, dtype="<f8").reshape(info["rows"], -1)

    def check(self):
        """Reads every chunk once. Raises WaveformError when one is missing or damaged."""
        for index in range(len(self.header["chunks"])):
            self.chunk(index)

    def read(self, start_s=-np.inf, stop_s=np.inf, columns=None, beyond=False):
        """Rows with start_s <= t <= stop_s as an array: time first, then the signals, or only the `columns` with these numbers.

        `beyond` adds the last row before the range and the first one after it, so that a line can be drawn to its edges.
        """
        chunks = self.header["chunks"]
        inside = [i for i, c in enumerate(chunks) if c["stop_s"] >= start_s and c["start_s"] <= stop_s]
        if beyond:
            before, after = [i for i, c in enumerate(chunks) if c["start_s"] < start_s], [i for i, c in enumerate(chunks) if c["stop_s"] > stop_s]
            inside = sorted({*inside, *before[-1:], *after[:1]})
        parts = [self.chunk(i) if columns is None else self.chunk(i)[:, columns] for i in inside]
        if not parts:
            return np.empty((0, len(self.labels) + 1 if columns is None else len(columns)))
        rows = np.concatenate(parts)
        time = rows[:, 0]
        first, last = int(np.searchsorted(time, start_s, "left")), int(np.searchsorted(time, stop_s, "right"))
        return rows[max(0, first - 1):last + 1] if beyond else rows[first:last]

    def _span(self, start_s, stop_s):
        """Numbers of the first row in the range and of the first one behind it. Reads at most the two chunks at its ends."""
        chunks, first, last = self.header["chunks"], 0, self.header["rows"]
        if start_s is not None:
            k = next((i for i, c in enumerate(chunks) if c["stop_s"] >= start_s), None)
            first = last if k is None else int(self._starts[k] + np.searchsorted(self.chunk(k)[:, 0], start_s, "left"))
        if stop_s is not None:
            k = next((i for i in reversed(range(len(chunks))) if chunks[i]["start_s"] <= stop_s), None)
            last = first if k is None else int(self._starts[k] + np.searchsorted(self.chunk(k)[:, 0], stop_s, "right"))
        return first, max(first, last)

    def view(self, label, points, start_s=None, stop_s=None, beyond=False):
        return self.views([label], points, start_s, stop_s, beyond)[0]

    def views(self, labels, points, start_s=None, stop_s=None, beyond=False):
        """Of each signal at most 2 * points samples (t, y): the least and the greatest value of each group of rows, in time order.

        Both extremes of every group are kept, so a spike of one row stays visible at any zoom. A recording may be larger than the memory:
        it is read once for all signals, and only one chunk is held at a time. `beyond` keeps the first and the last row as
        well, one row outside the range on each side: the line then reaches the edges of a screen.
        """
        if points < 2:
            raise WaveformError("A view needs at least 2 points")
        columns = [self.column(name) for name in labels]
        first, last = self._span(start_s, stop_s)
        if beyond:
            first, last = max(0, first - 1), min(self.header["rows"], last + 1)
        n = last - first
        if n <= 2 * points:
            edges = np.arange(first, last + 1)
        elif beyond:                                     # the rows at both ends are groups of their own
            edges = np.concatenate([[first], np.linspace(first + 1, last - 1, points + 1).astype(int), [last]])
        else:
            edges = first + np.linspace(0, n, points + 1).astype(int)
        # [least, greatest] of each group and signal: number of the row, time and value
        shape = (2, len(edges) - 1, len(columns))
        number, time, value = np.full(shape, -1), np.empty(shape), np.empty(shape)
        each = np.arange(len(columns))
        for k in range(len(self.header["chunks"])):
            base = int(self._starts[k])
            a, b = max(first, base), min(last, int(self._starts[k + 1]))
            if a >= b:
                continue
            rows = self.chunk(k)
            data = rows[:, columns]
            for g in range(int(np.searchsorted(edges, a, "right")) - 1, int(np.searchsorted(edges, b, "left"))):
                low = max(int(edges[g]), a) - base
                block = data[low:min(int(edges[g + 1]), b) - base]
                for side, at in ((0, block.argmin(axis=0)), (1, block.argmax(axis=0))):
                    found = block[at, each]
                    new = (number[side, g] < 0) | (found < value[0, g] if side == 0 else found > value[1, g])          # the first of equal ones stays
                    number[side, g, new], time[side, g, new], value[side, g, new] = (base + low + at)[new], rows[low + at, 0][new], found[new]
        out = []
        for c in range(len(columns)):
            order = np.argsort(number[:, :, c], axis=0, kind="stable")
            t, y = (np.take_along_axis(what[:, :, c], order, axis=0).T.ravel() for what in (time, value))
            keep = np.ones(len(t), dtype=bool)
            keep[1::2] = number[0, :, c] != number[1, :, c]
            out.append(np.column_stack([t[keep], y[keep]]))
        return out
