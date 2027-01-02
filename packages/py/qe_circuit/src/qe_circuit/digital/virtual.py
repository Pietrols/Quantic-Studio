"""Things that people connect to a microcontroller (WP-6.41): keys, displays, motors, sensors, a terminal and a memory.

Every number that belongs to a product is a field. The defaults that come from data sheets are named where they stand and in docs/sources/entries.
"""
from __future__ import annotations

import math

from qe_circuit.base import P, register, show
from qe_circuit.circuit.devices import CAPS, K_OVER_Q, SEMI, T0, Diode
from qe_circuit.circuit.parts import TNOM, TwoTerminal
from qe_circuit.circuit.switches import CLOSED, ON, OPEN_CONTACT, Switching

from .library import D, Display, lines, plain_number
from .simulator import PS, Logic, picoseconds
from .values import number, resolve

# ---- contacts ---------------------------------------------------------------------------------------------------------------------------------

CONTACT = {"presses": P([], "s", kind="matrix", help="Rows [pressed at, let go at]"), "bounces": P(0, kind="integer", low=0, high=100, help="How often the contact opens again before it stays closed"),
           "bounce_time": P(5e-3, "s", above=0, help="Time in which it does that; a setting for a mechanical key, measure your own")}


def contact(part):
    """[(time in s, closed)] of a key. Each bounce is shorter than the one before; the same key bounces the same way every time."""
    rows = [r for r in part.p["presses"] if len(r)]
    out, last = [], -math.inf
    for row in rows:
        if len(row) != 2 or not last <= row[0] < row[1]:
            part.fail("presses", "needs rows [pressed at, let go at] in the order of time")
        n, span = part.p["bounces"], part.p["bounce_time"]
        if n and row[1] - row[0] <= span:
            part.fail("bounce_time", "is longer than a press")
        for start, first in ((row[0], True), (row[1], False)):
            weights = [2 * n - k for k in range(2 * n)]
            t = start
            out.append((t, first))
            for k, w in enumerate(weights):
                t += span * w / sum(weights)
                out.append((t, first if k % 2 else not first))
        last = row[1] + (span if n else 0.0)
    return out


@register
class LogicButton(Logic):
    type, title = "logic_button", "Key that pulls a line to a level"
    terminals, drives = {"out": D}, ("out",)
    P = {**CONTACT, "level": P("0", kind="choice", choices=("0", "1"), help="Level while pressed; the line needs a pull-up or pull-down for the rest")}

    def check(self):
        self.moves = contact(self)

    def begin(self, sim):
        self.put(sim, "out", "Z")
        for t, closed in self.moves:
            sim.wake(self, picoseconds(t), closed)

    def evaluate(self, sim, changed):
        pass

    def wake(self, sim, tag):
        self.put(sim, "out", self.p["level"] if tag else "Z")


class Times:
    """The contact as a source for the time stepping: it only tells its corners."""
    kind = "contact"

    def __init__(self, moves):
        self.moves = moves

    def value(self, t, after=True):
        return 0.0

    def corner(self, t):
        return next((at for at, _ in self.moves if at > t), None)

    longest_step = staticmethod(lambda: None)
    rhythm = staticmethod(lambda: None)


@register
class PushButton(Switching):
    type, title, equation = "push_button", "Key with bounce", "closed at the given times: v = Ron i"
    P = {**CONTACT, **ON}
    fidelity = "key: an ideal contact with a fixed pattern of bounces"

    def check(self):
        self.moves = contact(self)
        self.shape_ = Times(self.moves)

    def stamp(self, m):
        super().stamp(m)
        m.source("i", self, 0.0)

    def carries(self, mode):
        return 0

    def timed_mode(self, t):
        closed = False
        for at, state in self.moves:
            if at <= t:
                closed = state
        return CLOSED if closed else OPEN_CONTACT


@register
class Keypad(Logic):
    """A pressed key joins its row and its column: each side sees the level that others put on the other side.

    A line may also lie at a pin of the circuit. Its voltage then tells what the joined lines carry, unless somebody drives them firmly.
    Two things keep this honest. What the keypad itself puts on that pin comes only from the other lines, never from the pin, so nothing holds
    itself. And after the pin was given a new level, it is read one picosecond later, when the circuit has answered."""
    type, title = "keypad", "Matrix of keys"
    sees_drivers = True
    P = {"rows": P(4, kind="integer", low=1, high=8), "columns": P(4, kind="integer", low=1, high=8), "presses": P([], kind="matrix", help="Rows [row, column, pressed at, let go at], counted from 0")}

    @classmethod
    def ports(cls, raw):
        return (), (), dict.fromkeys([*lines("row", plain_number(raw, "rows", 4, 1, 8)), *lines("column", plain_number(raw, "columns", 4, 1, 8))], D)

    def check(self):
        self.reads = self.drives = tuple(self.terminals)
        self.keys = [r for r in self.p["presses"] if len(r)]
        for row in self.keys:
            if len(row) != 4 or row[0] not in range(self.p["rows"]) or row[1] not in range(self.p["columns"]) or not 0 <= row[2] < row[3]:
                self.fail("presses", "needs rows [row, column, pressed at, let go at] with a key of this pad")

    def begin(self, sim):
        self.down, self.given, self.asked, self.told = set(), dict.fromkeys(self.drives, "Z"), {}, set()
        for r, c, a, b in self.keys:
            sim.wake(self, picoseconds(a), (int(r), int(c), True))
            sim.wake(self, picoseconds(b), (int(r), int(c), False))
        for port in self.drives:
            self.put(sim, port, "Z")

    def wake(self, sim, tag):
        if tag:
            (self.down.add if tag[2] else self.down.discard)(tag[:2])
        self.evaluate(sim, None)

    def at_pin(self, port):
        """Whether a voltage decides what is read here, and the keypad can act on it."""
        node = self.at.get(port)
        return node is not None and node.owner is not None and bool(node.owner.modes)

    def outside(self, port):
        """What everybody else puts on a line. A signal of the control side does not give way, so its level counts like a driver."""
        node = self.at.get(port)
        if node is None:
            return "Z"
        if node.owner is not None and not node.owner.modes:
            return node.value
        return resolve(o.value for (path, _), o in node.drivers.items() if path != self.path)

    def give(self, sim, port, levels):
        value = resolve(levels) if levels else "Z"
        if value != self.given[port]:
            self.given[port] = value
            if self.at_pin(port):
                self.asked[port] = sim.now + 1
                sim.wake(self, sim.now + 1)
        self.put(sim, port, value)

    def evaluate(self, sim, changed):
        # Lines that pressed keys join, also over several keys, carry one level.
        joined = {p: frozenset([p]) for p in self.drives}
        for r, c in self.down:
            both = joined[f"row{r}"] | joined[f"column{c}"]
            for p in both:
                joined[p] = both
        for group in sorted(set(joined.values()), key=sorted):
            level = {p: self.outside(p) for p in group}
            pins = sorted(p for p in group if self.at_pin(p))
            for port in pins:
                self.give(sim, port, [level[p] for p in group if p != port])
            seen = {}
            if resolve(level.values()) in "ZHLW":                        # nobody drives firmly, so the voltages decide
                seen = {p: self.at[p].value for p in pins if sim.now >= self.asked.get(p, 0)}
                if len(set(seen.values())) > 1:
                    self.tell(sim, pins)
            for port in group.difference(pins):
                self.give(sim, port, [*(level[p] for p in group if p != port), *seen.values()])

    def tell(self, sim, pins):
        if (names := ", ".join(pins)) not in self.told:
            self.told.add(names)
            self.report(sim, "KEY_IN_THE_CIRCUIT", f"A pressed key joins {names}, which are wires of the circuit with different voltages, and no digital part drives them. "
                        "The keypad carries levels, no current; use a push_button between these wires", "presses")


# ---- light and displays -----------------------------------------------------------------------------------------------------------------------------


@register
class LightEmittingDiode(Diode):
    """The exponential goes through the point of the data sheet: `current` at `voltage`."""
    type, title = "led", "Light emitting diode"
    equation = "i = Is (exp((v - R i) / (N Vt)) - 1)"
    P = {"voltage": P(unit="volt", above=0, help="Forward voltage at that current, from the data sheet of the colour"), "current": P(unit="ampere", above=0), "emission": P(2.0, above=0, help="Ideality; a setting"),
         "series_resistance": P(0.0, "ohm", low=0), **CAPS, **SEMI}
    fidelity = "light emitting diode: one exponential through one point; the light is taken as proportional to the current"

    def values(self):
        p = self.p
        inner = p["voltage"] - p["series_resistance"] * p["current"]
        if inner <= 0:
            self.fail("series_resistance", "takes the whole forward voltage at this current")
        x = inner / (p["emission"] * K_OVER_Q * (TNOM + T0))
        return {"is": p["current"] / math.expm1(min(x, 700.0)), "n": p["emission"], "bv": math.inf, "ibv": 1e-3, "nbv": 1.0, "cj": 0.0, "vj": 1.0, "m": 0.5, "tt": 0.0}

    def readings(self, now):
        i = self.law(now.v(*self.pins))[0]
        return {"current_a": i, "light": max(i, 0.0) / self.p["current"]}


@register
class CharacterDisplay(Display):
    """Controller HD44780U: instructions, 4 and 8 bit bus, busy times. Table 6 of its data sheet (Hitachi, ADE-207-272): 37 us, clear and home 1.52 ms, at 270 kHz."""
    type, title = "character_display", "Character display"
    terminals = dict.fromkeys(["rs", "rw", "e", *lines("d", 8)], D)
    reads, drives = ("rs", "rw", "e", *lines("d", 8)), lines("d", 8)
    optional = {"rw": "0"}
    memory = True
    P = {"columns": P(16, kind="integer", low=8, high=40), "lines": P(2, kind="integer", low=1, high=2), "power_on": P(0.0, "s", low=0, help="Time that its own start takes; the data sheet gives 10 ms after the supply is there")}
    fidelity = "character display: contents and busy times; own characters show as their number, contrast and the look of the cells are left out"

    def begin(self, sim):
        super().begin(sim)
        self.ram, self.address, self.step, self.shift, self.wide, self.half, self.on = [32] * 128, 0, 1, 0, True, None, False
        self.glyphs, self.to_glyphs, self.scroll = [0] * 64, False, False
        self.free, self.before, self.nibble = picoseconds(self.p["power_on"]), "0", False
        for port in self.drives:
            self.put(sim, port, "Z")
        self.redraw(sim)

    def redraw(self, sim):
        n = self.p["columns"]
        rows = [bytes(self.ram[base + (k + self.shift) % 40] for k in range(n)) for base in (0, 64)[: self.p["lines"]]]
        self.show(sim, "\n".join("".join(chr(c) if 32 <= c < 127 else f"<{c}>" for c in row) for row in rows) if self.on else "\n".join([" " * n] * self.p["lines"]))

    def evaluate(self, sim, changed):
        e = self.level("e")
        was, self.before = self.before, e
        if e == was:
            return
        reading = self.level("rw") == "1"
        if reading and e == "1":
            low = self.read_out(sim)
            if self.wide:
                values = low
            else:
                values = low & 0xF0 if not self.nibble else low << 4 & 0xF0
            for k in range(8):
                self.put(sim, f"d{k}", str(values >> k & 1) if self.wide or k > 3 else "Z")
        elif e == "0" and was == "1":
            if reading:
                for port in self.drives:
                    self.put(sim, port, "Z")
                whole = self.wide or self.nibble                  # a byte is read once its second half has gone out on a 4 bit bus
                self.nibble = not self.nibble and not self.wide
                if whole and self.level("rs") == "1":           # Table 6: a read of data moves the address as a write does; the busy flag does not
                    if self.to_glyphs:
                        self.address = self.address + self.step & 63
                    else:
                        self.move(self.step)
                return
            value = number(self.levels(lines("d", 8))) if self.wide else number(["0"] * 4 + self.levels([f"d{k}" for k in range(4, 8)]))
            if self.wide and value is None:
                value = number(["0"] * 4 + self.levels([f"d{k}" for k in range(4, 8)]))      # on a 4 bit bus the lower half is open while it starts
            if value is None or self.level("rs") == "X":
                self.report(sim, "UNKNOWN_DATA", "The display takes over data that are not known", "d7")
                return
            if not self.wide:
                if self.half is None:
                    self.half = value
                    return
                value, self.half = self.half | value >> 4, None
            self.take(sim, value, self.level("rs") == "1")

    def read_out(self, sim):
        if self.level("rs") == "1":
            return self.glyphs[self.address & 63] if self.to_glyphs else self.ram[self.address]
        return (128 if sim.now < self.free else 0) | self.address

    def move(self, step):
        """The next address; after the end of a line comes the other line."""
        self.address = {40: 64, 104: 0, -1: 103, 63: 39}.get(self.address + step, self.address + step)

    def take(self, sim, value, data):
        if sim.now < self.free:
            self.report(sim, "DISPLAY_BUSY", f"The display gets {'a character' if data else 'an instruction'} {show((self.free - sim.now) * PS)} s before it is ready, and loses it", "e")
            return
        long = False
        if data:
            if self.to_glyphs:
                self.glyphs[self.address & 63] = value
                self.address = self.address + self.step & 63
            else:
                self.ram[self.address] = value
                self.move(self.step)
                if self.scroll:
                    self.shift = (self.shift + self.step) % 40
        elif value & 128:
            self.address, self.to_glyphs = value & 127, False
            if value & 63 >= 40:
                self.address = 64 if value & 64 == 0 else 0
        elif value & 64:
            self.address, self.to_glyphs = value & 63, True
        elif value & 32:
            self.wide, self.half = bool(value & 16), None
        elif value & 16:
            if value & 8:
                self.shift = (self.shift + (-1 if value & 4 else 1)) % 40
            else:
                self.move(1 if value & 4 else -1)
        elif value & 8:
            self.on = bool(value & 4)
        elif value & 4:
            self.step, self.scroll = 1 if value & 2 else -1, bool(value & 1)
        elif value & 2 or value & 1:
            self.address, self.shift, self.to_glyphs, long = 0, 0, False, True
            if value & 1 and not value & 2:
                self.ram, self.step = [32] * 128, 1
        self.free = sim.now + picoseconds(1.52e-3 if long else 37e-6)
        self.redraw(sim)


# ---- movement ------------------------------------------------------------------------------------------------------------------------------------------------


@register
class Servo(Display):
    """The width of a pulse is the angle. The shaft follows with a constant speed."""
    type, title = "servo", "Servo motor"
    terminals, reads = {"in": D}, ("in",)
    P = {"shortest": P(1e-3, "s", above=0, help="Pulse for the angle 0; a common setting, look at the data sheet of the servo"), "longest": P(2e-3, "s", above=0, help="Pulse for the largest angle"),
         "range": P(180.0, above=0, help="Largest angle in degrees"), "speed": P(500.0, above=0, help="Degrees per second")}

    def check(self):
        if self.p["longest"] <= self.p["shortest"]:
            self.fail("longest", "must be longer than the shortest pulse")

    def begin(self, sim):
        super().begin(sim)
        self.up, self.start, self.origin, self.target = None, 0, 0.0, 0.0
        self.show(sim, 0.0)

    def angle(self, now):
        """Angle in degrees at a time in ps."""
        way = self.target - self.origin
        return self.target if way == 0 else self.origin + math.copysign(min(abs(way), self.p["speed"] * (now - self.start) * PS), way)

    def evaluate(self, sim, changed):
        level = self.level("in")
        if level == "1":
            self.up = sim.now
        elif level == "0" and self.up is not None:
            width, self.up = (sim.now - self.up) * PS, None
            low, high = self.p["shortest"], self.p["longest"]
            if not low * 0.5 <= width <= high * 1.5:
                self.report(sim, "SERVO_PULSE", f"A pulse of {show(width)} s is far outside {show(low)} to {show(high)} s; it is left out", "shortest")
                return
            self.origin, self.start = self.angle(sim.now), sim.now
            self.target = self.p["range"] * min(max((width - low) / (high - low), 0.0), 1.0)
            self.show(sim, round(self.target, 3))


@register
class Stepper(Display):
    """Four coils a quarter turn of the field apart. The rotor stands where the field points; a jump of half a turn of the field has no direction."""
    type, title = "stepper", "Stepper motor"
    terminals, reads = dict.fromkeys("abcd", D), tuple("abcd")
    P = {"steps": P(200, kind="integer", above=0, help="Full steps per turn"), "fastest": P(1000.0, above=0, help="Most full steps per second that it follows")}

    def begin(self, sim):
        super().begin(sim)
        self.position, self.field, self.last = 0, None, None
        self.show(sim, 0.0)

    def evaluate(self, sim, changed):
        v = self.levels("abcd")
        if "X" in v:
            return
        x, y = (v[0] == "1") - (v[2] == "1"), (v[1] == "1") - (v[3] == "1")
        if not x and not y:
            return                                          # without a current the rotor stays by its friction
        field = {(1, 0): 0, (1, 1): 1, (0, 1): 2, (-1, 1): 3, (-1, 0): 4, (-1, -1): 5, (0, -1): 6, (1, -1): 7}[x, y]
        if self.field is None:
            self.field = field
            return
        move = (field - self.field + 4) % 8 - 4             # in half steps
        if not move:
            return
        fast = self.last is not None and abs(move) / 2 / ((sim.now - self.last) * PS + 1e-30) > self.p["fastest"] * (1 + 1e-9) and sim.now != self.last
        if move == -4 or fast:
            self.report(sim, "STEP_LOST", "The field jumps by half a turn, and the rotor cannot know the direction" if move == -4 else "The steps come faster than the motor can follow", "a" if move == -4 else "fastest")
        else:
            self.position += move
        self.field, self.last = field, sim.now
        self.show(sim, self.position / 2)


# ---- sensors --------------------------------------------------------------------------------------------------------------------------------------------------------


def speed_of_sound(celsius):
    """c = sqrt(gamma R* T / M0) for dry air: U.S. Standard Atmosphere 1976 (NASA-TM-X-74335), equation (50), page 18; gamma, R* and M0 from table 2, page 2, and section 1.2.4."""
    return math.sqrt(1.40 * 8314.32 * (celsius + 273.15) / 28.9644)


@register
class DistanceSensor(Logic):
    """Module with ultrasound: after a trigger pulse of 10 us it sends 8 periods of 40 kHz, and the echo line is high for the time that the sound needs there and back.

    Without an echo the line falls after `timeout`. Times and distances from the HC-SR04 user manual, the speed of sound from `speed_of_sound`.
    """
    type, title = "distance_sensor", "Distance sensor with ultrasound"
    terminals, reads, drives = {"trigger": D, "echo": D}, ("trigger",), ("echo",)
    P = {"times": P([0.0], "s", kind="vector"), "distances": P([0.1], "meter", kind="vector", help="Distance at each time, straight lines between them"), "temperature": P(20.0, help="Air, degrees Celsius"),
         "farthest": P(4.0, "meter", above=0), "nearest": P(0.02, "meter", low=0), "trigger_time": P(10e-6, "s", above=0), "timeout": P(38e-3, "s", above=0, help="Length of the echo pulse when nothing comes back; differs between makers")}
    fidelity = "distance sensor: one flat target straight ahead"

    def check(self):
        t, d = self.p["times"], self.p["distances"]
        if len(t) != len(d) or not t or any(b <= a for a, b in zip(t, t[1:], strict=False)) or min(d) < 0:
            self.fail("times", "needs rising times and as many distances of at least 0")

    def begin(self, sim):
        self.up, self.busy = None, False
        self.put(sim, "echo", "0")

    def distance(self, t):
        ts, ds = self.p["times"], self.p["distances"]
        if t <= ts[0]:
            return ds[0]
        for (a, x), (b, y) in zip(zip(ts, ds, strict=True), zip(ts[1:], ds[1:], strict=True), strict=False):
            if t <= b:
                return x + (y - x) * (t - a) / (b - a)
        return ds[-1]

    def evaluate(self, sim, changed):
        level = self.level("trigger")
        if level == "1" and self.up is None:
            self.up = sim.now
        elif level == "0" and self.up is not None:
            width, self.up = sim.now - self.up, None
            if self.busy:
                return
            if width < picoseconds(self.p["trigger_time"]):
                self.report(sim, "TRIGGER_SHORT", f"The trigger pulse lasts {show(width * PS)} s, {show(self.p['trigger_time'])} s are needed", "trigger_time")
                return
            self.busy = True
            sim.wake(self, sim.now + picoseconds(8 / 40e3), "sent")

    def wake(self, sim, tag):
        if tag == "sent":
            d = self.distance(sim.now * PS)
            seen = self.p["nearest"] <= d <= self.p["farthest"]
            self.put(sim, "echo", "1")
            sim.wake(self, sim.now + picoseconds(2 * d / speed_of_sound(self.p["temperature"]) if seen else self.p["timeout"]), "back")
        else:
            self.put(sim, "echo", "0")
            self.busy = False


@register
class TemperatureSensor(TwoTerminal):
    type, title, equation = "temperature_sensor", "Temperature sensor with a voltage", "v = offset + slope T"
    inputs = ("temperature",)
    P = {"slope": P(unit="V", help="Volts per degree Celsius, from the data sheet; many have 0.01"), "offset": P(0.0, "volt", help="Voltage at 0 degrees Celsius"), "resistance": P(0.1, "ohm", above=0, help="Output resistance; a setting")}
    branches = ("i",)
    conducts = (("p", "n"),)
    fidelity = "temperature sensor: a straight line, without its time constant"

    def check(self):
        class Offset:
            kind = "constant"
            value = staticmethod(lambda t, after=True, v=self.p["offset"]: v)
            corner = longest_step = staticmethod(lambda *_: None)
            rhythm = staticmethod(lambda: None)
        self.shape_ = Offset

    def stamp(self, m):
        m.branch("i", "p", "n")
        m.row("i", "i", -self.p["resistance"])
        m.row("i", "temperature", -self.p["slope"])
        m.source("i", self, -1.0)

    def sense(self, m):
        pass

    def current(self, now):
        return now.x("i")


# ---- partners on a line ---------------------------------------------------------------------------------------------------------------------------------------------------


@register
class SerialTerminal(Display):
    type, title = "serial_terminal", "Terminal on a serial line"
    terminals, reads, drives = {"rx": D, "tx": D}, ("rx",), ("tx",)
    P = {"baud": P(9600.0, low=1, high=1e9), "parity": P("none", kind="choice", choices=("none", "even", "odd")), "stop_bits": P(1, kind="integer", low=1, high=2), "text": P("", kind="text", help="What it sends"),
         "start": P(0.0, "s", low=0), "pause": P(0.0, "s", low=0, help="Pause after every character")}

    def begin(self, sim):
        super().begin(sim)
        self.bit = 1 / self.p["baud"] / PS
        self.frame, self.old, self.received = None, "X", bytearray()
        self.put(sim, "tx", "1", "transport")
        t = picoseconds(self.p["start"])
        for byte in self.p["text"].encode("latin-1", "replace"):
            data = [byte >> k & 1 for k in range(8)]
            frame = [0, *data, *([sum(data) & 1 ^ (self.p["parity"] == "odd")] if self.p["parity"] != "none" else []), *[1] * self.p["stop_bits"]]
            for k, b in enumerate(frame):
                sim.wake(self, round(t + k * self.bit), ("send", str(b)))
            t += len(frame) * self.bit + picoseconds(self.p["pause"])
        self.show(sim, "")

    def evaluate(self, sim, changed):
        level = self.level("rx")
        if self.frame is None and self.old == "1" and level == "0":
            self.frame = []
            self.begun = sim.now
            sim.wake(self, round(sim.now + self.bit / 2), ("read", ""))
        self.old = level

    def wake(self, sim, tag):
        if tag[0] == "send":
            self.put(sim, "tx", tag[1], "transport")
            return
        level = self.level("rx")
        self.frame.append(level)
        extra = self.p["parity"] != "none"
        if self.frame == ["1"]:
            self.frame = None                                # only a short pulse
            return
        if len(self.frame) < 10 + extra:
            sim.wake(self, round(self.begun + (len(self.frame) + 0.5) * self.bit), ("read", ""))
            return
        frame, self.frame = self.frame, None
        byte = number(frame[1:9])
        if frame[-1] != "1" or byte is None:
            self.report(sim, "FRAME_ERROR", "A character without its stop bit arrives: the speeds may differ, or the line is broken", "baud")
        elif extra and (sum(b == "1" for b in frame[1:10]) & 1) != (self.p["parity"] == "odd"):
            self.report(sim, "PARITY_ERROR", "A character arrives with the wrong parity", "parity")
        self.received.append(byte if byte is not None else 63)
        self.show(sim, self.received.decode("latin-1")[-400:])


@register
class SerialMemory(Logic):
    """Memory on a two wire bus like the 24C02: 256 bytes, pages of 8, 5 ms for a write in which it does not answer (Atmel doc0976)."""
    type, title = "serial_memory", "Memory on a two wire bus"
    terminals = {"scl": D, "sda": D}
    reads, drives, memory = ("scl", "sda"), ("sda",), True
    P = {"address": P(0x50, kind="integer", low=0, high=127, help="7 bit address"), "content": P([], kind="vector", help="Bytes from 0 on"), "write_time": P(5e-3, "s", low=0), "page": P(8, kind="integer", low=1, high=256)}

    def check(self):
        if len(self.p["content"]) > 256 or any(v != int(v) or not 0 <= v < 256 for v in self.p["content"]):
            self.fail("content", "needs at most 256 whole numbers below 256")
        if 256 % self.p["page"]:                           # pages share the 256 bytes without a rest, so a write wraps inside its own page
            self.fail("page", "must divide 256, as the pages of these parts do (1, 2, 4, 8, 16, 32, 64, 128 or 256 bytes)")

    def begin(self, sim):
        given = [int(v) for v in self.p["content"]]
        self.cells = given + [255] * (256 - len(given))
        self.pointer, self.busy, self.state, self.bits, self.waiting = 0, 0, "idle", [], []
        self.scl = self.sda = "1"
        self.put(sim, "sda", "Z")

    def evaluate(self, sim, changed):
        scl, sda = self.level("scl"), self.level("sda")
        old, self.scl, self.sda = (self.scl, self.sda), scl, sda
        if not sim.started or "X" in (scl, sda):
            return
        if old[0] == scl == "1" and old[1] != sda:
            if sda == "0":                                 # start
                self.state, self.bits, self.waiting = "address", [], []
            else:                                          # stop
                if self.waiting:
                    for at, byte in self.waiting:
                        self.cells[at] = byte
                    self.busy = sim.now + picoseconds(self.p["write_time"])
                self.state, self.waiting = "idle", []
            self.put(sim, "sda", "Z")
        elif old[0] == "0" and scl == "1" and self.state not in ("idle", "away"):
            self.bits.append(sda)
        elif old[0] == "1" and scl == "0" and self.state not in ("idle", "away"):
            self.clocked(sim)

    def clocked(self, sim):
        """The clock has fallen: now the data line may change."""
        n = len(self.bits)
        if self.state == "send":
            if n < 8:
                self.put(sim, "sda", "0" if not self.byte >> 7 - n & 1 else "Z")
            elif n == 8:
                self.put(sim, "sda", "Z")                  # the master answers now
            elif self.bits[8] == "0":
                self.load(sim)
            else:
                self.state = "away"
            return
        if n == 8:
            value = number(list(reversed(self.bits)))
            if self.state == "address":
                self.reading = value & 1
                if value >> 1 != self.p["address"] or sim.now < self.busy:
                    self.state = "away"
                    return
            elif self.state == "word":
                self.pointer = value
            else:
                page = self.p["page"]
                self.waiting = [(a, b) for a, b in self.waiting if a != self.pointer] + [(self.pointer, value)]
                self.pointer = self.pointer - self.pointer % page + (self.pointer + 1) % page
            self.put(sim, "sda", "0")
        elif n == 9:
            self.put(sim, "sda", "Z")
            if self.state == "address" and self.reading:
                self.load(sim)
            else:
                self.state, self.bits = "word" if self.state == "address" else "data", []

    def load(self, sim):
        self.state, self.bits, self.byte = "send", [], self.cells[self.pointer]
        self.pointer = (self.pointer + 1) % 256
        self.put(sim, "sda", "0" if not self.byte >> 7 else "Z")
