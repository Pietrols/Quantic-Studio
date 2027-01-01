"""Processor core of the ATmega328P (WP-6.39): instructions, flags, memories and exact cycle counts.

Instructions and cycles: AVR Instruction Set Manual, Microchip DS40002198, section 5, column AVRe, for a program counter of 16 bits.

Speed in Python comes from translation. A run of instructions without a branch and without access to a peripheral becomes one Python
function; flags that the next instruction overwrites anyway are not computed. Whatever needs an exact instant (an interrupt, a pin, a timer)
is done one instruction at a time. Both ways are made from the same text, so they cannot differ in what an instruction does.

    m    data memory: registers 0 to 31, peripherals 32 to 255, memory from 256 on
    s    status register, bits I T H S V N Z C from 7 down to 0
"""
from __future__ import annotations

FLASH_WORDS = 0x4000
DATA_END = 0x900            # first address behind the memory
SPL, SPH, SREG = 0x5D, 0x5E, 0x5F
LONGEST = 40                # most instructions in one function
ALL = 0xFF

# Z, N and S of a byte while V is 0. Turning V on also turns S, which is N xor V: that is the mask 0x18.
ZNS = [(2 if y == 0 else 0) | (0x14 if y > 127 else 0) for y in range(256)]


class Halt(Exception):
    """The program did something that a real part does not define."""

    def __init__(self, code, message, pc):
        super().__init__(message)
        self.code, self.message, self.pc = code, message, pc


class Step:
    """One decoded instruction as Python text. `use` and `set` are flag masks; `flags` is a line that may be left out when nobody needs it."""
    __slots__ = ("body", "cycles", "data", "end", "flags", "io", "name", "quick", "set", "use", "words")

    def __init__(self, name, body=(), flags=None, sets=0, uses=0, cycles=1, words=1, io=None, end=None, data=False, quick=None):
        self.name, self.body, self.flags, self.set, self.use, self.cycles, self.words = name, list(body), flags, sets, uses, cycles, words
        self.io = io            # address in the peripheral range, when it is known from the text
        self.end = end          # lines that set cpu.pc and add cycles beyond `cycles`; a branch, jump, call or skip
        self.data = data        # "p" or "stack": an address that is known only when it runs
        self.quick = quick      # the same work for an address in the memory proper; its first line computes the address


HSVNZC, SVNZC, SVNZ, ZC = 0x3F, 0x1F, 0x1E, 0x03
ADD = "s = s & 0xC0 | ((a ^ b ^ x) & 16) << 1 | x >> 8 | (Z[y] ^ 24 if (a ^ y) & (b ^ y) & 128 else Z[y])"
SUB = "s = s & 0xC0 | ((a ^ b ^ x) & 16) << 1 | x >> 8 & 1 | (Z[y] ^ 24 if (a ^ b) & (a ^ y) & 128 else Z[y])"
SBC = "s = s & 0xC0 | ((a ^ b ^ x) & 16) << 1 | x >> 8 & 1 | (Z[y] ^ 24 if (a ^ b) & (a ^ y) & 128 else Z[y]) & (s | 0xFD)"        # Z stays only if it was set
LOGIC = "s = s & 0xE1 | Z[y]"
SHIFT = "s = s & 0xE0 | a & 1 | Z[y] & 6 | (8 if (y >> 7 ^ a) & 1 else 0) | (a & 1) << 4"        # V = N xor C, so S = N xor V = C


def word(d):
    return f"m[{d}] | m[{d + 1}] << 8"


def back(d):
    return [f"m[{d}] = w & 255", f"m[{d + 1}] = w >> 8"]


def signed(k, bits):
    return k - (1 << bits) if k >> bits - 1 else k


def target(pc, k):
    return (pc + k) % FLASH_WORDS


def decode(flash, pc):
    """The instruction at a word address."""
    op, second = flash[pc], flash[(pc + 1) % FLASH_WORDS]
    d, r = op >> 4 & 31, op & 15 | op >> 5 & 16
    dh, k8 = 16 + (op >> 4 & 15), op >> 4 & 0xF0 | op & 15
    top, six = op >> 12, op >> 10
    after = (pc + 1) % FLASH_WORDS

    def arithmetic(name, right, carry, keep, flags, d=d):
        sign = "+" if flags is ADD else "-"
        body = [f"a = m[{d}]; b = {right}", f"x = a {sign} b" + (f" {sign} (s & 1)" if carry else ""), "y = x & 255"]
        return Step(name, body + ([f"m[{d}] = y"] if keep else []), flags, HSVNZC, (1 if carry else 0) | (2 if flags is SBC else 0))

    def logic(name, text, d=d):
        return Step(name, [f"y = {text}", f"m[{d}] = y"], LOGIC, SVNZ)

    def skip(name, condition, cycles=1, **more):
        """Skips one or two words; each word skipped costs a cycle."""
        long = is_long(flash[after])
        over = target(pc, 3 if long else 2)
        return Step(name, [], cycles=cycles, end=[f"if {condition}:", f"    cpu.pc = {over}; c += {2 if long else 1}", "else:", f"    cpu.pc = {after}"], **more)

    if op == 0:
        return Step("nop")
    if six == 0b000011:
        return arithmetic("add", f"m[{r}]", False, True, ADD)
    if six == 0b000111:
        return arithmetic("adc", f"m[{r}]", True, True, ADD)
    if six == 0b000110:
        return arithmetic("sub", f"m[{r}]", False, True, SUB)
    if six == 0b000010:
        return arithmetic("sbc", f"m[{r}]", True, True, SBC)
    if six == 0b000101:
        return arithmetic("cp", f"m[{r}]", False, False, SUB)
    if six == 0b000001:
        return arithmetic("cpc", f"m[{r}]", True, False, SBC)
    if six == 0b000100:
        return skip("cpse", f"m[{d}] == m[{r}]")
    if six == 0b001000:
        return logic("and", f"m[{d}] & m[{r}]")
    if six == 0b001001:
        return logic("eor", f"m[{d}] ^ m[{r}]")
    if six == 0b001010:
        return logic("or", f"m[{d}] | m[{r}]")
    if six == 0b001011:
        return Step("mov", [f"m[{d}] = m[{r}]"])
    if top == 3:
        return arithmetic("cpi", str(k8), False, False, SUB, dh)
    if top == 4:
        return arithmetic("sbci", str(k8), True, True, SBC, dh)
    if top == 5:
        return arithmetic("subi", str(k8), False, True, SUB, dh)
    if top == 6:
        return logic("ori", f"m[{dh}] | {k8}", dh)
    if top == 7:
        return logic("andi", f"m[{dh}] & {k8}", dh)
    if top == 14:
        return Step("ldi", [f"m[{dh}] = {k8}"])
    if op >> 8 == 0x01:
        a, b = (op >> 4 & 15) * 2, (op & 15) * 2
        return Step("movw", [f"m[{a}] = m[{b}]; m[{a + 1}] = m[{b + 1}]"])
    if op >> 8 in (0x02, 0x03):
        return multiply(op)
    if top in (8, 10):                                   # ldd and std with a displacement, which may be 0
        q = op & 7 | op >> 7 & 24 | op >> 8 & 32
        base = 28 if op & 8 else 30
        name = ("std y" if op & 8 else "std z") if op & 0x200 else ("ldd y" if op & 8 else "ldd z")
        return memory(name, d, f"({word(base)}) + {q} & 65535" if q else word(base), bool(op & 0x200))
    if op >> 9 in (0b1001000, 0b1001001):
        return load_store(op, d, second)
    if op >> 9 == 0b1001010:
        found = one_operand(op, d, second, pc, after)
        if found:
            return found
    if op >> 8 in (0x96, 0x97):
        p, k = 24 + (op >> 4 & 3) * 2, op & 15 | op >> 2 & 48
        if op >> 8 == 0x96:
            return Step("adiw", [f"v = {word(p)}", f"w = v + {k} & 65535", *back(p)],
                        "s = s & 0xE0 | (1 if v & ~w & 32768 else 0) | (2 if w == 0 else 0) | (4 if w & 32768 else 0) | (8 if w & ~v & 32768 else 0); "
                        "s |= (s << 2 ^ s << 1) & 16", SVNZC, 0, 2)
        return Step("sbiw", [f"v = {word(p)}", f"w = v - {k} & 65535", *back(p)],
                    "s = s & 0xE0 | (1 if w & ~v & 32768 else 0) | (2 if w == 0 else 0) | (4 if w & 32768 else 0) | (8 if v & ~w & 32768 else 0); s |= (s << 2 ^ s << 1) & 16", SVNZC, 0, 2)
    if op >> 8 in (0x98, 0x99, 0x9A, 0x9B):
        address, bit = 32 + (op >> 3 & 31), 1 << (op & 7)
        if op >> 8 == 0x98:
            return Step("cbi", [f"cpu.write_bit({address}, {bit}, 0)"], cycles=2, io=address)
        if op >> 8 == 0x9A:
            return Step("sbi", [f"cpu.write_bit({address}, {bit}, 1)"], cycles=2, io=address)
        return skip("sbis" if op >> 8 == 0x9B else "sbic", f"cpu.read_bit({address}, {op & 7})" if op >> 8 == 0x9B else f"not cpu.read_bit({address}, {op & 7})", io=address)
    if top == 11:
        address = 32 + (op & 15 | op >> 5 & 48)
        if op & 0x800:
            return Step("out", [f"cpu.write({address}, m[{d}])"], io=address)
        return Step("in", [f"m[{d}] = cpu.read({address})"], io=address)
    if top == 12:
        return Step("rjmp", cycles=2, end=[f"cpu.pc = {target(pc, 1 + signed(op & 0xFFF, 12))}"])
    if top == 13:
        return Step("rcall", call(after), cycles=3, end=[f"cpu.pc = {target(pc, 1 + signed(op & 0xFFF, 12))}"], data="stack")
    if op >> 11 == 0b11110:
        bit, clear = 1 << (op & 7), op >> 10 & 1
        there = target(pc, 1 + signed(op >> 3 & 127, 7))
        return Step("brbc" if clear else "brbs", uses=ALL, end=[f"if {'not ' if clear else ''}s & {bit}:", f"    cpu.pc = {there}; c += 1", "else:", f"    cpu.pc = {after}"])
    if op >> 9 == 0b1111100 and not op & 8:
        return Step("bld", [f"m[{d}] = m[{d}] | {1 << (op & 7)} if s & 64 else m[{d}] & {255 ^ 1 << (op & 7)}"], uses=64)
    if op >> 9 == 0b1111101 and not op & 8:
        return Step("bst", [], f"s = s | 64 if m[{d}] & {1 << (op & 7)} else s & 191", 64)
    if op >> 9 == 0b1111110 and not op & 8:
        return skip("sbrc", f"not m[{d}] & {1 << (op & 7)}")
    if op >> 9 == 0b1111111 and not op & 8:
        return skip("sbrs", f"m[{d}] & {1 << (op & 7)}")
    return Step("illegal", [f"raise Halt('ILLEGAL_INSTRUCTION', 'The word {op:#06x} is no instruction of this processor', {pc})"], io=-1)


def is_long(op):
    """lds, sts, jmp and call take two words."""
    return op & 0xFC0F == 0x9000 or op & 0xFE0C == 0x940C


def multiply(op):
    if op >> 8 == 2:
        d, r, name, a, b = 16 + (op >> 4 & 15), 16 + (op & 15), "muls", True, True
    else:
        d, r = 16 + (op >> 4 & 7), 16 + (op & 7)
        name, a, b = {0: ("mulsu", True, False), 8: ("fmul", False, False), 0x80: ("fmuls", True, True), 0x88: ("fmulsu", True, False)}[op & 0x88]
    return product(name, d, r, a, b)


def product(name, d, r, a, b):
    def value(n, is_signed):
        return f"(m[{n}] ^ 128) - 128" if is_signed else f"m[{n}]"
    shift = name[0] == "f"
    return Step(name, [f"v = ({value(d, a)}) * ({value(r, b)}) & 65535", "w = v << 1 & 65535" if shift else "w = v", *back(0)], "s = s & 0xFC | v >> 15 | (0 if w else 2)", ZC, 0, 2)


def call(after):
    """The return address goes to the stack, low byte first, so that it lies high byte first in memory order."""
    return ["p = cpu.sp", f"cpu.push({after & 255}); cpu.push({after >> 8})"]


POINTERS = {0x1: ("z+", 30), 0x2: ("-z", 30), 0x9: ("y+", 28), 0xA: ("-y", 28), 0xC: ("x", 26), 0xD: ("x+", 26), 0xE: ("-x", 26)}


def memory(name, d, address, store, before=(), after=(), words=1):
    full = f"cpu.write(p, m[{d}])" if store else f"m[{d}] = cpu.read(p)"
    quick = f"m[p] = m[{d}]" if store else f"m[{d}] = m[p]"
    return Step(name, [f"p = {address}", *before, full, *after], cycles=2, words=words, data="p", quick=[f"p = {address}", *before, quick, *after])


def load_store(op, d, second):
    store, how = op >> 9 & 1, op & 15
    if how == 0:
        name, plain = ("sts", 32 <= second < 256) if store else ("lds", 32 <= second < 256)
        step = memory(name, d, str(second), bool(store), words=2)
        step.data = False
        step.io = second if plain else -1 if second >= DATA_END else None
        return step
    if how == 15:
        return Step("push", [f"cpu.push(m[{d}])"], cycles=2, data="stack") if store else Step("pop", [f"m[{d}] = cpu.pop()"], cycles=2, data="stack")
    if how in POINTERS:
        text, base = POINTERS[how]
        name = ("st " if store else "ld ") + text
        if text[-1] == "+":
            return memory(name, d, word(base), bool(store), after=[f"m[{base}] = p + 1 & 255; m[{base + 1}] = p + 1 >> 8 & 255"])
        if text[0] == "-":
            return memory(name, d, f"({word(base)}) - 1 & 65535", bool(store), before=[f"m[{base}] = p & 255; m[{base + 1}] = p >> 8"])
        return memory(name, d, word(base), bool(store))
    if not store and how in (4, 5):
        body = [f"p = {word(30)}", f"m[{d}] = f[p >> 1 & {FLASH_WORDS - 1}] >> ((p & 1) << 3) & 255"]
        return Step("lpm z+" if how == 5 else "lpm z", body + (["m[30] = p + 1 & 255; m[31] = p + 1 >> 8 & 255"] if how == 5 else []), cycles=3)
    return Step("illegal", [f"raise Halt('ILLEGAL_INSTRUCTION', 'The word {op:#06x} is no instruction of this processor', cpu.pc)"], io=-1)


def one_operand(op, d, second, pc, after):
    low = op & 15
    a = f"a = m[{d}]"
    if low == 0:
        return Step("com", [f"y = 255 - m[{d}]", f"m[{d}] = y"], "s = s & 0xE0 | 1 | Z[y]", SVNZC)
    if low == 1:
        return Step("neg", [f"b = m[{d}]; a = 0", "x = -b", "y = x & 255", f"m[{d}] = y"], SUB, HSVNZC)
    if low == 2:
        return Step("swap", [a, f"m[{d}] = a >> 4 | a << 4 & 240"])
    if low == 3:
        return Step("inc", [f"y = m[{d}] + 1 & 255", f"m[{d}] = y"], "s = s & 0xE1 | (Z[y] ^ 24 if y == 128 else Z[y])", SVNZ)
    if low == 5:
        return Step("asr", [a, "y = a >> 1 | a & 128", f"m[{d}] = y"], SHIFT, SVNZC)
    if low == 6:
        return Step("lsr", [a, "y = a >> 1", f"m[{d}] = y"], SHIFT, SVNZC)
    if low == 7:
        return Step("ror", [a, "y = a >> 1 | (s & 1) << 7", f"m[{d}] = y"], SHIFT, SVNZC, 1)
    if low == 10:
        return Step("dec", [f"y = m[{d}] - 1 & 255", f"m[{d}] = y"], "s = s & 0xE1 | (Z[y] ^ 24 if y == 127 else Z[y])", SVNZ)
    if low in (12, 13):
        return Step("jmp", cycles=3, words=2, end=[f"cpu.pc = {second % FLASH_WORDS}"])
    if low in (14, 15):
        return Step("call", call((pc + 2) % FLASH_WORDS), cycles=4, words=2, end=[f"cpu.pc = {second % FLASH_WORDS}"], data="stack")
    if low == 8:
        if op & 0x100 == 0:
            bit = 1 << (op >> 4 & 7)
            if bit == 128:                                 # sei and cli decide about interrupts, so they stand alone
                return Step("cli" if op & 0x80 else "sei", [f"s = s {'& 127' if op & 0x80 else '| 128'}", *([] if op & 0x80 else ["cpu.hold = 1"])], uses=ALL, end=[f"cpu.pc = {after}"])
            return Step("bclr" if op & 0x80 else "bset", [], f"s = s & {255 ^ bit}" if op & 0x80 else f"s = s | {bit}", bit)
        special = {0x9508: ("ret", 4), 0x9518: ("reti", 4), 0x9588: ("sleep", 1), 0x9598: ("break", 1), 0x95A8: ("wdr", 1), 0x95C8: ("lpm", 3), 0x95E8: ("spm", 1)}.get(op)
        if special:
            name, cycles = special
            if name in ("ret", "reti"):
                body = ["t = cpu.pop() << 8; t |= cpu.pop()"] + (["s |= 128; cpu.hold = 1"] if name == "reti" else [])
                return Step(name, body, cycles=cycles, uses=ALL, end=[f"cpu.pc = t & {FLASH_WORDS - 1}"], data="stack")
            if name == "lpm":
                return Step("lpm", [f"p = {word(30)}", f"m[0] = f[p >> 1 & {FLASH_WORDS - 1}] >> ((p & 1) << 3) & 255"], cycles=3)
            return Step(name, [f"cpu.special({name!r})"], cycles=cycles, io=-1)
    if op == 0x9409:
        return Step("ijmp", cycles=2, end=[f"cpu.pc = ({word(30)}) & {FLASH_WORDS - 1}"])
    if op == 0x9509:
        return Step("icall", call(after), cycles=3, end=[f"cpu.pc = ({word(30)}) & {FLASH_WORDS - 1}"], data="stack")
    return None


def mul(op):
    return product("mul", op >> 4 & 31, op & 15 | op >> 5 & 16, False, False)


class Core:
    """Registers, memory and the running of translated functions. Peripherals hang on `reads` and `writes`: {address: function}."""

    def __init__(self):
        self.flash = [0xFFFF] * FLASH_WORDS
        self.m = [0] * DATA_END
        self.reads, self.writes = {}, {}
        self.fast, self.single = {}, {}
        self.stops = frozenset()        # places where a debugger may stop; no translated run goes across them
        self.asked = set()              # addresses outside the memory that the program touched
        self.start()

    def start(self):
        """After a reset. The stack pointer starts at the end of the memory."""
        self.pc, self.s, self.sp, self.cycles, self.hold = 0, 0, DATA_END - 1, 0, 0
        self.asleep = self.broken = False

    def load(self, image, at=0):
        """Puts bytes into the flash from a byte address on."""
        if at < 0 or at + len(image) > 2 * FLASH_WORDS:
            raise Halt("FLASH_SIZE", f"The program needs {at + len(image)} bytes, the flash has {2 * FLASH_WORDS}", 0)
        for k, byte in enumerate(image, at):
            old = self.flash[k >> 1]
            self.flash[k >> 1] = old & 0xFF | byte << 8 if k & 1 else old & 0xFF00 | byte
        self.fast.clear()
        self.single.clear()

    # ---- data space ---------------------------------------------------------------------------------------------------------------------

    def read(self, a):
        if a in self.reads:
            return self.reads[a](a)
        if a < DATA_END:
            if a == SREG:
                return self.s_now
            return self.sp & 255 if a == SPL else self.sp >> 8 if a == SPH else self.m[a]
        self.asked.add(a)
        return 0

    def write(self, a, v):
        if a in self.writes:
            self.writes[a](a, v)
        elif a < DATA_END:
            if a == SREG:
                self.s_new = v
            elif a == SPL:
                self.sp = self.sp & 0xFF00 | v
            elif a == SPH:
                self.sp = self.sp & 0xFF | v << 8
            else:
                self.m[a] = v
        else:
            self.asked.add(a)

    def read_bit(self, a, bit):
        return self.read(a) >> bit & 1

    def write_bit(self, a, mask, on):
        old = self.read(a)
        self.write(a, old | mask if on else old & (255 ^ mask))

    def push(self, v):
        a = self.sp
        if 256 <= a < DATA_END:
            self.m[a] = v
        else:
            self.write(a, v)
        self.sp = a - 1 & 0xFFFF

    def pop(self):
        self.sp = a = self.sp + 1 & 0xFFFF
        return self.m[a] if 256 <= a < DATA_END else self.read(a)

    def special(self, name):
        """sleep, break, wdr and spm; the full part knows more about them."""
        if name == "sleep":
            self.asleep = True
        elif name == "break":
            self.broken = True

    # ---- translation ------------------------------------------------------------------------------------------------------------------------

    def step_at(self, pc):
        op = self.flash[pc]
        return mul(op) if op >> 10 == 0b100111 else decode(self.flash, pc)

    def translate(self, pc, alone):
        """A function for the instructions from pc on: one of them when `alone`, otherwise as many as go without a branch or a peripheral.
        Returns (function, most cycles), or None when the first one already needs a peripheral."""
        steps, at = [], pc
        while True:
            step = self.step_at(at)
            if not alone and step.io is not None:
                break
            steps.append((at, step))
            at = (at + step.words) % FLASH_WORDS
            if alone or step.end or len(steps) == LONGEST or at < steps[-1][0] or at in self.stops:
                break
        if not steps:
            return None
        live, needed = ALL, []
        for _, step in reversed(steps):
            if step.data and not alone:
                live = ALL                                  # the function may end here, so the flags must be right
            needed.append(bool(step.flags) and bool(step.set & live))
            live = live & ~step.set | step.use if step.flags else live | step.use
        needed.reverse()
        loop = not alone and pc not in self.stops and steps[-1][1].end and len(steps[-1][1].end) == 4 and f"cpu.pc = {pc};" in steps[-1][1].end[1]
        most = sum(st.cycles for _, st in steps) + (2 if steps[-1][1].end else 0)
        text = ["def run(cpu, m=m, f=f, Z=Z):", "    s, c = cpu.s, cpu.cycles"]
        pad = "    "
        if loop:
            text += [f"    edge = cpu.edge - {most}", "    while True:"]
            pad = "        "
        done = 0
        for (here, step), flags in zip(steps, needed, strict=True):
            if alone:
                if step.io is not None or step.data:
                    # What a peripheral does happens in the last cycle of the instruction.
                    text += [f"{pad}cpu.cycles = c + {step.cycles - 1}; cpu.s_now = s; cpu.s_new = None"]
                text += [pad + line for line in step.body]
                if step.io is not None or step.data:
                    text += [f"{pad}if cpu.s_new is not None: s = cpu.s_new"]
            else:
                leave = f"cpu.s = s; cpu.pc = {here}; cpu.cycles = c + {done}; return False"
                if step.data == "stack":
                    text += [f"{pad}if not 260 <= cpu.sp < {DATA_END - 4}: {leave}"] if step.name != "ret" else [f"{pad}if not 256 <= cpu.sp < {DATA_END - 2}: {leave}"]
                if step.data == "p":
                    text += [pad + step.quick[0], f"{pad}if p < 256 or p >= {DATA_END}: {leave}", *(pad + line for line in step.quick[1:])]
                else:
                    text += [pad + line for line in step.body]
            if flags:
                text.append(pad + step.flags)
            done += step.cycles
        text.append(f"{pad}c += {done}")
        end = steps[-1][1].end or [f"cpu.pc = {at}"]
        if loop:
            text += [pad + end[0], f"{pad}    c += 1", f"{pad}    if c <= edge: continue", f"{pad}    cpu.pc = {pc}", *(pad + line for line in end[2:]), f"{pad}break"]
        else:
            text += [pad + line for line in end]
        text += ["    cpu.s = s; cpu.cycles = c"]
        space = {"m": self.m, "f": self.flash, "Z": ZNS, "Halt": Halt}
        exec(compile("\n".join(text), f"<avr {2 * pc:#x}>", "exec"), space)
        return space["run"], most

    def stop_at(self, places):
        if places != self.stops:
            self.stops = frozenset(places)
            self.fast.clear()

    def one(self):
        """Exactly one instruction."""
        run = self.single.get(self.pc)
        if run is None:
            run = self.single[self.pc] = self.translate(self.pc, True)[0]
        run(self)

    def address(self):
        """The peripheral address that the instruction at pc is going to touch, or None."""
        step = self.step_at(self.pc)
        if step.io is not None:
            return step.io
        if step.data == "p":
            space = {"m": self.m, "cpu": self}
            exec(step.body[0], space)
            return space["p"] if 32 <= space["p"] < 256 else None
        if step.data == "stack":
            low = self.sp - 1 if step.name in ("push", "call", "rcall", "icall") else self.sp + 1
            return low if 32 <= low < 256 else None
        return None

    def run(self, edge):
        """Runs until `edge` cycles, never beyond by more than the last instruction. For programs without any peripheral."""
        self.edge = edge
        fast = self.fast
        while self.cycles < edge and not (self.asleep or self.broken):
            found = fast.get(self.pc, 0)
            if found == 0:
                found = fast[self.pc] = self.translate(self.pc, False)
            if found is None or self.cycles + found[1] > edge or found[0](self) is False:
                if self.cycles < edge:
                    self.one()
