"""Levels of a digital node. Letters and rules follow IEEE 1164.

    strong  0 1 X      weak (behind a resistor)  L H W      Z nobody drives      U not set since the start

X means: some level, but not known which. That is honest information and spreads through gates only where it matters.
"""
WEAK = {"L": "0", "H": "1", "W": "X"}
PLAIN = {"0": "0", "1": "1", "L": "0", "H": "1"}
LEVELS = "UX01ZWLH"
NUMBER = {"0": 0.0, "1": 1.0, "L": 0.0, "H": 1.0}


def plain(level):
    """What an input makes of a level: 0, 1 or X."""
    return PLAIN.get(level, "X")


def resolve(levels):
    """The level of a node that several outputs drive. Strong beats weak, weak beats nobody, and two strong opposites are X."""
    strong = weak = None
    for v in levels:
        if v == "U":
            return "U"
        if v in "01X":
            strong = v if strong in (None, v) else "X"
        elif v in WEAK:
            weak = v if weak in (None, v) else "W"
    return strong or weak or "Z"


def weaker(level):
    """The same level behind a resistor."""
    return {"0": "L", "1": "H", "X": "W", "U": "W"}.get(level, level)


def invert(v):
    return "1" if v == "0" else "0" if v == "1" else "X"


def number(bits):
    """Bits, lowest first, as a number; None when one of them is not known."""
    out = 0
    for k, v in enumerate(bits):
        if v == "1":
            out |= 1 << k
        elif v != "0":
            return None
    return out


def bits(value, count):
    """A number as bits, lowest first; None gives unknown bits."""
    return ["X"] * count if value is None else ["1" if value >> k & 1 else "0" for k in range(count)]
