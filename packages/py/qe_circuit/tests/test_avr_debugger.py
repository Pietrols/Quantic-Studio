"""Debugger (WP-6.42)."""
import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from circuit_models import model
from qe_circuit.__main__ import main
from qe_circuit.digital.avr.debugger import Debugger
from qe_circuit.digital.avr.dwarf import Debug, Unknown
from qe_circuit.digital.avr.files import read
from qe_circuit.errors import CircuitError
from qe_circuit.study import transient
from qe_circuit.waveforms import WaveformReader

FIRMWARE = Path(__file__).parent / "data" / "firmware"
PROGRAMS = json.loads((FIRMWARE / "programs.json").read_text(encoding="utf-8"))
SOURCE = (FIRMWARE / "debug.c").read_text(encoding="utf-8").splitlines()


def line(text):
    return next(n for n, row in enumerate(SOURCE, 1) if text in row)


def board(program="debug", stop=1e-3, extra=(), nodes=()):
    m = model([("u", "atmega328p", {"program": PROGRAMS[program] if isinstance(program, str) else program}), *extra], nodes=nodes, stop_s=stop, method="trapezoidal")
    m["record"] = [{"element": "u", "port": "pb0", "label": "pb0"}]
    return m


@pytest.fixture
def session(tmp_path):
    opened = []

    def start(*args, **fields):
        opened.append(Debugger(board(*args, **fields), tmp_path / str(len(opened))))
        return opened[-1]
    yield start
    for d in opened:
        d.close()


def test_a_breakpoint_in_a_function_shows_its_values(session):
    d = session()
    assert d.now.reason == "pause" and d.now.cycles == 0
    d.break_at("add")
    s = d.run()
    assert (s.reason, s.function, s.file) == ("breakpoint", "add", "debug.c") and s.time_s == pytest.approx(s.cycles / 16e6)
    # On paper: total starts at -5, count at 0.
    assert d.value("a") == -5 and d.value("b") == 0 and [f for f, *_ in d.stack()] == ["add", "main"]
    assert d.globals() == {"count": 0, "here": {"x": 3, "y": 4}, "list": [1, 2, 3, 4], "ratio": 0.5, "total": -5}
    for _ in range(9):
        d.run()
    assert d.value("a") == -5 + sum(range(9)) and d.value("b") == 9
    s = d.finish()
    assert s.function == "main" and s.line == line("total = add") and d.registers()["r24"] | d.registers()["r25"] << 8 == 40
    d.clear()
    s = d.run()
    assert s.reason == "end" and s.time_s == pytest.approx(1e-3, abs=2e-7)
    assert d.value("ratio") == 40.0 and d.memory(0x25, 1) == b"\x55" and d.memory(0x24, 1) == b"\xff"


def test_line_by_line(session):
    d = session()
    at = line("total = add")
    d.break_at(f"debug.c:{at}")
    s = d.run()
    assert s.line == at
    d.clear()
    inside = [d.step_line().function for _ in range(2)]
    assert "add" in inside
    d.break_at(f"debug.c:{at}")
    s = d.run()
    d.clear()
    lines = [d.step_line(into=False) for _ in range(4)]
    assert all(x.function == "main" for x in lines) and len({x.line for x in lines}) >= 3
    one = d.step()
    assert one.cycles - lines[-1].cycles in (1, 2, 3, 4)


def test_the_run_is_the_same_with_and_without_a_debugger(tmp_path):
    """The circuit stands still while the program does. Every stop adds a time step, so the same curve has more points."""
    parts = [("p", "logic_pin", {"family": "atmega328p", "supply": 5}), ("R", "resistor", {"resistance": 1e3}), ("C", "capacitor", {"capacitance": 1e-8}), ("g", "ground", {})]
    nodes = [("digital", "u.pb5 p.d"), ("electrical", "p.p R.p"), ("electrical", "R.n C.p"), ("electrical", "p.n C.n g.t")]
    m = board("blink", 5e-3, parts, nodes)
    m["record"] = [{"element": "C", "port": "v", "label": "v"}]
    r = transient(m, tmp_path / "a")
    assert r["status"] == "complete", r["diagnostics"]
    d = Debugger(m, tmp_path / "b")
    d.break_at(0x8C)                                     # the instruction inside the waiting loop
    for _ in range(100):
        assert d.run().reason == "breakpoint"
    d.clear()
    d.run()
    d.close()
    a, b = (WaveformReader(tmp_path / k / "waveforms").read() for k in "ab")
    assert len(b) > len(a) and a[-1, 0] == b[-1, 0] and np.ptp(a[:, 1]) > 1
    assert np.abs(np.interp(b[:, 0], a[:, 0], a[:, 1]) - b[:, 1]).max() < 5e-3 * np.ptp(a[:, 1])


def test_looking_does_not_change_anything(session):
    d = session("serial")
    d.break_at(0)
    before = d.registers(), d.memory(0, 0x900)
    assert (d.registers(), d.memory(0, 0x900)) == before and len(d.memory(0, 1024, "eeprom")) == 1024 and d.memory(0, 2, "flash") == b"\x0c\x94"
    with pytest.raises(CircuitError):
        d.memory(0x8FF, 2)
    assert d.globals() == {} and d.variables() == {}
    with pytest.raises(CircuitError, match="no debug information"):
        d.break_at("main")


def test_pause_from_another_thread(session):
    d = session("blink", stop=100.0)
    timer = threading.Timer(0.3, d.pause)
    timer.start()
    begin = time.monotonic()
    s = d.run()
    assert s.reason in ("pause", "step") and time.monotonic() - begin < 20 and s.cycles > 0


def test_a_fault_stops_the_debugger_where_it_happens(session):
    d = session([":02000000FFFFFF"[:13] + "00", ":00000001FF"])
    s = d.run()
    assert s.reason == "fault" and "no instruction" in s.message and s.address == 0


def test_questions_without_an_answer(session, tmp_path):
    d = session()
    for place in ("nobody", "debug.c:999", "other.c:3", 1, 70000):
        with pytest.raises(CircuitError):
            d.break_at(place)
    with pytest.raises(CircuitError, match="no variable"):
        d.value("nothing")
    with pytest.raises(CircuitError, match="no microcontroller"):
        Debugger(board(), tmp_path / "x", part="v")
    m = board()
    m["systems"][0]["elements"][0]["parameters"]["program"] = ["rubbish"]
    with pytest.raises(CircuitError, match="Intel HEX"):
        Debugger(m, tmp_path / "y")


def test_damaged_debug_information_is_refused_and_never_guessed():
    elf = read("\n".join(PROGRAMS["debug"]))[2]
    whole = Debug(elf.sections)
    assert whole.function(whole.functions[0][0])
    for name in (".debug_info", ".debug_abbrev", ".debug_line", ".debug_str", ".debug_loc", ".debug_frame"):
        raw = elf.sections[name]
        for cut in range(0, len(raw), max(len(raw) // 25, 1)):
            for damaged in (raw[:cut], raw[:cut] + b"\xff\x7f\x01" + raw[cut + 3:]):
                try:
                    Debug({**elf.sections, name: damaged})
                except Unknown:
                    pass


def test_from_the_terminal(tmp_path, capsys):
    (tmp_path / "m.json").write_text(json.dumps(board()), encoding="utf-8")
    commands = "break add; run; vars; stack; regs; mem 0x100 4; over; finish; clear; bad; break nowhere; run; quit"
    assert main(["debug", str(tmp_path / "m.json"), "--commands", commands, "--out", str(tmp_path / "run")]) == 0
    out = capsys.readouterr().out
    assert "breakpoint at" in out and "a = -5" in out and "main debug.c" in out and "00 00 00 3f" in out and "unknown command 'bad'" in out and "There is no code" in out and "end at 0.001" in out
    (tmp_path / "p.hex").write_text("\n".join(PROGRAMS["blink"]), encoding="utf-8")
    assert main(["firmware", str(tmp_path / "p.hex")]) == 0 and json.loads(capsys.readouterr().out) == PROGRAMS["blink"]
    assert main(["firmware", str(tmp_path / "m.json")]) == 2


def test_the_example_with_firmware(tmp_path):
    """The program holds 2.5 V, also after the second load: the ripple of about 0.05 V remains, and the measurement sits at its lower end."""
    m = json.loads((Path(__file__).resolve().parents[4] / "examples/circuit/firmware-voltage-regulator.json").read_text(encoding="utf-8"))
    r = transient(m, tmp_path / "run")
    assert r["status"] == "complete" and not r["diagnostics"], r["diagnostics"]
    t, v = WaveformReader(tmp_path / "run" / "waveforms").read().T
    # The caller is found at every instruction of the interrupt routine, also where it already gives its registers back.
    d = Debugger(m, tmp_path / "debug")
    d.break_at("__vector_21")
    s = d.run()
    d.clear()
    seen = 0
    while s.function == "__vector_21":
        rows = d.stack()
        if rows[0][3] >= s.address:
            seen += rows[-1][0] == "main"
            assert rows[-1][0] == "main", (s, rows)
        s = d.step()
    assert seen > 40 and s.function == "main"
    d.close()
    last = t > 0.024
    mean = np.trapezoid(v[last], t[last]) / np.ptp(t[last])
    assert mean == pytest.approx(2.5, abs=0.03) and np.ptp(v[last]) < 0.06 and v[(t > 0.012) & (t < 0.015)].min() < 2.2
    assert r["values"]["logic"]["displays"]["terminal"][-1][1].endswith("==")


@pytest.mark.parametrize("size", [1, 2, 4])
def test_an_address_made_from_a_register_has_both_bytes_whatever_lies_there(size):
    """A byte at Y + 1 with Y = 0x08f0 lies at 0x08f1. The width of the variable has nothing to do with the width of the pointer."""
    from qe_circuit.digital.avr import debugger, dwarf
    machine = object.__new__(debugger.Machine)
    machine.registers, machine.sp = [0] * 32, 0x08FF
    machine.registers[28], machine.registers[29], machine.registers[24], machine.registers[25] = 0xF0, 0x08, 0x10, 0x77
    look = lambda *text: dwarf.Debug._expression(None, bytes(text), None, machine, size)  # noqa: E731
    assert look(0x70 + 28, 1) == [("memory", 0x08F1, size)] and look(0x70 + 28, 0x7F) == [("memory", 0x08EF, size)]
    assert look(0x70 + 28, 1, 0x93, 1, 0x70 + 28, 2, 0x93, 1) == [("memory", 0x08F1, 1), ("memory", 0x08F2, 1)]
    ((kind, value, n),) = look(0x70 + 24, 1, 0x9F)          # a value, not a place: the bytes of the variable count
    assert (kind, value & 0xFF, n) == ("value", 0x11, size)


def test_pieces_of_a_variable_may_be_numbers():
    """A byte that the compiler knows, next to one in a register: the number is no address, and what follows is no number."""
    from qe_circuit.digital.avr import debugger, dwarf
    machine = object.__new__(debugger.Machine)
    machine.registers, machine.sp = [0] * 32, 0x08FF
    look = lambda *text: dwarf.Debug._expression(None, bytes(text), type("E", (), {"unit": {"size": 4}}), machine, 2)  # noqa: E731
    assert look(0x30, 0x9F, 0x93, 1, 0x50, 0x93, 1) == [("value", 0, 1), ("register", 0, 1)]
    assert look(0x50, 0x93, 1, 0x35, 0x9F, 0x93, 1) == [("register", 0, 1), ("value", 5, 1)]
    assert look(0x35, 0x9F, 0x93, 1, 0x0A, 0x00, 0x02, 0x93, 1) == [("value", 5, 1), ("memory", 0x200, 1)]
    assert look(0x9E, 2, 0x34, 0x12) == [("value", 0x1234, 2)]                                     # the bytes stand in the expression itself
    assert look(0x9E, 1, 0x34, 0x93, 1, 0x51, 0x93, 1) == [("value", 0x34, 1), ("register", 1, 1)]
    ((_, value, _),) = look(0x09, 0xFE, 0x31, 0x25, 0x9F)                                         # -2 >> 1 without a sign, in 32 bits
    assert value == 0x7FFFFFFF


def test_a_breakpoint_on_a_function_stays_inside_that_function():
    """A function on one line of its own, [0x100, 0x106), and the next function at 0x106 on another line: the stop is at 0x100, never at 0x106."""
    from types import SimpleNamespace
    rows = [(0x100, "a.c", 5, True), (0x102, "a.c", 5, True), (0x104, "a.c", 5, True), (0x106, "a.c", 9, True), (0x108, "a.c", 10, True), (0x10C, None, 0, True)]
    functions = [(0x100, 0x106, "one_line", None), (0x106, 0x10C, "next", None)]
    debug = SimpleNamespace(rows=rows, functions=functions, line=lambda w: next(((f, n) for a, f, n, _ in reversed(rows) if a <= w), None))
    d = object.__new__(Debugger)
    d.debug, d.spots, d._stops = debug, {}, lambda _: None
    assert d.break_at("one_line") == [(0x100, "a.c", 5)]
    # A function with a body behind its first line still stops at the body, as before.
    assert d.break_at("next") == [(0x108, "a.c", 10)]


def test_a_saved_register_reads_the_same_in_both_forms_of_the_frame_rule():
    """DW_CFA_offset_extended (0x05) carries the register first and the offset second, as DW_CFA_offset (0x80 + register) does; both say r28 at -3."""
    from types import SimpleNamespace

    from qe_circuit.digital.avr import dwarf
    for text in (bytes([0x05, 0x1C, 0x03]), bytes([0x80 | 0x1C, 0x03])):
        frames = [(0, 0x100, (1, -1, 36, b""), text)]
        assert dwarf.Debug.rules(SimpleNamespace(frames=frames), 0x10) == ((32, 0), {28: -3}), text.hex()
