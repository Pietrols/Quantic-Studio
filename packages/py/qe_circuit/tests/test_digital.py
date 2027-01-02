"""Event-driven logic (WP-6.35) and its library (WP-6.36)."""
import itertools
import json
import random

import pytest
from circuit_models import damaged, model
from qe_circuit.base import REGISTRY
from qe_circuit.digital import study
from qe_circuit.digital.library import SEGMENTS
from qe_circuit.digital.simulator import PS, Logic, Simulator
from qe_circuit.digital.values import LEVELS, number, resolve
from qe_circuit.errors import CircuitError
from qe_circuit.study import transient
from qe_circuit.waveforms import WaveformReader
from qe_core.simulation import validate_result

NS = 1e-9


def make(kind, name, **fields):
    cls = REGISTRY[kind]
    return cls(name, {k: s.default for k, s in cls.P.items()} | fields)


def net(parts, *nodes, start=True):
    """parts: (name, kind, fields); nodes: 'a.out b.in1'. Returns (simulator, trace)."""
    trace = []
    named = {f"n{k}": [tuple(e.split(".")) for e in ends.split()] for k, ends in enumerate(nodes)}
    sim = Simulator([make(kind, name, **f) for name, kind, f in parts], named, lambda t, n: trace.append((t, n.name, n.value)))
    if start:
        sim.start()
    return sim, trace


def course(trace, node):
    return [(t, v) for t, n, v in trace if n == node]


# ---- levels --------------------------------------------------------------------------------------------------------------------------------


def test_levels_of_a_shared_node():
    """The table of IEEE 1164: commutative, associative, and these values."""
    for a, b, c in itertools.product(LEVELS, repeat=3):
        assert resolve([a, b]) == resolve([b, a]) and resolve([resolve([a, b]), c]) == resolve([a, resolve([b, c])]) == resolve([a, b, c])
    assert [resolve(p) for p in ("01", "0H", "LH", "LZ", "ZZ", "WH", "X0", "U1", "")] == ["X", "0", "W", "L", "Z", "W", "X", "U", "Z"]


# ---- time -----------------------------------------------------------------------------------------------------------------------------------


def test_ring_of_three_inverters_has_the_period_of_six_delays():
    parts = [("a", "nand_gate", {"rise": 3 * NS, "fall": 2 * NS}), ("b", "not_gate", {"rise": 3 * NS, "fall": 2 * NS}), ("c", "not_gate", {"rise": 3 * NS, "fall": 2 * NS}), ("go", "logic_pattern", {"times": [0, 20 * NS], "levels": "01"})]
    sim, trace = net(parts, "go.out a.in1", "a.out b.in1", "b.out c.in1", "c.out a.in2")
    sim.run(200_000)
    ups = [t for t, v in course(trace, "n3") if v == "1" and t > 40_000]
    assert {b - a for a, b in itertools.pairwise(ups)} == {15_000}


def test_a_pulse_shorter_than_the_delay_does_not_get_through():
    parts = [("p", "logic_pattern", {"times": [0, 10 * NS, 13 * NS, 30 * NS, 36 * NS], "levels": "01010"}), ("g", "buffer", {"rise": 5 * NS, "fall": 5 * NS})]
    sim, trace = net(parts, "p.out g.in1", "g.out")
    sim.run(100_000)
    assert course(trace, "n1")[-2:] == [(35_000, "1"), (41_000, "0")] and [v for _, v in course(trace, "n1")].count("1") == 1 and sim.swallowed == 1


def test_hazard_of_two_paths():
    """y = (a and s) or (b and not s) with a = b = 1: y drops for one inverter delay when s falls, as on paper."""
    d = {"rise": 2 * NS, "fall": 2 * NS}
    parts = [("s", "logic_pattern", {"times": [0, 50 * NS], "levels": "10"}), ("one", "logic_constant", {}), ("n", "not_gate", d), ("x", "and_gate", d), ("y", "and_gate", d), ("o", "or_gate", d)]
    sim, trace = net(parts, "s.out n.in1 x.in1", "one.out x.in2 y.in2", "n.out y.in1", "x.out o.in1", "y.out o.in2", "o.out")
    sim.run(100_000)
    assert [e for e in course(trace, "n5") if e[0] > 50_000] == [(54_000, "0"), (56_000, "1")]


def test_two_outputs_against_each_other_are_reported():
    parts = [("a", "logic_constant", {"level": "1"}), ("b", "tri_state_buffer", {}), ("zero", "logic_constant", {"level": "0"}), ("on", "logic_pattern", {"times": [0, 5 * NS, 9 * NS], "levels": "010"})]
    sim, trace = net(parts, "a.out b.out", "zero.out b.in", "on.out b.enable")
    sim.run(20_000)
    assert course(trace, "n0")[-3:] == [(0, "1"), (5_000, "X"), (9_000, "1")]
    assert [(r["code"], r["t_ps"]) for r in sim.reports] == [("BUS_CONFLICT", 5_000)] and "a.out drive n0 high while b.out" in sim.reports[0]["message"]


def test_open_drain_bus_with_a_pull_up():
    parts = [("up", "pull_up", {}), ("a", "logic_pattern", {"times": [0, 1 * NS, 2 * NS, 3 * NS], "levels": "1011"}), ("x", "buffer", {"output": "open_drain"}), ("b", "logic_pattern", {"times": [0, 2 * NS, 3 * NS], "levels": "101"}), ("y", "buffer", {"output": "open_drain"})]
    parts[1][2].update(times=[0, 1 * NS, 2 * NS], levels="101")
    sim, trace = net(parts, "a.out x.in1", "b.out y.in1", "up.out x.out y.out")
    sim.run(10_000)
    assert course(trace, "n2")[-3:] == [(0, "H"), (1_000, "0"), (3_000, "H")] and not sim.reports


def test_a_loop_without_any_delay_is_named():
    sim, _ = net([("a", "nand_gate", {}), ("b", "buffer", {}), ("go", "logic_pattern", {"times": [0, 1 * NS], "levels": "01"})], "go.out a.in1", "a.out b.in1", "b.out a.in2")
    with pytest.raises(CircuitError, match="a, b") as found:
        sim.run(10_000)
    assert found.value.code == "ENDLESS_LOOP" and sim.now == 1_000


def test_latch_of_two_gates_keeps_its_state():
    parts = [("s", "logic_pattern", {"times": [0, 2 * NS, 9 * NS], "levels": "101"}), ("r", "logic_pattern", {"times": [0, 5 * NS, 6 * NS], "levels": "101"}), ("a", "nand_gate", {}), ("b", "nand_gate", {})]
    parts[0][2].update(times=[0, 2 * NS, 3 * NS], levels="101")
    sim, trace = net(parts, "s.out a.in1", "r.out b.in1", "a.out b.in2", "b.out a.in2")
    assert sim.nodes["n2"].value == "X"               # nobody set it yet
    sim.run(4_000)
    assert (sim.nodes["n2"].value, sim.nodes["n3"].value) == ("1", "0")
    sim.run(10_000)
    assert (sim.nodes["n2"].value, sim.nodes["n3"].value) == ("0", "1")


def test_the_order_of_the_drawing_does_not_matter():
    """The same circuit in twenty shuffled orders gives the same events in the same order."""
    parts = [("ck", "logic_clock", {"frequency": 1e8}), *[(f"f{k}", "t_flip_flop", {"initial": "0", "edge": "falling"}) for k in range(5)], ("g", "xor_gate", {"inputs": 5}), ("h", "d_flip_flop", {"initial": "0"})]
    nodes = ["ck.out f0.clk h.clk", *[f"f{k}.q f{k + 1}.clk g.in{k + 1}" for k in range(4)], "f4.q g.in5", "g.out h.d", "h.q"]
    seen = set()
    for seed in range(20):
        mixed = parts[:]
        random.Random(seed).shuffle(mixed)
        sim, trace = net(mixed, *nodes)
        sim.run(2_000_000)
        seen.add(json.dumps(trace))
    assert len(seen) == 1
    assert number([sim.nodes[f"n{k + 1}"].value for k in range(5)]) == 200 % 32


# ---- library -----------------------------------------------------------------------------------------------------------------------------------


def drive(kind, inputs, /, **fields):
    """The outputs of one part for given levels of its inputs."""
    part = make(kind, "u", **fields)
    given = [(f"i_{k}", "logic_constant", {"level": v}) for k, v in inputs.items()]
    sim, _ = net([("u", kind, fields), *given], *[f"i_{k}.out u.{k}" for k in inputs], *[f"u.{o}" for o in part.drives])
    return {o: sim.nodes[f"n{len(inputs) + k}"].value for k, o in enumerate(part.drives)}


GATES = {"and_gate": all, "nand_gate": lambda v: not all(v), "or_gate": any, "nor_gate": lambda v: not any(v), "xor_gate": lambda v: sum(v) % 2 == 1, "xnor_gate": lambda v: sum(v) % 2 == 0}


@pytest.mark.parametrize("kind", GATES)
def test_truth_tables(kind):
    for v in itertools.product((0, 1), repeat=3):
        assert drive(kind, {f"in{k + 1}": str(x) for k, x in enumerate(v)}, inputs=3)["out"] == str(int(GATES[kind](v)))


def test_adder_and_comparator_for_all_numbers():
    for a, b in itertools.product(range(8), repeat=2):
        wires = {f"a{k}": str(a >> k & 1) for k in range(3)} | {f"b{k}": str(b >> k & 1) for k in range(3)}
        out = drive("adder", {**wires, "carry_in": "1"}, bits=3)
        assert number([out["s0"], out["s1"], out["s2"], out["carry_out"]]) == a + b + 1
        assert drive("comparator_logic", wires, bits=3) == {"less": str(int(a < b)), "equal": str(int(a == b)), "greater": str(int(a > b))}


COMBINED = [("and_gate", {"inputs": 3}), ("nor_gate", {"inputs": 3}), ("xor_gate", {"inputs": 3}), ("adder", {"bits": 2}), ("comparator_logic", {"bits": 2}), ("decoder", {"bits": 2}), ("multiplexer", {"bits": 2}),
            ("segment_decoder", {}), ("tri_state_buffer", {}), ("rom", {"address_bits": 2, "bits": 2, "content": [1, 2, 3]})]


@pytest.mark.parametrize("kind, fields", COMBINED)
def test_an_unknown_input_never_gives_a_wrong_output(kind, fields):
    """With an X at an input an output may be X, or a level that is right for both values of the input. Never anything else."""
    names = make(kind, "u", **fields).reads
    pick = random.Random(5)
    for _ in range(60):
        v = {n: pick.choice("01X") for n in names}
        out = drive(kind, v, **fields)
        for sharp in itertools.islice(itertools.product("01", repeat=sum(x == "X" for x in v.values())), 16):
            fill = iter(sharp)
            exact = drive(kind, {n: next(fill) if x == "X" else x for n, x in v.items()}, **fields)
            assert all(out[o] in ("X", exact[o]) for o in out), (v, out, exact)


def clocked(kind, data, until=100, period=10, **fields):
    """A part with a clock of 10 ns whose rising edges are at 5, 15, ... ns; data = {port: (times in ns, levels)}."""
    part = make(kind, "u", **fields)
    parts = [("u", kind, fields), ("ck", "logic_clock", {"frequency": 1e9 / period, "delay": 5 * NS})]
    parts += [(f"i_{k}", "logic_pattern", {"times": [t * NS for t in times], "levels": levels}) for k, (times, levels) in data.items()]
    nodes = ["ck.out u.clk", *[f"i_{k}.out u.{k}" for k in data], *[f"u.{o}" for o in part.drives]]
    sim, _ = net(parts, *nodes)
    rows = []
    for edge in range((until - 5) // period):
        sim.run((5 + edge * period) * 1000 + 1)
        rows.append({o: sim.nodes[f"n{1 + len(data) + k}"].value for k, o in enumerate(part.drives)})
    return sim, rows


def words(rows, n, name="q"):
    return [number([r[f"{name}{k}"] for k in range(n)]) for r in rows]


def test_flip_flops():
    _, rows = clocked("d_flip_flop", {"d": ([0, 12, 22], "101"), "reset": ([0, 57], "01")})
    assert "".join(r["q"] for r in rows) == "101111000"
    _, rows = clocked("jk_flip_flop", {"j": ([0, 10, 30], "101"), "k": ([0, 10], "01")})
    assert "".join(r["q"] for r in rows) == "100101010"
    _, rows = clocked("t_flip_flop", {}, initial="0")
    assert "".join(r["q"] for r in rows) == "101010101" and all(r["q"] != r["nq"] for r in rows)


def test_counter_up_down_load_and_carry():
    _, rows = clocked("counter", {"up": ([0, 50], "10")}, bits=3, initial=0, modulus=6)
    assert words(rows, 3) == [1, 2, 3, 4, 5, 4, 3, 2, 1] and [r["carry"] for r in rows] == list("000010000")
    data = {"load": ([0, 20, 30], "010"), **{f"d{k}": ([0], v) for k, v in enumerate("101")}}
    _, rows = clocked("counter", data, bits=3)
    assert words(rows, 3) == [None, None, 5, 6, 7, 0, 1, 2, 3]       # not known until something is loaded
    _, rows = clocked("counter", {"enable": ([0, 30], "10"), "reset": ([0, 70, 71], "010")}, bits=2, initial=2)
    assert words(rows, 2) == [3, 0, 1, 1, 1, 1, 1, 0, 0]


def test_an_unknown_reset_keeps_a_zero_word_only_while_the_clock_would_keep_it():
    """State 0 and reset X: a reset would hold 0, a free clock would count or load. Where the two differ the word is not known; where they agree it stays 0."""
    _, rows = clocked("counter", {"reset": ([0], "X")}, until=30, bits=1, initial=0)
    assert words(rows, 1) == [None, None]
    _, rows = clocked("register", {"reset": ([0], "X"), "d0": ([0], "1")}, until=30, bits=1, initial=0)
    assert words(rows, 1) == [None, None]
    _, rows = clocked("register", {"reset": ([0], "X"), "d0": ([0], "0")}, until=30, bits=1, initial=0)
    assert words(rows, 1) == [0, 0]                    # loading 0 gives 0 either way


def test_shift_register_and_register():
    _, rows = clocked("shift_register", {"serial": ([0, 10, 20], "101")}, bits=4)
    assert ["".join(r[f"q{k}"] for k in range(4)) for r in rows[:5]] == ["1XXX", "01XX", "101X", "1101", "1110"]
    _, rows = clocked("register", {"enable": ([0, 20], "10"), "d0": ([0, 10, 20], "101"), "d1": ([0], "1")}, bits=2)
    assert words(rows, 2) == [3, 2, 2, 2, 2, 2, 2, 2, 2]


def test_setup_hold_and_pulse_width_are_reported():
    """Edges at 5, 15, 25 ns. The data moves 1 ns before the second and 1 ns after the third edge."""
    sim, rows = clocked("d_flip_flop", {"d": ([0, 14, 26], "010")}, until=60, setup=2 * NS, hold=1.5 * NS)
    assert [(r["code"], r["t_ps"]) for r in sim.reports] == [("SETUP_TIME", 15_000), ("HOLD_TIME", 26_000)]
    assert "".join(r["q"] for r in rows) == "0X100"
    sim, _ = clocked("d_flip_flop", {"d": ([0], "0")}, until=30, pulse=6 * NS)
    assert sim.reports[0]["code"] == "PULSE_WIDTH" and "5000 ps, 6000 ps are needed" in sim.reports[0]["message"]
    sim, _ = clocked("d_flip_flop", {"d": ([0, 13, 27], "010")}, until=60, setup=2 * NS, hold=2 * NS)
    assert not sim.reports                             # exactly at both limits


def test_memory():
    d = {"d0": ([0, 40], "1Z"), "d1": ([0, 40], "0Z"), "write": ([0, 2, 8, 12, 18], "01010"), "a0": ([0, 10, 50], "010")}
    part = [("u", "ram", {"address_bits": 1, "bits": 2}), *[(f"i_{k}", "logic_pattern", {"times": [t * NS for t in ts], "levels": v}) for k, (ts, v) in d.items()]]
    sim, _ = net(part, *[f"i_{k}.out u.{k}" for k in d])
    sim.run(45_000)
    assert sim.nodes["n0"].value + sim.nodes["n1"].value == "10"
    assert next(p for p in sim.parts if p.path == "u").cells == [1, 1]
    out = drive("rom", {"a0": "1", "a1": "0"}, address_bits=2, bits=3, content=[7, 5])
    assert out == {"d0": "1", "d1": "0", "d2": "1"}


def test_number_on_a_display():
    for n in range(16):
        segments = drive("segment_decoder", {f"a{k}": str(n >> k & 1) for k in range(4)})
        assert "".join(s for s in "abcdefg" if segments[s] == "1") == SEGMENTS[n]
    parts = [("ck", "logic_clock", {"frequency": 1e9}), ("n", "counter", {"bits": 4, "initial": 0, "modulus": 10}), ("s", "segment_decoder", {}), ("show", "seven_segments", {})]
    sim, _ = net(parts, "ck.out n.clk", *[f"n.q{k} s.a{k}" for k in range(4)], *[f"s.{x} show.{x}" for x in "abcdefg"])
    sim.run(12_000)
    assert "".join(w for _, w in next(p for p in sim.parts if p.path == "show").history) == "0123456789012"


# ---- the public study ------------------------------------------------------------------------------------------------------------------------------


def counter_model():
    m = model([("ck", "logic_clock", {"frequency": 1e6}), ("n", "counter", {"bits": 2, "initial": 0, "rise": 10 * NS, "fall": 12 * NS}), ("g", "and_gate", {}), ("p", "logic_probe", {})],
              nodes=[("digital", "ck.out n.clk"), ("digital", "n.q0 g.in1"), ("digital", "n.q1 g.in2"), ("digital", "g.out p.in")], stop_s=1e-5)
    m["record"] = [{"element": "n", "port": "q0", "label": "q0"}, {"element": "g", "port": "out", "label": "both"}]
    return m


def test_a_digital_model_runs_from_the_public_study(tmp_path):
    r = transient(counter_model(), tmp_path)
    assert validate_result(r) == [] and r["status"] == "complete" and not r["diagnostics"] and r["reached_s"] == pytest.approx(1e-5)
    rows = WaveformReader(tmp_path / "waveforms").read()
    ups = [round(a[0] / PS) for a, b in itertools.pairwise(rows) if a[2] == 0 and b[2] == 1]
    # q1 rises 2 ns before q0 falls: from 1 to 2 the gate sees 3 for a moment.
    assert ups == [2_010_000, 3_010_000, 6_010_000, 7_010_000]
    assert r["values"]["logic"]["displays"]["p"][-1][1] == "0" and r["working"]


def test_a_second_run_into_the_same_folder_keeps_the_first(tmp_path):
    """The recording exists already: a result that names the folder, never an exception, and the first recording stays as it was."""
    first = transient(counter_model(), tmp_path)
    kept = {f.name: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()}
    again = transient(counter_model(), tmp_path)
    assert first["status"] == "complete" and validate_result(again) == []
    assert again["status"] == "failed" and [d["code"] for d in again["diagnostics"]] == ["RESULT_EXISTS"] and again["diagnostics"][0]["element_ref"]["field"] == "folder"
    assert {f.name: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()} == kept


def test_no_damage_to_a_digital_model_ends_in_an_exception(tmp_path):
    for k, (path, bad, m) in enumerate(damaged(counter_model())):
        if k % 3 == 0:
            r = transient(m, tmp_path / str(k), progress=lambda _: False)
            assert validate_result(r) == [] and (r["status"] != "failed" or r["diagnostics"]), (path, bad)


def test_every_logic_part_starts_with_nothing_connected():
    for name, cls in REGISTRY.items():
        if issubclass(cls, Logic) and name != "atmega328p":
            fields = {"frequency": 1e6} if name == "logic_clock" else {}
            sim, _ = net([("u", name, fields)])
            sim.run(1_000)


def test_a_time_beyond_all_numbers_is_named(tmp_path):
    m = model([("d", "logic_pattern", {"times": [0, 1e-6, 1e308], "levels": "010"})], stop_s=2e-6)
    m["record"] = [{"element": "d", "port": "out"}]
    assert transient(m, tmp_path)["diagnostics"][0]["element_ref"]["field"] == "times"


def test_a_run_whose_parts_cannot_begin_is_a_valid_result(tmp_path):
    """The clock finds at its start that its pulse is too short for the engine; the lamp has not begun then."""
    m = model([("c", "logic_clock", {"frequency": 1e11, "duty": 0.01}), ("p", "logic_probe", {})], nodes=[("digital", "c.out p.in")], stop_s=1e-9)
    m["record"] = [{"element": "c", "port": "out"}]
    r = transient(m, tmp_path)
    assert r["status"] == "failed" and r["diagnostics"][0]["element_ref"]["field"] == "frequency" and validate_result(r) == []


def test_open_ends_and_limits(tmp_path):
    m = counter_model()
    m["solver"]["stop_s"] = 1e9
    assert transient(m, tmp_path)["diagnostics"][0]["code"] == "RUN_TOO_LONG"
    for stop in (1e-13, 5e-324):
        m["solver"]["stop_s"] = stop
        assert transient(m, tmp_path)["diagnostics"][0]["code"] == "RUN_TOO_SHORT"
    assert study.level_number("Z") == 0.5
