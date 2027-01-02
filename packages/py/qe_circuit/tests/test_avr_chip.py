"""The microcontroller with its peripherals in digital circuits (WP-6.40).

The programs are in data/firmware, as source and compiled. Expected times come from the instruction cycles of the manual and from the formulas of the data sheet.
"""
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest
from circuit_models import run_mixed
from qe_circuit.digital.avr.chip import Chip, Outside
from qe_circuit.digital.avr.files import FileFault, read, read_hex
from qe_circuit.errors import CircuitError
from test_circuit_mixed import V, part
from test_digital import course, make, net
from test_digital_pins import model

PROGRAMS = {k: "\n".join(v) for k, v in json.loads((Path(__file__).parent / "data" / "firmware" / "programs.json").read_text(encoding="utf-8")).items()}
CLOCK = 62_500            # ps, 16 MHz
MS = 10**9                # ps


def desk(program, *nodes, others=(), until=MS, **fields):
    """The chip 'u' with other parts on it. Returns (simulator, chip part, trace)."""
    sim, trace = net([("u", "atmega328p", {"program": PROGRAMS[program], **fields}), *others], *nodes)
    sim.run(round(until))
    return sim, next(p for p in sim.parts if p.path == "u"), trace


def edges(trace, node, level=None):
    out, last = [], None
    for t, v in course(trace, node):
        if v in "01" and v != last:
            if last is not None and level in (None, v):
                out.append(t)
            last = v
    return out


def test_pulses_of_a_loop_to_the_cycle():
    """High: 2 + 399 * 4 - 1 + 2 + 1 + 2 = 1602 cycles; the whole round is 1602 + 2 + 199 * 4 - 1 + 2 + 1 + 1 + 2 + 2 = 2407."""
    _, _, trace = desk("blink", "u.pb5", "u.pb0")
    up, down = edges(trace, "n0", "1"), edges(trace, "n0", "0")
    assert {d - u for u, d in zip(up, down, strict=False)} == {1602 * CLOCK} and {b - a for a, b in itertools.pairwise(up)} == {2407 * CLOCK}
    assert {b - a for a, b in itertools.pairwise(edges(trace, "n1"))} == {2407 * CLOCK}


def widths(trace, node, skip=2):
    up, down = edges(trace, node, "1")[skip:], edges(trace, node, "0")
    pairs = [(u, next(d for d in down if d > u)) for u in up[:-1]]
    return {d - u for u, d in pairs}, {b - a for a, b in itertools.pairwise(up)}


def test_timers_make_the_pulses_of_the_data_sheet():
    _, _, trace = desk("timers", "u.pd6", "u.pd5", "u.pb1", "u.pb2", "u.pb3", "u.pc0", until=2 * MS)
    # Fast PWM: high for OCR + 1 of 256 counts, 8 cycles each.
    assert widths(trace, "n0") == ({64 * 8 * CLOCK}, {2048 * CLOCK}) and widths(trace, "n1") == ({192 * 8 * CLOCK}, {2048 * CLOCK})
    # Phase correct: 2 * OCR of 2 * TOP counts, the inverted output the rest.
    assert widths(trace, "n2") == ({500 * CLOCK}, {2000 * CLOCK}) and widths(trace, "n3") == ({1500 * CLOCK}, {2000 * CLOCK})
    # CTC with a toggling output: half a period is OCR + 1 counts.
    assert widths(trace, "n4") == ({800 * CLOCK}, {1600 * CLOCK})
    gaps = [b - a for a, b in itertools.pairwise(edges(trace, "n5"))]
    assert np.mean(gaps) == pytest.approx(2048 * CLOCK, rel=1e-3) and max(gaps) - min(gaps) <= 2 * CLOCK      # the loop of 2 cycles decides when


def frames(trace, node, bit, parity=False):
    """Bytes of an asynchronous line, read in the middle of every bit."""
    levels = course(trace, node)

    def at(t):
        return next(v for time, v in reversed(levels) if time <= t)
    out, free = [], 0
    for t in edges(trace, node, "0"):
        if t < free:
            continue
        bits = [int(at(t + (k + 0.5) * bit)) for k in range(11 if parity else 10)]
        assert bits[0] == 0 and bits[-1] == 1
        assert not parity or sum(bits[1:10]) % 2 == 0
        out.append(sum(b << k for k, b in enumerate(bits[1:9])))
        free = t + (9.5 + parity) * bit
    return bytes(out)


def wire(data, bit, start, parity=False):
    """Times and levels that send bytes."""
    times, levels, t = [0.0], "1", start
    for byte in data:
        bits = [0, *(byte >> k & 1 for k in range(8)), *([bin(byte).count("1") & 1] if parity else []), 1]
        for b in bits:
            if str(b) != levels[-1]:
                times.append(t * 1e-12)
                levels += str(b)
            t += bit
    return {"times": times, "levels": levels}


@pytest.mark.parametrize("parity", [False, True])
def test_serial_port_both_ways(parity):
    """115200 asked for; 16 MHz / 8 / 17 gives 117647. The sender uses the exact 115200, 2 % slower, as a real partner would."""
    bit = 8 * 17 * CLOCK
    others = [("in", "logic_pattern", wire(b"HAL", 1e12 / 115200, 1.5 * MS, parity)), ("low", "logic_constant", {"level": "0" if parity else "Z"})]
    sim, chip, trace = desk("serial", "in.out u.pd0", "u.pd1", "low.out u.pd7", others=others, until=2 * MS)
    assert chip.text() == "Hello, Peter\r\nIBM" and frames(trace, "n1", bit, parity) == b"Hello, Peter\r\nIBM" and not sim.reports


def test_a_wrong_parity_is_noticed():
    others = [("in", "logic_pattern", wire(b"HAL", 1e12 / 115200, 1.5 * MS)), ("low", "logic_constant", {"level": "0"})]
    _, chip, _ = desk("serial", "in.out u.pd0", "u.pd1", "low.out u.pd7", others=others, until=2 * MS)
    assert "?" in chip.text()


def test_inputs_that_interrupt():
    """INT0 counts falling edges, a pin change toggles, input capture measures 12 345 cycles exactly although the program sleeps in between."""
    others = [("a", "logic_pattern", {"times": [0, 20e-6, 40e-6, 60e-6, 80e-6, 100e-6], "levels": "101010"}), ("b", "logic_pattern", {"times": [0, 30e-6, 31e-6], "levels": "010"}),
              ("c", "logic_pattern", {"times": [0, 1e-4, 1.2e-4, 1e-4 + 12345 / 16e6], "levels": "0101"})]
    _, chip, trace = desk("events", "a.out u.pd2", "b.out u.pc3", "c.out u.pb0", "u.pb1", "u.pb2", "u.pb7", others=others, until=2 * MS)
    assert [course(trace, f"n{k}")[-1][1] for k in (3, 4)] == ["1", "1"]                      # 3 falling edges
    toggles = edges(trace, "n5")
    assert len(toggles) == 2 and all(30_000_000 < t < 35_000_000 for t in toggles)
    assert chip.sent[-2][1] * 256 + chip.sent[-1][1] == 12345


def test_a_fault_lies_in_the_future_until_the_circuit_gets_there():
    """The chip computes ahead. An edge before the bad instruction leads the program away from it, so there is no fault; without the edge it is reported at its own time."""
    for times, faults in (([0, 1e-4], 0), ([0, 3e-4], 1)):
        sim, _, trace = desk("rescued", "a.out u.pd2", "u.pb0", others=[("a", "logic_pattern", {"times": times, "levels": "10"})], until=MS)
        assert len(sim.reports) == faults and len([v for _, v in course(trace, "n1") if v == "1"]) == 1 - faults
    assert 190_000_000 < sim.reports[0]["t_ps"] < 200_000_000


def test_the_answer_to_an_interrupt_takes_the_cycles_of_the_manual():
    """From the edge at INT0 to the change of port B: at most the present instruction, 4 cycles, 3 for the jump, then the instructions up to the write; asleep 4 more."""
    others = [("a", "logic_pattern", {"times": [0, 50e-6], "levels": "10"})]
    _, _, trace = desk("events", "a.out u.pd2", "u.pb1", others=others, until=MS)
    delay = (edges(trace, "n1", "1")[0] - 50_000_000) / CLOCK
    assert 4 + 4 + 3 < delay < 45


def test_eeprom_watchdog_and_deep_sleep():
    """An empty EEPROM holds 255, so the count begins at 0. Three lives end by the watchdog after 16 ms, the fourth sleeps and is woken by it. The reason of the start is power on (1), then the watchdog (8)."""
    _, chip, trace = desk("memory", "u.pb0", until=140 * MS)
    assert [b for _, b in chip.sent] == [0, 1, 1, 8, 2, 8, 3, 8] and chip.chip.eeprom[5] == 3
    starts = [t for t, _ in chip.sent[::2]]
    assert starts[1] - starts[0] == pytest.approx(16 * MS + 3.4 * MS, rel=5e-3)
    gaps = [b - a for a, b in itertools.pairwise(edges(trace, "n0"))]
    assert gaps == pytest.approx([16 * MS] * len(gaps), rel=1e-4) and len(gaps) >= 3


def test_conversion_takes_its_time_and_the_reset_pin_stops_everything():
    others = [("r", "logic_pattern", {"times": [0, 5e-4, 6e-4], "levels": "101"})]
    _, _, trace = desk("analog", "r.out u.reset", "u.pb0", "u.pd0", others=others, until=MS)
    marks = edges(trace, "n1")
    # 13 clocks of 125 kHz are 1664 cycles; the loop waits for the next edge of the divided clock, so every conversion takes 14 of them.
    assert [b - a for a, b in itertools.pairwise(marks[:3])] == pytest.approx([14 * 128 * CLOCK] * 2, abs=4 * CLOCK)
    assert not [t for t in marks if 5.01e8 < t < 6e8 or 6.02e8 < t < 7.9e8] and marks[-1] > 8.1e8


def test_program_files():
    line = ":100000000C9434000C943E000C943E000C943E0082"
    assert read_hex(line + "\n:00000001FF")[0] == 0x0C
    for text, words in ((line, "end record"), (line[:-1] + "3\n:00000001FF", "check sum"), ("hello", "no Intel HEX"), (":00000001FF", "empty"), ("elf:AAAA", "no ELF"), ("elf:%", "base64"),
                        (":0300000200807F00\n:01000000FFFF\n:00000001FF", "line 1"), (":020000021000EC\n:0100000000FF\n:00000001FF", "0x10000")):
        with pytest.raises(FileFault, match=words):
            read(text)
    with pytest.raises(CircuitError, match="end record"):
        make("atmega328p", "u", program=line)
    image, _, elf = read(PROGRAMS["debug"])
    assert elf.symbols["main"][2] == 2 and len(image) > 200
    raw = PROGRAMS["debug"]
    for cut in range(8, len(raw), 397):
        try:
            read(raw[:cut])
        except FileFault:
            pass


# ---- with a circuit -----------------------------------------------------------------------------------------------------------------------------------


def pins(*names):
    return [part(f"pin_{n}", "logic_pin", family="atmega328p", supply=5.0) for n in names]


def test_analog_input_of_a_divider():
    """5 V * 1100 / 4100 = 1.3415 V; times 1024 / 5 V is 274.7, so the result is 274 and its upper 8 bits are 68."""
    parts = [V(dc=5), part("A", "resistor", resistance=3000), part("B", "resistor", resistance=1100), part("u", "atmega328p", program=PROGRAMS["analog"]), *pins("pc0")]
    m = model(parts, ["V.p A.p", "A.n B.p pin_pc0.p", "V.n B.n pin_pc0.n g.t"], ["u.pc0 pin_pc0.d", *[f"u.pd{k}" for k in range(8)]], record=" ".join(f"u.pd{k}" for k in range(8)), stop_s=5e-4, relative_tolerance=1e-4)
    t, y, run = run_mixed(m)
    assert sum(int(y[k][-1]) << k for k in range(8)) == 68


def test_a_fan_of_pulses_through_a_filter():
    """Fast PWM with 192 of 256 through 1 kiloohm and 1 uF: the mean is 0.75 of the supply behind the output resistance."""
    parts = [part("u", "atmega328p", program=PROGRAMS["timers"]), *pins("pd5"), part("R", "resistor", resistance=1000), part("C", "capacitor", capacitance=1e-6)]
    m = model(parts, ["pin_pd5.p R.p", "R.n C.p", "pin_pd5.n C.n g.t"], ["u.pd5 pin_pd5.d"], record="C.v", stop_s=8e-3, relative_tolerance=1e-4)
    t, (v,), _ = run_mixed(m, start="given")
    last = t > 7e-3
    mean = np.trapezoid(v[last], t[last]) / (t[last][-1] - t[last][0])
    assert mean == pytest.approx(3.75 * (1 - math.exp(-7.5)), rel=2e-3)


def sts(address, value):
    """ldi r16, value and sts address, r16"""
    return [0xE000 | (value & 0xF0) << 4 | value & 15, 0x9300, address]


def sbi(address, bit, clear=False):
    return [(0x9800 if clear else 0x9A00) | address - 32 << 3 | bit]


class Bench(Outside):
    """All pins read high. The cycles at which the ADC takes its samples are noted."""

    def __init__(self):
        self.samples, self.chip = [], None

    def level(self, port, bit, whole=False):
        return 1

    def volts(self, channel):
        self.samples.append(self.chip.cycles)
        return 2.5


def bare(words):
    bench = Bench()
    bench.chip = chip = Chip(outside=bench)
    chip.load([b for w in words for b in (w & 255, w >> 8)], 0)
    return chip, bench


@pytest.mark.parametrize("pin", [0x23, 0x26, 0x29])
def test_one_bit_of_a_pin_register_toggles_one_output(pin):
    """sbi PINx toggles its own output although all pins read high; cbi writes a zero and does nothing."""
    chip, _ = bare([*sts(pin + 2, 0x82), *sbi(pin, 0), *sbi(pin, 1), *sbi(pin, 7, clear=True), *sbi(pin, 3), *sbi(pin, 3), 0xCFFF])
    chip.advance(40)
    assert chip.m[pin + 2] == 0x81


@pytest.mark.parametrize("register, name, every", [(0x35, 0, 7), (0x36, 1, 0x27), (0x37, 2, 7), (0x3B, "lines", 7), (0x3C, "changes", 3)])
def test_one_bit_of_a_flag_register_clears_one_flag(register, name, every):
    """A flag is cleared by writing a one. sbi must not clear those beside it, and cbi clears none."""
    def flags():
        return chip.timers[name].flags if isinstance(name, int) else getattr(chip, name)
    chip, _ = bare([*sbi(register, 1, clear=True), *sbi(register, 1), 0xCFFF])
    if isinstance(name, int):
        chip.timers[name].flags = every
    else:
        setattr(chip, name, every)
    chip.advance(2)
    assert flags() == every
    chip.advance(4)
    assert flags() == every & ~2


@pytest.mark.parametrize("source, setup, flag, period", [
    (3, [(0x44, 2), (0x47, 7), (0x45, 2)], (0x35, 1), 64), (4, [(0x45, 1)], (0x35, 0), 256), (5, [(0x89, 0), (0x88, 99), (0x8B, 0), (0x8A, 50), (0x81, 9)], (0x36, 2), 100),
    (6, [(0x80, 1), (0x81, 9)], (0x36, 0), 256), (7, [(0x81, 0x18), (0x87, 0), (0x86, 99), (0x81, 0x19)], (0x36, 5), 100)])
def test_a_timer_starts_conversions_without_any_interrupt(source, setup, flag, period):
    """Neither a mask nor a compare output is used. The program only clears the flag again, and each new flag starts one conversion."""
    words = [w for a, v in [*setup, (0x7B, source), (0x7A, 0xA0)] for w in sts(a, v)]
    chip, bench = bare([*words, *sbi(*flag), 0xCFFE])
    chip.advance(4000)
    gaps = {b - a for a, b in itertools.pairwise(bench.samples[1:])}
    assert gaps == {period} and len(bench.samples) == pytest.approx(4000 / period, abs=2)
    chip, bench = bare([*words, 0xCFFF])
    chip.advance(4000)
    assert len(bench.samples) == 1                                     # the flag stays up, so there is no second edge


def test_a_flag_from_before_starts_nothing_until_it_is_chosen():
    """A timer that has overflowed unnoticed is no new edge when the ADC is switched on; choosing a source whose flag is up is one."""
    chip, bench = bare([*sts(0x45, 1), *[0] * 400, *sts(0x7B, 5), *sts(0x7A, 0xA0), *[0] * 60, *sts(0x7B, 4), 0xCFFF])
    chip.advance(405 + 60)
    assert chip.synced(chip.timers[0]).flags & 1 and bench.samples == []
    chip.advance(700)
    assert len(bench.samples) == 1


def test_an_external_interrupt_starts_a_conversion_without_being_enabled():
    chip, bench = bare([*sts(0x69, 3), *sts(0x7B, 2), *sts(0x7A, 0xA0), 0xCFFF])
    chip.advance(50)
    assert chip.listens(2, 2) and bench.samples == []
    chip.input(2, 2, 0)
    chip.advance(100)
    assert bench.samples == []
    chip.input(2, 2, 1)
    chip.advance(200)
    assert len(bench.samples) == 1
    chip, _ = bare([*sts(0x7B, 1), *sts(0x7A, 0xA0), 0xCFFF])
    chip.advance(50)
    assert "ANALOG_COMPARATOR" in chip.notes


@pytest.mark.parametrize("give", [[0x9478], [0xE800, 0xBF0F], [0xE800, 0x9300, 0x5F], [0xE800, 0xE5AF, 0xE0B0, 0x930C]], ids=["sei", "out", "sts", "st"])
def test_a_pending_interrupt_is_served_however_the_program_allows_it(give):
    """sei, or writing bit 7 of SREG with out, sts or st, as at the end of a section that must not be disturbed."""
    words = [0xC000 + 9, *[0] * 9, *[0] * 10, *sts(0x3D, 1), *[0] * 5, *give, 0, 0xCFFF]
    words[2] = 0xCFFF                            # vector 1, INT0: stay here
    chip, _ = bare(words)
    chip.advance(4)
    chip.changes = 1
    chip.advance(17)
    assert chip.changes == 1 and not chip.s & 128
    chip.advance(80)
    assert chip.pc == 2 and chip.changes == 0 and not chip.s & 128


def test_the_processor_stands_still_after_the_instruction_that_uses_the_eeprom():
    """Chapter 12: 4 cycles for a read and 2 for the start of a write, beside those of the instruction."""
    chip, _ = bare([*sbi(0x3F, 2), *sbi(0x3F, 1), 0, 0xCFFF])
    chip.one()
    chip.one()
    assert chip.cycles == 2 + 2 + 2 and chip.m[0x3F] & 2
    chip, _ = bare([*sbi(0x3F, 2), *sbi(0x3F, 1), 0, 0xCFFF])
    chip.advance(6)
    assert (chip.cycles, chip.pc) == (6, 2)
    chip, _ = bare([*sbi(0x3F, 0), 0, 0xCFFF])
    chip.one()
    assert chip.cycles == 2 + 4


def hex_lines(words):
    data = [b for w in words for b in (w & 255, w >> 8)]
    out = []
    for at in range(0, len(data), 16):
        row = [len(data[at:at + 16]), at >> 8, at & 255, 0, *data[at:at + 16]]
        out.append(":" + bytes([*row, -sum(row) & 255]).hex())
    return "\n".join([*out, ":00000001FF"])


def pulses(words, pin="u.pd6", until=MS // 20, others=(), nodes=()):
    sim, trace = net([("u", "atmega328p", {"program": hex_lines(words)}), *others], pin, *nodes)
    sim.run(until)
    return [t // CLOCK for t in edges(trace, "n0")]


SLOW = {"rjmp": [0xCFFF], "call": [0x940E, 0, 0xCFFD], "memory": [0x9180, 0x0200, 0x9380, 0x0200, 0xCFFB], "peripheral": [0x9180, 0x0046, 0xB185, 0xB985, 0xCFFB]}


@pytest.mark.parametrize("slow", SLOW)
@pytest.mark.parametrize("top", [0, 1, 2, 4, 6])
def test_every_pulse_of_a_timer_comes_at_its_own_cycle(slow, top):
    """CTC without a prescaler toggles the pin every top + 1 cycles, whatever instruction is under way: jumps, calls, memory and registers of the same timer."""
    words = [w for a, v in ((0x2A, 0x40), (0x47, top), (0x44, 0x42), (0x45, 1)) for w in sts(a, v)]
    loop = list(SLOW[slow])
    if slow == "call":                            # call a place that only returns
        here = len(words)
        loop = [0xC001, 0x9508, 0x940E, here + 1, 0xCFFD]
    at = pulses([*words, *loop])
    gaps = {b - a for a, b in itertools.pairwise(at)}
    assert gaps == {top + 1} and len(at) == pytest.approx(800 / (top + 1), rel=0.06)


def test_a_pin_change_in_the_middle_of_an_instruction_is_captured_at_its_cycle():
    """Timer 1 counts cycles and captures the edge at PB0. All offsets within a loop of 8 cycles (call and ret) give the count of that cycle."""
    words = [w for a, v in ((0x81, 0x41),) for w in sts(a, v)]
    here = len(words)
    words += [0xC001, 0x9508, 0x940E, here + 1, 0xCFFD]
    seen = []
    for k in range(12):
        sim, _ = net([("u", "atmega328p", {"program": hex_lines(words)}), ("a", "logic_pattern", {"times": [0, (200 + k) * CLOCK * 1e-12], "levels": "01"})], "a.out u.pb0")
        sim.run(MS // 20)
        seen.append(next(p for p in sim.parts if p.path == "u").chip.timers[1].icr)
    assert {b - a for a, b in itertools.pairwise(seen)} == {1}


def test_what_is_not_modelled_is_told_however_short_the_run():
    """The chip runs 2 ms ahead, so a run of 100 us ends before it wakes. The note must not be lost, and one that lies behind the end must not be told."""
    for wait, told in ((1, ["ANALOG_COMPARATOR"]), (3000, [])):
        words = [0] * wait + [*sts(0x50, 8), 0xCFFF]
        sim, _ = net([("u", "atmega328p", {"program": hex_lines(words)})], "u.pb0")
        sim.run(100 * 10**6)
        sim.finish(100 * 10**6)
        assert [r["code"] for r in sim.reports] == told


@pytest.mark.parametrize("seed", range(30))
def test_a_jump_over_many_cycles_ends_where_single_cycles_end(seed):
    """Any mode, any registers, buffered or not: the count, its direction, the flags, the registers in use and the outputs are the same, however the time is cut into pieces."""
    from qe_circuit.digital.avr.timers import LARGE, SECOND, SHARED, SMALL, Prescaler, Timer
    rng = np.random.default_rng(seed)
    for _ in range(25):
        wide, outputs = bool(rng.integers(2)), bool(rng.integers(2))
        modes = LARGE if wide else SMALL
        number = int(rng.choice(list(modes)))
        control = number & 3 | (int(rng.integers(16)) << 4 if outputs else 0), (number & 12) << 1 if wide else (number & 4) << 1
        high = int(rng.choice([3, 20, 255, 1023 if wide else 255]))
        start, first, later = int(rng.integers(0, high + 1)), rng.integers(0, high + 1, 3).tolist(), rng.integers(0, high + 1, 3).tolist()
        moments = np.cumsum(rng.integers(1, 9000, 4)).tolist()
        ends = []
        for single in (False, True):
            t = Timer(1 if wide else 0, Prescaler(), modes, SHARED if wide else SECOND, wide)
            t.control_a(control[0], 0)
            t.icr = first[2]
            t.control_b(control[1] | 1, 0)
            t.set_count(start)
            for n in (0, 1):
                t.compare(n, first[n])
                if seed % 3:
                    t.ocr[n] = first[n]
            seen, now = [], 0
            for k, moment in enumerate(moments):
                while single and now < moment - 1:
                    now += 1
                    t.sync(now)
                now = moment
                t.sync(now)
                seen.append((t.count, t.up if t.kind > 2 and t.kind != 2 else None, t.flags, list(t.ocr), list(t.level)))
                if k == 1:                                  # new values in the middle of a period
                    t.compare(0, later[0])
                    t.compare(1, later[1])
                    t.flags = 0
            ends.append(seen)
        assert ends[0] == ends[1], (number, control, start, first, later, moments)


@pytest.mark.parametrize("divider", [1, 3, 5, 7])
def test_conversions_take_the_cycles_of_the_table(divider):
    """Clocks of the ADC from start to sample and to the end: first 13.5 and 25, normal 1.5 and 13, started by a source 2 and 13.5 (and 3 cycles to notice it), free running one after the other."""
    clock = 2 ** divider

    def ends(chip, until):
        out = []
        while chip.cycles < until:
            chip.m[0x7A] &= ~16
            chip.advance(chip.cycles + 1)
            if chip.m[0x7A] & 16:
                out.append(chip.cycles - 1)
        return out
    chip, bench = bare([*sts(0x7B, 0), *sts(0x7A, 0xE0 | divider), 0xCFFF])              # free running
    found = ends(chip, 25 * clock + 5 * 13 * clock + 20)
    assert {b - a for a, b in itertools.pairwise(found)} == {13 * clock} and found[0] - bench.samples[0] == 23 * clock // 2
    assert {e - s for s, e in zip(bench.samples[1:], found[1:], strict=False)} == {23 * clock // 2}
    chip, bench = bare([*sts(0x69, 3), *sts(0x7B, 2), *sts(0x7A, 0xA0 | divider), 0xCFFF])
    chip.adc_first = False
    chip.advance(37)                              # any place within a clock: the divider begins anew with the source
    chip.input(2, 2, 1)
    (end,) = ends(chip, 37 + 15 * clock + 10)
    assert bench.samples == [37 + 3 + 2 * clock] and end == 37 + 3 + 27 * clock // 2


def test_the_divider_of_the_adc_begins_when_it_is_switched_on():
    for wait in range(8):
        chip, bench = bare([*[0] * wait, *sts(0x7A, 0x83), 0, 0, *sts(0x7A, 0xC3), 0xCFFF])
        chip.advance(400)
        on = wait + 3                             # the last cycle of ldi and sts is the third
        start = on - 1 + 5
        first = on - 1 + math.ceil((start - (on - 1) + 1) / 8) * 8
        assert bench.samples == [first + 27 * 8 // 2]


def test_sleep_for_less_noise_starts_a_conversion():
    for mode, samples in ((3, 1), (1, 0)):
        chip, bench = bare([*sts(0x7A, 0x83), *sts(0x53, mode), 0x9588, 0xCFFF])
        chip.advance(400)
        assert len(bench.samples) == samples


def test_after_a_watchdog_reset_the_watchdog_stays_on_until_the_reason_is_cleared():
    """WDE is set as long as WDRF is. A program that does not know that is reset again and again, every 16 ms."""
    off = [*sts(0x60, 0x18), *sts(0x60, 0x00)]
    for first, lives in (([], 4), ([*sts(0x54, 0)], 1)):
        chip, _ = bare([*first, *off, 0xCFFF])
        chip.restart(8)
        resets, restart = [], chip.restart
        chip.restart = lambda flag, r=resets, go=restart, c=chip: (r.append(c.cycles), go(flag))
        chip.advance(round(3.5 * 16e-3 * 16e6))
        assert len(resets) == lives - 1


def test_serial_flags_by_the_data_sheet():
    """TXC stays until a one is written, not until the next byte; the ninth bit is there before the byte is read; a byte under way is finished when the transmitter is switched off."""
    chip, _ = bare([0xCFFF])
    chip.write(0xC1, 0x18)
    chip.m[0xC4] = 0
    chip.write(0xC6, 0x55)
    chip.advance(chip.cycles + 200)
    assert chip.m[0xC0] & 64
    chip.write(0xC6, 0x55)
    assert chip.m[0xC0] & 64 and not chip.m[0xC0] & 32
    chip.write(0xC0, 64)
    assert not chip.m[0xC0] & 64
    chip.advance(chip.cycles + 20)
    chip.write(0xC1, 0x10)
    assert chip.drive(2, 1) in "01"
    chip.advance(chip.cycles + 200)
    assert chip.drive(2, 1) == "Z" and chip.m[0xC0] & 64
    chip.rx = ((0x1AB, 0), (0x0CD, 0))
    assert chip.read(0xC1) & 2 and chip.read(0xC6) == 0xAB and not chip.read(0xC1) & 2 and chip.read(0xC6) == 0xCD


@pytest.mark.parametrize("sense, edge", [(1, "01"), (1, "10"), (2, "10"), (3, "01")])
@pytest.mark.parametrize("pin, flag", [("pd2", 1), ("pd3", 2)])
def test_an_edge_is_remembered_while_its_interrupt_is_off(sense, edge, pin, flag):
    """The flag rises with the edge, whether or not anybody listens. Later the program reads it, or allows the interrupt and is called at once."""
    setup = sts(0x69, sense * (1 if flag == 1 else 4))
    words = [*setup, *[0] * 40, 0xB30C, 0x9300, 0x0200, 0xCFFF]                    # in r16, EIFR and sts 0x0200, r16
    for quiet in (False, True):
        given = [("a", "logic_pattern", {"times": [0, 20 * CLOCK * 1e-12], "levels": edge[0] * 2 if quiet else edge})]
        sim, _ = net([("u", "atmega328p", {"program": hex_lines(words)}), *given], f"a.out u.{pin}")
        sim.run(MS // 50)
        sim.finish(MS // 50)
        chip = next(p for p in sim.parts if p.path == "u").chip
        assert chip.m[0x0200] == (0 if quiet else flag)


def test_pin_changes_are_remembered_by_the_mask_of_the_pin():
    """PCMSK chooses the pin, PCICR only whether the program is interrupted."""
    for mask, seen in ((1, 1), (2, 0)):
        words = [*sts(0x6B, mask), *[0] * 40, 0xB30B, 0x9300, 0x0200, 0xCFFF]         # in r16, PCIFR
        sim, _ = net([("u", "atmega328p", {"program": hex_lines(words)}), ("a", "logic_pattern", {"times": [0, 20 * CLOCK * 1e-12], "levels": "01"})], "a.out u.pb0")
        sim.run(MS // 50)
        sim.finish(MS // 50)
        assert next(p for p in sim.parts if p.path == "u").chip.m[0x0200] == seen


def test_a_reset_starts_a_program_again_after_a_fault():
    """SBIS PINB,0 jumps over a word that is no instruction, then loops. With PB0 low the program stops at that word; PB0 goes high and a reset
    pulse at 100 us starts it again, and now it loops without a fault. One report of the fault, not one more at the reset."""
    program = hex_lines([0x9B18, 0xFFFF, 0xCFFF])
    parts = [("u", "atmega328p", {"program": program}), ("b", "logic_pattern", {"times": [0, 50e-6], "levels": "01"}), ("r", "logic_pattern", {"times": [0, 100e-6, 101e-6], "levels": "101"})]
    sim, _ = net(parts, "b.out u.pb0", "r.out u.reset")
    u = next(p for p in sim.parts if p.path == "u")
    sim.run(20 * 10**6)
    assert u.stopped and u.fault.code == "ILLEGAL_INSTRUCTION"
    sim.run(300 * 10**6)
    assert not u.stopped and u.fault is None and u.chip.pc == 2 and [r["code"] for r in sim.reports] == ["ILLEGAL_INSTRUCTION"]
