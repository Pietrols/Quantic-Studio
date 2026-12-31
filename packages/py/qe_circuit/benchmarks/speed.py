"""Repeatable speed measurement of the engines: python packages/py/qe_circuit/benchmarks/speed.py

Prints a table for docs/benchmarks/circuit/speed.md. It is not a test: a time depends on the machine.
"""
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from circuit_models import model, simulate  # noqa: E402


def chain(count):
    """`count` first-order lags in a ring with a step."""
    parts = [("u", "step", {}), ("e", "sum", {"signs": "+-"}), *((f"b{k:03}", "transfer_function", {}) for k in range(count))]
    lines = [("u", "e.in1"), ("e", "b000"), *((f"b{k:03}", f"b{k + 1:03}") for k in range(count - 1)), (f"b{count - 1:03}", "e.in2")]
    return parts, lines


def cases():
    parts, lines = chain(48)
    yield "50 blocks, 48 states, rk4, 10 000 steps", model(parts, lines, record="b047", method="rk4", step_s=0.001, stop_s=10)
    yield "50 blocks, 48 states, rk45", model(parts, lines, record="b047", stop_s=100)
    yield "relay loop, 10 000 events", model([("i", "integrator", {}), ("r", "relay", {"on_point": 0.5, "off_point": -0.5, "on_value": -1, "off_value": 1})],
                                             [("i", "r"), ("r", "i")], record="i", stop_s=10_000, max_step_s=10)
    yield "sampled PI loop, 10 000 samples", model(
        [("u", "step", {}), ("e", "sum", {"signs": "+-"}), ("h", "zero_order_hold", {"sample_time": "1/100"}), ("i", "discrete_integrator", {"sample_time": "1/100"}),
         ("k", "gain", {"gain": 2}), ("s", "sum", {}), ("p", "transfer_function", {})],
        [("u", "e.in1"), ("e", "h"), ("h", "i k"), ("i", "s.in1"), ("k", "s.in2"), ("s", "p"), ("p", "e.in2")], record="p", stop_s=100)


if __name__ == "__main__":
    print(f"Python {platform.python_version()}, {platform.machine()}\n\n| Case | Steps | Time in s | Time per step in us |\n| --- | --- | --- | --- |")
    for name, m in cases():
        start = time.perf_counter()
        _, run = simulate(m)
        spent = time.perf_counter() - start
        print(f"| {name} | {run.steps} | {spent:.2f} | {spent / run.steps * 1e6:.0f} |")
