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
