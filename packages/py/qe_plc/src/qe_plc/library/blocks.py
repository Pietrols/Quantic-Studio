"""Function blocks of the library quantic-iec-1.0 (docs/specs/instruction-library-1.0.md).

Timers and counters have the rules of the first library, see qe_plc.blocks. What differs is the input that a call does
not give: here it keeps the value of the previous call, and at first FALSE, 0 or T#0ms. This is the rule that Schneider
Electric's product help states for IEC 61131-3 (docs/research/automation/capability-register.md, S1).
"""
from __future__ import annotations

from ..blocks import BLOCK_TYPES
from ..parser import BLOCKS as TIMERS_AND_COUNTERS

LIBRARY = "quantic-iec-1.0"
VERSION = "1.0.0"


class R_TRIG:  # noqa: N801  the names are those of the language
    """Q is TRUE for the one call in which CLK is TRUE and was FALSE at the call before (ABB R_TRIG: Q := CLK AND NOT M).
    Before the first call CLK counts as FALSE."""

    def __init__(self):
        self.Q, self.before = False, False

    def call(self, now, CLK):
        self.Q, self.before = CLK and not self.before, CLK

    def state(self):
        return {"Q": self.Q}


class F_TRIG(R_TRIG):  # noqa: N801
    """Q is TRUE for the one call in which CLK is FALSE and was TRUE at the call before (Rockwell F_TRIG). Before the first
    call CLK counts as FALSE, so a signal that is FALSE from the start gives no edge (choice: the code that ABB prints does)."""

    def call(self, now, CLK):
        self.Q, self.before = not CLK and self.before, CLK


class SR:
    """Set dominant (Beckhoff SR): Q1 := SET1 OR (Q1 AND NOT RESET)."""

    def __init__(self):
        self.Q1 = False

    def call(self, now, SET1, RESET):
        self.Q1 = SET1 or self.Q1 and not RESET

    def state(self):
        return {"Q1": self.Q1}


class RS(SR):
    """Reset dominant (Beckhoff RS): Q1 := NOT RESET1 AND (Q1 OR SET)."""

    def call(self, now, SET, RESET1):
        self.Q1 = not RESET1 and (self.Q1 or SET)


CLASSES = {"R_TRIG": R_TRIG, "F_TRIG": F_TRIG, "SR": SR, "RS": RS, **BLOCK_TYPES}
# (inputs, outputs), each name with its type.
BLOCKS = {
    "R_TRIG": ({"CLK": "BOOL"}, {"Q": "BOOL"}),
    "F_TRIG": ({"CLK": "BOOL"}, {"Q": "BOOL"}),
    "SR": ({"SET1": "BOOL", "RESET": "BOOL"}, {"Q1": "BOOL"}),
    "RS": ({"SET": "BOOL", "RESET1": "BOOL"}, {"Q1": "BOOL"}),
    **TIMERS_AND_COUNTERS,
}
START = {"BOOL": False, "INT": 0, "TIME": 0}


class LibraryBlock:
    """One instance. It remembers the inputs of its last call."""

    def __init__(self, kind):
        self.block = CLASSES[kind]()
        self.given = {name: START[t] for name, t in BLOCKS[kind][0].items()}
        self.values = self.block.state()

    def call(self, now, arguments):
        self.given.update(arguments)
        self.block.call(now, **self.given)
        self.values = self.block.state()

    def outputs(self):
        return dict(self.values)
