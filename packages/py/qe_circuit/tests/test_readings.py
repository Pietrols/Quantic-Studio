"""Readings of a run against exact values and against calculations that share no code with them (WP-6.08)."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qe_circuit.measure import effective, value_at
from qe_circuit.project import NAME, readings, run_circuit, view
from qe_circuit.waveforms import WaveformReader, WaveformWriter

SERVO = json.loads((Path(__file__).resolve().parents[4] / "examples/circuit/servo-position-loop.json").read_text(encoding="utf-8"))


def stored(folder, t, *signals, chunk=16):
    with WaveformWriter(folder / NAME, [{"label": f"y{k}", "source": f"y{k}", "unit": "1"} for k in range(len(signals))], chunk_rows=chunk) as out:
        for row in zip(t, *signals, strict=True):
            out.append(row[0], row[1:])
    return folder


def test_the_servo_loop_reads_as_the_formulas_of_a_second_order_system(tmp_path):
    """J s^2 + (B + K Kh) s + K: the values follow from natural frequency and damping."""
    m = json.loads(json.dumps(SERVO))
    m["solver"] |= {"max_step_s": 0.01, "stop_s": 8}
    run_circuit(m, tmp_path)
    p = {x["name"]: x["value"] for x in m["parameters"]}
    wn = math.sqrt(p["K"] / p["J"])
    zeta = (p["B"] + p["K"] * p["Kh"]) / (2 * math.sqrt(p["K"] * p["J"]))
    wd = wn * math.sqrt(1 - zeta**2)
    # After 8 s the response is still 6e-5 away from its end. Told the end value, the readings do not depend on when the run stops.
    got = readings(tmp_path, ["position"], final=1.0)[0]["step"]
    assert got["overshoot_percent"] == pytest.approx(100 * math.exp(-math.pi * zeta / math.sqrt(1 - zeta**2)), rel=1e-5)
    assert got["peak_time_s"] == pytest.approx(math.pi / wd, rel=1e-4)
    # Rise and settling time: the exact response on a dense grid, read without the code under test.
    t = np.linspace(0, 8, 2_000_001)
    y = 1 - np.exp(-zeta * wn * t) * (np.cos(wd * t) + zeta / math.sqrt(1 - zeta**2) * np.sin(wd * t))
    assert got["rise_time_s"] == pytest.approx(t[np.argmax(y >= 0.9)] - t[np.argmax(y >= 0.1)], abs=2e-4)
    assert got["settling_time_s"] == pytest.approx(t[np.flatnonzero(np.abs(y - 1) > 0.02)[-1]], abs=5e-4)


def test_mean_and_effective_value_count_time_and_not_rows(tmp_path):
    """Rows are much closer together at the beginning; a mean over rows would be far off."""
    t = np.concatenate([np.linspace(0, 1, 2001), np.linspace(1, 10, 9002)[1:]])
    stored(tmp_path, t, 3 * np.sin(2 * np.pi * t) + 1, np.where(t < 4, 0.0, 0.0))
    a, b = readings(tmp_path, ["y0", "y1"])
    assert a["summary"]["mean"] == pytest.approx(1, abs=1e-6) and a["summary"]["effective"] == pytest.approx(math.sqrt(1 + 4.5), rel=1e-5)
    assert b["summary"] == {"minimum": 0.0, "maximum": 0.0, "mean": 0.0, "final": 0.0, "effective": 0.0}


def test_effective_value_of_straight_lines_is_exact():
    assert effective([0, 1], [0, 1]) == pytest.approx(1 / math.sqrt(3), rel=1e-15)
    assert effective([0, 1, 1, 2], [1, 1, -1, -1]) == pytest.approx(1, rel=1e-15)
    assert effective([0, 1], [1e200, 1e200]) == pytest.approx(1e200) and effective([2], [-5]) == 5


def test_a_cursor_on_a_jump_sees_both_sides(tmp_path):
    t, y = np.array([0, 1, 1, 2.0]), np.array([0, 2, 5, 7.0])
    assert [value_at(t, y, m) for m in (0, 0.5, 1, 1.5, 2, -1, 2.1)] == [(0, 0), (1, 1), (2, 5), (6, 6), (7, 7), None, None]
    assert readings(stored(tmp_path, t, y), ["y0"], moments=[1])[0]["at"] == [{"t": 1, "before": 2.0, "after": 5.0}]


def test_the_part_on_the_screen_is_read_on_its_own_and_an_empty_part_gives_no_numbers(tmp_path):
    t = np.arange(100) / 10
    stored(tmp_path, t, np.floor(t))
    part = readings(tmp_path, ["y0"], 2.0, 3.0)[0]
    assert part["rows"] == 11 and part["summary"]["minimum"] == 2 and part["summary"]["maximum"] == 3
    empty = readings(tmp_path, ["y0"], 2.01, 2.02)[0]
    assert empty["rows"] == 0 and empty["summary"] is None and empty["step"] is None


def test_a_signal_that_comes_back_has_no_step(tmp_path):
    t = np.linspace(0, 1, 101)
    pulse, step = readings(stored(tmp_path, t, np.sin(np.pi * t), t), ["y0", "y1"])
    assert pulse["step"] is None and pulse["summary"]["maximum"] == pytest.approx(1) and step["step"]["rise_time_s"] == pytest.approx(0.8)
    assert readings(tmp_path, ["y0"], final=0.5)[0]["step"]["overshoot_percent"] == pytest.approx(100, rel=1e-3)


def test_a_line_reaches_the_edges_of_the_screen_and_a_spike_is_seen_at_every_zoom(tmp_path):
    rng = np.random.default_rng(3)
    t = np.sort(rng.uniform(0, 1, 5000))
    y = rng.normal(0, 1e-3, 5000)
    y[2718] = 1.0
    reader = WaveformReader(stored(tmp_path, t, y, chunk=64) / NAME)
    for width in (1, 0.3, 0.01, 1e-4):
        for shift in rng.uniform(-0.9, 0.9, 5):
            a = t[2718] - width / 2 + shift * width / 2
            row = view(tmp_path, ["y0"], 50, a, a + width)[0]
            assert max(row["y"]) == 1.0 and len(row["t"]) <= 102
            assert row["t"][0] <= max(a, t[0]) and row["t"][-1] >= min(a + width, t[-1])
    # Between two rows there is nothing but the line that joins them.
    a, b = t[100], t[101]
    inside = reader.read(a + (b - a) / 3, b - (b - a) / 3, beyond=True)
    assert inside[:, 0].tolist() == [a, b] and len(reader.read(a + (b - a) / 3, b - (b - a) / 3)) == 0
    whole = reader.read()
    for _ in range(200):
        a, b = np.sort(rng.uniform(-0.1, 1.1, 2))
        k = np.flatnonzero((t >= a) & (t <= b))
        assert np.array_equal(reader.read(a, b), whole[k])
        first, last = np.searchsorted(t, a, "left"), np.searchsorted(t, b, "right")
        assert np.array_equal(reader.read(a, b, beyond=True), whole[max(0, first - 1):last + 1])
