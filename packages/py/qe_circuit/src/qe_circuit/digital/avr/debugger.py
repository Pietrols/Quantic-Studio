"""Debugger for a program in a simulated circuit (WP-6.42).

The simulation runs in a thread of its own. When the program meets a breakpoint, that thread waits inside the microcontroller, at the time of the
instruction. So the circuit stands still as well: no capacitor discharges while somebody reads a variable.

    d = Debugger(model, folder)
    d.break_at("main.c:12")          a line, a function name or an address
    d.run()                          -> Stop(reason, time, address, file, line)
    d.variables(); d.registers(); d.step(); d.run(); d.close()
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from qe_circuit.digital.simulator import PS
from qe_circuit.errors import CircuitError

from .core import DATA_END, FLASH_WORDS
from .dwarf import DATA_SPACE, Debug, Unknown

CALLS = ("call", "rcall", "icall")
LIMIT = 200_000               # most instructions of one step over a line


@dataclass(frozen=True)
class Stop:
    """Where the program stands. `reason` is breakpoint, step, pause, fault or end."""
    reason: str
    time_s: float
    cycles: int
    address: int
    file: str | None = None
    line: int | None = None
    function: str | None = None
    message: str = ""


class Machine:
    """Registers and memory at one place of the call stack."""

    def __init__(self, chip, debug, address, sp, registers):
        self.chip, self.debug, self.address, self.sp, self.registers = chip, debug, address, sp, registers

    def register(self, n):
        return self.registers[n]

    def wide(self, n, size):
        if n == 32:
            return self.sp
        return self.registers[n] | (self.registers[n + 1] << 8 if n < 31 and size > 1 else 0)

    def memory(self, at, n):
        at = at - DATA_SPACE if DATA_SPACE <= at < DATA_SPACE + 0x10000 else at
        if not 0 <= at <= DATA_END - n:
            raise Unknown("it lies outside the data memory")
        return bytes(self.registers[a] if a < 32 else self.chip.look(a) for a in range(at, at + n))

    def frame(self):
        """(address of the frame, {register: where it was saved}).

        avr-gcc (seen with 7.3.0) forgets one push in its description of an interrupt routine: that of the flags, `in r0, 0x3f` and `push r0`.
        Everything saved after it lies one byte lower than described."""
        (register, offset), saved = self.debug.rules(self.address)
        found = self.debug.function(self.address)
        pc, pushes = found[0] // 2 if found else 0, 0
        while found and pushes < 3 and self.chip.step_at(pc).name == "push":
            pc, pushes = pc + 1, pushes + 1
        step = self.chip.step_at(pc)
        if pushes and step.name == "in" and step.io == 0x5F and self.address // 2 > pc + 1:
            offset += 1
            saved = {n: at - (at < -1 - pushes) for n, at in saved.items()}
        frame = self.wide(register, 2) + offset
        return frame, {n: frame + at for n, at in saved.items()}

    def cfa(self):
        return self.frame()[0]

    def ending(self):
        """The caller while the function already takes back what it saved. The compiler does not describe this part, so the instructions themselves are followed up to the return."""
        pc, sp, registers = self.address // 2, self.sp, list(self.registers)
        for _ in range(40):
            step = self.chip.step_at(pc)
            if step.name in ("ret", "reti"):
                high, low = self.memory(sp + 1, 2)
                return Machine(self.chip, self.debug, 2 * (high << 8 | low), sp + 2, registers)
            if step.name == "pop":
                sp += 1
                registers[self.chip.flash[pc] >> 4 & 31] = self.memory(sp, 1)[0]
            elif step.name != "out" or step.io != 0x5F:             # the flags may be written back in between
                return None
            pc += 1
        return None

    def caller(self):
        """The machine of the calling function."""
        ending = self.ending()
        if ending:
            return ending
        frame, saved = self.frame()
        registers = list(self.registers)
        for n, at in saved.items():
            if n < 32:
                registers[n] = self.memory(at, 1)[0]
        high, low = self.memory(frame - 1, 2) if 36 not in saved else self.memory(saved[36], 2)
        return Machine(self.chip, self.debug, 2 * (high << 8 | low), frame, registers)


class Debugger:
    def __init__(self, model, folder, part=None, **options):
        """`part` is the ID or path of the microcontroller when there are several."""
        self.name, self.chip_part, self.chip = part, None, None
        self.spots, self.once = {}, set()          # {word address: how the user named it}, and stops for one time
        self.mode, self.wish = "run", None
        self.stopped, self.go = threading.Event(), threading.Event()
        self.now, self.result, self.ending = None, None, False
        self.thread = threading.Thread(target=self._work, args=(model, folder, options), daemon=True)
        self.debug, self.trouble, self.failure = None, None, None
        self._begin()

    # ---- the thread of the simulation --------------------------------------------------------------------------------------------------------------

    def _work(self, model, folder, options):
        from qe_circuit.study import transient

        from .part import WATCHERS
        WATCHERS[threading.get_ident()] = self
        try:
            self.result = transient(model, folder, progress=lambda _: False if self.ending else None, **options)
        except Exception as exc:                                         # the user waits in another thread and must hear of it
            self.failure = exc
        finally:
            WATCHERS.pop(threading.get_ident(), None)
            self._tell("end")

    def attach(self, part):
        """Called by every microcontroller when its run begins."""
        if self.chip_part is not None or (self.name is not None and self.name not in (part.path, part.path.rpartition("/")[2])):
            return False
        self.chip_part, self.chip = part, part.chip
        self.debug = None
        if part.elf is not None:
            try:
                self.debug = Debug(part.elf.sections)
            except Unknown as exc:
                self.trouble = str(exc)
        self.mode = "pause"
        return True

    def wants(self, chip):
        """Asked in the running thread before an instruction: whether to stop there."""
        return self.mode != "run" or chip.pc in self.spots or chip.pc in self.once

    def arrive(self, part):
        """The circuit has come to an instruction before which the program stops. Waits here until the user goes on. False ends the run."""
        chip = part.chip
        if self.ending:
            return False
        reason = "breakpoint" if chip.pc in self.spots else "step" if self.mode == "step" or chip.pc in self.once else "pause"
        if self.mode == "step" and chip.pc not in self.spots and self.wish and not self.wish(chip):
            return True                                                 # still inside what is stepped over
        if self.mode == "run" and chip.pc in self.once and self.wish and not self.wish(chip):
            return True
        self._tell(reason)
        self.go.wait()
        self.go.clear()
        return not self.ending

    def fault(self, part):
        self._tell("fault", part.fault.message)
        self.go.wait()
        self.go.clear()

    def _tell(self, reason, message=""):
        if self.chip is not None:
            self.now = self._stop(reason, message)
        else:
            self.now = Stop(reason, 0.0, 0, 0, message=message)
        if reason == "end" and self.result is not None and self.result["status"] == "failed":
            found = self.result["diagnostics"][0]
            self.now = Stop("end", self.now.time_s, self.now.cycles, self.now.address, message=f"{found['message']} [{found['code']}]")
        self.stopped.set()

    def _stop(self, reason, message=""):
        c = self.chip
        address = 2 * c.pc
        file, line = (self.debug.line(address) if self.debug else None) or (None, None)
        function = self.debug.function(address) if self.debug else None
        return Stop(reason, self.chip_part.when(c.cycles) * PS, c.cycles, address, file, line, function[2] if function else None, message)

    # ---- what the user does -----------------------------------------------------------------------------------------------------------------------------

    def _begin(self):
        """Runs to the first instruction, so that breakpoints can be set."""
        self.thread.start()
        self.stopped.wait()
        if self.failure:
            raise self.failure
        if self.chip is None:
            message = self.now.message or "The model has no microcontroller with this name"
            raise CircuitError("DEBUGGER", message, "debugger", "part", "debugger")

    def _resume(self, mode, wish=None, once=()):
        if self.now.reason == "end":
            return self.now
        self.mode, self.wish = mode, wish
        self._stops(once)
        self.stopped.clear()
        self.go.set()
        self.stopped.wait()
        self.mode, self.wish = "pause", None
        self._stops(())
        if self.failure:
            raise self.failure
        return self.now

    def _stops(self, once):
        """Translated runs end before every place where the program may stop."""
        self.once = set(once)
        self.chip.stop_at(set(self.spots) | self.once)

    def run(self):
        """Goes on until a breakpoint, a fault or the end."""
        return self._resume("run")

    def step(self):
        """One instruction."""
        return self._resume("step")

    def step_line(self, into=True):
        """To the next line of the source. With into=False a called function runs through."""
        here, depth, count = (self.now.file, self.now.line), self.chip.sp, [0]
        if here == (None, None):
            return self.step()

        def arrived(chip):
            count[0] += 1
            if count[0] > LIMIT:
                return True
            if not into and chip.sp < depth:
                return False
            place = self.debug.line(2 * chip.pc)
            begins = place is not None and any(r[0] == 2 * chip.pc and r[3] for r in self._rows(2 * chip.pc))
            return place is not None and place != here and begins
        if not into and self.chip.step_at(self.chip.pc).name in CALLS:
            after = (self.chip.pc + self.chip.step_at(self.chip.pc).words) % FLASH_WORDS
            stop = self._resume("run", lambda chip: chip.sp >= depth, [after])
            if stop.reason != "step" or arrived(self.chip):
                return stop
        return self._resume("step", arrived)

    def _rows(self, address):
        import bisect
        k = bisect.bisect_left(self.debug.starts, address)
        while k < len(self.debug.rows) and self.debug.rows[k][0] == address:
            yield self.debug.rows[k]
            k += 1

    def finish(self):
        """Until the present function returns."""
        try:
            back = self._machine().caller()
        except (Unknown, AttributeError) as exc:
            raise CircuitError("DEBUGGER", f"The caller cannot be found: {exc}", "debugger", "finish", "debugger") from None
        return self._resume("run", lambda chip: chip.sp >= back.sp, [back.address // 2])

    def pause(self):
        """Asks a running program to stop; for a user interface that called run in another thread."""
        self.mode, self.wish = "step", None

    def break_at(self, place):
        """'file.c:12', 'function', or a byte address. Returns the places as [(address, file, line)]."""
        words = []
        if isinstance(place, int):
            words = [place]
        elif self.debug is None:
            if self.chip_part.elf is not None and place in self.chip_part.elf.symbols:
                words = [self.chip_part.elf.symbols[place][0]]
        elif ":" in place:
            file, _, line = place.rpartition(":")
            if line.isdigit():
                words = self.debug.addresses(file, int(line))[1]
        else:
            words = [self._body(low, high) for low, high, name, _ in self.debug.functions if name == place]
        if not words or any(w % 2 or not 0 <= w < 2 * FLASH_WORDS for w in words):
            raise CircuitError("NO_SUCH_PLACE", f"There is no code at {place!r}" + ("" if self.debug else "; the program has no debug information, so give a byte address"), "debugger", "place", "debugger")
        for w in words:
            self.spots[w // 2] = place
        self._stops(())
        return [(w, *((self.debug.line(w) if self.debug else None) or (None, None))) for w in words]

    def _body(self, low, high):
        """Behind what the compiler puts before the first line of a function, and never past its end: a function on one line stops at its entry."""
        rows = [r for r in self.debug.rows if low <= r[0] < high and r[3]]
        return next((r[0] for r in rows[1:] if r[2] != rows[0][2] and r[1]), low) if rows else low

    def clear(self, place=None):
        """Takes away one breakpoint, or all of them."""
        self.spots = {} if place is None else {w: p for w, p in self.spots.items() if p != place and 2 * w != place}
        self._stops(())

    # ---- looking -------------------------------------------------------------------------------------------------------------------------------------------------

    def _machine(self, level=0):
        c = self.chip
        machine = Machine(c, self.debug, 2 * c.pc, c.sp, c.m[:32])
        for _ in range(level):
            machine = machine.caller()
        return machine

    def registers(self):
        c = self.chip
        return {**{f"r{k}": c.m[k] for k in range(32)}, "pc": 2 * c.pc, "sp": c.sp, "sreg": c.s, "flags": "".join(n if c.s >> 7 - k & 1 else "-" for k, n in enumerate("ITHSVNZC")),
                "x": c.m[26] | c.m[27] << 8, "y": c.m[28] | c.m[29] << 8, "z": c.m[30] | c.m[31] << 8}

    def memory(self, at, count, space="data"):
        """Bytes from the data memory, the flash or the EEPROM. Looking changes nothing, also not a flag that a program clears by reading."""
        size = {"data": DATA_END, "flash": 2 * FLASH_WORDS, "eeprom": 1024}.get(space)
        if size is None or not 0 <= at <= at + count <= size:
            raise CircuitError("ADDRESS", f"{space} has the addresses 0 to {(size or 1) - 1}", "debugger", "address", "debugger")
        c = self.chip
        if space == "data":
            return bytes(c.look(a) for a in range(at, at + count))
        if space == "eeprom":
            return bytes(c.eeprom[at:at + count])
        return bytes(c.flash[a >> 1] >> (8 if a & 1 else 0) & 255 for a in range(at, at + count))

    def stack(self):
        """[(function, file, line, address)] from the present function outwards."""
        out, machine = [], self._machine()
        for level in range(64):
            place = self.debug.line(machine.address - 2 * bool(level)) if self.debug else None
            found = self.debug.function(machine.address - 2 * bool(level)) if self.debug else None
            out.append((found[2] if found else None, *(place or (None, None)), machine.address))
            if self.debug is None or not found or found[2] == "main":
                break
            try:
                machine = machine.caller()
            except Unknown:
                break
        return out

    def variables(self, level=0):
        """{name: value} of the function at a level of the stack. A variable without a value gives the reason as text in angle brackets."""
        if self.debug is None:
            return {}
        machine = self._machine(level)
        return {name: self._value(entry, machine) for name, entry in self.debug.locals(machine.address).items()}

    def globals(self):
        """The variables of the program, without the registers that the library lists as variables."""
        if self.debug is None:
            return {}
        machine = self._machine()
        out = {}
        for name, entry in sorted(self.debug.globals.items()):
            try:
                where = self.debug.place(entry, machine)[0]
            except Unknown:
                continue
            if where[0] == "memory" and DATA_SPACE + 0x100 <= where[1] < DATA_SPACE + DATA_END:
                out[name] = self._value(entry, machine)
        return out

    def value(self, name, level=0):
        """One variable: a local one first, then a global one."""
        found = self.variables(level)
        if name in found:
            return found[name]
        everything = self.globals()
        if name not in everything:
            raise CircuitError("NO_SUCH_NAME", f"There is no variable {name!r} here. Known are: {', '.join([*found, *everything][:20]) or 'none'}", "debugger", "name", "debugger")
        return everything[name]

    def _value(self, entry, machine):
        try:
            return self.debug.value(entry, machine)
        except (Unknown, IndexError) as exc:
            return f"<{exc}>"

    def close(self):
        """Ends the simulation. Returns its result; what was recorded up to here is kept."""
        self.ending = True
        self.go.set()
        self.thread.join()
        return self.result
