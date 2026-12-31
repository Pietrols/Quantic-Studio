"""Repeatable speed measurement of the engines: python packages/py/qe_circuit/benchmarks/speed.py

Prints a table for docs/benchmarks/circuit/speed.md. It is not a test: a time depends on the machine.
"""
import json
import platform
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from circuit_models import circuit, mixed, model, simulate  # noqa: E402
from qe_circuit.circuit import converters, studies  # noqa: E402
from qe_circuit.digital.avr.chip import Chip, Outside  # noqa: E402
from qe_circuit.digital.avr.files import read  # noqa: E402
from qe_circuit.study import transient  # noqa: E402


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


def ladder(count, junctions=False):
    """`count` sections of resistor and capacitor, or a rectifying ladder that multiplies a voltage."""
    parts = [("V", "voltage_source", {"shape": "sine", "amplitude": 10, "frequency": 1000}), ("g", "ground", {})]
    ends = {k: [] for k in range(count + 1)}
    ends[0] += ["V.p"]
    base = ["V.n", "g.t"]
    for k in range(count):
        if junctions:
            parts += [(f"D{k}", "diode", {"junction_capacitance": 1e-11}), (f"C{k}", "capacitor", {"capacitance": 1e-7}), (f"R{k}", "resistor", {"resistance": 1e5})]
            ends[k].append(f"D{k}.p")
            ends[k + 1] += [f"D{k}.n", f"C{k}.p", f"R{k}.p"]
            base += [f"C{k}.n", f"R{k}.n"]
        else:
            parts += [(f"R{k}", "resistor", {"resistance": 100}), (f"C{k}", "capacitor", {"capacitance": 1e-8})]
            ends[k].append(f"R{k}.p")
            ends[k + 1] += [f"R{k}.n", f"C{k}.p"]
            base.append(f"C{k}.n")
    return parts, [" ".join(e) for e in ends.values()] + [" ".join(base)], f"C{count - 1}.v"


def circuits():
    yield "RC ladder, 51 nodes, 10 periods", circuit(*ladder(50), stop_s=1e-2)
    yield "RC ladder, 401 nodes, 10 periods, sparse", circuit(*ladder(400), stop_s=1e-2)
    yield "one rectifier, 10 periods", circuit(*ladder(1, True), stop_s=1e-2)
    yield "20 diodes, 20 capacitors, 10 periods", circuit(*ladder(20, True), stop_s=1e-2)


def converters_and_machines():
    def buck(averaged):
        m = mixed([("V", "voltage_source", {"dc": 24}), ("X", "subsystem", {"Ron": 1e-4}), ("d", "constant", {"value": 0.4}), ("R", "resistor", {"resistance": 5}), ("g", "ground", {})], [("d", "X.duty")],
                  ["V.p X.in", "V.n X.com R.n g.t", "X.out R.p"], "R.v", stop_s=1e-2)
        m["systems"][0]["elements"][1]["system"] = "buck"
        m["systems"].append(converters.system("buck", averaged, "buck"))
        return m
    yield "buck converter, 500 switching periods", buck(False)
    yield "the same, averaged", buck(True)
    yield "induction machine, 40 periods of the mains", mixed(
        [*[(f"V{k}", "voltage_source", {"shape": "sine", "amplitude": 325, "frequency": 50, "phase": 1.5708 - n * 2.0944}) for n, k in enumerate("abc")],
         ("M", "induction_machine", {"stator_resistance": 0.4, "rotor_resistance": 0.35, "stator_leakage": 2e-3, "rotor_leakage": 2e-3, "magnetising": 60e-3}), ("J", "inertia", {"inertia": 0.1}), ("g", "ground", {})],
        [], ["Va.p M.a", "Vb.p M.b", "Vc.p M.c", "Va.n Vb.n Vc.n g.t"], "J.shaft", shafts=["M.shaft J.shaft"], stop_s=0.8)


def logic_and_firmware():
    """(name, amount of work, unit, function)"""
    here = Path(__file__).resolve()
    programs = json.loads((here.parents[1] / "tests/data/firmware/programs.json").read_text(encoding="utf-8"))
    counters = [("clk", "logic_clock", {"frequency": 1e7}), *((f"c{k}", "counter", {"bits": 8}) for k in range(20))]
    clocked = model(counters, nodes=[("digital", "clk.out " + " ".join(f"c{k}.clk" for k in range(20)))], stop_s=1e-4)

    def chip(name, cycles):
        def work():
            c = Chip(16e6, Outside())
            for at, byte in read("\n".join(programs[name]))[0].items():
                c.load([byte], at)
            c.advance(cycles)
        return work

    def study(m):
        def work():
            with tempfile.TemporaryDirectory() as folder:
                r = transient(m, Path(folder) / "run")
            assert r["status"] == "complete", r["diagnostics"]
        return work
    pin = model([("u", "atmega328p", {"program": programs["blink"]})], nodes=[("digital", "u.pb5")], stop_s=0.1)
    pin["record"] = [{"element": "u", "port": "pb5"}]
    clocked["record"] = [{"element": "clk", "port": "out"}]
    yield "20 counters of 8 bits, 1000 clock periods", 1000, "clock periods", study(clocked)
    yield "ATmega328P alone, waiting loops, 1 s", 16e6, "clock cycles", chip("blink", 16_000_000)
    yield "ATmega328P alone, arithmetic, 1 s", 16e6, "clock cycles", chip("arithmetic", 16_000_000)
    yield "the same chip with one pin observed, 0.1 s", 1.6e6, "clock cycles", study(pin)
    yield "voltage regulator in firmware with its circuit, 25 ms", 4e5, "clock cycles", study(json.loads((here.parents[4] / "examples/circuit/firmware-voltage-regulator.json").read_text(encoding="utf-8")))


def time_circuit(m, start="rest"):
    b = studies.Bench(m, mixed=True)
    t = studies.runner(b, b.ir["solver"], lambda *_: None, None, start)
    t.run()
    return t


if __name__ == "__main__":
    print(f"Python {platform.python_version()}, {platform.machine()}\n\n| Case | Steps | Time in s | Time per step in us |\n| --- | --- | --- | --- |")
    for name, m in cases():
        start = time.perf_counter()
        _, run = simulate(m)
        spent = time.perf_counter() - start
        print(f"| {name} | {run.steps} | {spent:.2f} | {spent / run.steps * 1e6:.0f} |")
    for name, m in circuits():
        start = time.perf_counter()
        run = time_circuit(m)
        spent = time.perf_counter() - start
        print(f"| {name} | {run.steps} | {spent:.2f} | {spent / run.steps * 1e6:.0f} |")
    for name, m in converters_and_machines():
        start = time.perf_counter()
        run = time_circuit(m, "given")
        spent = time.perf_counter() - start
        print(f"| {name} | {run.steps} | {spent:.2f} | {spent / run.steps * 1e6:.0f} |")
    print("\n| Case | Time in s | Speed |\n| --- | --- | --- |")
    for name, amount, unit, work in logic_and_firmware():
        start = time.perf_counter()
        work()
        spent = time.perf_counter() - start
        print(f"| {name} | {spent:.2f} | {amount / spent:,.0f} {unit} per second |")
