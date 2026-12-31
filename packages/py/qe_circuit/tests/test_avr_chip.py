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
