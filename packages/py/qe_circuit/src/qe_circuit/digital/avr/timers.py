"""Timer/Counters 0, 1 and 2 (WP-6.40).

Facts: Microchip DS40002061B, chapters 19, 20 and 22 (modes, compare outputs, update of the compare registers, flags, clock selection).

A timer is not moved cycle by cycle. Only a few counts matter: the compare values, the top and the ends. The timer jumps from one of them to
the next, so a period costs a few steps whatever its length. A flag rises when the count leaves the value, one timer clock after the match.
"""
from __future__ import annotations

NORMAL, CTC, FAST, PHASE, BOTH = range(5)
STOP, RISING, FALLING = 0, -1, -2             # external clock on the pin T0 or T1
SHARED = (STOP, 1, 8, 64, 256, 1024, FALLING, RISING)
SECOND = (STOP, 1, 8, 32, 64, 128, 256, 1024)
# mode: (kind, top); "a" and "i" are the registers OCRnA and ICR1
SMALL = {0: (NORMAL, 255), 1: (PHASE, 255), 2: (CTC, "a"), 3: (FAST, 255), 5: (PHASE, "a"), 7: (FAST, "a")}
LARGE = {0: (NORMAL, 0xFFFF), 1: (PHASE, 0xFF), 2: (PHASE, 0x1FF), 3: (PHASE, 0x3FF), 4: (CTC, "a"), 5: (FAST, 0xFF), 6: (FAST, 0x1FF), 7: (FAST, 0x3FF),
         8: (BOTH, "i"), 9: (BOTH, "a"), 10: (PHASE, "i"), 11: (PHASE, "a"), 12: (CTC, "i"), 14: (FAST, "i"), 15: (FAST, "a")}
TOV, OCA, OCB, ICF = 1, 2, 4, 32


class Prescaler:
    """The free running divider in front of a timer; timers 0 and 1 share one."""

    def __init__(self):
        self.origin = 0


class Timer:
    def __init__(self, number, prescaler, modes, clocks, wide):
        self.number, self.prescaler, self.modes, self.clocks, self.limit = number, prescaler, modes, clocks, 0xFFFF if wide else 0xFF
        self.reset()

    def reset(self):
        self.a = self.b = 0                      # TCCRnA, TCCRnB
        self.count, self.up, self.at, self.edges = 0, True, 0, 0
        self.ocr, self.buffer, self.icr = [0, 0], [0, 0], 0
        self.flags = self.mask = 0
        self.wanted = 0                          # the flag that starts conversions of the ADC
        self.level = [0, 0]                      # what the compare outputs would give
        self.blocked = False                     # a write to the count hides a match for one clock
        self.setting()

    def setting(self):
        wide = self.limit > 255
        number = self.a & 3 | (self.b >> 1 & 12 if wide else self.b >> 1 & 4)
        self.mode = number
        self.kind, self.source = self.modes.get(number, (NORMAL, self.limit))
        self.divider = self.clocks[self.b & 7]
        self.pwm = self.kind in (FAST, PHASE, BOTH)
        com = (self.a >> 6 & 3, self.a >> 4 & 3)
        if self.pwm:
            # Toggling is only there for output A and only where OCRnA is the top.
            com = (com[0] if com[0] != 1 or self.source == "a" else 0, com[1] if com[1] != 1 else 0)
        self.com = com

    @property
    def top(self):
        return self.ocr[0] if self.source == "a" else self.icr if self.source == "i" else self.source

    # ---- time ----------------------------------------------------------------------------------------------------------------------------

    def ticks(self, now):
        return (now - self.prescaler.origin) // self.divider if self.divider > 0 else self.edges

    def restart(self, now):
        """After any change of the clock: ticks are counted from here on."""
        self.at = self.ticks(now) if self.divider else 0

    def marks(self, only_heard=False):
        """Counts at which something happens."""
        heard = self.mask | self.wanted if only_heard else 0xFF
        out = []
        if heard & OCA or self.com[0]:
            out.append(self.ocr[0])
        if heard & OCB or self.com[1]:
            out.append(self.ocr[1])
        if not only_heard or heard & TOV or self.pwm or heard & ICF:
            out.append(-1)
        return out

    def distance(self, only_heard=False):
        """Clocks until the next count that matters is left; None when there is none."""
        top, v, best = self.top, self.count, None
        end = top if v <= top and self.kind != NORMAL else self.limit
        if self.kind in (PHASE, BOTH):
            for mark in self.marks(only_heard):
                if self.up:
                    d = top - v if mark == -1 or mark >= top else mark - v if mark >= v else top - v
                else:
                    d = v if mark == -1 or mark > v else v - mark
                d = max(d, 0) + 1
                best = d if best is None else min(best, d)
            return best
        for mark in self.marks(only_heard):
            d = (end - v if mark == -1 or mark > end else mark - v if mark >= v else end - v) + 1
            best = d if best is None else min(best, d)
        return best

    def heard(self):
        """Whether anything outside notices this timer without asking."""
        return bool(self.mask or self.wanted or self.com[0] or self.com[1])

    def next(self, now):
        """Cycle of the next event that somebody notices, or None."""
        if self.divider <= 0 or not self.heard():
            return None
        d = self.distance(True)
        return None if d is None else self.prescaler.origin + (self.at + d) * self.divider

    def sync(self, now):
        """Brings the count to the cycle `now`. Returns whether a compare output changed."""
        if not self.divider:
            return False
        k = self.ticks(now) - self.at
        if k <= 0:
            return False
        self.at += k
        before = tuple(self.level)
        skip = not (self.com[0] or self.com[1])
        while k > 0:
            if skip and (not self.pwm or self.ocr == self.buffer):
                # Whole periods repeat themselves, but only once nothing waits in the buffers, where a new top may be. Two of them are walked, so that every flag is up.
                period = 2 * self.top if self.kind in (PHASE, BOTH) else (self.limit if self.kind == NORMAL else self.top) + 1
                if self.count <= max(self.top, 0):
                    skip = False
                    if period > 0 and k > 4 * period:
                        k -= (k // period - 3) * period
            step = self.distance()
            if step > k:
                self.count += k if self.up else -k
                self.blocked = False
                break
            self.count += step - 1 if self.up else 1 - step
            if step > 1:
                self.blocked = False
            self.leave()
            self.blocked = False
            k -= step
        return tuple(self.level) != before

    def leave(self):
        """One clock that leaves a count which matters."""
        v, top, up = self.count, self.top, self.up
        dual = self.kind in (PHASE, BOTH)
        if not self.blocked:
            for n in (0, 1):
                if v == self.ocr[n]:
                    self.flags |= OCA if n == 0 else OCB
                    self.match(n, up)
        if self.source == "i" and v == top and up:
            self.flags |= ICF
        if dual:
            if up:
                if v >= top:
                    if self.kind == PHASE:
                        self.take(top)
                    self.up, self.count = False, max(top - 1, 0)
                    self.edge_levels()
                else:
                    self.count = v + 1
            elif v == 0:
                self.flags |= TOV
                if self.kind == BOTH:
                    self.take(top)
                self.up, self.count = True, min(1, self.top)
                self.edge_levels()
            else:
                self.count = v - 1
        elif v == top and self.kind != NORMAL:
            self.count = 0
            if self.kind == FAST:
                self.flags |= TOV
                self.take(top)
                self.bottom()
        elif v >= self.limit:
            self.count = 0
            if self.kind in (NORMAL, CTC):
                self.flags |= TOV
        else:
            self.count = v + 1

    def take(self, top):
        """The compare registers of a PWM mode take over what the program wrote."""
        self.ocr = list(self.buffer)

    # ---- compare outputs ----------------------------------------------------------------------------------------------------------------------

    def match(self, n, up):
        com = self.com[n]
        if not com:
            return
        if self.kind in (NORMAL, CTC) or com == 1:
            self.level[n] = 1 - self.level[n] if com == 1 else com - 2
        elif self.kind == FAST:
            self.level[n] = com - 2
        else:
            self.level[n] = com - 2 if up else 3 - com

    def bottom(self):
        """Fast PWM: the pulse begins with the count 0. It wins over a match at the top, which gives a constant level."""
        for n in (0, 1):
            if self.com[n] > 1:
                self.level[n] = 3 - self.com[n]

    def edge_levels(self):
        """Phase correct PWM at its ends: a compare value at the top gives a constant pulse, one at 0 none."""
        for n in (0, 1):
            if self.com[n] > 1:
                if self.ocr[n] >= self.top:
                    self.level[n] = 3 - self.com[n]
                elif self.ocr[n] == 0:
                    self.level[n] = self.com[n] - 2

    # ---- registers ----------------------------------------------------------------------------------------------------------------------------------

    def control_a(self, v, now):
        self.a = v
        self.setting()
        if not self.pwm:
            self.ocr = list(self.buffer)
            self.up = True

    def control_b(self, v, now):
        self.b = v & 0x1F if self.limit == 255 else v & 0xDF
        self.setting()
        if not self.pwm:
            self.ocr = list(self.buffer)
            self.up = True
        self.restart(now)

    def force(self, n):
        """Force output compare: moves the output as a match does, without a flag."""
        if not self.pwm:
            self.match(n, True)

    def compare(self, n, v):
        self.buffer[n] = v
        if not self.pwm:
            self.ocr[n] = v

    def set_count(self, v):
        self.count, self.blocked = v, True

    def capture(self):
        """The pin or the comparator asks for the present count."""
        if self.source != "i":
            self.icr = self.count
            self.flags |= ICF
