"""The ATmega328P with its peripherals (WP-6.40), counted in clock cycles. It knows nothing of volts or picoseconds: `outside` tells it the
levels at its pins and the voltages at its ADC inputs, and it tells which level every pin drives.

Facts: Microchip DS40002061B. Chapters: 12 EEPROM, 14 sleep, 15 reset and watchdog, 16 interrupts, 17 external interrupts, 18 ports, 19 to 22 timers,
23 SPI, 24 USART, 26 TWI, 28 ADC. Addresses and bit numbers as in the free header iom328p.h of avr-libc, status codes of the TWI as in its util/twi.h.

Not modelled, and reported when a program uses it: SPI slave, TWI slave and several masters, synchronous USART, timer 2 on its own crystal, the analog comparator,
writing the flash from the program, changing the clock divider.
"""
from __future__ import annotations

import math

from .core import DATA_END, SREG, Core
from .timers import ICF, LARGE, OCA, OCB, SECOND, SHARED, SMALL, TOV, Prescaler, Timer

PINB, PINC, PIND = 0x23, 0x26, 0x29
TIFR, TIMSK = (0x35, 0x36, 0x37), (0x6E, 0x6F, 0x70)
PCIFR, EIFR, EIMSK, EECR, EEDR, EEARL, EEARH, GTCCR = 0x3B, 0x3C, 0x3D, 0x3F, 0x40, 0x41, 0x42, 0x43
SPCR, SPSR, SPDR, ACSR, SMCR, MCUSR, MCUCR, SPMCSR, WDTCSR, CLKPR, PCICR, EICRA = 0x4C, 0x4D, 0x4E, 0x50, 0x53, 0x54, 0x55, 0x57, 0x60, 0x61, 0x68, 0x69
PCMSK = (0x6B, 0x6C, 0x6D)
ADCL, ADCH, ADCSRA, ADCSRB, ADMUX = 0x78, 0x79, 0x7A, 0x7B, 0x7C
TWBR, TWSR, TWAR, TWDR, TWCR, ASSR = 0xB8, 0xB9, 0xBA, 0xBB, 0xBC, 0xB6
UCSRA, UCSRB, UCSRC, UBRRL, UBRRH, UDR = 0xC0, 0xC1, 0xC2, 0xC4, 0xC5, 0xC6
B, C, D = 0, 1, 2
# compare outputs: (port, bit) of OCnA and OCnB
OUTPUTS = (((D, 6), (D, 5)), ((B, 1), (B, 2)), ((B, 3), (D, 3)))
WATCHDOG = 128_000           # hertz, chapter 15: 2K cycles are 16 ms
EEPROM_TIMES = (3.4e-3, 1.8e-3, 1.8e-3, 3.4e-3)
ADC_DIVIDERS = (2, 2, 4, 8, 16, 32, 64, 128)
BANDGAP = 1.1
ACTING = {PINB, PINC, PIND, *TIFR, PCIFR, EIFR}              # registers in reach of sbi where writing a one does something and a zero nothing
SOURCES = {3: (0, OCA), 4: (0, TOV), 5: (1, OCB), 6: (1, TOV), 7: (1, ICF)}          # chapter 28, register ADCSRB: {ADTS: (timer, its flag)}


class Outside:
    """What the chip asks its surroundings. This one is an empty desk: every pin reads what the chip drives, or low."""
    supply = 5.0
    reference = None              # volts at AREF, None when nothing is connected

    def level(self, port, bit, whole=False):
        """0 or 1 at a pin. `whole` tells that a whole port is read, so that nobody knows whether this bit matters."""
        return 0

    def volts(self, channel):
        return 0.0

    def sent(self, byte):
        """A byte has left the serial port."""

    def moved(self):
        """The chip changed what it drives."""


class Chip(Core):
    def __init__(self, frequency=16_000_000, outside=None):
        self.frequency, self.outside = frequency, outside or Outside()
        self.eeprom = [0xFF] * 1024
        self.first, self.third = Prescaler(), Prescaler()
        self.timers = [Timer(0, self.first, SMALL, SHARED, False), Timer(1, self.first, LARGE, SHARED, True), Timer(2, self.third, SMALL, SECOND, False)]
        self.notes = {}                          # what was used but is not modelled: {code: message}
        self.vectors = self._vectors()
        self.reset_flags = 1                     # power on
        super().__init__()
        self._registers()

    # ---- reset --------------------------------------------------------------------------------------------------------------------------------

    def start(self):
        now = getattr(self, "cycles", 0)
        super().start()
        self.cycles = now
        for a in range(32, 256):
            self.m[a] = 0
        self.m[MCUSR], self.m[UCSRA], self.m[UCSRC], self.m[TWSR], self.m[TWDR], self.m[TWAR] = self.reset_flags, 0x20, 0x06, 0xF8, 0xFF, 0xFE
        self.first.origin = self.third.origin = now
        for t in self.timers:
            t.reset()
        self.jobs = {}                           # {name: (cycle, function, whether the outside is involved)}
        self.dirty, self.next = True, 0
        self.high = 0                            # TEMP register of the 16 bit accesses
        self.changes, self.lines = 0, 0          # bits of EIFR and PCIFR
        self.unlocked = {}                       # timed sequences: {name: last cycle}
        self.spi_seen = False
        self.tx, self.shifting, self.rx, self.frame = None, None, (), None
        self.serial_level, self.spi_lines, self.twi = 1, None, None
        self.twi_lines = (1, 1)
        self.adc_first, self.adc_value, self.adc_locked = True, 0, False
        self.adc_origin = now                    # beginning of the divided clock
        self.sleeping = None
        self.busy = None                         # the processor is in the middle of something until this cycle; `cycles` may be earlier
        self.begun = None                        # first cycle of an instruction that has still to touch a peripheral in its last one
        self.shown = now                         # end of the cycle in which the last thing was done
        self.passed = -1                         # the cycle at which a debugger has let the program go on
        if self.reset_flags & 8:
            self.m[WDTCSR] = 8                   # the watchdog stays on until the program clears WDRF
        self.watch(now)
        self.replan()

    def restart(self, flag):
        """A reset from inside or from the pin; `flag` is the bit in MCUSR."""
        self.reset_flags = self.m[MCUSR] | flag
        self.start()
        self.outside.moved()

    def note(self, code, message):
        self.notes.setdefault(code, (self.cycles, message))

    # ---- registers -----------------------------------------------------------------------------------------------------------------------------------

    def _registers(self):
        r, w = self.reads, self.writes
        for port, pin in enumerate((PINB, PINC, PIND)):
            r[pin] = lambda a, port=port: self.pins(port)
            w[pin] = lambda a, v, pin=pin: self.set_port(pin + 2, self.m[pin + 2] ^ v)       # a one toggles the output
            w[pin + 1] = w[pin + 2] = self.set_port
        for t, base in zip(self.timers, (0x44, 0x80, 0xB0), strict=True):
            n = t.number
            r[TIFR[n]] = lambda a, t=t: self.synced(t).flags
            w[TIFR[n]] = lambda a, v, t=t: self.clear_flags(t, v)
            w[TIMSK[n]] = lambda a, v, t=t: self.set_mask(t, a, v)
            w[base] = lambda a, v, t=t: self.set_control(t, a, v, "a")
            w[base + 1] = lambda a, v, t=t: self.set_control(t, a, v, "b")
            if n != 1:
                r[base + 2] = lambda a, t=t: self.synced(t).count
                w[base + 2] = lambda a, v, t=t: self.set_timer(t, "set_count", v)
                for k in (0, 1):
                    r[base + 3 + k] = lambda a, t=t, k=k: t.buffer[k]
                    w[base + 3 + k] = lambda a, v, t=t, k=k: self.set_timer(t, "compare", k, v)
        w[0x82] = lambda a, v: self.forced(self.timers[1], v)
        self._wide(0x84, lambda: self.synced(self.timers[1]).count, lambda v: self.set_timer(self.timers[1], "set_count", v))
        self._wide(0x86, lambda: self.synced(self.timers[1]).icr, self.set_icr)
        for k in (0, 1):
            self._wide(0x88 + 2 * k, lambda k=k: self.timers[1].buffer[k], lambda v, k=k: self.set_timer(self.timers[1], "compare", k, v), direct=True)
        w[GTCCR] = self.reset_prescalers
        w[ASSR] = lambda a, v: self.refuse(a, v, 0x60, "TIMER2_CRYSTAL", "Timer 2 on its own crystal is not modelled; it goes on with the system clock")
        r[PCIFR], r[EIFR] = lambda a: self.lines, lambda a: self.changes
        w[PCIFR], w[EIFR] = lambda a, v: self.clear_lines("lines", v), lambda a, v: self.clear_lines("changes", v)
        for a in (EIMSK, PCICR, EICRA, *PCMSK, SMCR):
            w[a] = self.plain
        w[MCUCR] = self.set_mcucr
        w[MCUSR] = lambda a, v: self.m.__setitem__(a, self.m[a] & v)
        w[EECR] = self.eeprom_control
        w[WDTCSR] = self.set_watchdog
        w[CLKPR] = lambda a, v: self.refuse(a, v, 0x0F, "CLOCK_DIVIDER", "Changing the clock divider is not modelled; the clock stays as given")
        w[SPMCSR] = lambda a, v: self.refuse(a, v, 0x01, "FLASH_WRITE", "Writing the flash from the program is not modelled")
        w[ACSR] = lambda a, v: self.refuse(a, v, 0x0C, "ANALOG_COMPARATOR", "The analog comparator is not modelled")
        w[SPCR], w[SPSR], w[SPDR], r[SPSR], r[SPDR] = self.spi_control, self.spi_double, self.spi_send, self.spi_status, self.spi_data
        w[UCSRA], w[UCSRB], w[UCSRC], w[UDR], r[UDR], r[UCSRA] = self.serial_a, self.serial_b, self.serial_c, self.serial_send, self.serial_data, self.serial_status
        r[UCSRB] = self.serial_control
        w[ADCSRA], w[ADMUX], w[ADCSRB], r[ADCL], r[ADCH] = self.adc_control, self.plain, self.adc_source, self.adc_low, self.adc_high
        w[ADCL] = w[ADCH] = lambda a, v: None
        w[TWCR], w[TWSR], w[TWDR], w[TWAR] = self.twi_control, lambda a, v: self.m.__setitem__(a, self.m[a] & 0xF8 | v & 3), self.plain, self.plain
        self.visible = {PINB, PINB + 1, PINB + 2, PINC, PINC + 1, PINC + 2, PIND, PIND + 1, PIND + 2, 0x44, 0x45, 0x80, 0x81, 0x82, 0xB0, 0xB1, 0x46, 0x47, 0x48, 0x84, 0x86, 0x88, 0x8A, 0xB2, 0xB3, 0xB4,
                        MCUCR, UCSRB, SPCR, SPDR, UDR, TWCR, ADCSRA, ADCSRB, EIMSK, PCICR, EICRA, *PCMSK, GTCCR, WDTCSR, SMCR, -1}

    def _wide(self, low, get, put, direct=False):
        """16 bit registers go through one common high byte: reading the low byte stores the high one, writing the high byte waits for the low one."""
        def read_low(a):
            v = get()
            if not direct:
                self.high = v >> 8
            return v & 255
        self.reads[low], self.reads[low + 1] = read_low, (lambda a: get() >> 8) if direct else (lambda a: self.high)
        self.writes[low] = lambda a, v: put(self.high << 8 | v)
        self.writes[low + 1] = lambda a, v: setattr(self, "high", v)

    def plain(self, a, v):
        self.m[a] = v
        self.replan()

    def refuse(self, a, v, mask, code, message):
        self.m[a] = v
        if v & mask:
            self.note(code, message)

    def replan(self):
        self.next, self.dirty = 0, True

    # ---- ports ------------------------------------------------------------------------------------------------------------------------------------------

    def set_port(self, a, v):
        self.m[a] = v
        self.outside.moved()

    def set_mcucr(self, a, v):
        if v & 2:
            self.note("BOOT_VECTORS", "Interrupt vectors in the boot section are not modelled")
        self.m[a] = v
        self.outside.moved()

    def pins(self, port):
        return sum(self.outside.level(port, bit, True) << bit for bit in range(8))

    def write_bit(self, a, mask, on):
        """sbi and cbi work on one bit only (data sheet, chapter 18 and the notes below the register summary). Where a one acts, a toggle or a flag, the other bits must not be written back."""
        if a in ACTING:
            if on:
                self.write(a, mask)
        else:
            super().write_bit(a, mask, on)

    def write(self, a, v):
        super().write(a, v)
        if a == SREG:
            self.dirty = True                    # an interrupt that waited may be allowed now

    def read_bit(self, a, bit):
        if a in (PINB, PINC, PIND):
            return self.outside.level((a - PINB) // 3, bit)
        return super().read_bit(a, bit)

    def drive(self, port, bit):
        """What the chip puts on a pin: 0, 1, H for the pull-up, Z for nothing."""
        pin = PINB + 3 * port
        out, direction = self.m[pin + 2] >> bit & 1, self.m[pin + 1] >> bit & 1
        if port == D and bit < 2:
            control = self.m[UCSRB]
            if bit == 1 and (control & 8 or self.shifting is not None):          # switched off, it still finishes what it has
                return str(self.serial_level)
            if bit == 0 and control & 16:
                direction = 0
        elif port == B and bit >= 2 and self.spi_lines is not None:
            if bit == 5 and direction:
                return str(self.spi_lines[0])
            if bit == 3 and direction:
                return str(self.spi_lines[1])
            if bit == 4:
                direction = 0
        elif port == C and bit in (4, 5) and self.m[TWCR] & 4:
            return "0" if not self.twi_lines[bit == 4] else "H" if out else "Z"
        for t, places in zip(self.timers, OUTPUTS, strict=True):
            for n in (0, 1):
                if places[n] == (port, bit) and t.com[n] and direction:
                    return str(t.level[n])
        if direction:
            return str(out)
        return "H" if out and not self.m[MCUCR] & 16 else "Z"

    # ---- timers -------------------------------------------------------------------------------------------------------------------------------------------

    def synced(self, t):
        before = t.flags
        if t.sync(self.cycles):
            self.outside.moved()
        if t.wanted & t.flags & ~before:             # only a flag that rises starts a conversion
            self.trigger()
        return t

    def after(self, t):
        """Something about a timer was changed by the program."""
        self.replan()
        self.outside.moved()

    def set_control(self, t, a, v, which):
        self.synced(t)
        if which == "a":
            t.control_a(v, self.cycles)
        else:
            t.control_b(v, self.cycles)
            if t.number != 1:
                self.forced(t, v)
        self.m[a] = v & 0x3F if which == "b" and t.number != 1 else v
        self.after(t)

    def forced(self, t, v):
        for n, bit in ((0, 128), (1, 64)):
            if v & bit:
                t.force(n)
        self.after(t)

    def set_timer(self, t, name, *values):
        getattr(self.synced(t), name)(*values)
        self.after(t)

    def set_icr(self, v):
        if self.synced(self.timers[1]).source == "i":           # writable only in the modes that use it as the top
            self.timers[1].icr = v
            self.after(self.timers[1])
        else:
            self.note("ICR1_LOCKED", "The program writes ICR1 before it chooses a mode with ICR1 as the top. The chip ignores that; set the mode bits first")

    def set_mask(self, t, a, v):
        self.synced(t).mask = self.m[a] = v & (0x27 if t.number == 1 else 7)
        self.replan()

    def clear_flags(self, t, v):
        self.synced(t).flags &= ~v
        self.replan()

    def reset_prescalers(self, a, v):
        for t in self.timers:
            self.synced(t)
        for bit, scaler in ((1, self.first), (2, self.third)):
            if v & bit:
                scaler.origin = self.cycles
                for t in self.timers:
                    if t.prescaler is scaler and t.divider > 0:
                        t.at = 0
        if v & 128:
            self.note("TIMER_STOP", "Holding the prescalers with TSM is not modelled")
        self.replan()

    # ---- external interrupts and other inputs ---------------------------------------------------------------------------------------------------------------

    def clear_lines(self, name, v):
        setattr(self, name, getattr(self, name) & ~v)
        self.replan()

    def listens(self, port, bit):
        """Whether a change at this pin can do something without an instruction that reads it."""
        m = self.m
        # The flags of edges rise whether or not their interrupts are allowed: the program may read them, or allow the interrupt later.
        if port == D and bit in (2, 3) and (m[EICRA] >> 2 * (bit - 2) & 3 or m[EIMSK] >> bit - 2 & 1):
            return True
        if m[PCMSK[port]] >> bit & 1:
            return True
        if port == D and bit == 0 and m[UCSRB] & 16:
            return True
        if port == D and bit in (4, 5) and self.timers[bit - 4].divider < 0:
            return True
        if port == B and bit == 0 and self.timers[1].divider and self.timers[1].source != "i":
            return True
        return bool(port == C and bit in (4, 5) and m[TWCR] & 4)

    def input(self, port, bit, level):
        """A pin has a new level at the present cycle."""
        self.shown = self.cycles
        m = self.m
        if port == D and bit in (2, 3):
            sense = m[EICRA] >> 2 * (bit - 2) & 3
            if sense == 1 or sense == 2 + level:
                fresh = not self.changes >> bit - 2 & 1
                self.changes |= 1 << bit - 2
                if fresh and bit == 2 and self.source() == 2:
                    self.trigger()
        if m[PCMSK[port]] >> bit & 1:
            self.lines |= 1 << port
        if port == D and bit in (4, 5):
            t = self.timers[bit - 4]
            if t.divider == (-1 if level else -2):
                t.edges += 1
                self.synced(t)
        if port == B and bit == 0 and self.timers[1].divider and bool(self.timers[1].b & 64) == bool(level):
            t = self.synced(self.timers[1])
            before = t.flags
            t.capture()
            if t.wanted & t.flags & ~before:
                self.trigger()
        if port == D and bit == 0 and m[UCSRB] & 16 and not level and self.frame is None:
            self.frame = ()
            self.job("rx", self.cycles + self.bit_time() // 2, self.receive_bit, True)
        self.replan()

    # ---- jobs ---------------------------------------------------------------------------------------------------------------------------------------------------

    def job(self, name, cycle, function, outside=False):
        self.jobs[name] = (cycle, function, outside)
        self.next = 0

    def plan(self):
        """The cycle of the next event, and whether it involves the outside."""
        best, outside = None, False
        for cycle, _, out in self.jobs.values():
            if best is None or cycle < best:
                best, outside = cycle, out
            elif cycle == best:
                outside |= out
        for t in self.timers:
            at = t.next(self.cycles)
            if at is not None:
                out = bool(t.com[0] or t.com[1] or t.wanted)
                if best is None or at < best:
                    best, outside = at, out
                elif at == best:
                    outside |= out
        self.next = best if best is not None else 1 << 62
        self.next_outside = outside

    def happen(self):
        """Everything that is due at the present cycle."""
        now = self.shown = self.cycles
        for name, (cycle, function, _) in sorted(self.jobs.items(), key=lambda x: x[1][0]):
            if cycle <= now and self.jobs.get(name, (None,))[0] == cycle:
                del self.jobs[name]
                function(cycle)
        for t in self.timers:
            if t.heard() and t.divider > 0:
                self.synced(t)
        self.next, self.dirty = 0, True

    # ---- interrupts --------------------------------------------------------------------------------------------------------------------------------------------------

    def _vectors(self):
        """In the order of their priority: (number, whether it asks, what serving it clears)."""
        t0, t1, t2 = self.timers

        def of(t, flag):
            return (lambda: t.flags & t.mask & flag), lambda: setattr(t, "flags", t.flags & ~flag)

        def m(a, mask):
            return self.m[a] & mask == mask

        def nothing():
            pass

        def external(n):
            def asks():
                if not self.m[EIMSK] >> n & 1:
                    return False
                return bool(self.changes >> n & 1) or (self.m[EICRA] >> 2 * n & 3 == 0 and not self.outside.level(D, 2 + n))
            return asks, lambda: setattr(self, "changes", self.changes & ~(1 << n))

        def line(n):
            return (lambda: self.lines & self.m[PCICR] & 1 << n), lambda: setattr(self, "lines", self.lines & ~(1 << n))

        def drop(a, bit):
            return lambda: self.m.__setitem__(a, self.m[a] & ~bit)
        return [(1, *external(0)), (2, *external(1)), (3, *line(0)), (4, *line(1)), (5, *line(2)), (6, lambda: m(WDTCSR, 0xC0), self.watchdog_served),
                (7, *of(t2, OCA)), (8, *of(t2, OCB)), (9, *of(t2, TOV)), (10, *of(t1, ICF)), (11, *of(t1, OCA)), (12, *of(t1, OCB)), (13, *of(t1, TOV)),
                (14, *of(t0, OCA)), (15, *of(t0, OCB)), (16, *of(t0, TOV)), (17, lambda: self.m[SPCR] & 128 and self.m[SPSR] & 128, drop(SPSR, 128)),
                (18, lambda: self.m[UCSRB] & 128 and self.rx, nothing), (19, lambda: self.m[UCSRB] & 32 and self.m[UCSRA] & 32, nothing), (20, lambda: self.m[UCSRB] & 64 and self.m[UCSRA] & 64, drop(UCSRA, 64)),
                (21, lambda: m(ADCSRA, 0x18), drop(ADCSRA, 16)), (22, lambda: m(EECR, 8) and not self.m[EECR] & 2, nothing), (24, lambda: m(TWCR, 0x81), nothing)]

    def asking(self):
        """The first interrupt that is enabled and asks, or None."""
        for number, asks, clear in self.vectors:
            if asks():
                return number, clear
        return None

    def serve(self, found):
        """Four cycles: the present place goes to the stack and the program goes on at the vector."""
        number, clear = found
        clear()
        self.s_now, self.s_new = self.s, None
        self.push(self.pc & 255)
        self.push(self.pc >> 8)
        self.s &= 127
        self.pc = 2 * number
        self.cycles += 4
        self.dirty = True

    # ---- the run ------------------------------------------------------------------------------------------------------------------------------------------------------------

    watcher = None                # a debugger; it is asked before every place in `stops`, and before every instruction while it steps

    def look(self, a):
        """A byte of the data memory as it stands, without the side effects of reading."""
        if a == SREG:
            return self.s
        if a in (0x5D, 0x5E):
            return self.sp >> (8 if a == 0x5E else 0) & 255
        kept = self.save() if a in self.reads else None
        if kept is None:
            return self.m[a]
        try:
            return self.reads[a](a)
        finally:
            self.restore(kept)

    def advance(self, limit, look=False):
        """Runs until `limit` cycles. With `look` it stops before anything that involves the outside and returns True there."""
        fast = self.fast
        watched = look and self.watcher is not None
        while self.cycles < limit:
            if self.cycles >= self.next:
                self.plan()
                if self.cycles >= self.next:
                    if look and self.next_outside:
                        return True
                    self.happen()
                    continue
            if self.busy is not None:
                if self.busy > self.cycles:
                    self.cycles = min(self.busy, self.next, limit)
                    continue
                self.busy = None
            if self.begun is not None:
                if look and self.touches():
                    return True
                self.end_one(limit)
                if self.broken:
                    return False
                continue
            if self.hold:
                if watched and (self.watcher.mode != "run" or self.pc in self.stops) and self.passed != self.cycles:
                    return True
                self.hold = 0                     # after sei and reti one more instruction comes first
                self.dirty = True
                if look and self.touches():
                    self.hold = 1
                    return True
                self.begin_one(limit)
                continue
            if self.dirty:
                self.dirty = False
                if self.s & 128 and (found := self.asking()):
                    begin = self.cycles
                    if self.asleep:
                        self.wake_up()
                    self.serve(found)
                    self.back(begin, limit)
                    continue
            if watched and not self.asleep and (self.watcher.mode != "run" or self.pc in self.stops) and self.passed != self.cycles:
                return True
            edge = min(limit, self.next)
            if self.asleep:
                self.cycles = max(edge, self.cycles)
                continue
            self.edge = edge
            found = fast.get(self.pc, 0) if not watched or self.watcher.mode == "run" else None        # one by one while a debugger steps
            if found == 0:
                found = fast[self.pc] = self.translate(self.pc, False)
            if found is None or self.cycles + found[1] > edge or found[0](self) is False:
                if self.cycles >= edge:
                    continue
                if look and self.touches():
                    return True
                self.begin_one(limit)
            if self.broken:
                return False
        return False

    def touches(self):
        a = self.address()
        return a in self.visible

    def act(self):
        """Does the one thing before which `advance` stopped."""
        self.plan()
        if self.cycles >= self.next:
            self.happen()
            return
        self.shown = self.cycles
        if self.busy is not None and self.busy > self.cycles:
            return
        self.busy = None
        self.dirty = True
        if self.begun is not None:
            self.end_one()
        else:
            self.hold = 0
            self.begin_one()

    # An instruction may take several cycles, and a timer, a transfer or a pin may have an event in the middle of it. Every event must happen at its own
    # cycle: two of them taken together could hide a pulse. An instruction that touches a peripheral does so in its last cycle, so the events up to there
    # come first. All others do not see the peripherals at all: they are carried out at once, and the time goes back to the event.

    def begin_one(self, limit=math.inf):
        step = self.step_at(self.pc)
        self.begun = self.cycles
        last = self.cycles + step.cycles - 1
        if (step.io is not None or step.data) and last > self.cycles and min(self.next, limit) <= last:
            self.busy = last
        else:
            self.end_one(limit)

    def end_one(self, limit=math.inf):
        step = self.step_at(self.pc)
        self.cycles, self.begun = self.begun, None
        first = self.cycles + step.cycles - 1 if step.io is not None or step.data else self.cycles
        self.edge = self.cycles + 1
        self.one()
        self.shown = self.cycles
        self.back(first, limit)

    def back(self, first, limit):
        """The processor is through until the present cycle. Goes back to the next event or to the limit if that is earlier, but not before `first`."""
        if self.next < self.cycles:
            self.plan()
        to = max(min(self.next, limit), first)
        if to < self.cycles:
            self.busy, self.cycles = self.cycles, to

    def special(self, name):
        if name == "wdr":
            self.watch(self.cycles)
        elif name == "sleep":
            if self.m[SMCR] & 1:
                self.asleep, self.dirty = True, True
                mode = self.m[SMCR] >> 1 & 7
                if mode == 1 and self.m[ADCSRA] & 0xC0 == 0x80:
                    self.adc_begin()                     # less noise: the conversion starts by itself
                if mode:
                    # Everything on the system clock stands still. The timers go on from where they stopped.
                    for t in self.timers:
                        self.synced(t)
                    if any(n in self.jobs for n in ("tx", "rx", "spi", "twi")):
                        self.note("SLEEP_CUTS", "The program sleeps deeply while a transfer is running; here the transfer goes on, in the part it stops")
                    self.sleeping = self.cycles
                    self.held = [(t, t.divider) for t in self.timers if t.divider > 0]
                    for t, _ in self.held:
                        t.divider = 0
                    self.next = 0
        elif name == "spm":
            self.note("FLASH_WRITE", "Writing the flash from the program is not modelled")
        else:
            super().special(name)

    def wake_up(self):
        self.asleep = False
        self.cycles += 4
        if self.sleeping is not None:
            slept = self.cycles - self.sleeping
            self.first.origin += slept
            self.third.origin += slept
            for t, divider in self.held:
                t.divider = divider
            self.sleeping = None
        self.next = 0

    # ---- a picture of everything, to go back to ----------------------------------------------------------------------------------------------------------------------------------

    KEPT = ("pc", "s", "sp", "cycles", "hold", "asleep", "broken", "dirty", "next", "high", "changes", "lines", "spi_seen", "tx", "shifting", "rx", "frame", "serial_level", "spi_lines", "twi", "twi_lines",
            "adc_first", "adc_origin", "adc_value", "adc_locked", "sleeping", "reset_flags", "dog", "passed", "busy", "begun", "shown")

    def save(self):
        return (self.m[:], {k: getattr(self, k) for k in self.KEPT}, [{k: list(v) if isinstance(v, list) else v for k, v in vars(t).items()} for t in self.timers], self.first.origin, self.third.origin,
                dict(self.jobs), dict(self.unlocked), self.eeprom[:], list(getattr(self, "held", ())), dict(self.notes))

    def restore(self, kept):
        m, values, timers, first, third, jobs, unlocked, eeprom, held, notes = kept
        self.m[:] = m
        for k, v in values.items():
            setattr(self, k, v)
        for t, was in zip(self.timers, timers, strict=True):
            for k, v in was.items():
                setattr(t, k, list(v) if isinstance(v, list) else v)
        self.first.origin, self.third.origin, self.jobs, self.unlocked, self.eeprom[:], self.held, self.notes = first, third, dict(jobs), dict(unlocked), eeprom, list(held), dict(notes)

    # ---- EEPROM --------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def eeprom_control(self, a, v):
        old, m, now = self.m[a], self.m, self.cycles
        address = (m[EEARL] | m[EEARH] << 8) & 1023
        keep = old & 2 | v & 0x38
        if v & 4 and not v & 2:
            keep |= 4
            self.unlocked["eeprom"] = now + 4
        elif v & 2 and old & 4 and not old & 2 and now <= self.unlocked.get("eeprom", -1):
            mode = v >> 4 & 3
            byte = m[EEDR]
            self.eeprom[address] = 0xFF if mode == 1 else self.eeprom[address] & byte if mode == 2 else byte
            keep |= 2
            self.extra(2)
            self.job("eeprom", now + round(EEPROM_TIMES[mode] * self.frequency), self.eeprom_done)
        elif v & 1 and not old & 2:
            m[EEDR] = self.eeprom[address]
            self.extra(4)
        m[a] = keep
        self.replan()

    def extra(self, cycles):
        """The processor stands still for some cycles more than the instruction takes."""
        self.pause = cycles

    def one(self):
        self.pause = 0
        super().one()
        self.cycles += self.pause

    def eeprom_done(self, cycle):
        self.m[EECR] &= ~2

    # ---- watchdog ----------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def watch(self, now):
        """Starts the time anew."""
        v = self.m[WDTCSR]
        self.dog = v & 0x48
        if self.dog:
            p = min(v & 7 | v >> 2 & 8, 9)
            self.job("watchdog", now + round((2048 << p) / WATCHDOG * self.frequency), self.bark)
        else:
            self.jobs.pop("watchdog", None)

    def set_watchdog(self, a, v):
        old, now = self.m[a], self.cycles
        free = now <= self.unlocked.get("watchdog", -1)
        if v & 0x18 == 0x18:
            self.unlocked["watchdog"] = now + 4
        new = old & 0x2F | v & 0x40 | (old & ~v & 0x80)
        if free:
            new = new & ~0x2F | v & 0x2F
        elif v & 8:
            new |= 8
        if self.m[MCUSR] & 8:
            new |= 8                             # WDE cannot be cleared before WDRF
        self.m[a] = new & ~0x10
        if (new ^ old) & 0x6F:
            self.watch(now)
        self.replan()

    def bark(self, cycle):
        v = self.m[WDTCSR]
        if v & 0x40:
            self.m[WDTCSR] |= 0x80
            self.watch(cycle)
        else:
            self.restart(8)

    def watchdog_served(self):
        """With both bits set the first time asks and the second time resets."""
        v = self.m[WDTCSR] & ~0x80
        self.m[WDTCSR] = v & ~0x40 if v & 8 else v

    # ---- serial port --------------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def bit_time(self):
        return (8 if self.m[UCSRA] & 2 else 16) * ((self.m[UBRRL] | self.m[UBRRH] << 8 & 0xF00) + 1)

    def form(self):
        """(data bits, parity: 0 none, 2 even, 3 odd, stop bits)"""
        size = self.m[UCSRC] >> 1 & 3 | self.m[UCSRB] & 4
        return {0: 5, 1: 6, 2: 7, 3: 8, 7: 9}.get(size, 8), self.m[UCSRC] >> 4 & 3, 2 if self.m[UCSRC] & 8 else 1

    def serial_status(self, a):
        return self.m[a] & 0x63 | (128 if self.rx else 0) | (self.rx[0][1] if self.rx else 0)

    def serial_a(self, a, v):
        self.m[a] = self.m[a] & ~(v & 64) & ~3 | v & 3
        self.replan()

    def serial_control(self, a):
        """With the ninth bit of the byte that is to be read next."""
        return self.m[a] & ~2 | (self.rx[0][0] >> 7 & 2 if self.rx else 0)

    def serial_b(self, a, v):
        self.m[a] = v & 0xFD
        if not v & 16:
            self.rx, self.frame = (), None
            self.jobs.pop("rx", None)
        self.replan()
        self.outside.moved()

    def serial_c(self, a, v):
        self.refuse(a, v, 0xC0, "USART_MODE", "Only the asynchronous mode of the serial port is modelled")

    def serial_send(self, a, v):
        if not self.m[UCSRB] & 8 or not self.m[UCSRA] & 32:
            return                                        # without the transmitter, or with a full buffer, the byte is ignored
        self.m[UCSRA] &= ~32                              # TXC is cleared by its interrupt or by writing a one, not here
        self.tx = v | self.m[UCSRB] << 8 & 256
        if self.shifting is None:
            self.job("tx", self.cycles + 1, self.send_bit, True)
        self.replan()

    def send_bit(self, cycle):
        """The next bit of the frame goes to the pin."""
        if not self.shifting:
            if self.shifting is not None and self.tx is None:
                self.shifting = None                       # the last stop bit is over
                self.m[UCSRA] |= 64
                self.dirty = True
                self.outside.moved()
                return
            data, parity, stop = self.form()
            byte, self.tx = self.tx & (1 << data) - 1, None
            self.m[UCSRA] |= 32
            bits = [0, *(byte >> k & 1 for k in range(data))]
            if parity > 1:
                bits.append((bin(byte).count("1") & 1) ^ (parity & 1))
            self.shifting = (*bits, *([1] * stop))
            self.outside.sent(byte)
        self.serial_level, self.shifting = self.shifting[0], self.shifting[1:]
        self.outside.moved()
        self.job("tx", cycle + self.bit_time(), self.send_bit, True)

    def receive_bit(self, cycle):
        """In the middle of a bit."""
        level = self.outside.level(D, 0)
        data, parity, _ = self.form()
        got = (*self.frame, level)
        if len(got) == 1 and level:
            self.frame = None                              # the start bit was only a short pulse
            return
        if len(got) < 1 + data + (parity > 1) + 1:
            self.frame = got
            self.job("rx", cycle + self.bit_time(), self.receive_bit, True)
            return
        self.frame = None
        byte = sum(b << k for k, b in enumerate(got[1: 1 + data]))
        wrong = (0 if level else 16) | (4 if parity > 1 and (sum(got[1: 2 + data]) & 1) != (parity & 1) else 0)
        if len(self.rx) >= 2:
            self.rx = (*self.rx[:1], (self.rx[1][0], self.rx[1][1] | 8))      # nobody read in time
        else:
            self.rx = (*self.rx, (byte, wrong))
        self.replan()

    def serial_data(self, a):
        if not self.rx:
            return 0
        byte, self.rx = self.rx[0][0], self.rx[1:]
        self.replan()
        return byte & 255

    # ---- SPI, as master ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def spi_control(self, a, v):
        self.m[a] = v
        if v & 64 and not v & 16:
            self.note("SPI_SLAVE", "The SPI as a slave is not modelled")
        self.spi_lines = (v >> 3 & 1, 1) if v & 0x50 == 0x50 else None
        self.replan()
        self.outside.moved()

    def spi_double(self, a, v):
        self.m[a] = self.m[a] & 0xFE | v & 1

    def spi_status(self, a):
        self.spi_seen = bool(self.m[a] & 0xC0)
        return self.m[a]

    def spi_data(self, a):
        if self.spi_seen:
            self.m[SPSR] &= 0x3F
            self.spi_seen = False
        return self.m[a]

    def spi_send(self, a, v):
        if self.spi_seen:
            self.m[SPSR] &= 0x3F
            self.spi_seen = False
        if self.spi_lines is None:
            self.m[a] = v
            return
        if "spi" in self.jobs:
            self.m[SPSR] |= 64                             # the byte under way goes on, the new one is lost
            return
        order = range(8) if self.m[SPCR] & 32 else range(7, -1, -1)
        self.spi_step(self.cycles + 1, tuple(v >> k & 1 for k in order), (), 0)

    def spi_step(self, cycle, bits, got, edge):
        """`edge` counts the 16 edges of the clock. Phase 0 puts data out half a clock before the first edge, phase 1 with it."""
        def work(now):
            control = self.m[SPCR]
            idle, phase = control >> 3 & 1, control >> 2 & 1
            clock, line = self.spi_lines or (idle, 1)
            mine, answers = bits, got
            if edge:
                clock = idle ^ (edge & 1)
            leading = edge & 1
            if (phase == 0 and (edge == 0 or not leading)) or (phase == 1 and leading):
                if mine:
                    line, mine = mine[0], mine[1:]
            if edge and (leading if phase == 0 else not leading):
                answers = (*answers, self.outside.level(B, 4))
            if self.spi_lines is not None:
                self.spi_lines = (clock, line)
            self.outside.moved()
            if edge == 16:
                order = range(8) if control & 32 else range(7, -1, -1)
                self.m[SPDR] = sum(b << k for b, k in zip(answers, order, strict=True))
                self.m[SPSR] |= 128
                self.dirty = True
            else:
                self.spi_step(now + self.spi_half(), mine, answers, edge + 1)
        self.job("spi", cycle, work, True)

    def spi_half(self):
        return (4, 16, 64, 128)[self.m[SPCR] & 3] // (4 if self.m[SPSR] & 1 else 2)

    # ---- two wire interface, as master -----------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def twi_control(self, a, v):
        """Writing a one to TWINT starts the next action. Actions are steps of a quarter of the clock period."""
        old = self.m[a]
        self.m[a] = old & 0x80 & ~v | v & 0x7D
        if not v & 4:
            self.twi, self.twi_lines = None, (1, 1)
            self.jobs.pop("twi", None)
        elif v & 0x80 and "twi" not in self.jobs:
            if v & 0x40 and not v & 0x30 and self.twi is None:
                self.note("TWI_SLAVE", "The two wire interface as a slave is not modelled")
            elif v & 0x10:
                self.twi_run([("stop",)])
            elif v & 0x20:
                self.twi_run([("start",)])
            elif self.twi is not None:
                self.twi_run([("byte",)])
        self.replan()
        self.outside.moved()

    def quarter(self):
        return max((16 + 2 * self.m[TWBR] * 4 ** (self.m[TWSR] & 3)) // 4, 1)

    def twi_run(self, plan):
        kind = plan[0][0]
        if kind == "start":
            # Data falls while the clock is high. For a repeated start both lines are let go first.
            steps = [(0, 1), (1, 1), (1, 1), (1, 0), (0, 0)] if self.twi is not None else [(1, 1), (1, 0), (0, 0)]
            done = ("start", 0x10 if self.twi is not None else 0x08)
        elif kind == "stop":
            steps, done = [(0, 0), (1, 0), (1, 1)], ("stop", 0xF8)
        else:
            mode = self.twi
            reading = mode == "read"
            bits = [1] * 8 if reading else [self.m[TWDR] >> k & 1 for k in range(7, -1, -1)]
            bits.append((0 if self.m[TWCR] & 0x40 else 1) if reading else 1)
            steps, done = [s for b in bits for s in ((0, b), (1, b), "sample", (0, b))], ("byte", mode)
        self.twi_step(self.cycles + 1, tuple(steps), (), done)

    def twi_step(self, cycle, steps, got, done):
        def work(now):
            step, answers = steps[0], got
            if step == "sample":
                if not self.outside.level(C, 5):
                    self.job("twi", now + self.quarter(), work, True)       # somebody stretches the clock
                    return
                answers = (*answers, self.outside.level(C, 4))
            else:
                self.twi_lines = step
                self.outside.moved()
            if len(steps) > 1:
                self.twi_step(now + self.quarter(), steps[1:], answers, done)
            else:
                self.twi_done(answers, *done)
        self.job("twi", cycle, work, True)

    def twi_done(self, got, kind, detail):
        m = self.m
        if kind == "stop":
            self.twi = None
            m[TWCR] &= ~0x10
            m[TWSR] = m[TWSR] & 3 | 0xF8
            self.dirty = True
            return
        if kind == "start":
            self.twi, status = "address", detail
        else:
            acknowledged = not got[8]
            if detail == "address":
                reading = m[TWDR] & 1
                self.twi = "read" if reading else "write"
                status = (0x40 if acknowledged else 0x48) if reading else (0x18 if acknowledged else 0x20)
            elif detail == "write":
                status = 0x28 if acknowledged else 0x30
            else:
                m[TWDR] = sum(b << 7 - k for k, b in enumerate(got[:8]))
                status = 0x50 if acknowledged else 0x58
        m[TWSR] = m[TWSR] & 3 | status
        m[TWCR] |= 0x80
        self.dirty = True

    # ---- analog to digital ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def source(self):
        """Number of the source that starts conversions by itself, or None. 0 is the end of the conversion before."""
        return self.m[ADCSRB] & 7 if self.m[ADCSRA] & 0xA0 == 0xA0 else None

    def choose(self, write):
        """Any change of the source. Flags that rose before count as old; a source whose flag is up already is an edge, but not the end of a conversion."""
        for t in self.timers:
            self.synced(t)
        old = self.source()
        was = old is not None and self.raised(old)
        write()
        now = self.source()
        for t in self.timers:
            t.wanted = SOURCES.get(now, (None, 0))[1] if SOURCES.get(now, (None, 0))[0] == t.number else 0
        if now == 1:
            self.note("ANALOG_COMPARATOR", "The analog comparator is not modelled, so it starts no conversion")
        if old is not None and now and now != old and self.raised(now) and not was:
            self.trigger()
        self.replan()

    def raised(self, source):
        if source in SOURCES:
            number, flag = SOURCES[source]
            return bool(self.timers[number].flags & flag)
        return bool(self.changes & 1 if source == 2 else self.m[ADCSRA] & 16 if source == 0 else 0)

    def adc_source(self, a, v):
        self.choose(lambda: self.m.__setitem__(a, v & 0x47))

    def adc_control(self, a, v):
        self.choose(lambda: self.adc_switch(a, v))

    def adc_switch(self, a, v):
        old = self.m[a]
        self.m[a] = v & 0xAF | old & 0x40 & (0xFF if v & 128 else 0) | (old & 16 & ~v)
        if not v & 128:
            self.adc_first = True
            self.jobs.pop("adc", None)
            return
        if not old & 128:
            self.adc_origin = self.cycles
        if v & 64 and not old & 64:
            self.adc_begin()

    def trigger(self):
        """The chosen source has an edge. One that comes during a conversion is lost."""
        if self.m[ADCSRA] & 0xE0 == 0xA0:
            self.adc_origin = self.cycles + 3              # the divider begins anew; three cycles to notice the edge
            self.adc_begin(self.adc_origin, 4, 27)

    def adc_begin(self, begin=None, hold=3, whole=26):
        """Sampled 1.5 clocks after the start and ready after 13; 2 and 13.5 when a source started it; 13.5 and 25 for the first one after switching on."""
        self.m[ADCSRA] |= 64
        clock = ADC_DIVIDERS[self.m[ADCSRA] & 7]
        if begin is None:
            begin = self.cycles + clock - (self.cycles - self.adc_origin) % clock          # the next edge of the divided clock
        if self.adc_first:
            hold, whole = 27, 50                          # in half clocks
        self.adc_first = False
        mux = self.m[ADMUX]

        def sample(at):
            self.adc_value = self.convert(mux)
            self.job("adc", begin + whole * clock // 2, ready)

        def ready(at):
            if not self.adc_locked:
                self.adc_result = self.adc_value
                self.m[ADCL], self.m[ADCH] = self.adc_value & 255, self.adc_value >> 8
            self.m[ADCSRA] = self.m[ADCSRA] & ~64 | 16
            self.dirty = True
            if self.m[ADCSRA] & 0xA0 == 0xA0 and self.m[ADCSRB] & 7 == 0:
                self.adc_begin(at)                        # free running: at once
        self.job("adc", begin + hold * clock // 2, sample, True)

    def convert(self, mux):
        out = self.outside
        full = (out.reference if out.reference is not None else 0.0, out.supply, None, BANDGAP)[mux >> 6]
        channel = mux & 15
        if full is None or channel in range(9, 14):
            self.note("ADC_CHANNEL", "The program asks for a channel or a reference that is reserved")
            return 0
        if channel == 8:
            self.note("ADC_TEMPERATURE", "The temperature sensor in the chip is not modelled; it reads 0")
            return 0
        volts = BANDGAP if channel == 14 else 0.0 if channel == 15 else out.volts(channel)
        if full <= 0:
            self.note("ADC_REFERENCE", "The ADC has no reference voltage; every result is 1023")
            return 1023
        return min(max(int(volts * 1024 / full), 0), 1023)

    def adc_low(self, a):
        self.adc_locked = True                             # until the high byte is read the result stays
        v = self.m[ADCL] | self.m[ADCH] << 8
        return v << 6 & 255 if self.m[ADMUX] & 32 else v & 255

    def adc_high(self, a):
        self.adc_locked = False
        v = self.m[ADCL] | self.m[ADCH] << 8
        return v >> 2 if self.m[ADMUX] & 32 else v >> 8


__all__ = ["DATA_END", "SREG", "Chip", "Outside"]
