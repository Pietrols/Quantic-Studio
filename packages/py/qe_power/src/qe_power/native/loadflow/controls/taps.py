"""Stepped transformer voltage control, one position per outer iteration."""
from collections import deque

from ..islands import neighbours_of


def _controls_lv_side(snapshot, control):
    """True when the controlled node lies nearer the LV winding, ignoring this transformer."""
    branch = next(b for b in snapshot.branches if b.id == control.id)
    neighbours = neighbours_of(snapshot, skip=branch.id)
    distance = {}
    for name, start in (("hv", branch.i), ("lv", branch.j)):
        seen, queue = {start: 0}, deque([start])
        while queue and control.node not in seen:
            i = queue.popleft()
            for j, _ in neighbours[i]:
                if j not in seen:
                    seen[j] = seen[i] + 1
                    queue.append(j)
        distance[name] = seen.get(control.node, float("inf"))
    return distance["lv"] <= distance["hv"]


def tap_moves(snapshot, magnitudes):
    """(control, new position) for every transformer outside its band, and limit notes."""
    moves, notes = [], []
    for control in snapshot.taps:
        voltage = magnitudes[control.node]
        low, high = control.band
        if low <= voltage <= high:
            continue
        raise_voltage = voltage < low
        # The turns ratio HV:LV must fall to raise the LV side, and rise to raise the HV side.
        raise_ratio = raise_voltage != _controls_lv_side(snapshot, control)
        changer = control.changer
        # A higher HV winding voltage raises the ratio; a higher LV winding voltage lowers it.
        up = raise_ratio == (changer.side == "hv")
        step = 1 if up == (changer.step > 0) else -1
        position = control.position + step
        if (changer.low is not None and position < changer.low) or (changer.high is not None and position > changer.high):
            notes.append(f"{control.id} is at tap limit {control.position}; "
                         f"{snapshot.node_ids[control.node]} is {voltage:.4f} pu, outside {low:g} to {high:g}")
            continue
        moves.append((control, position))
    return moves, notes
