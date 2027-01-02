"""Processor core of the ATmega328P (WP-6.39) against avr8js 0.21.2 and against sums by hand.

The answers of avr8js are stored in data/avr8js-reference.json and were made by data/make_avr8js_reference.mjs.
"""
import json
from pathlib import Path

import pytest
from qe_circuit.digital.avr.core import DATA_END, FLASH_WORDS, SREG, Core, Halt

REFERENCE = json.loads((Path(__file__).parent / "data" / "avr8js-reference.json").read_text(encoding="utf-8"))
M32 = 0xFFFFFFFF

# Four differences to avr8js 0.21.2, settled with the manual (DS40002198). They are left out of the comparison and tested below by the rule of the manual.
#   half carry: avr8js takes bit 0 of the formula where the manual takes bit 3, and sbiw does not touch this flag at all
#   fmulsu: avr8js turns the zero flag round
#   cbi: 2 cycles on this processor
#   st -x with r26 or r27 as the value: the manual leaves the result open
HALF_CARRY = {"add", "adc", "sub", "sbc", "cp", "cpc", "cpi", "sbci", "subi", "neg", "sbiw"}


def numbers(seed):
    """xorshift32, the same as in the script that made the reference."""
    s = ((seed + 1) * 2654435761 & M32) ^ 0x5BD1E995 or 1

    def step():
        nonlocal s
        s ^= s << 13 & M32
        s ^= s >> 17
        s ^= s << 5 & M32
        return s
    for _ in range(4):
        step()
    return step


def prepare(core, rand):
    data = [rand() >> 24 for _ in range(DATA_END)]
    for p in (26, 28, 30):
        a = 0x140 + (rand() >> 8) % 0x700 if (rand() >> 8) % 8 else 2 + (rand() >> 8) % 0xA0
        data[p], data[p + 1] = a & 255, a >> 8
    for _ in range(4):
        to = (rand() >> 8) % 26
        data[to] = data[(rand() >> 8) % 26]
    for _ in range(4):
        to = (rand() >> 8) % 26
        data[to] = [0, 1, 127, 128, 255][(rand() >> 8) % 5]
    core.sp = 0x200 + (rand() >> 8) % 0x600
    data[0x5D], data[0x5E] = core.sp & 255, core.sp >> 8
    core.s = data[SREG] = rand() >> 24
    core.m[:] = data


def picture(core):
    out = core.m[:]
    out[0x5D], out[0x5E], out[SREG] = core.sp & 255, core.sp >> 8, core.s
    return out


@pytest.mark.parametrize("kind", range(len(REFERENCE["kinds"])), ids=[k[0] for k in REFERENCE["kinds"]])
def test_every_instruction_with_random_operands(kind):
    name, fixed, mask = REFERENCE["kinds"][kind]
    for n, answer in enumerate(REFERENCE["cases"][kind * 24:(kind + 1) * 24]):
        rand = numbers(answer[0])
        core = Core()
        core.flash[:] = [0] * FLASH_WORDS
        for _ in range(64):
            at = (rand() >> 8) % FLASH_WORDS
            core.flash[at] = rand() >> 16
        pc = 200 + (rand() >> 8) % 0x3E00
        core.flash[pc] = fixed | (rand() >> 16 & ~mask & 0xFFFF)
        core.flash[pc + 1] = rand() >> 16 if kind % 2 or n % 3 else 0x9000
        if name in ("lds", "sts"):
            core.flash[pc + 1] = 0x100 + (rand() >> 8) % 0x800
        if name in ("jmp", "call"):
            core.flash[pc + 1] &= 0x3FFF
        prepare(core, rand)
        core.pc = pc
        before = picture(core)
        core.one()
        after = picture(core)
        changes = [x for a in range(DATA_END) if after[a] != before[a] for x in (a, after[a])]
        want, found = dict(zip(answer[3::2], answer[4::2], strict=True)), dict(zip(changes[::2], changes[1::2], strict=True))
        blind = 0x20 if name in HALF_CARRY else 0x02 if name == "fmulsu" else 0
        flags = [d.pop(SREG, before[SREG]) & ~blind for d in (want, found)]
        if name == "st_mx" and core.flash[pc] >> 4 & 31 in (26, 27):
            continue
        assert found == want and flags[0] == flags[1], f"case {n}, instruction {core.flash[pc]:#06x}"
        assert (core.pc, core.cycles) == (answer[1], 2 if name == "cbi" else answer[2])


def test_translated_runs_agree_with_avr8js_and_with_single_steps():
    kinds = {k[0]: k[1:] for k in REFERENCE["kinds"]}
    for seed, pc, cycles, flags, registers in REFERENCE["programs"]:
        cores = []
        for _ in range(2):
            rand, core = numbers(seed), Core()
            core.flash[:] = [0] * FLASH_WORDS
            for k in range(120):
                fixed, mask = kinds[REFERENCE["straight"][(rand() >> 8) % len(REFERENCE["straight"])]]
                core.flash[k] = fixed | (rand() >> 16 & ~mask & 0xFFFF)
            prepare(core, rand)
            cores.append(core)
        cores[0].run(cycles)
        for _ in range(120):
            cores[1].one()
        for core in cores:
            assert (core.pc, core.cycles, core.s & 0xC1, bytes(core.m[:32]).hex()) == (pc, cycles, flags & 0xC1, registers), seed
        assert cores[0].m == cores[1].m and cores[0].s == cores[1].s


# ---- by hand -----------------------------------------------------------------------------------------------------------------------------------


def program(*words):
    core = Core()
    core.flash[: len(words)] = words
    return core


def test_half_carry_and_the_other_flags_by_the_rule_of_the_manual():
    """All flags of add, adc, sub and sbc for many pairs, from whole numbers instead of from formulas for bits."""
    for a in range(0, 256, 7):
        for b in range(0, 256, 5):
            for carry in (0, 1):
                for word, sign, uses in ((0x0F01, 1, 0), (0x1F01, 1, 1), (0x1B01, -1, 0), (0x0B01, -1, 1)):
                    core = program(word)                    # d = r16, r = r17
                    core.m[16], core.m[17], core.s = a, b, carry | 2
                    core.one()
                    c = carry * uses
                    whole, small = a + sign * (b + c), a % 16 + sign * (b % 16 + c)
                    signed = (a ^ 128) - 128 + sign * ((b ^ 128) - 128 + c)
                    y = whole % 256
                    n, v = y >> 7, not -128 <= signed <= 127
                    z = y == 0               # sbc keeps a zero flag that was set, and it was
                    assert core.m[16] == y and core.s == ((not 0 <= small < 16) << 5 | (n ^ v) << 4 | v << 3 | n << 2 | z << 1 | (not 0 <= whole < 256)), (a, b, carry, hex(word))


def test_sbiw_leaves_the_half_carry_and_fmulsu_sets_zero_for_zero():
    core = program(0x9701, 0x0388)                         # sbiw r24, 1; fmulsu r16, r16
    core.s = 0x20
    core.one()
    assert core.s & 0x20 and core.m[24:26] == [255, 255] and core.s & 1
    core.one()
    assert core.s & 3 == 2


def test_a_waiting_loop_takes_the_cycles_of_the_manual():
    """ldi r24, 0; ldi r25, 0x10; sbiw r24, 1; brne back; break. A round is 2 + 2 cycles, the last one 2 + 1."""
    core = program(0xE080, 0xE190, 0x9701, 0xF7F1, 0x9598)
    core.run(10**6)
    assert core.broken and core.cycles == 2 + 0x1000 * 4 - 1 + 1 and core.pc == 5
    core = program(0xE080, 0xE190, 0x9701, 0xF7F1, 0x9598)
    core.run(5001)                                      # stops at the asked instant, to the instruction
    assert 5001 <= core.cycles <= 5002


def test_call_and_return_keep_the_stack():
    core = program(0x940E, 0x0004, 0x9598, 0x0000, 0x9508)
    core.run(100)
    assert core.broken and core.sp == DATA_END - 1 and core.cycles == 4 + 4 + 1 and core.m[DATA_END - 2:] == [0, 2]


def test_sei_holds_interrupts_back_for_one_instruction():
    core = program(0x9478, 0x0000)
    core.one()
    assert core.s == 128 and core.hold == 1


def test_what_is_no_instruction_stops_with_its_address():
    core = program(0x0000, 0xFFFF)
    with pytest.raises(Halt) as found:
        core.run(10)
    assert (found.value.code, found.value.pc) == ("ILLEGAL_INSTRUCTION", 1)


def test_addresses_behind_the_memory_are_remembered():
    core = program(0x9180, 0x0A00)                     # lds r24, 0x0a00
    core.one()
    assert core.m[24] == 0 and core.asked == {0x0A00}


def test_every_word_is_either_an_instruction_or_refused():
    core, seen = Core(), {}
    for word in range(0x10000):
        core.flash[0] = word
        name = core.step_at(0).name
        seen[name] = seen.get(name, 0) + 1
    # Words without a meaning, counted from the opcode table of the manual for this processor.
    assert seen["mul"] == seen["add"] == 1024 and seen["ldi"] == 4096 and seen["movw"] == 256 and seen["sei"] == seen["cli"] == 1
    assert seen["ret"] == seen["reti"] == seen["sleep"] == seen["break"] == seen["wdr"] == seen["spm"] == seen["ijmp"] == seen["icall"] == 1


EDGES = (0, 1, 2, 7, 8, 9, 15, 16, 17, 0x55, 0x7E, 0x7F, 0x80, 0x81, 0xAA, 0xEF, 0xF0, 0xF8, 0xFE, 0xFF)
BEFORE = (0, 1, 2, 3, 0xFC, 0xFD, 0xFE, 0xFF)


def by_the_rule(name, a, b, s):
    """(result, flags) from whole numbers. Flags that an instruction leaves alone stay as they were: AVR Instruction Set Manual, section 5."""
    c, h = s & 1, None
    s8 = lambda v: (v ^ 128) - 128  # noqa: E731
    kind, uses = {"add": ("+", 0), "adc": ("+", 1), "sub": ("-", 0), "subi": ("-", 0), "cp": ("-", 0), "cpi": ("-", 0), "sbc": ("-", 1), "sbci": ("-", 1), "cpc": ("-", 1), "neg": ("-", 0)}.get(name, ("", 0))
    if kind:
        sign = 1 if kind == "+" else -1
        if name == "neg":
            a, b = 0, a
        whole, small, true = a + sign * (b + uses * c), a % 16 + sign * (b % 16 + uses * c), s8(a) + sign * (s8(b) + uses * c)
        y, h, v, c = whole % 256, not 0 <= small < 16, not -128 <= true <= 127, not 0 <= whole < 256
    elif name in ("inc", "dec"):
        true = s8(a) + (1 if name == "inc" else -1)
        y, v = true % 256, not -128 <= true <= 127
    elif name in ("lsr", "asr", "ror"):
        y, c = a // 2 + {"lsr": 0, "asr": a & 128, "ror": 128 * c}[name], a % 2
        v = (y > 127) != bool(c)
    else:
        y, v = {"and": a & b, "andi": a & b, "or": a | b, "ori": a | b, "eor": a ^ b, "com": 255 - a}[name], False
        c = 1 if name == "com" else c
    n, z = y > 127, y == 0
    if name in ("sbc", "sbci", "cpc"):
        z = z and bool(s & 2)
    h = bool(s & 32) if h is None else h
    return a if name in ("cp", "cpi", "cpc") else y, s & 0xC0 | h << 5 | (n != v) << 4 | v << 3 | n << 2 | z << 1 | int(c)


@pytest.mark.parametrize("name, word", [("add", 0x0F01), ("adc", 0x1F01), ("sub", 0x1B01), ("sbc", 0x0B01), ("cp", 0x1701), ("cpc", 0x0701), ("and", 0x2301), ("or", 0x2B01), ("eor", 0x2701),
                                        ("subi", 0x5000), ("sbci", 0x4000), ("cpi", 0x3000), ("andi", 0x7000), ("ori", 0x6000),
                                        ("com", 0x9500), ("neg", 0x9501), ("inc", 0x9503), ("dec", 0x950A), ("asr", 0x9505), ("lsr", 0x9506), ("ror", 0x9507)])
def test_all_flags_after_all_flags(name, word):
    """Every instruction that counts, at the edges of its numbers and from different flags before: the zero flag set and not, carry, half carry."""
    constant, single = name in ("subi", "sbci", "cpi", "andi", "ori"), word >> 8 == 0x95
    for b in (0,) if single else EDGES:
        core = program(word | (b & 0xF0) << 4 | b & 15 if constant else word)
        for a in EDGES:
            for s in BEFORE:
                core.pc, core.m[16], core.m[17], core.s = 0, a, b, s
                core.one()
                want = by_the_rule(name, a, b, s)
                assert (core.m[16], core.s) == want, f"{name} {a:#x}, {b:#x} with flags {s:#04x}: {core.m[16]:#x} {core.s:#04x} instead of {want[0]:#x} {want[1]:#04x}"


@pytest.mark.parametrize("word, sign", [(0x9601, 1), (0x96CF, 1), (0x9701, -1), (0x97CF, -1)])
def test_flags_of_adding_to_a_pair(word, sign):
    """adiw and sbiw on r25:r24, with 1 and with 63."""
    k = word & 15 | word >> 2 & 48
    core = program(word)
    for a in (0, 1, 62, 63, 64, 255, 256, 0x7FC0, 0x7FC1, 0x7FFE, 0x7FFF, 0x8000, 0x8001, 0x803E, 0x803F, 0xFFC0, 0xFFC1, 0xFFFF):
        for s in BEFORE:
            core.pc, core.m[24], core.m[25], core.s = 0, a & 255, a >> 8, s
            core.one()
            whole, true = a + sign * k, (a ^ 0x8000) - 0x8000 + sign * k
            y = whole % 65536
            n, v = y > 0x7FFF, not -0x8000 <= true <= 0x7FFF
            assert core.m[24] | core.m[25] << 8 == y and core.s == s & 0xE0 | (n != v) << 4 | v << 3 | n << 2 | (y == 0) << 1 | (not 0 <= whole < 65536), (a, s)
