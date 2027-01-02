"""Program files: Intel HEX and ELF (WP-6.39)."""
from __future__ import annotations

import base64
import binascii
import struct

FLASH, EEPROM = 0x8000, 0x400
AVR = 83                  # machine number of the ELF format


class FileFault(ValueError):
    pass


def read_hex(text):
    """{address: byte} of an Intel HEX text. Every line is checked."""
    out, base, ended = {}, 0, False
    for n, line in enumerate(text.split(), 1):
        if ended:
            raise FileFault(f"line {n}: there is something after the end record")
        try:
            raw = bytes.fromhex(line[1:]) if line[0] == ":" else b""
        except ValueError:
            raw = b""
        if len(raw) < 5 or len(raw) != raw[0] + 5:
            raise FileFault(f"line {n} is no Intel HEX record")
        if sum(raw) & 255:
            raise FileFault(f"line {n}: the check sum is wrong")
        kind, at, data = raw[3], raw[1] << 8 | raw[2], raw[4:-1]
        if kind == 0:
            for k, byte in enumerate(data):
                out[base + at + k] = byte
        elif kind == 1:
            ended = True
        elif kind in (2, 4) and len(data) == 2:
            base = (data[0] << 8 | data[1]) << (4 if kind == 2 else 16)
        elif kind not in (3, 5):
            raise FileFault(f"line {n}: record type {kind} is not known")
    if not ended:
        raise FileFault("the end record is missing, so the file may be cut off")
    return out


class Elf:
    """Sections, loadable parts and symbols of an ELF file for this processor."""

    def __init__(self, raw):
        self.raw = raw
        try:
            if raw[:6] != b"\x7fELF\x01\x01":
                raise FileFault("this is no ELF file for a small processor (32 bit, low byte first)")
            _, machine, _, self.entry, segments, sections, _, _, size, count, step, number, names = struct.unpack_from("<HHIIIIIHHHHHH", raw, 16)
            if machine != AVR:
                raise FileFault(f"the program is for machine {machine}, not for an AVR")
            self.image, self.eeprom = {}, {}
            for k in range(count):
                kind, offset, _, physical, length, _, _, _ = struct.unpack_from("<8I", raw, segments + k * size)
                if kind == 1:
                    if offset + length > len(raw):
                        raise FileFault("the file is cut off")
                    into, low = (self.eeprom, 0x810000) if physical >= 0x810000 else (self.image, 0)
                    if physical < 0x800000 or 0x810000 <= physical < 0x820000:
                        for j in range(length):
                            into[physical - low + j] = raw[offset + j]
            heads = [struct.unpack_from("<10I", raw, sections + k * step) for k in range(number)]
            table = heads[names] if heads else None
            self.sections = {}
            for head in heads:
                name = self.text(table[4] + head[0])
                if head[1] != 8:                       # 8 is a section without content in the file
                    self.sections.setdefault(name, raw[head[4]:head[4] + head[5]])
            self.symbols = {}
            for head in heads:
                if head[1] == 2 and head[6] < len(heads):
                    for k in range(head[5] // 16):
                        name, value, length, info, _, _ = struct.unpack_from("<IIIBBH", raw, head[4] + 16 * k)
                        label = self.text(heads[head[6]][4] + name)
                        if label and info & 15 in (0, 1, 2):
                            self.symbols[label] = (value, length, info & 15)
        except (struct.error, IndexError, UnicodeDecodeError, TypeError):
            raise FileFault("the ELF file is damaged") from None

    def text(self, at):
        return self.raw[at:self.raw.index(0, at)].decode() if 0 <= at < len(self.raw) else ""


def read(program):
    """(flash bytes, EEPROM bytes, Elf or None) from the text in a model: Intel HEX, or an ELF file in base64 after 'elf:'."""
    if program.startswith("elf:"):
        try:
            elf = Elf(base64.b64decode("".join(program[4:].split()), validate=True))
        except binascii.Error:
            raise FileFault("the text after 'elf:' is no base64") from None
        except ValueError as exc:
            raise FileFault(str(exc) if isinstance(exc, FileFault) else "the ELF file is damaged") from None
        image, eeprom = elf.image, elf.eeprom
    else:
        elf, image, eeprom = None, read_hex(program), {}
    if not image:
        raise FileFault("the program is empty")
    for data, size, name in ((image, FLASH, "flash"), (eeprom, EEPROM, "EEPROM")):
        if data and (max(data) >= size or min(data) < 0):
            raise FileFault(f"the program needs address {max(data):#x} and the {name} ends at {size - 1:#x}")
    return image, eeprom, elf


def as_lines(raw):
    """What goes into the field `program` for the bytes of a file."""
    if raw[:4] != b"\x7fELF":
        return raw.decode("ascii").split()
    text = base64.b64encode(raw).decode()
    return ["elf:", *(text[k:k + 120] for k in range(0, len(text), 120))]
