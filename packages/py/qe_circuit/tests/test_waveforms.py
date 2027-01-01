import json

import numpy as np
import pytest
from qe_circuit.waveforms import WaveformError, WaveformReader, WaveformWriter

SIGNALS = [{"label": "y", "source": "main/y", "unit": "V"}, {"label": "z", "source": "main/z", "unit": "1"}]


def test_two_million_points_keep_a_spike_of_one_row(tmp_path):
    n = 2_000_000
    with WaveformWriter(tmp_path / "w", SIGNALS, 65536) as w:
        for k in range(n):
            w.append(k * 1e-6, (100.0 if k == 1_234_567 else 0.0, k))
    r = WaveformReader(tmp_path / "w")
    assert (r.header["status"], r.header["rows"]) == ("complete", n)
    view = r.view("y", 500)
    assert len(view) <= 1000 and view[:, 1].max() == 100.0
    assert view[view[:, 1].argmax(), 0] == 1_234_567 * 1e-6
    part = r.read(0.5, 0.500010)
    assert part[0, 2] == 500_000 and len(part) == 11


def test_a_jump_keeps_both_values_and_time_never_runs_back(tmp_path):
    w = WaveformWriter(tmp_path / "w", SIGNALS, 4)
    for t, y in ((0, 0), (1, 0), (1, 5), (2, 5)):
        w.append(t, (y, 0))
    with pytest.raises(WaveformError, match="backwards"):
        w.append(1.5, (0, 0))
    with pytest.raises(WaveformError, match="finite"):
        w.append(3, (float("nan"), 0))
    w.close()
    assert WaveformReader(tmp_path / "w").read(1, 1)[:, 1].tolist() == [0, 5]


def test_a_partial_run_can_be_read_and_damage_is_found(tmp_path):
    w = WaveformWriter(tmp_path / "w", SIGNALS, 10)
    for k in range(25):
        w.append(k, (k, -k))
    live = WaveformReader(tmp_path / "w")
    assert (live.header["status"], live.header["rows"], len(live.read())) == ("running", 20, 20)
    w.close("partial")
    assert len(WaveformReader(tmp_path / "w").read()) == 25
    data = bytearray((tmp_path / "w.bin").read_bytes())
    data[300] ^= 1
    (tmp_path / "w.bin").write_bytes(data)
    with pytest.raises(WaveformError, match="Chunk 1 is damaged"):
        WaveformReader(tmp_path / "w").read()
    header = json.loads((tmp_path / "w.json").read_text())
    header["rows"] = 24
    (tmp_path / "w.json").write_text(json.dumps(header))
    with pytest.raises(WaveformError, match="agree"):
        WaveformReader(tmp_path / "w")
    with pytest.raises(FileExistsError):
        WaveformWriter(tmp_path / "w", SIGNALS)
    assert np.isfinite(live.header["rows"])


def whole(reader, label, points, start_s, stop_s):
    """The rule of a view, written down for a recording that fits into memory."""
    rows = reader.read(-np.inf if start_s is None else start_s, np.inf if stop_s is None else stop_s)[:, [0, reader.column(label)]]
    if len(rows) <= 2 * points:
        return rows
    edges = np.linspace(0, len(rows), points + 1).astype(int)
    return rows[[k for a, b in zip(edges[:-1], edges[1:], strict=True) for k in sorted({a + int(rows[a:b, 1].argmin()), a + int(rows[a:b, 1].argmax())})]]


def test_views_of_several_signals_follow_the_rule_wherever_chunks_end(tmp_path):
    rng = np.random.default_rng(4)
    for k in range(40):
        n, size = int(rng.integers(1, 400)), int(rng.integers(1, 90))
        t = np.sort(rng.integers(0, 120, n)) / 10                     # many equal times, as at jumps
        with_ties = rng.integers(-3, 4, (n, 3)).astype(float)
        writer = WaveformWriter(tmp_path / f"w{k}", [{"label": a, "unit": "1", "source": a} for a in "abc"], chunk_rows=size)
        for row in np.column_stack([t, with_ties]):
            writer.append(row[0], row[1:])
        writer.close("complete")
        reader = WaveformReader(tmp_path / f"w{k}")
        for start, stop in ((None, None), (3.0, 7.0), (None, 5.05), (4.95, None), (50.0, None), (None, -1.0), (6.01, 6.02)):
            for points in (2, 7, 60, 1000):
                views = reader.views(["c", "a", "c"], points, start, stop)
                assert all(np.array_equal(v, whole(reader, name, points, start, stop)) for v, name in zip(views, "cac", strict=True))
                # With a row outside on each side the line reaches the edges; its ends are always there, and so are both extremes.
                every = reader.read()
                near = np.flatnonzero((every[:, 0] >= (-np.inf if start is None else start)) & (every[:, 0] <= (np.inf if stop is None else stop)))
                first = near[0] if len(near) else int(np.searchsorted(every[:, 0], start if start is not None else -np.inf))
                last = near[-1] + 1 if len(near) else first
                wide = every[max(0, first - 1):last + 1]
                for v, name in zip(reader.views(["c", "a"], points, start, stop, beyond=True), "ca", strict=True):
                    rows = wide[:, [0, reader.column(name)]]
                    assert np.array_equal(v[[0, -1]], rows[[0, -1]]) and len(v) <= 2 * points + 2 and {tuple(r) for r in v} <= {tuple(r) for r in rows}
                    assert np.all(np.diff(v[:, 0]) >= 0) and v[:, 1].min() == rows[:, 1].min() and v[:, 1].max() == rows[:, 1].max()
                    assert len(rows) > 2 * points or np.array_equal(v, rows)


def test_a_view_of_many_signals_reads_each_chunk_once_and_holds_one_at_a_time(tmp_path, monkeypatch):
    """64 MB in 250 chunks: the views of 30 signals need a few of them in memory, not the whole recording."""
    import tracemalloc
    rows, labels = 250_000, [f"s{k}" for k in range(31)]
    writer = WaveformWriter(tmp_path / "w", [{"label": a, "unit": "1", "source": a} for a in labels], chunk_rows=1000)
    line = np.arange(31.0)
    for k in range(rows):
        writer.append(k * 1e-6, line)
    writer.close("complete")
    reader, seen = WaveformReader(tmp_path / "w"), []
    chunk = WaveformReader.chunk
    monkeypatch.setattr(WaveformReader, "chunk", lambda self, k: seen.append(k) or chunk(self, k))
    tracemalloc.start()
    views = reader.views(labels[:30], 50)
    most = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert seen == list(range(250)) and len(views) == 30 and most < 3e6
