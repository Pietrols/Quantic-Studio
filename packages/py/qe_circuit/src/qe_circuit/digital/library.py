"""Logic parts (WP-6.36). All delays are 0 unless the user gives them; no data sheet values are built in."""
from __future__ import annotations

from qe_circuit.base import P, register

from .simulator import DELAYS, Logic, picoseconds
from .values import bits, invert, number

D = "digital"
STYLE = {"output": P("push_pull", kind="choice", choices=("push_pull", "open_drain"), help="open_drain only pulls low and lets go for high")}
TIMING = {"setup": P(0.0, "s", low=0, high=1e3, help="Data must stand still this long before the clock edge"), "hold": P(0.0, "s", low=0, high=1e3, help="and this long after it"),
          "pulse": P(0.0, "s", low=0, high=1e3, help="Shortest allowed clock pulse")}
EDGE = {"edge": P("rising", kind="choice", choices=("rising", "falling"))}


def plain_number(raw, field, default, low, high):
    """A field that shapes the terminals is read before it is checked; a wrong value falls back and is refused afterwards."""
    v = raw.get(field, default)
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high and v == int(v) else default


def lines(prefix, count):
    return tuple(f"{prefix}{k}" for k in range(count))


# ---- gates -------------------------------------------------------------------------------------------------------------------------------


def all_high(v):
    return "0" if "0" in v else "X" if "X" in v else "1"


def any_high(v):
    return "1" if "1" in v else "X" if "X" in v else "0"


def odd(v):
    return "X" if "X" in v else "1" if v.count("1") % 2 else "0"


class Gate(Logic):
    P = {"inputs": P(2, kind="integer", low=1, high=16), **DELAYS, **STYLE}
    rule = staticmethod(all_high)
    turned = False
    drives = ("out",)

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "inputs", 2, 1, 16)
        return (), (), dict.fromkeys([*(f"in{k + 1}" for k in range(n)), "out"], D)

    def check(self):
        self.reads = tuple(t for t in self.terminals if t != "out")

    def evaluate(self, sim, changed):
        v = type(self).rule(self.levels(self.reads))
        v = invert(v) if self.turned else v
        self.put(sim, "out", "Z" if v == "1" and self.p["output"] == "open_drain" else v)


def gate(name, title, rule, turned):
    return register(type(f"Gate_{name}", (Gate,), {"type": name, "title": title, "rule": staticmethod(rule), "turned": turned}))


for _name, _title, _rule, _turned in (("and_gate", "AND", all_high, False), ("nand_gate", "NAND", all_high, True), ("or_gate", "OR", any_high, False),
                                      ("nor_gate", "NOR", any_high, True), ("xor_gate", "XOR, high for an odd number of highs", odd, False), ("xnor_gate", "XNOR", odd, True)):
    gate(_name, _title, _rule, _turned)


@register
class Inverter(Gate):
    type, title = "not_gate", "Inverter"
    P = {**DELAYS, **STYLE}
    turned = True

    @classmethod
    def ports(cls, raw):
        return (), (), {"in1": D, "out": D}


@register
class Buffer(Inverter):
    type, title, turned = "buffer", "Buffer", False


@register
class TriStateBuffer(Logic):
    type, title = "tri_state_buffer", "Buffer that can let go of its output"
    terminals = {"in": D, "enable": D, "out": D}
    reads, drives, P = ("in", "enable"), ("out",), DELAYS

    def evaluate(self, sim, changed):
        on = self.level("enable")
        self.put(sim, "out", "Z" if on == "0" else self.level("in") if on == "1" else "X")


@register
class PullUp(Logic):
    type, title = "pull_up", "Resistor to the high level"
    terminals, drives = {"out": D}, ("out",)
    value = "H"

    def evaluate(self, sim, changed):
        self.put(sim, "out", self.value)


@register
class PullDown(PullUp):
    type, title, value = "pull_down", "Resistor to the low level", "L"


# ---- sources ------------------------------------------------------------------------------------------------------------------------------


@register
class Constant(Logic):
    type, title = "logic_constant", "Fixed level"
    terminals, drives = {"out": D}, ("out",)
    P = {"level": P("1", kind="choice", choices=("0", "1", "X", "Z", "L", "H"))}

    def evaluate(self, sim, changed):
        self.put(sim, "out", self.p["level"])


@register
class Clock(Logic):
    """Edges are computed from their number, so a clock does not drift."""
    type, title = "logic_clock", "Clock"
    terminals, drives = {"out": D}, ("out",)
    P = {"frequency": P(unit="hertz", low=1e-6, high=2e11), "duty": P(0.5, above=0, below=1), "delay": P(0.0, "s", low=0, high=1e6, help="First rising edge")}

    def check(self):
        self.count = 0

    def edge(self, k):
        return picoseconds(self.p["delay"] + (k // 2 + (self.p["duty"] if k % 2 else 0.0)) / self.p["frequency"])

    def begin(self, sim):
        if self.edge(1) <= self.edge(0) or self.edge(2) <= self.edge(1):
            self.fail("frequency", "gives a pulse shorter than 1 ps")
        self.count = 0
        self.put(sim, "out", "0")
        sim.wake(self, self.edge(0))

    def evaluate(self, sim, changed):
        pass

    def wake(self, sim, tag):
        self.put(sim, "out", "0" if self.count % 2 else "1")
        self.count += 1
        sim.wake(self, self.edge(self.count))


@register
class Pattern(Logic):
    type, title = "logic_pattern", "Levels at given times"
    terminals, drives = {"out": D}, ("out",)
    P = {"times": P([0.0], "s", kind="vector"), "levels": P("0", kind="text", help="One letter of 0 1 X Z L H for each time")}

    def check(self):
        times, levels = self.p["times"], self.p["levels"]
        if len(times) != len(levels) or not set(levels) <= set("01XZLH"):
            self.fail("levels", f"needs {len(times)} letters of 0 1 X Z L H, one for each time")
        self.plan = [(picoseconds(t), v) for t, v in zip(times, levels, strict=True)]
        if any(t < 0 or t > 1e18 for t, _ in self.plan) or any(b[0] <= a[0] for a, b in zip(self.plan, self.plan[1:], strict=False)):
            self.fail("times", "must rise, from 0 on and by at least 1 ps")

    def begin(self, sim):
        for t, v in self.plan:
            sim.wake(self, t, v)

    def evaluate(self, sim, changed):
        pass

    def wake(self, sim, tag):
        self.put(sim, "out", tag)


# ---- parts with memory ---------------------------------------------------------------------------------------------------------------------


class Clocked(Logic):
    """Watches the clock and the times around its edge. After a violation the state is not known: a real part may settle either way."""
    clock, data, memory = "clk", (), True
    drives: tuple = ()

    def check(self):
        self.shape()
        self.before = "X"
        self.last_edge = self.last_clock = None
        self.moved = {}
        self.times = tuple(picoseconds(self.p.get(k, 0.0), self, k) for k in ("setup", "hold", "pulse"))

    def shape(self):
        pass

    def begin(self, sim):
        self.before, self.last_edge, self.last_clock, self.moved = "X", None, None, {}

    def edge(self, sim, changed):
        """'edge', 'doubt' (a clock that is not known may or may not have been an edge) or None. Checks the times."""
        setup, hold, pulse = self.times
        now, broken = sim.now, None
        for name in changed:
            if name in self.data:
                if hold and self.last_edge is not None and 0 <= now - self.last_edge < hold and self.used(name):
                    broken = ("HOLD_TIME", f"{name} changes {now - self.last_edge} ps after the clock edge, {hold} ps are needed")
                self.moved[name] = now
        level = self.level(self.clock)
        found = None
        if not sim.started:                 # the first levels are no edges
            self.before = level
            return None
        if self.clock in changed or not changed:
            up = "1" if self.p.get("edge", "rising") == "rising" else "0"
            if level != self.before:
                if pulse and self.last_clock is not None and now - self.last_clock < pulse:
                    broken = ("PULSE_WIDTH", f"The clock pulse lasts {now - self.last_clock} ps, {pulse} ps are needed")
                self.last_clock = now
                if changed and level == up:
                    found = "edge" if self.before == invert(up) else "doubt"
                elif changed and level == "X" and self.before == invert(up):
                    found = "doubt"
            self.before = level
            if found == "edge":
                self.last_edge = now
                late = [n for n in self.data if setup and n in self.moved and now - self.moved[n] < setup and self.used(n)]
                if late:
                    broken = ("SETUP_TIME", f"{late[0]} changed {now - self.moved[late[0]]} ps before the clock edge, {setup} ps are needed")
        if broken:
            self.report(sim, *broken)
            return "broken"
        return found

    def used(self, name):
        """Whether an input matters at the present levels."""
        return True


@register
class DFlipFlop(Clocked):
    type, title = "d_flip_flop", "D flip-flop"
    terminals = {"d": D, "clk": D, "set": D, "reset": D, "q": D, "nq": D}
    reads, drives, data = ("d", "clk", "set", "reset"), ("q", "nq"), ("d",)
    optional = {"set": "0", "reset": "0"}
    P = {**EDGE, "initial": P("X", kind="choice", choices=("X", "0", "1")), **DELAYS, **TIMING}

    def begin(self, sim):
        super().begin(sim)
        self.q = self.p["initial"]

    def after(self):
        return self.level("d")

    def evaluate(self, sim, changed):
        what = self.edge(sim, changed)
        forced = self.level("set"), self.level("reset")
        if forced == ("0", "0"):
            if what == "edge":
                self.q = self.after()
            elif what == "broken" or (what == "doubt" and self.after() != self.q):
                self.q = "X"
        elif "X" in forced:
            wish = "1" if forced[1] == "0" else "0" if forced[0] == "0" else None
            self.q = self.q if self.q == wish and what is None else "X"
        else:
            self.q = "X" if forced == ("1", "1") else "1" if forced[0] == "1" else "0"
        self.put(sim, "q", self.q)
        self.put(sim, "nq", invert(self.q))


@register
class JKFlipFlop(DFlipFlop):
    type, title = "jk_flip_flop", "JK flip-flop"
    terminals = {"j": D, "k": D, "clk": D, "set": D, "reset": D, "q": D, "nq": D}
    reads, data = ("j", "k", "clk", "set", "reset"), ("j", "k")

    def after(self):
        j, k = self.level("j"), self.level("k")
        return {("0", "0"): self.q, ("0", "1"): "0", ("1", "0"): "1", ("1", "1"): invert(self.q)}.get((j, k), "X")


@register
class TFlipFlop(DFlipFlop):
    type, title = "t_flip_flop", "T flip-flop"
    terminals = {"t": D, "clk": D, "set": D, "reset": D, "q": D, "nq": D}
    reads, data = ("t", "clk", "set", "reset"), ("t",)
    optional = {**DFlipFlop.optional, "t": "1"}

    def after(self):
        t = self.level("t")
        return self.q if t == "0" else invert(self.q) if t == "1" else "X"


@register
class DLatch(Logic):
    type, title = "d_latch", "Latch: follows d while enable is high"
    terminals = {"d": D, "enable": D, "q": D, "nq": D}
    reads, drives, P, memory = ("d", "enable"), ("q", "nq"), DELAYS, True

    def begin(self, sim):
        self.q = "X"

    def evaluate(self, sim, changed):
        on, d = self.level("enable"), self.level("d")
        if on == "1" or (on == "X" and d != self.q):
            self.q = d if on == "1" else "X"
        self.put(sim, "q", self.q)
        self.put(sim, "nq", invert(self.q))


class Word(Clocked):
    """A clocked part with a number of `bits` as its state; None is not known."""
    P = {"bits": P(4, kind="integer", low=1, high=32), **EDGE, "initial": P(-1, kind="integer", low=-1, help="Start value; -1 is not known"), **DELAYS, **TIMING}
    optional = {"reset": "0", "enable": "1"}

    def begin(self, sim):
        super().begin(sim)
        if self.p["initial"] >= 1 << self.n:
            self.fail("initial", f"does not fit into {self.n} bits")
        self.state = self.p["initial"] if self.p["initial"] >= 0 else None

    def shape(self):
        self.n = self.p["bits"]
        self.q = lines("q", self.n)

    def next(self):
        raise NotImplementedError

    def evaluate(self, sim, changed):
        what, reset = self.edge(sim, changed), self.level("reset")
        if reset == "1":
            self.state = 0
        elif reset == "X":                                # a reset would give 0, a free clock what it proposes: known only where both agree
            proposed = self.state if what is None else self.next() if what in ("edge", "doubt") else None
            if what == "doubt" and proposed != self.state:
                proposed = None
            self.state = 0 if self.state == 0 and proposed == 0 else None
        elif what == "edge":
            self.state = self.next()
        elif what == "broken" or (what == "doubt" and self.next() != self.state):
            self.state = None
        for port, v in zip(self.q, bits(self.state, self.n), strict=True):
            self.put(sim, port, v)
        self.more(sim)

    def more(self, sim):
        pass

    def step(self, wanted):
        """The next state under an enable that may be unknown."""
        on = self.level("enable")
        return wanted if on == "1" else self.state if on == "0" or wanted == self.state else None


@register
class Counter(Word):
    """Counts in steps of one, up or down, and can load a number."""
    type, title = "counter", "Counter"
    optional = {**Word.optional, "up": "1", "load": "0"}
    P = {**Word.P, "modulus": P(0, kind="integer", low=0, help="Counts from 0 to this number less one; 0 is all bits")}

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 4, 1, 32)
        return (), (), dict.fromkeys(["clk", "reset", "enable", "up", "load", *lines("d", n), *lines("q", n), "carry"], D)

    def shape(self):
        super().shape()
        self.top = (self.p["modulus"] or 1 << self.n) - 1
        if self.top >= 1 << self.n:
            self.fail("modulus", f"does not fit into {self.n} bits")
        self.d = lines("d", self.n)
        self.data = ("enable", "up", "load", *self.d)
        self.reads, self.drives = ("clk", "reset", *self.data), (*self.q, "carry")

    def used(self, name):
        return name not in self.d or self.level("load") != "0"

    def next(self):
        load, up = self.level("load"), self.level("up")
        if load == "1":
            return number(self.levels(self.d))
        if load == "X" or up == "X" or self.state is None:
            return self.step(None)
        return self.step((0 if self.state >= self.top else self.state + 1) if up == "1" else (self.top if self.state == 0 else self.state - 1))

    def more(self, sim):
        up, on = self.level("up"), self.level("enable")
        end = None if self.state is None or up == "X" else self.state == (self.top if up == "1" else 0)
        self.put(sim, "carry", all_high(["X" if end is None else "1" if end else "0", on]))


@register
class Register(Word):
    type, title = "register", "Register"

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 4, 1, 32)
        return (), (), dict.fromkeys(["clk", "reset", "enable", *lines("d", n), *lines("q", n)], D)

    def shape(self):
        super().shape()
        self.d = lines("d", self.n)
        self.data = ("enable", *self.d)
        self.reads, self.drives = ("clk", "reset", *self.data), self.q

    def next(self):
        return self.step(number(self.levels(self.d)))


@register
class ShiftRegister(Word):
    """Bit 0 takes the serial input, bit k the one before it. Parallel load on request."""
    type, title = "shift_register", "Shift register"
    optional = {**Word.optional, "load": "0", "serial": "0"}

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 4, 1, 32)
        return (), (), dict.fromkeys(["clk", "reset", "enable", "serial", "load", *lines("d", n), *lines("q", n)], D)

    def shape(self):
        super().shape()
        self.d = lines("d", self.n)
        self.data = ("serial", "enable", "load", *self.d)
        self.reads, self.drives = ("clk", "reset", *self.data), self.q

    def begin(self, sim):
        super().begin(sim)
        self.cells = bits(self.state, self.n)

    def used(self, name):
        return name not in self.d or self.level("load") != "0"

    def evaluate(self, sim, changed):
        """Kept as single bits, so that one unknown bit wanders through instead of spoiling the word."""
        what, reset = self.edge(sim, changed), self.level("reset")
        load, on = self.level("load"), self.level("enable")
        shifted = [self.level("serial"), *self.cells[:-1]]
        wanted = self.levels(self.d) if load == "1" else ["X"] * self.n if load == "X" else shifted if on == "1" else self.cells if on == "0" else ["X"] * self.n
        if reset == "1":
            self.cells = ["0"] * self.n
        elif reset == "X" or what == "broken":
            self.cells = ["X"] * self.n
        elif what == "edge":
            self.cells = list(wanted)
        elif what == "doubt":
            self.cells = [a if a == b else "X" for a, b in zip(self.cells, wanted, strict=True)]
        for port, v in zip(self.q, self.cells, strict=True):
            self.put(sim, port, v)


# ---- parts without memory, several bits wide -------------------------------------------------------------------------------------------------


@register
class Decoder(Logic):
    type, title = "decoder", "Decoder: one output per number"
    P = {"bits": P(3, kind="integer", low=1, high=6), "active": P("high", kind="choice", choices=("high", "low")), **DELAYS}
    optional = {"enable": "1"}

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 3, 1, 6)
        return (), (), dict.fromkeys([*lines("a", n), "enable", *lines("y", 1 << n)], D)

    def check(self):
        self.a, self.drives = lines("a", self.p["bits"]), lines("y", 1 << self.p["bits"])
        self.reads = (*self.a, "enable")

    def evaluate(self, sim, changed):
        a, on = self.levels(self.a), self.level("enable")
        for k, port in enumerate(self.drives):
            hit = all_high([on, *(v if k >> j & 1 else invert(v) for j, v in enumerate(a))])
            self.put(sim, port, hit if self.p["active"] == "high" else invert(hit))


@register
class Multiplexer(Logic):
    type, title = "multiplexer", "Multiplexer"
    P = {"bits": P(2, kind="integer", low=1, high=5, help="Address bits; there are 2^bits inputs"), **DELAYS}

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 2, 1, 5)
        return (), (), dict.fromkeys([*lines("a", n), *lines("in", 1 << n), "out"], D)

    def check(self):
        self.a, self.ways, self.drives = lines("a", self.p["bits"]), lines("in", 1 << self.p["bits"]), ("out",)
        self.reads = (*self.a, *self.ways)

    def evaluate(self, sim, changed):
        a = self.levels(self.a)
        possible = {self.level(p) for k, p in enumerate(self.ways) if all(v in ("X", "1" if k >> j & 1 else "0") for j, v in enumerate(a))}
        self.put(sim, "out", possible.pop() if len(possible) == 1 else "X")


@register
class Adder(Logic):
    type, title = "adder", "Adder"
    P = {"bits": P(4, kind="integer", low=1, high=32), **DELAYS}
    optional = {"carry_in": "0"}

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 4, 1, 32)
        return (), (), dict.fromkeys([*lines("a", n), *lines("b", n), "carry_in", *lines("s", n), "carry_out"], D)

    def check(self):
        n = self.p["bits"]
        self.a, self.b, self.s = lines("a", n), lines("b", n), lines("s", n)
        self.reads, self.drives = (*self.a, *self.b, "carry_in"), (*self.s, "carry_out")

    def evaluate(self, sim, changed):
        carry = self.level("carry_in")
        for a, b, s in zip(self.levels(self.a), self.levels(self.b), self.s, strict=True):
            three = [a, b, carry]
            self.put(sim, s, odd(three))
            carry = "1" if three.count("1") > 1 else "0" if three.count("0") > 1 else "X"
        self.put(sim, "carry_out", carry)


@register
class Comparator(Logic):
    type, title = "comparator_logic", "Comparator of two numbers"
    P = {"bits": P(4, kind="integer", low=1, high=32), **DELAYS}
    drives = ("less", "equal", "greater")

    @classmethod
    def ports(cls, raw):
        n = plain_number(raw, "bits", 4, 1, 32)
        return (), (), dict.fromkeys([*lines("a", n), *lines("b", n), "less", "equal", "greater"], D)

    def check(self):
        self.a, self.b = lines("a", self.p["bits"]), lines("b", self.p["bits"])
        self.reads = (*self.a, *self.b)

    def evaluate(self, sim, changed):
        a, b = self.levels(self.a), self.levels(self.b)
        # From the highest bit down: the first known difference decides, an unknown bit before it leaves the order open.
        less = greater = "0"
        for x, y in zip(reversed(a), reversed(b), strict=True):
            if "X" in (x, y):
                less = greater = "X"
                break
            if x != y:
                less, greater = ("1", "0") if x < y else ("0", "1")
                break
        same = "0" if any({x, y} == {"0", "1"} for x, y in zip(a, b, strict=True)) else "X" if "X" in a + b else "1"
        for port, v in zip(self.drives, (less, same, greater), strict=True):
            self.put(sim, port, v)


# ---- memories --------------------------------------------------------------------------------------------------------------------------------


class Memory(Logic):
    SHAPE = {"address_bits": P(4, kind="integer", low=1, high=16), "bits": P(8, kind="integer", low=1, high=32),
             "content": P([], kind="vector", help="Numbers from address 0 on")}

    def check(self):
        self.a, self.d = lines("a", self.p["address_bits"]), lines("d", self.p["bits"])
        top, given = 1 << self.p["bits"], self.p["content"]
        if len(given) > 1 << self.p["address_bits"] or any(v != int(v) or not 0 <= v < top for v in given):
            self.fail("content", f"needs at most {1 << self.p['address_bits']} whole numbers below {top}")

    def filled(self, rest):
        given = [int(v) for v in self.p["content"]]
        return given + [rest] * ((1 << self.p["address_bits"]) - len(given))


@register
class ReadOnlyMemory(Memory):
    type, title = "rom", "Read-only memory"
    P = {**Memory.SHAPE, **DELAYS}
    optional = {"enable": "1"}

    @classmethod
    def ports(cls, raw):
        return (), (), dict.fromkeys([*lines("a", plain_number(raw, "address_bits", 4, 1, 16)), "enable", *lines("d", plain_number(raw, "bits", 8, 1, 32))], D)

    def check(self):
        super().check()
        self.reads, self.drives = (*self.a, "enable"), self.d
        self.cells = self.filled(0)

    def evaluate(self, sim, changed):
        on, at = self.level("enable"), number(self.levels(self.a))
        for port, v in zip(self.d, bits(None if at is None or on == "X" else self.cells[at], len(self.d)), strict=True):
            self.put(sim, port, "Z" if on == "0" else v)


@register
class StaticMemory(Memory):
    """Writes while select and write are high, reads while select is high and write is low. A cell that was never written is not known."""
    type, title = "ram", "Static memory"
    P = {**Memory.SHAPE, **DELAYS}
    optional, memory = {"select": "1"}, True

    @classmethod
    def ports(cls, raw):
        return (), (), dict.fromkeys([*lines("a", plain_number(raw, "address_bits", 4, 1, 16)), "select", "write", *lines("d", plain_number(raw, "bits", 8, 1, 32))], D)

    def check(self):
        super().check()
        self.reads, self.drives = (*self.a, "select", "write", *self.d), self.d

    def begin(self, sim):
        self.cells = self.filled(None)

    def evaluate(self, sim, changed):
        on, write, at = self.level("select"), self.level("write"), number(self.levels(self.a))
        writing = all_high([on, write])
        if writing == "1":
            if at is None:
                self.cells = [None] * len(self.cells)       # it may have been any cell
                self.report(sim, "WRITE_ADDRESS", "Something is written while the address is not known; the whole content is lost", "a0")
            else:
                self.cells[at] = number(self.levels(self.d))
        elif writing == "X" and changed:
            self.cells = [None] * len(self.cells) if at is None else [None if k == at else v for k, v in enumerate(self.cells)]
        reading = all_high([on, invert(write)])
        out = bits(None if at is None or reading == "X" else self.cells[at], len(self.d))
        for port, v in zip(self.d, out, strict=True):
            self.put(sim, port, "Z" if reading == "0" else v)


# ---- displays ----------------------------------------------------------------------------------------------------------------------------------

SEGMENTS = {0: "abcdef", 1: "bc", 2: "abdeg", 3: "abcdg", 4: "bcfg", 5: "acdfg", 6: "acdefg", 7: "abc", 8: "abcdefg", 9: "abcdfg", 10: "abcefg", 11: "cdefg", 12: "adef", 13: "bcdeg", 14: "adefg", 15: "aefg"}


@register
class SegmentDecoder(Logic):
    type, title = "segment_decoder", "Number to seven segments"
    terminals = dict.fromkeys(["a0", "a1", "a2", "a3", *"abcdefg"], D)
    reads, drives = ("a0", "a1", "a2", "a3"), tuple("abcdefg")
    P = {"active": P("high", kind="choice", choices=("high", "low")), "above_nine": P("letters", kind="choice", choices=("letters", "dark")), **DELAYS}

    def evaluate(self, sim, changed):
        n = number(self.levels(self.reads))
        lit = "" if n is not None and n > 9 and self.p["above_nine"] == "dark" else SEGMENTS.get(n)
        for s in "abcdefg":
            v = "X" if n is None else "1" if s in lit else "0"
            self.put(sim, s, v if self.p["active"] == "high" else invert(v))


class Display(Logic):
    """Remembers what it shows and since when."""

    def begin(self, sim):
        self.shown, self.history = None, []

    def show(self, sim, what):
        if what != self.shown:
            self.shown = what
            if self.history and self.history[-1][0] == sim.now:
                self.history.pop()
            if len(self.history) < 100_000:
                self.history.append((sim.now, what))


@register
class SevenSegments(Display):
    type, title = "seven_segments", "Seven-segment display"
    terminals = dict.fromkeys([*"abcdefg", "dot", "enable"], D)
    reads = (*"abcdefg", "dot", "enable")
    optional = {"dot": "0", "enable": "1"}
    P = {"active": P("high", kind="choice", choices=("high", "low"), help="Level that lights a segment; `enable` is always active high")}

    def evaluate(self, sim, changed):
        on = "1" if self.p["active"] == "high" else "0"
        lit = "".join(s for s in "abcdefg" if self.level(s) == on) if self.level("enable") == "1" else ""
        digit = next((k for k, v in SEGMENTS.items() if v == lit), None)
        dot = "." if self.level("enable") == "1" and self.level("dot") == on else ""
        self.show(sim, (" " if not lit else "0123456789AbCdEF"[digit] if digit is not None else f"[{lit}]") + dot)


@register
class LogicProbe(Display):
    type, title = "logic_probe", "Lamp that shows a level"
    terminals, reads = {"in": D}, ("in",)

    def evaluate(self, sim, changed):
        node = self.at.get("in")
        self.show(sim, node.value if node else "Z")
