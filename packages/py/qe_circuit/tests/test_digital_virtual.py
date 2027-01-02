"""Virtual parts (WP-6.41), alone and with the microcontroller."""
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest
from circuit_models import run_mixed
from qe_circuit.circuit import converters
from qe_circuit.errors import CircuitError
from test_circuit_mixed import V, part
from test_digital import NS, course, make, net
from test_digital_pins import flips, model

MS, US = 10**9, 10**6
PROGRAMS = {k: "\n".join(v) for k, v in json.loads((Path(__file__).parent / "data" / "firmware" / "programs.json").read_text(encoding="utf-8")).items()}


def pattern(name, *moves):
    """(time in us, level) pairs"""
    return name, "logic_pattern", {"times": [t * 1e-6 for t, _ in moves], "levels": "".join(v for _, v in moves)}


def one(sim, name):
    return next(p for p in sim.parts if p.path == name)


def test_a_key_that_bounces():
    sim, trace = net([("k", "logic_button", {"presses": [[1e-3, 20e-3]], "bounces": 3, "bounce_time": 2e-3}), ("up", "pull_up", {})], "k.out up.out")
    sim.run(30 * MS)
    moves = [(t, v) for t, v in course(trace, "n0") if t]
    assert [v for _, v in moves] == ["0", "H"] * 3 + ["0"] + ["H", "0"] * 3 + ["H"]
    assert moves[0][0] == MS and moves[6][0] == 3 * MS and moves[7][0] == 20 * MS and moves[-1][0] == 22 * MS
    with pytest.raises(CircuitError, match="longer than a press"):
        make("logic_button", "k", presses=[[0, 1e-3]], bounces=1)


def test_a_key_in_the_circuit_with_a_capacitor_against_its_bounces():
    """10 kiloohm and 1 uF: after a press the voltage falls through 100 ohm; the bounces of 2 ms are too short to charge it to the high threshold."""
    logic = {"supply": 5.0, "low": 0.3, "high": 0.6, "resistance_low": 50.0, "resistance_high": 50.0, "pull": 1e4}
    parts = [V(dc=5), part("R", "resistor", resistance=1e4), part("K", "push_button", presses=[[5e-3, 30e-3]], bounces=4, bounce_time=2e-3), part("S", "resistor", resistance=100), part("C", "capacitor", capacitance=1e-6), part("a", "logic_pin", **logic)]
    m = model(parts, ["V.p R.p", "R.n C.p S.p a.p", "S.n K.p", "V.n K.n C.n a.n g.t"], record="a.d C.v", stop_s=60e-3)
    t, (d, v), run = run_mixed(m)
    assert len(flips(t, d)) == 2 and len([c for c in run.changes if c.path.endswith("K")]) == 18
    low = 5 * 100 / 10100
    assert flips(t, d)[1] == pytest.approx(32e-3 + 1e-2 * math.log((5 - low) / (5 - 3)), abs=2e-3)
    m["systems"][0]["elements"][4]["parameters"]["capacitance"] = 1e-9
    t, (d, _), _ = run_mixed(m)
    assert len(flips(t, d)) == 18                      # without the large capacitor every bounce gets through


def test_a_keypad_is_read_line_by_line():
    """Row 1 is pulled low, the other rows are let go; the key in row 1 and column 2 pulls its column."""
    parts = [("k", "keypad", {"rows": 3, "columns": 3, "presses": [[1, 2, 1e-6, 3e-6]]}), pattern("r0", (0, "Z")), pattern("r1", (0, "0"), (2, "Z")), pattern("r2", (0, "Z")), *[(f"u{k}", "pull_up", {}) for k in range(3)]]
    sim, trace = net(parts, *[f"r{k}.out k.row{k}" for k in range(3)], *[f"u{k}.out k.column{k}" for k in range(3)])
    sim.run(5 * US)
    assert [(t, v) for t, v in course(trace, "n5") if t] == [(US, "0"), (2 * US, "H")] and all(v in "HU" for _, v in course(trace, "n3"))


def test_light_emitting_diode_goes_through_its_point():
    """2 V at 10 mA, then 5 V through 330 ohm: the current of the exponential solved by hand with a few steps of Newton."""
    parts = [V(dc=5), part("R", "resistor", resistance=330), part("D", "led", voltage=2.0, current=0.01)]
    _, (i, v), _ = run_mixed(model(parts, ["V.p R.p", "R.n D.p", "V.n D.n g.t"], record="D.i D.v"))
    vt = 2 * 1.380649e-23 * 300.15 / 1.602176634e-19
    x = 2.0
    for _ in range(30):
        f = 0.01 * math.exp((x - 2) / vt) - (5 - x) / 330
        x -= f / (0.01 * math.exp((x - 2) / vt) / vt + 1 / 330)
    assert v[-1] == pytest.approx(x, rel=1e-5) and i[-1] == pytest.approx((5 - x) / 330, rel=1e-5)


def bus(pairs, wide=True):
    """Signals for the display: (rs, byte, time in us); a write is a pulse of 1 us on e."""
    lines = {n: [(0, "0")] for n in ("rs", "e", *(f"d{k}" for k in range(8)))}

    def write(t, rs, value):
        lines["rs"].append((t, str(rs)))
        for k in range(8):
            lines[f"d{k}"].append((t, str(value >> k & 1)))
        lines["e"] += [(t + 0.5, "1"), (t + 1.5, "0")]
    for rs, byte, t in pairs:
        if wide:
            write(t, rs, byte)
        else:
            write(t, rs, byte & 0xF0)
            write(t + 3, rs, byte << 4 & 0xF0)
    return lines


@pytest.mark.parametrize("wide", [True, False])
def test_character_display(wide):
    say = [(0, 0x38 if wide else 0x28, 100), (0, 0x0C, 150), (0, 0x01, 200), (0, 0x06, 1800), *[(1, ord(c), 1900 + 50 * k) for k, c in enumerate("Quantic")], (0, 0x80 | 0x44, 2400), *[(1, ord(c), 2500 + 50 * k) for k, c in enumerate("25 C")]]
    lines = bus(say, wide)
    if not wide:                                            # the first instruction still goes over 8 lines: function set for 4
        first = bus([(0, 0x20, 20)])
        lines = {n: [*first[n], *lines[n][1:]] for n in lines}
    names = [n for n in lines if wide or n not in ("d0", "d1", "d2", "d3")]
    sim, _ = net([("lcd", "character_display", {}), *[pattern(f"i_{n}", *lines[n]) for n in names]], *[f"i_{n}.out lcd.{n}" for n in names])
    sim.run(4 * MS)
    assert one(sim, "lcd").shown == "Quantic         \n    25 C        " and not sim.reports


@pytest.mark.parametrize("wide", [True, False])
def test_reading_the_display_back_moves_its_address(wide):
    """Write AB, set the address to 0 and read twice: A then B, and the address stands at 2 (HD44780U data sheet, Table 6: a read of data moves
    the address like a write). A read of the busy flag does not move it."""
    say = [(0, 0x38 if wide else 0x28, 100), (0, 0x0C, 150), (0, 0x01, 200), (0, 0x06, 1800), (1, 65, 1900), (1, 66, 1950), (0, 0x80, 2000)]
    lines = bus(say, wide)
    if not wide:
        first = bus([(0, 0x20, 20)])
        lines = {n: [*first[n], *lines[n][1:]] for n in lines}
    reads = [(2100, 0), (2200, 1), (2300, 1)]                  # busy flag, then two bytes of data
    lines["rw"] = [(0, "0"), (2050, "1")]
    for k in range(8):
        lines[f"d{k}"].append((2050, "Z"))
    starts = []
    for t, rs in reads:
        lines["rs"].append((t, str(rs)))
        for half in (0,) if wide else (0, 10):
            lines["e"] += [(t + half + 0.5, "1"), (t + half + 1.5, "0")]
            starts.append((t + half + 1) * US)
    names = [n for n in lines if wide or n not in ("d0", "d1", "d2", "d3")]
    sim, _ = net([("lcd", "character_display", {}), *[pattern(f"i_{n}", *lines[n]) for n in names]], *[f"i_{n}.out lcd.{n}" for n in names])
    lcd, seen = one(sim, "lcd"), []
    for when in starts:
        sim.run(when)
        seen.append(sum(int(lcd.level(f"d{k}") == "1") << k for k in range(4, 8)) | (sum(int(lcd.level(f"d{k}") == "1") << k for k in range(4)) if wide else 0))
    got = seen if wide else [seen[k] | seen[k + 1] >> 4 for k in range(0, len(seen), 2)]
    sim.run(3 * MS)
    assert got == [0, 65, 66] and lcd.address == 2 and not sim.reports


def test_a_page_of_the_serial_memory_divides_its_256_bytes():
    """Pages of a 24C02 are 8 bytes; a page that does not divide 256 would let the last page run past the end. It is refused by name, and the last
    whole page wraps within itself."""
    for page in (3, 7, 100):
        with pytest.raises(CircuitError) as found:
            make("serial_memory", "m", page=page)
        assert found.value.field == "page"
    for page in (1, 2, 8, 16, 64, 256):                 # two bytes from the last address: the second goes to the start of the last page
        m = make("serial_memory", "m", page=page)
        m.put, m.state, m.waiting, m.pointer = (lambda *_: None), "data", [], 255
        for byte in (0xA5, 0x5A):
            m.bits = [str(byte >> 7 - k & 1) for k in range(8)]
            m.clocked(None)
        assert [a for a, _ in m.waiting] == ([255] if page == 1 else [255, 256 - page]) and [b for _, b in m.waiting][-1] == 0x5A


def test_a_display_that_is_not_given_its_time_loses_characters():
    say = [(0, 0x38, 100), (0, 0x0C, 150), (0, 0x01, 200), (1, 65, 300), (1, 66, 1800), (1, 67, 1820), (1, 68, 1850)]
    lines = bus(say)
    sim, _ = net([("lcd", "character_display", {}), *[pattern(f"i_{n}", *lines[n]) for n in lines]], *[f"i_{n}.out lcd.{n}" for n in lines])
    sim.run(3 * MS)
    assert one(sim, "lcd").shown.strip() == "BD" and [r["code"] for r in sim.reports] == ["DISPLAY_BUSY"] * 2


def test_servo_follows_the_width_of_the_pulse():
    sim, _ = net([("s", "servo", {"speed": 1000}), pattern("p", (0, "0"), (100, "1"), (1600, "0"), (20100, "1"), (22100, "0"), (40100, "1"), (40400, "0"))], "p.out s.in")
    sim.run(21 * MS)
    servo = one(sim, "s")
    assert servo.target == pytest.approx(90) and servo.angle(1600 * US + 45 * MS) == pytest.approx(45)
    sim.run(50 * MS)
    assert servo.target == pytest.approx(180) and [r["code"] for r in sim.reports] == ["SERVO_PULSE"]


def test_stepper_counts_half_and_full_steps_and_notices_what_it_cannot_follow():
    def phases(order, gap, start=10):
        table = {0: "1000", 1: "1100", 2: "0100", 3: "0110", 4: "0010", 5: "0011", 6: "0001", 7: "1001"}
        return [pattern(name, *[(start + gap * k if k else 0, table[f % 8][j]) for k, f in enumerate(order)]) for j, name in enumerate("abcd")]
    wires = [f"{n}.out m.{n}" for n in "abcd"]
    sim, _ = net([("m", "stepper", {}), *phases(range(0, 17), 2000)], *wires)
    sim.run(100 * MS)
    assert one(sim, "m").position == 16 and not sim.reports                    # 16 half steps
    sim, _ = net([("m", "stepper", {}), *phases([0, 2, 4, 2, 0, -2], 2000)], *wires)
    sim.run(100 * MS)
    assert one(sim, "m").position == -2 and not sim.reports
    sim, _ = net([("m", "stepper", {}), *phases([0, 2, 6], 2000)], *wires)
    sim.run(100 * MS)
    assert [r["code"] for r in sim.reports] == ["STEP_LOST"]
    sim, _ = net([("m", "stepper", {"fastest": 400}), *phases(range(0, 9, 2), 2000)], *wires)
    sim.run(100 * MS)
    assert {r["code"] for r in sim.reports} == {"STEP_LOST"}


def test_distance_sensor():
    """1 m at 20 degrees. The speed grows with the root of the temperature, from 340.294 m/s at 15 degrees."""
    parts = [("s", "distance_sensor", {"times": [0, 0.05, 0.051], "distances": [1.0, 1.0, 9.0]}), pattern("t", (0, "0"), (100, "1"), (112, "0"), (60000, "1"), (60012, "0"), (99000, "1"), (99005, "0"))]
    sim, trace = net(parts, "t.out s.trigger", "s.echo")
    sim.run(200 * MS)
    e = [t for t, v in course(trace, "n1") if t]
    assert e[0] == 112 * US + 200 * US and (e[1] - e[0]) * 1e-12 == pytest.approx(2 / (340.294 * math.sqrt(293.15 / 288.15)), rel=2e-6) and e[3] - e[2] == 38 * MS
    assert [r["code"] for r in sim.reports] == [] or sim.reports[0]["code"] == "TRIGGER_SHORT"


def test_two_terminals_talk():
    fields = {"baud": 57600.0, "parity": "odd", "stop_bits": 2}
    sim, _ = net([("a", "serial_terminal", {**fields, "text": "Mufulira"}), ("b", "serial_terminal", {**fields, "text": "Kitwe", "start": 1e-4})], "a.tx b.rx", "b.tx a.rx")
    sim.run(5 * MS)
    assert (one(sim, "a").shown, one(sim, "b").shown) == ("Kitwe", "Mufulira") and not sim.reports
    sim, _ = net([("a", "serial_terminal", {"baud": 9600.0, "text": "UUUU"}), ("b", "serial_terminal", {"baud": 4800.0})], "a.tx b.rx")
    sim.run(10 * MS)
    assert "FRAME_ERROR" in {r["code"] for r in sim.reports} or one(sim, "b").shown != "UUUU"


# ---- with the microcontroller ---------------------------------------------------------------------------------------------------------------------------


def test_serial_port_with_a_terminal():
    parts = [("u", "atmega328p", {"program": PROGRAMS["serial"]}), ("t", "serial_terminal", {"baud": 115200.0, "text": "abc", "start": 1.5e-3})]
    sim, _ = net(parts, "u.pd1 t.rx", "t.tx u.pd0")
    sim.run(3 * MS)
    assert one(sim, "t").shown == "Hello, Peter\r\nbcd"


def test_both_buses():
    """SPI into a shift register whose last bit comes back: the second byte returns the first one. Then a memory on the two wire bus; status codes as in util/twi.h."""
    parts = [("u", "atmega328p", {"program": PROGRAMS["buses"]}), ("r", "shift_register", {"bits": 8, "initial": 0x81}), ("m", "serial_memory", {}), ("p", "pull_up", {}), ("q", "pull_up", {})]
    sim, trace = net(parts, "u.pb5 r.clk", "u.pb3 r.serial", "u.pb4 r.q7", "u.pc5 m.scl p.out", "u.pc4 m.sda q.out", "u.pb2")
    sim.run(5 * MS)
    sent = [b for _, b in one(sim, "u").sent]
    assert sent[:2] == [0x81, 0xA5]
    assert sent[2:8] == [0x08, 0x18, 0x28, 0x28, 0x28, 0x28]
    assert one(sim, "m").cells[16:19] == [11, 22, 33]
    # The memory is busy writing, so it does not answer: repeated start 0x10, no answer to the address 0x48.
    assert sent[8:10] == [0x10, 0x48] and sent[-2:] == [0x20, ord(".")]
    clock = [t for t, v in course(trace, "n0") if v == "1"]
    assert {b - a for a, b in itertools.pairwise(clock[:8])} == {16 * 62_500}


def test_reading_a_memory_that_has_finished_writing():
    parts = [("u", "atmega328p", {"program": PROGRAMS["buses"]}), ("m", "serial_memory", {"write_time": 0.0}), ("p", "pull_up", {}), ("q", "pull_up", {})]
    sim, trace = net(parts, "u.pc5 m.scl p.out", "u.pc4 m.sda q.out")
    sim.run(5 * MS)
    sent = [b for _, b in one(sim, "u").sent]
    assert sent[8:15] == [0x10, 0x40, 0x50, 11, 22, 0x58, 33] and sent[-2:] == [0x20, ord(".")]
    ups = [t for t, v in course(trace, "n0") if v == "H" and t > US]
    gaps = [b - a for a, b in itertools.pairwise(ups)]
    assert max(set(gaps), key=gaps.count) == 160 * 62_500                                                      # 100 kHz


def test_motor_on_a_bridge_with_logic_inputs():
    """One way, brake, the other way. The speed at rest is (12 V - R i) / k with i = B w / k."""
    m = model([V(dc=12), part("X", "subsystem"), part("M", "dc_machine", resistance=1.0, inductance=1e-3, constant=0.05), part("J", "inertia", inertia=2e-5), part("B", "friction", coefficient=1e-5),
               part("one", "logic_pattern", times=[0, 0.2, 0.3], levels="100"), part("two", "logic_pattern", times=[0, 0.3], levels="01"), part("on", "logic_constant")],
              ["V.p X.plus", "V.n X.minus g.t", "X.a M.p", "X.b M.n"], ["one.out X.in1", "two.out X.in2", "on.out X.enable"], record="J.shaft", stop_s=0.5, relative_tolerance=1e-4)
    m["systems"][0]["nodes"].append({"id": "shaft", "kind": "rotational", "terminals": [{"element": e, "port": "shaft"} for e in "MJB"]})
    m["systems"][0]["elements"][1]["system"] = "driver"
    m["systems"].append(converters.system("motor_driver", name="driver"))
    t, (w,), _ = run_mixed(m, start="given")
    rest = 12 / (0.05 + 1.002 * 1e-5 / 0.05)
    assert np.interp(0.199, t, w) == pytest.approx(rest, rel=1e-3) and abs(np.interp(0.299, t, w)) < 1 and w[-1] == pytest.approx(-rest, rel=1e-3)


def test_temperature_sensor():
    m = model([part("T", "constant", value=25), part("s", "temperature_sensor", slope=0.01, offset=0.5), part("R", "resistor", resistance=1e4)], ["s.p R.p", "s.n R.n g.t"], lines=[("T", "s.temperature")], record="R.v")
    assert run_mixed(m)[1][0][-1] == pytest.approx(0.75, rel=1e-4)


def test_presses_that_make_no_sense():
    for bad in ([[1, 2, 3]], [[2, 1]], [[1, 2], [1.5, 3]]):
        with pytest.raises(CircuitError):
            make("logic_button", "k", presses=bad)
    with pytest.raises(CircuitError):
        make("keypad", "k", presses=[[9, 0, 0, 1]])
    assert NS == 1e-9


@pytest.mark.parametrize("one, two, enable, turns", [(1, 0, 1, 1), (0, 1, 1, -1), (0, 0, 1, 0), (1, 1, 1, 0), (1, 0, 0, None), (0, 1, 0, None), (0, 0, 0, None), (1, 1, 0, None)])
def test_every_input_of_the_motor_driver(one, two, enable, turns):
    """A source of 1 V behind 1 ohm between the outputs: +-12 V turn, 0 V brake (1 A flows through two switches), open lets the 1 V stand."""
    m = model([V(dc=12), part("X", "subsystem"), part("R", "resistor", resistance=1), part("E", "voltage_source", dc=1), part("c", "resistor", resistance=1e6), *[part(k, "logic_constant", level=str(v)) for k, v in (("one", one), ("two", two), ("on", enable))]],
              ["V.p X.plus", "V.n X.minus g.t", "X.a R.p", "R.n E.p", "X.b E.n c.p", "c.n g.t"], ["one.out X.in1", "two.out X.in2", "on.out X.enable"], record="R.p c.p R.i", stop_s=1e-4)
    m["systems"][0]["nodes"] = [n for n in m["systems"][0]["nodes"] if n["terminals"] != [{"element": "c", "port": "n"}, {"element": "g", "port": "t"}]]
    next(n for n in m["systems"][0]["nodes"] if {"element": "g", "port": "t"} in n["terminals"])["terminals"].append({"element": "c", "port": "n"})
    m["systems"][0]["elements"][1]["system"] = "driver"
    m["systems"].append(converters.system("motor_driver", name="driver"))
    _, (a, b, i), _ = run_mixed(m, start="given")
    if turns is None:
        assert a[-1] - b[-1] == pytest.approx(1, abs=1e-3) and abs(i[-1]) < 1e-3
    else:
        assert a[-1] - b[-1] == pytest.approx(12 * turns, abs=0.05) and i[-1] == pytest.approx(12 * turns - 1, abs=0.05)


def test_speed_of_sound_of_the_standard_atmosphere():
    """340.294 m/s at 15 degrees Celsius, as table 10 of the U.S. Standard Atmosphere 1976 prints for sea level."""
    from qe_circuit.digital.virtual import speed_of_sound
    assert speed_of_sound(15.0) == pytest.approx(340.294, abs=5e-4)


PAD = {"rows": 1, "columns": 1, "presses": [[0, 0, 1e-3, 3e-3]]}


def steps(t, x):
    """[(time in ms, level)] of a recorded logic level, with the start."""
    return [(0.0, int(round(x[0])))] + [(round(1e3 * b, 2), int(round(w))) for a, b, v, w in zip(t, t[1:], x, x[1:], strict=False) if round(v) != round(w)]


@pytest.mark.parametrize("line, other", [("row0", "column0"), ("column0", "row0")])
@pytest.mark.parametrize("through", ["pin", "signal"])
def test_a_line_that_the_circuit_drives_goes_through_a_key(line, other, through):
    """The circuit holds one line low until 2 ms, then high. While the key is down the other line, which has a pull-up, follows it."""
    source = [V(shape="table", points=[[0, 0], [2e-3, 0], [2.000001e-3, 5]]), part("R", "resistor", resistance=100.0), part("a", "logic_pin", supply=5.0, low=0.3, high=0.6, resistance_low=25.0, resistance_high=25.0, pull=35e3)]
    nets, signals = ["V.p R.p", "R.n a.p", "V.n a.n g.t"], []
    if through == "signal":
        source, nets, signals = [part("s", "step", time=2e-3), part("a", "signal_to_logic"), V(dc=1), part("R", "resistor", resistance=1)], ["V.p R.p", "V.n R.n g.t"], [("s.out", "a.in")]
    parts = [*source, part("k", "keypad", **PAD), part("u", "pull_up")]
    t, (d,), _ = run_mixed(model(parts, nets, [f"a.d k.{line}", f"u.out k.{other}"], signals, record="u.out", stop_s=4e-3))
    assert steps(t, d) == [(0.0, 1), (1.0, 0), (2.0, 1)]


def test_a_pull_up_in_the_circuit_gives_way_to_a_row_that_is_driven():
    """The usual wiring: a resistor of 10 kiloohm at the column, the row from a pin. No conflict is told, and letting the row go frees both lines."""
    parts = [V(dc=5), part("R", "resistor", resistance=1e4), part("a", "logic_pin", supply=5.0, low=0.3, high=0.6, resistance_low=25.0, resistance_high=25.0, pull=35e3),
             part("k", "keypad", **PAD), pattern("r", (0, "0"), (2e3, "Z"))]
    t, (row, column), run = run_mixed(model(parts, ["V.p R.p", "R.n a.p", "V.n a.n g.t"], ["a.d k.column0", "r.out k.row0"], record="r.out a.d", stop_s=4e-3))
    assert steps(t, column) == [(0.0, 1), (1.0, 0), (2.0, 1)]
    assert steps(t, row)[:2] == [(0.0, 0), (2.0, 1)]
    assert not [n for n in run.logic.reports if n["code"] == "BUS_CONFLICT"]


def test_a_weak_level_goes_to_the_circuit_first():
    """A wire that only leaks reads low by itself. The pull-up behind the key lifts it; the pulled line never falls, not even for an instant."""
    parts = [V(dc=0), part("S", "resistor", resistance=1e7), part("R", "resistor", resistance=1e7), part("a", "logic_pin", supply=5.0, low=0.3, high=0.6, resistance_low=25.0, resistance_high=25.0, pull=35e3),
             part("k", "keypad", **PAD), part("u", "pull_up")]
    t, (line, pulled), _ = run_mixed(model(parts, ["V.p S.p", "S.n R.p a.p", "V.n R.n a.n g.t"], ["a.d k.row0", "u.out k.column0"], record="a.d u.out", stop_s=4e-3))
    assert steps(t, line) == [(0.0, 0), (1.0, 1), (3.0, 0)] and steps(t, pulled) == [(0.0, 1)]


def test_lines_that_held_each_other_are_free_when_both_drivers_let_go():
    """Both lines are driven low; one lets go, later the other. A key holds nothing by itself."""
    parts = [("k", "keypad", {"rows": 1, "columns": 1, "presses": [[0, 0, 0, 1]]}), pattern("r", (0, "0"), (1, "Z")), pattern("c", (0, "0"), (2, "Z")), ("u", "pull_up", {})]
    sim, trace = net(parts, "r.out k.row0", "c.out u.out k.column0")
    sim.run(3 * US)
    assert [course(trace, n)[-1] for n in ("n0", "n1")] == [(2 * US, "H")] * 2


def test_a_key_between_two_wires_of_the_circuit_is_told():
    """Nobody on the digital side drives either line: what such a key does is for the equations, so the study says what to use."""
    pin = {"supply": 5.0, "low": 0.3, "high": 0.6, "resistance_low": 25.0, "resistance_high": 25.0, "pull": 35e3}
    parts = [V(dc=5), part("R", "resistor", resistance=1e4), part("S", "resistor", resistance=1e3), part("a", "logic_pin", **pin), part("b", "logic_pin", **pin), part("k", "keypad", **PAD)]
    _, _, run = run_mixed(model(parts, ["V.p R.p", "R.n a.p", "S.p b.p", "V.n S.n a.n b.n g.t"], ["a.d k.column0", "b.d k.row0"], record="a.d", stop_s=4e-3))
    (note,) = [n for n in run.logic.reports if n["code"] == "KEY_IN_THE_CIRCUIT"]
    assert "push_button" in note["message"] and "row0" in note["message"] and "column0" in note["message"]
