"""Debug information of a compiled program (WP-6.42): lines, functions, variables, frames. DWARF versions 2 to 5, from the public standard (dwarfstd.org).

Only what the debugger asks for is read. What is not understood is left out, never guessed: a variable that the compiler removed has no value.
"""
from __future__ import annotations

import bisect
import struct

DATA_SPACE = 0x800000                 # avr-gcc puts the data memory there in its addresses
KINDS = {0x24: "base", 0x0F: "pointer", 0x01: "array", 0x13: "struct", 0x17: "union", 0x16: "typedef", 0x26: "const", 0x35: "volatile", 0x04: "enum", 0x10: "pointer"}


class Unknown(Exception):
    """This value cannot be told, with the reason."""


class Bytes:
    """A place in a section."""

    def __init__(self, raw, at=0):
        self.raw, self.at = raw, at

    def take(self, n):
        out = self.raw[self.at:self.at + n]
        if len(out) != n:
            raise Unknown("the debug information is cut off")
        self.at += n
        return out

    def u(self, n):
        return int.from_bytes(self.take(n), "little")

    def leb(self, signed=False):
        value = shift = 0
        while True:
            byte = self.take(1)[0]
            value |= (byte & 127) << shift
            shift += 7
            if not byte & 128:
                return value - (1 << shift) if signed and byte & 64 else value

    def text(self):
        end = self.raw.index(0, self.at)
        out = self.raw[self.at:end].decode("utf-8", "replace")
        self.at = end + 1
        return out


class Entry:
    """One entry of the tree: tag, attributes, children."""
    __slots__ = ("at", "attributes", "children", "tag", "unit")

    def __init__(self, tag, attributes, unit, at):
        self.tag, self.attributes, self.unit, self.at, self.children = tag, attributes, unit, at, []

    def get(self, name, other=None):
        return self.attributes.get(name, other)


NAME, SIZE, LOW, HIGH, LOCATION, TYPE, ENCODING, UPPER, COUNT, MEMBER, FRAME, ORIGIN, CONST, LINES, SPECIFICATION, RANGES = \
    0x03, 0x0B, 0x11, 0x12, 0x02, 0x49, 0x3E, 0x2F, 0x37, 0x38, 0x40, 0x31, 0x1C, 0x10, 0x47, 0x55
EXPRESSION = object()


class Debug:
    def __init__(self, sections):
        self.s = {name: sections.get("." + name, b"") for name in ("debug_info", "debug_abbrev", "debug_line", "debug_str", "debug_loc", "debug_loclists", "debug_line_str", "debug_frame", "debug_str_offsets", "debug_addr")}
        self.entries, self.units = {}, []
        self.rows, self.functions, self.globals = [], [], {}
        try:
            self._info()
            self._lines()
            self._frames()
        except (Unknown, ValueError, IndexError, struct.error, KeyError) as exc:
            raise Unknown(f"the debug information is damaged or of a kind that is not known ({exc})") from None
        self.rows.sort(key=lambda r: r[0])
        self.starts = [r[0] for r in self.rows]
        self._collect()

    # ---- tree of entries --------------------------------------------------------------------------------------------------------------------

    def _abbreviations(self, at):
        b, out = Bytes(self.s["debug_abbrev"], at), {}
        while code := b.leb():
            tag, more, fields = b.leb(), b.u(1), []
            while True:
                name, form = b.leb(), b.leb()
                value = b.leb(True) if form == 0x21 else None
                if not name and not form:
                    break
                fields.append((name, form, value))
            out[code] = tag, more, fields
        return out

    def _info(self):
        b = Bytes(self.s["debug_info"])
        while b.at < len(b.raw):
            begin = b.at
            end = b.u(4) + b.at
            version = b.u(2)
            if version >= 5:
                kind, size, abbreviations = b.u(1), b.u(1), b.u(4)
                if kind in (4, 5):
                    b.take(8)
                elif kind in (2, 6):
                    b.take(8 + 4)
            else:
                abbreviations, size = b.u(4), b.u(1)
            table = self._abbreviations(abbreviations)
            unit = {"begin": begin, "version": version, "size": size, "low": 0}
            self.units.append(unit)
            path = []
            while b.at < end:
                at = b.at
                code = b.leb()
                if not code:
                    if path:
                        path.pop()
                    continue
                tag, more, fields = table[code]
                entry = Entry(tag, {}, unit, at)
                for name, form, value in fields:
                    entry.attributes[name] = self._form(b, form, unit, value)
                self.entries[at] = entry
                if path:
                    path[-1].children.append(entry)
                else:
                    unit["top"], unit["low"] = entry, entry.get(LOW, 0)
                if more:
                    path.append(entry)
            b.at = end

    def _form(self, b, form, unit, value):
        sizes = {0x0B: 1, 0x05: 2, 0x06: 4, 0x07: 8, 0x0C: 1, 0x11: 1, 0x12: 2, 0x13: 4, 0x14: 8, 0x17: 4, 0x1E: 16, 0x20: 8}
        if form == 0x01:
            return b.u(unit["size"])
        if form in sizes:
            v = b.u(sizes[form])
            return v + unit["begin"] if form in (0x11, 0x12, 0x13, 0x14) else v
        if form in (0x0A, 0x03, 0x04, 0x09, 0x18):
            n = b.u(1) if form == 0x0A else b.u(2) if form == 0x03 else b.u(4) if form == 0x04 else b.leb()
            return EXPRESSION, b.take(n)
        if form == 0x08:
            return b.text()
        if form == 0x0E:
            return Bytes(self.s["debug_str"], b.u(4)).text()
        if form == 0x1F:
            return Bytes(self.s["debug_line_str"], b.u(4)).text()
        if form == 0x0D:
            return b.leb(True)
        if form in (0x0F, 0x15, 0x1A, 0x1B, 0x22, 0x23):
            v = b.leb()
            return v + unit["begin"] if form == 0x15 else v
        if form == 0x10:
            return b.u(4 if unit["version"] > 2 else unit["size"])
        if form == 0x19:
            return True
        if form == 0x21:
            return value
        if form == 0x16:
            return self._form(b, b.leb(), unit, value)
        raise Unknown(f"form {form:#x}")

    # ---- lines ----------------------------------------------------------------------------------------------------------------------------------

    def _lines(self):
        for unit in self.units:
            at = unit["top"].get(LINES) if "top" in unit else None
            if at is not None:
                self._program(at)

    def _program(self, at):
        b = Bytes(self.s["debug_line"], at)
        end = b.u(4) + b.at
        version = b.u(2)
        if version >= 5:
            b.u(2)
        body = b.u(4) + b.at
        shortest = b.u(1)
        if version >= 4:
            b.u(1)
        b.u(1)
        base, span, first = struct.unpack("b", b.take(1))[0], b.u(1), b.u(1)
        lengths = [b.u(1) for _ in range(first - 1)]
        files = [""]
        if version >= 5:
            for what in range(2):
                formats = [(b.leb(), b.leb()) for _ in range(b.u(1))]
                names = []
                for _ in range(b.leb()):
                    row = {kind: self._form(b, form, {"begin": 0, "size": 4, "version": 5}, None) for kind, form in formats}
                    names.append(row.get(1, ""))
                if what:
                    files = names
        else:
            while b.raw[b.at]:
                b.text()
            b.at += 1
            while b.raw[b.at]:
                files.append(b.text())
                b.leb(), b.leb(), b.leb()
            b.at += 1
        b.at = body
        address, file, line, statement = 0, 1, 1, True

        def emit(last=False):
            name = files[file] if 0 <= file < len(files) else "?"
            self.rows.append((address, None if last else name.replace("\\", "/").rpartition("/")[2], line, statement))
        while b.at < end:
            op = b.u(1)
            if op >= first:
                op -= first
                address += op // span * shortest
                line += base + op % span
                emit()
            elif op == 0:
                n = b.leb()
                here = b.at
                kind = b.u(1)
                if kind == 1:
                    emit(True)
                    address, file, line, statement = 0, 1, 1, True
                elif kind == 2:
                    address = b.u(n - 1)
                b.at = here + n
            elif op == 1:
                emit()
            elif op == 2:
                address += b.leb() * shortest
            elif op == 3:
                line += b.leb(True)
            elif op == 4:
                file = b.leb()
            elif op == 6:
                statement = not statement
            elif op == 8:
                address += (255 - first) // span * shortest
            elif op == 9:
                address += b.u(2)
            else:
                for _ in range(lengths[op - 1]):
                    b.leb()

    def line(self, address):
        """(file, line) of the instruction at a byte address, or None."""
        k = bisect.bisect_right(self.starts, address) - 1
        # Of several rows for one address the last one counts.
        if k < 0 or self.rows[k][1] is None or self.rows[k][2] == 0:
            return None
        return self.rows[k][1], self.rows[k][2]

    def addresses(self, file, line):
        """Byte addresses where the code of a line begins; without code there, those of the next line that has some. Returns (line, addresses)."""
        own = [r for r in self.rows if r[1] == file.rpartition("/")[2] and r[2] >= line and r[3]]
        if not own:
            return None, []
        found = min(r[2] for r in own)
        out, before = [], None
        for address, name, number, statement in self.rows:
            here = (name, number)
            if number == found and name == own[0][1] and statement and here != before:
                out.append(address)
            before = here
        return found, sorted(set(out))

    # ---- functions and variables -----------------------------------------------------------------------------------------------------------------------

    def _attribute(self, entry, name):
        """An attribute, also where an entry only points to another one that has it."""
        for _ in range(8):
            if name in entry.attributes:
                return entry.attributes[name]
            other = entry.get(ORIGIN, entry.get(SPECIFICATION))
            if other not in self.entries:
                return None
            entry = self.entries[other]
        return None

    def _collect(self):
        def walk(entry):
            if entry.tag == 0x2E and LOW in entry.attributes and HIGH in entry.attributes:
                low, high = entry.get(LOW), entry.get(HIGH)
                self.functions.append((low, high if high > low and entry.unit["version"] < 4 else low + high, self._attribute(entry, NAME), entry))
            elif entry.tag == 0x34 and LOCATION in entry.attributes:
                place = entry.get(LOCATION)
                name = self._attribute(entry, NAME)
                if isinstance(place, tuple) and place[1][:1] == b"\x03" and name:
                    self.globals.setdefault(name, entry)
            for child in entry.children:
                if entry.tag != 0x2E:
                    walk(child)
        for unit in self.units:
            if "top" in unit:
                walk(unit["top"])
        self.functions.sort(key=lambda f: f[0])

    def function(self, address):
        """(low, high, name, entry) around a byte address, or None."""
        return next((f for f in self.functions if f[0] <= address < f[1]), None)

    def locals(self, address):
        """{name: entry} of the parameters and variables that exist at an address."""
        found, out = self.function(address), {}

        def walk(entry):
            for child in entry.children:
                if child.tag in (0x05, 0x34):
                    name = self._attribute(child, NAME)
                    if name:
                        out[name] = child
                elif child.tag == 0x0B:
                    low, high = child.get(LOW), child.get(HIGH)
                    if low is None or low <= address < (high if entry.unit["version"] < 4 and high > low else low + high):
                        walk(child)
        if found:
            walk(found[3])
        return out

    # ---- values ----------------------------------------------------------------------------------------------------------------------------------------------

    def kind(self, entry):
        """The type of a variable or member without its const, volatile and other names."""
        at = self._attribute(entry, TYPE)
        for _ in range(20):
            if at is None:
                return None
            entry = self.entries[at]
            if KINDS.get(entry.tag) not in ("typedef", "const", "volatile"):
                return entry
            at = entry.get(TYPE)
        return None

    def size(self, kind):
        if kind is None:
            return 0
        if KINDS.get(kind.tag) == "array":
            n = 1
            for child in kind.children:
                if child.tag == 0x21:
                    n *= child.get(COUNT, child.get(UPPER, -1) + 1)
            return n * self.size(self.kind(kind))
        return kind.get(SIZE, 2 if KINDS.get(kind.tag) == "pointer" else 0)

    def place(self, entry, machine):
        """Where a variable is: [("memory", address, size) or ("register", number, 1) or ("value", number, size)]."""
        size = self.size(self.kind(entry))
        value = self._attribute(entry, LOCATION)
        if value is None:
            constant = self._attribute(entry, CONST)
            if isinstance(constant, int):
                return [("value", constant, size)]
            raise Unknown("the compiler removed it")
        if not isinstance(value, tuple):
            value = EXPRESSION, self._from_list(value, entry, machine.address)
        return self._expression(value[1], entry, machine, size)

    def _from_list(self, at, entry, address):
        """The expression that counts at this address."""
        base = entry.unit["low"]
        if entry.unit["version"] >= 5:
            b = Bytes(self.s["debug_loclists"], at)
            while kind := b.u(1):
                if kind == 6:
                    base = b.u(entry.unit["size"])
                    continue
                if kind == 4:
                    low, high = base + b.leb(), base + b.leb()
                elif kind == 7:
                    low = b.u(entry.unit["size"])
                    high = b.u(entry.unit["size"])
                elif kind == 8:
                    low = b.u(entry.unit["size"])
                    high = low + b.leb()
                elif kind == 5:
                    low, high = 0, 1 << 32
                else:
                    raise Unknown("its place is written in a way that is not known here")
                text = b.take(b.leb())
                if low <= address < high:
                    return text
        else:
            b, n = Bytes(self.s["debug_loc"], at), entry.unit["size"]
            while True:
                low, high = b.u(n), b.u(n)
                if low == high == 0:
                    break
                if low == (1 << 8 * n) - 1:
                    base = high
                    continue
                text = b.take(b.u(2))
                if base + low <= address < base + high:
                    return text
        raise Unknown("it has no value at this place; it is not set yet or not needed any more")

    def _expression(self, text, entry, machine, size):
        b, stack, out, place, done = Bytes(text), [], [], None, False
        if not text:
            raise Unknown("the compiler removed it")
        while b.at < len(text):
            op = b.u(1)
            if op == 0x03:
                stack.append(b.u(entry.unit["size"]))
            elif 0x50 <= op <= 0x6F:
                place = ("register", op - 0x50, 1)
            elif op == 0x90:
                place = ("register", b.leb(), 1)
            elif 0x70 <= op <= 0x8F:
                stack.append(machine.wide(op - 0x70, 2) + b.leb(True))          # a pointer, whatever lies there
            elif op == 0x91:
                stack.append(self.frame_base(machine) + b.leb(True))
            elif op == 0x9C:
                stack.append(machine.cfa())
            elif 0x30 <= op <= 0x4F:
                stack.append(op - 0x30)
            elif op in (0x08, 0x0A, 0x0C):
                stack.append(b.u({0x08: 1, 0x0A: 2, 0x0C: 4}[op]))
            elif op in (0x09, 0x0B, 0x0D):
                n = {0x09: 1, 0x0B: 2, 0x0D: 4}[op]
                stack.append(int.from_bytes(b.take(n), "little", signed=True))
            elif op in (0x10, 0x11):
                stack.append(b.leb(op == 0x11))
            elif op == 0x23:
                stack.append(stack.pop() + b.leb())
            elif op in (0x1A, 0x1C, 0x1E, 0x21, 0x22, 0x24, 0x25, 0x27):
                y, x = stack.pop(), stack.pop()
                stack.append({0x1A: x & y, 0x1C: x - y, 0x1E: x * y, 0x21: x | y, 0x22: x + y, 0x24: x << (y & 63), 0x25: (x & (1 << 8 * entry.unit["size"]) - 1) >> (y & 63), 0x27: x ^ y}[op])
            elif op == 0x20:
                stack.append(~stack.pop())
            elif op == 0x1F:
                stack.append(-stack.pop())
            elif op == 0x12:
                stack.append(stack[-1])
            elif op == 0x9F:
                done = True
            elif op == 0x9E:
                stack.append(int.from_bytes(b.take(b.leb()), "little"))
                done = True
            elif op == 0x93:
                n = b.leb()
                if place:
                    out.append((place[0], place[1], n))
                elif stack:
                    out.append(("value" if done else "memory", stack.pop(), n))
                else:
                    raise Unknown("a part of it was removed by the compiler")
                place, done = None, False
            else:
                raise Unknown("its value is only known where the function was called" if op in (0xF3, 0xA3) else f"its place needs an operation ({op:#04x}) that is not known here")
        if out:
            return out
        if place:
            return [(place[0], place[1], size)]
        if not stack:
            raise Unknown("the compiler removed it")
        return [("value", stack[-1], size)] if done else [("memory", stack[-1], size)]

    def value(self, entry, machine):
        """A Python value: number, list, dict or text for what has no value."""
        raw = b""
        for where, at, n in self.place(entry, machine):
            if where == "memory":
                raw += machine.memory(at, n)
            elif where == "register":
                raw += bytes(machine.register(at + k) for k in range(n))
            else:
                raw += (at & (1 << 8 * n) - 1).to_bytes(n, "little")
        return self.decode(self.kind(entry), raw)

    def decode(self, kind, raw):
        what = KINDS.get(kind.tag) if kind is not None else None
        if what == "base":
            size, coding = kind.get(SIZE), kind.get(ENCODING)
            raw = raw[:size]
            if coding == 4 and size == 4:
                return struct.unpack("<f", raw)[0]
            if coding == 2:
                return bool(raw[0])
            return int.from_bytes(raw, "little", signed=coding in (5, 6))
        if what in ("pointer", "enum"):
            n = int.from_bytes(raw[:self.size(kind)], "little")
            if what == "enum":
                return next((self._attribute(c, NAME) for c in kind.children if c.tag == 0x28 and c.get(CONST) == n), n)
            return n
        if what == "array":
            inner = self.kind(kind)
            step = self.size(inner)
            return [self.decode(inner, raw[k:k + step]) for k in range(0, min(len(raw), 256 * max(step, 1)), step)] if step else []
        if what in ("struct", "union"):
            out = {}
            for child in kind.children:
                if child.tag == 0x0D:
                    at = child.get(MEMBER, 0)
                    if isinstance(at, tuple):
                        at = Bytes(at[1], 1).leb()
                    inner = self.kind(child)
                    out[self._attribute(child, NAME)] = self.decode(inner, raw[at:at + self.size(inner)])
            return out
        raise Unknown("its type is not known")

    # ---- frames ---------------------------------------------------------------------------------------------------------------------------------------------------

    def _frames(self):
        b, commons, self.frames = Bytes(self.s["debug_frame"]), {}, []
        while b.at < len(b.raw):
            begin = b.at
            end = b.u(4) + b.at
            mark = b.u(4)
            if mark == 0xFFFFFFFF:
                version = b.u(1)
                b.text()
                if version >= 4:
                    b.take(2)
                code, data = b.leb(), b.leb(True)
                back = b.u(1) if version == 1 else b.leb()
                commons[begin] = code, data, back, b.raw[b.at:end]
            else:
                low, length = b.u(4), b.u(4)
                self.frames.append((low, low + length, commons.get(mark), b.raw[b.at:end]))
            b.at = end

    def rules(self, address):
        """(register, offset) of the frame address and {register: offset from it} of what the function saved."""
        found = next((f for f in self.frames if f[0] <= address < f[1] and f[2]), None)
        if not found:
            raise Unknown("there is no information on the frame of this function")
        low, _, (code, data, _, first), text = found
        rule, saved, here, stack = (32, 0), {}, low, []

        for part in (first, text):
            b = Bytes(part)
            while b.at < len(part):
                op = b.u(1)
                top, low6 = op >> 6, op & 63
                if top == 1:
                    here += low6 * code
                elif top == 2:
                    saved[low6] = b.leb() * data
                elif top == 3:
                    saved.pop(low6, None)
                elif op in (0x02, 0x03, 0x04):
                    here += b.u({2: 1, 3: 2, 4: 4}[op]) * code
                elif op == 0x01:
                    here = b.u(4)
                elif op == 0x05:                              # DW_CFA_offset_extended: the register comes first, then the offset
                    register = b.leb()
                    saved[register] = b.leb() * data
                elif op == 0x0A:
                    stack.append((rule, dict(saved)))
                elif op == 0x0B:
                    rule, saved = stack.pop()
                elif op == 0x0C:
                    rule = b.leb(), b.leb()
                elif op == 0x0D:
                    rule = b.leb(), rule[1]
                elif op == 0x0E:
                    rule = rule[0], b.leb()
                elif op == 0x2E:
                    b.leb()
                elif op:
                    raise Unknown("the frame is written in a way that is not known here")
                if part is text and here > address:
                    return rule, saved
        return rule, saved

    def frame_base(self, machine):
        found = self.function(machine.address)
        base = found[3].get(FRAME) if found else None
        if base is None:
            raise Unknown("the frame of this function is not described")
        if not isinstance(base, tuple):
            base = EXPRESSION, self._from_list(base, found[3], machine.address)
        text = base[1]
        if text[:1] == b"\x9c":
            return machine.cfa()
        place = self._expression(text, found[3], machine, 2)
        if place[0][0] == "register":
            return machine.wide(place[0][1], 2)
        return place[0][1]
