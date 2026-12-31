"""Worked examples of owned books, run by the engines. The data stays in the private library (AGENTS.md rule 6)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tests" / "benchmarks"), str(ROOT / "packages" / "py" / "qe_circuit" / "tests")]
from circuit_models import model, simulate  # noqa: E402
from private_fixtures import load_private_fixture  # noqa: E402
from qe_circuit.measure import crossing_time, step_info  # noqa: E402


def example(name):
    return load_private_fixture("circuits-control.json")[name]


def agree(found, book):
    """Names of the readings that differ from the print by more than half of its last digit. No value is shown."""
    wrong = [name for name, half in book["half"].items() if abs(found[name] - book[name]) > half]
    assert not wrong, f"differ from the print: {wrong}"


def test_servo_with_speed_feedback():
    book = example("ogata-5-2")
    rows, _ = simulate(model(
        [("r", "step", {}), ("e", "sum", {"signs": "+--"}), ("k", "gain", {"gain": "K"}), ("p", "transfer_function", {"denominator": "[J B]"}), ("i", "integrator", {}),
         ("h", "gain", {"gain": "Kh"})], [("r", "e.in1"), ("e", "k"), ("k", "p"), ("p", "i h"), ("i", "e.in2"), ("h", "e.in3")],
        parameters={n: book[n] for n in ("J", "B", "K", "Kh")}, record="i", stop_s=10, max_step_s=0.01, relative_tolerance=1e-8))
    t, y = np.array(rows).T
    info = step_info(t, y, final=1)
    agree({"overshoot": info["overshoot_percent"] / 100, "peak_time": info["peak_time_s"], "rise_time_0_to_100": crossing_time(t, y, 1.0)}, book)
