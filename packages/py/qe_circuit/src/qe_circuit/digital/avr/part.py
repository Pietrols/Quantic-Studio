"""The microcontroller as a part of a digital circuit (WP-6.40).

The program runs ahead of the circuit as long as it touches nothing outside: no pin, no conversion, no transfer. It waits before the first such
instruction until the circuit has come to the same instant. If a pin changes earlier and the chip listens to it (an interrupt, a start bit), the
chip goes back to its last picture and runs again up to that change. So nothing is late and nothing depends on how far it ran ahead.
"""
from __future__ import annotations

import threading

from qe_circuit.base import P, register, show
from qe_circuit.digital.simulator import PS, Logic

from .chip import ADCSRA, Chip, Outside
from .core import Halt
from .files import FileFault, read

WATCHERS = {}                 # {thread: debugger}, for the runs that are watched
AHEAD = 32_000                # most cycles that the program runs ahead: 2 ms at 16 MHz
PORTS = "BCD"
PINS = [(port, bit) for port, count in enumerate((8, 7, 8)) for bit in range(count) if (port, bit) != (1, 6)]
NAME = {(port, bit): f"p{PORTS[port].lower()}{bit}" for port, bit in PINS}


class Desk(Outside):
    def __init__(self, part):
        self.part, self.supply, self.dirty = part, part.p["supply"], True
        self.reference = part.p["reference"] or None

    def level(self, port, bit, whole=False):
        return self.part.seen(NAME.get((port, bit)), whole)

    def volts(self, channel):
        return self.part.volts(channel)

    def sent(self, byte):
        self.part.written(byte)

    def moved(self):
        self.dirty = True


@register
class ATmega328P(Logic):
    type, title = "atmega328p", "Microcontroller ATmega328P (Arduino Uno)"
    terminals = {**dict.fromkeys([*NAME.values(), "reset", "adc6", "adc7"], "digital")}
    reads = (*NAME.values(), "reset", "adc6", "adc7")
    drives = tuple(NAME.values())
    optional = {"reset": "1"}
    memory = True
    fidelity = "microcontroller: exact to the clock cycle for the parts that are modelled; what a program uses beyond them is reported"
    P = {"program": P(kind="lines", help="Lines of an Intel HEX file, or of an ELF file in base64 after 'elf:'. The command `firmware` makes them from a file"), "frequency": P(16e6, "hertz", low=1, high=20e6, help="Clock; 16 MHz on an Arduino Uno"),
         "supply": P(5.0, "volt", low=1.8, high=5.5, help="Also the reference of the ADC when the program chooses AVCC"), "reference": P(0.0, "volt", low=0, high=5.5, help="Voltage at the pin AREF; 0 is not connected")}

    def check(self):
        try:
            self.image, self.eeprom, self.elf = read(self.p["program"])
        except FileFault as exc:
            self.fail("program", str(exc), "PROGRAM_FILE")

    def begin(self, sim):
        self.sim, self.desk = sim, Desk(self)
        self.chip = Chip(self.p["frequency"], self.desk)
        for at, byte in self.image.items():
            self.chip.load([byte], at)
        for at, byte in self.eeprom.items():
            self.chip.eeprom[at] = byte
        self.period = 1 / self.p["frequency"] / PS
        self.sent, self.given, self.levels_now, self.before = [], {}, {}, {}
        self.kept = self.alarm = None
        self.stopped = False                     # by a debugger or a fault
        self.fault = None
        self.watcher = WATCHERS.get(threading.get_ident())
        if self.watcher is not None and not self.watcher.attach(self):
            self.watcher = None
        self.chip.watcher = self.watcher

    # ---- time ----------------------------------------------------------------------------------------------------------------------------

    def when(self, cycle):
        """Time of the beginning of a clock cycle, computed from its number."""
        return round(cycle * self.period)

    def cycle(self, time):
        """The first cycle that begins at or after a time."""
        n = int(time / self.period)
        while self.when(n) < time:
            n += 1
        while n and self.when(n - 1) >= time:
            n -= 1
        return n

    # ---- what the chip sees --------------------------------------------------------------------------------------------------------------------

    def seen(self, name, whole=False):
        """Level at a pin as the synchroniser holds it: a change at this very instant is not seen yet. An unknown or open input reads low and is reported."""
        node = self.at.get(name) if name else None
        if node is None:
            given = self.given.get(name, "Z")
            return 1 if given in "1H" else 0
        old = self.before.get(name)
        level = old[1] if old is not None and old[0] == self.sim.now and self.sim.now else self.level(name)
        if level == "X":
            if not whole and self.told(name):
                self.report(self.sim, "OPEN_INPUT", f"The program reads {name}, and its level is not known or nobody drives it; 0 is taken", name)
            return 0
        return int(level)

    def told(self, name):
        key = "open", name
        if key in self.given:
            return False
        self.given[key] = True
        return True

    def volts(self, channel):
        name = f"pc{channel}" if channel < 6 else f"adc{channel}"
        node = self.at.get(name)
        if node is None:
            return 0.0
        if node.owner is not None and hasattr(node.owner, "volts"):
            return node.owner.volts
        return self.p["supply"] * {"0": 0.0, "1": 1.0}.get(self.level(name), 0.5)

    def written(self, byte):
        self.sent.append((self.when(self.chip.cycles), byte))

    # ---- the run ---------------------------------------------------------------------------------------------------------------------------------------

    def evaluate(self, sim, changed):
        if not changed:
            self.levels_now = {n: self.level(n) for n in self.reads}
            self.held = self.level("reset") != "1"
            self.show()
            if not self.held:
                self.go_on()
            return
        moved = []
        for name in changed:
            new = self.level(name)
            if new != self.levels_now.get(name):
                self.before[name] = sim.now, self.levels_now.get(name, "X")
                self.levels_now[name] = new
                moved.append((name, new))
        for name, new in moved:
            if name == "reset":
                self.reset(new)
                return
        if self.held or self.stopped:
            return
        heard = [(name, new) for name, new in moved if name.startswith("p") and new != "X" and self.chip.listens(PORTS.index(name[1].upper()), int(name[2]))]
        if heard:
            self.back_to(sim.now)
            for name, new in heard:
                self.chip.input(PORTS.index(name[1].upper()), int(name[2]), int(new))
            self.show()
            self.go_on()

    def reset(self, level):
        self.sim.cancel(self.alarm)
        if level != "1":
            self.held = True
            if self.fault is not None:                # a reset starts a program that stopped at a fault again; the faulty state is not run on
                self.fault, self.stopped = None, False
            else:
                self.back_to(self.sim.now)
            self.chip.restart(2)
            self.show()
        elif self.held:
            self.held = False
            self.chip.cycles = self.cycle(self.sim.now)
            self.chip.restart(2)
            self.show()
            self.go_on()

    def back_to(self, time):
        """Brings the chip to the first cycle at or after a time, going back first if it is ahead."""
        at = self.cycle(time)
        if self.kept is not None and self.chip.cycles > at:
            self.chip.restore(self.kept)
        self.guard(lambda: self.chip.advance(at))

    def guard(self, work):
        try:
            return work()
        except Halt as exc:
            self.fault = exc
            self.stopped = True
            self.report(self.sim, exc.code, f"{exc.message}, at address {2 * exc.pc:#06x}. The program stops here", "program")
            if self.watcher is not None:
                self.watcher.fault(self)
            return False

    def go_on(self):
        """Runs ahead to the next thing that involves the outside and asks to be woken there."""
        self.sim.cancel(self.alarm)
        self.alarm = None
        if self.stopped:
            return
        self.kept = self.chip.save()
        self.guard(lambda: self.chip.advance(self.chip.cycles + AHEAD, True))
        if not self.stopped:
            self.alarm = self.sim.wake(self, max(self.when(self.chip.cycles), self.sim.now))

    def wake(self, sim, tag):
        """The circuit has come to where the program waits."""
        chip = self.chip
        if self.watcher is not None and not self.stopped and self.at_a_stop():
            if not self.watcher.arrive(self):
                self.stopped = True
                return
            chip.passed = chip.cycles
            if not chip.touches():
                self.go_on()                      # nothing outside is touched: only the debugger wanted to look
                return
        self.guard(chip.act)
        self.show()
        self.notes()
        self.go_on()

    def at_a_stop(self):
        """Whether the program waits before an instruction that the debugger asked for, and not for an event."""
        c = self.chip
        return not c.asleep and c.busy is None and c.begun is None and c.cycles < c.next and c.passed != c.cycles and self.watcher.wants(c)

    def show(self):
        """Puts new levels on the pins at the end of the cycle that made them."""
        if not self.desk.dirty:
            return
        self.desk.dirty = False
        delay = max(self.when(self.chip.shown) - self.sim.now, 0)
        for (port, bit), name in NAME.items():
            level = "Z" if self.held else self.chip.drive(port, bit)
            if self.given.get(name) != level:
                self.given[name] = level
                out = self.out.get(name)
                if out is not None:
                    self.sim.plan(out, level, delay, "transport")

    def notes(self):
        for code, (_, message) in self.chip.notes.items():
            if self.told(code):
                self.report(self.sim, code, message, "program")
        if self.chip.asked and self.told("MEMORY_RANGE"):
            self.report(self.sim, "MEMORY_RANGE", f"The program uses the address {min(self.chip.asked):#06x}, and the memory ends at 0x08ff", "program")

    def finish(self, sim):
        if not self.held and not self.stopped:
            self.back_to(sim.now)
        self.notes()

    def text(self):
        """What was written to the serial port, as text."""
        return bytes(b & 255 for _, b in self.sent).decode("latin-1")

    def explain(self):
        c = self.chip
        return "one instruction after the other, cycles from the manual", f"clock {show(self.p['frequency'])} Hz, {c.cycles} cycles", \
            f"address {2 * c.pc:#06x}, stack {c.sp:#06x}" + (f", serial port: {self.text()[-60:]!r}" if self.sent else "") + (", ADC on" if c.m[ADCSRA] & 128 else "")
