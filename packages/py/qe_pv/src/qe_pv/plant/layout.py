"""Fills areas of the site plan with modules.

Plan: x to the east, y to the north, z up, in metres. An azimuth is the direction a module looks to, clockwise from north.

Each area has its own axes on the plan:

    a   along the row, to the right for someone who stands behind the modules and looks the way they look
    b   from the lower edge of a module towards its upper edge, away from where it looks

    for every row (one step of the pitch in b)
        free stretches in a = inside the area, away from its edges by the setback, outside every keep-out
        frames fill each stretch, from the left, the right, the middle, or spread out

A stretch is free when the whole depth of the row fits. Near a slanted edge the setback is kept at the corners of the row, so it
is never too small there, and sometimes a little larger than needed.
"""
import math
from dataclasses import dataclass

import numpy as np

MOST = 40000  # modules of one design: about 20 MW, a limit of memory and not of the method
JOINED = 0.05  # m: frames with a smaller gap throw one common shadow


class LayoutError(ValueError):
    """The drawing or its settings cannot be built. Carries the id of the element and the field."""

    def __init__(self, message, element, field):
        super().__init__(message)
        self.element, self.field = element, field


@dataclass(frozen=True)
class Table:
    """A rectangle of modules in one plane that throws one shadow. For a tracker the plane turns about `axis`."""
    segment: int
    row: int
    corner: np.ndarray  # lower left corner in space; for a tracker the left end of the axis
    along: np.ndarray  # unit vector along the row
    up: np.ndarray  # unit vector up the slope
    length: float
    height: float  # along the slope
    tracker: bool = False


@dataclass(frozen=True)
class Module:
    key: str
    segment: int
    table: int
    row: int
    column: int
    u: float  # position of the lower left corner in its table, along the row
    v: float  # and up the slope
    width: float  # along the row
    height: float  # up the slope
    centre: tuple  # in space


def axes(azimuth_deg):
    """(along the row, towards the upper edge) on the plan."""
    g = math.radians(azimuth_deg)
    return np.array([math.cos(g), -math.sin(g)]), np.array([-math.sin(g), -math.cos(g)])


def area(polygon):
    p = np.asarray(polygon, dtype=float)
    q = np.roll(p, -1, axis=0)
    return float(np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]) / 2)


def crosses_itself(polygon):
    p = [tuple(map(float, q)) for q in polygon]
    n = len(p)

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for i in range(n):
        for j in range(i + 1, n):
            if j - i in (1, n - 1):
                continue
            a, b, c, d = p[i], p[(i + 1) % n], p[j], p[(j + 1) % n]
            # Two sides on one straight line, like the ends of a U, only meet when they also reach the same place.
            if any(max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k]) for k in (0, 1)):
                continue
            if side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0:
                return True
    return False


def inside(points, polygon):
    """For each point whether it lies in the polygon."""
    p = np.asarray(points, dtype=float).reshape(-1, 2)
    corner = np.asarray(polygon, dtype=float)
    other = np.roll(corner, -1, axis=0)
    found = np.zeros(len(p), dtype=bool)
    for (x1, y1), (x2, y2) in zip(corner, other, strict=True):
        if y1 != y2:
            found ^= ((y1 > p[:, 1]) != (y2 > p[:, 1])) & (p[:, 0] < x1 + (x2 - x1) * (p[:, 1] - y1) / (y2 - y1))
    return found


def _hits(polygon, low, high, margin):
    """Stretches in a where an edge of the polygon comes closer than the margin to the band low < b < high."""
    found = []
    p = np.asarray(polygon, dtype=float)
    for (a1, b1), (a2, b2) in zip(p, np.roll(p, -1, axis=0), strict=True):
        bottom, top = low - margin, high + margin
        if max(b1, b2) <= bottom + 1e-9 or min(b1, b2) >= top - 1e-9:
            continue
        ends = [a1, a2]
        if b1 != b2:
            ends = [a1 + (a2 - a1) * min(1.0, max(0.0, (level - b1) / (b2 - b1))) for level in (bottom, top)]
        found.append((min(ends) - margin, max(ends) + margin))
    return found


def _free(low, high, outline, setback, blocks):
    """Free stretches in a for a row between low and high in b."""
    hits = _hits(outline, low, high, setback)
    for polygon, margin in blocks:
        hits += _hits(polygon, low, high, margin)
    if not hits:
        return []
    hits.sort()
    middle, stretches, reach = (low + high) / 2, [], hits[0][1]
    for start, end in hits[1:]:
        if start > reach + 1e-9:
            point = [((reach + start) / 2, middle)]
            if inside(point, outline)[0] and not any(inside(point, polygon)[0] for polygon, _ in blocks):
                stretches.append((reach, start))
        reach = max(reach, end)
    return stretches


def solstice_pitch(segment, depth, rise, latitude, sun):
    """Smallest pitch at which no row shades the next between two hours of the darkest day."""
    window = segment["row_spacing"]
    height, bearing = sun(latitude, window["from_h"], window["to_h"])
    if np.any(height <= 0):
        raise LayoutError("The sun is below the horizon during part of the shade-free hours. Choose a shorter time", segment["id"], "row_spacing.from_h")
    # A shadow runs away from the sun. Only its part across the rows reaches the next one.
    across = np.cos(np.radians(bearing - segment["azimuth_deg"])) / np.tan(np.radians(height))
    return depth + rise * max(0.0, float(across.max()))


STEP = 12.0  # m: on uneven ground a row is built in pieces of this length, each level and at the height of the ground below it


def ground_of(design):
    """Height of the ground at a point of the plan. Between the measured points it is flat triangles, outside them that of the nearest."""
    points = np.array(design.get("ground") or [], dtype=float).reshape(-1, 3)
    if not len(points):
        return None
    from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator

    near = NearestNDInterpolator(points[:, :2], points[:, 2])
    try:
        inner = LinearNDInterpolator(points[:, :2], points[:, 2])
    except Exception:  # fewer than three points, or all on one line: qhull has no triangle  # noqa: BLE001
        inner = None

    def height(x, y):
        z = float(inner(x, y)) if inner is not None else math.nan
        return z if math.isfinite(z) else float(near(x, y))

    return height


def build(design, sun=None):
    """(modules, tables) of all areas. `sun(latitude, from_h, to_h)` gives heights and bearings on the darkest day."""
    types = {m["id"]: m for m in design["modules"]}
    modules, tables, ground = [], [], ground_of(design)
    for number, segment in enumerate(design["segments"]):
        _segment(number, segment, types[segment["module_id"]], design, sun, modules, tables, ground)
    return modules, tables


def frame_of(segment, module):
    """(width along the row, height up the slope, gap) of one module as it is mounted."""
    long, short = module["length_m"], module["width_m"]
    return (short, long) if segment["orientation"] == "portrait" else (long, short)


def _segment(number, segment, module, design, sun, modules, tables, terrain=None):
    name, outline = segment["id"], segment["polygon"]
    if crosses_itself(outline) or abs(area(outline)) < 1e-6:
        raise LayoutError("The outline crosses itself or has no area", name, "polygon")
    racking, tilt = segment["racking"], segment["tilt_deg"]
    tracker = racking == "tracker"
    azimuth = segment["azimuth_deg"]
    along, back = axes(azimuth)
    flat = 0.0 if tracker else math.radians(tilt)
    w, h = frame_of(segment, module)
    wide, up = segment["frame"]["wide"], segment["frame"]["up"]
    gap, between = segment["module_gap_m"], segment["frame_gap_m"]
    width = wide * w + (wide - 1) * gap
    slope = up * h + (up - 1) * gap
    depth, rise = slope * math.cos(flat), slope * math.sin(flat)
    spacing = segment["row_spacing"]
    if racking == "flush":
        pitch = depth + spacing.get("gap_m", gap) * math.cos(flat)
    elif spacing["mode"] == "pitch":
        pitch = spacing["pitch_m"]
    elif spacing["mode"] == "ground_cover":
        pitch = slope / spacing["ratio"]
    else:
        if tracker or racking == "east_west":
            raise LayoutError("Shade-free hours set the pitch of rows at a fixed tilt only. Give a pitch or a ground cover ratio", name, "row_spacing.mode")
        pitch = solstice_pitch(segment, depth, rise, design["site"]["latitude_deg"], sun)
    double = racking == "east_west"
    ridge = spacing.get("ridge_gap_m", 0.02) if double else 0.0
    unit = 2 * depth + ridge if double else depth
    if pitch < unit - 1e-9:
        raise LayoutError(f"Rows {unit:.2f} m deep do not fit into a pitch of {pitch:.2f} m", name, "row_spacing")

    def own(points):
        p = np.asarray(points, dtype=float)
        return np.stack([p @ along, p @ back], axis=1)

    shape = own(outline)
    blocks = [(own(k["polygon"]), k["setback_m"]) for k in design["keepouts"]]
    removed = set(segment.get("removed", []))
    limit = segment.get("max_modules")
    lowest, highest = float(shape[:, 1].min()), float(shape[:, 1].max())
    edge = segment["setback_m"]
    if highest - lowest > MOST * pitch:  # a wall seen from above has no depth, so its rows would never end
        raise LayoutError(f"Seen from above the rows stand only {pitch:.2g} m apart, so more than {MOST} of them would fit. An outline is a plan: a flush area cannot stand upright", name, "tilt_deg" if racking == "flush" else "row_spacing")
    placed, row, b = 0, 0, lowest + edge + segment.get("shift_row_m", 0.0) % pitch
    while b + unit <= highest - edge + 1e-9 and (limit is None or placed < limit):
        for start, end in _free(b, b + unit, shape, edge, blocks):
            count = int((end - start + between + 1e-9) // (width + between))
            if count < 1:
                continue
            spare = end - start - count * width - (count - 1) * between
            step = width + between
            first = {"left": start, "right": start + spare, "centre": start + spare / 2, "justify": start}[segment["alignment"]]
            if segment["alignment"] == "justify" and count > 1:
                step += spare / (count - 1)
            joined = step - width <= JOINED
            sides = [(0, 1), (1, -1)] if double else [(0, 1)]
            for side, turn in sides:
                # The second half of an east-west pair looks the other way. Its lower edge is at the far side.
                own_along = along * turn
                own_back = back * turn
                low = b if side == 0 else b + unit
                up_vector = np.array([*(own_back * math.cos(flat)), math.sin(flat)])
                along_vector = np.array([*own_along, 0.0])
                groups = [range(count)] if joined else [[k] for k in range(count)]
                if terrain and joined and racking != "flush":
                    several = max(1, int(STEP // step))
                    groups = [range(k, min(k + several, count)) for k in range(0, count, several)]
                for group in groups:
                    group = list(group)
                    left = first + group[0] * step
                    right = first + group[-1] * step + width
                    a0 = left if side == 0 else right
                    ground = a0 * along + low * back
                    base = segment["base_height_m"]
                    if terrain:  # to 5 cm, so that pieces at almost the same height are calculated once
                        x, y = np.mean(np.asarray(outline, dtype=float), axis=0) if racking == "flush" else (left + right) / 2 * along + (b + unit / 2) * back
                        base += round(terrain(x, y) * 20) / 20
                    if racking == "flush":  # the roof rises with b
                        base += (low - lowest) * math.tan(flat)
                    corner = np.array([*ground, base])
                    if tracker:
                        corner = np.array([*(a0 * along + (low + depth / 2) * back), base])
                    index = len(tables)
                    kept = 0
                    for k in group:
                        for i in range(wide):
                            for j in range(up):
                                key = f"{name}/{row}{'ab'[side] if double else ''}/{_column(first, k, step, i, w, gap, start)}-{j}"
                                if key in removed or (limit is not None and placed >= limit):
                                    continue
                                a = first + k * step + i * (w + gap)
                                u = a - left if side == 0 else right - a - w
                                v = j * (h + gap) - (slope / 2 if tracker else 0.0)
                                middle = corner + (u + w / 2) * along_vector + (v + h / 2) * up_vector
                                modules.append(Module(key, number, index, row, k * wide + i, u, v, w, h, tuple(float(c) for c in middle)))
                                placed += 1
                                kept += 1
                    if kept:
                        tables.append(Table(number, row, corner, along_vector, up_vector, right - left, slope, tracker))
        if len(modules) > MOST:
            raise LayoutError(f"The design holds more than {MOST} modules. Divide it into several designs", name, "polygon")
        row += 1
        b += pitch


def _column(first, k, step, i, w, gap, start):
    """Column number, counted from the start of the free stretch in decimetres, so that two stretches of one row never share a key."""
    return round((first + k * step + i * (w + gap)) * 10)


def rows_pitch(segment, module, design, sun=None):
    """The pitch that a segment is built with, for the user to read."""
    copy = {**design, "segments": [segment], "keepouts": []}
    modules, tables = build(copy, sun)
    levels = sorted({t.row for t in tables})
    if len(levels) < 2:
        return None
    _, back = axes(segment["azimuth_deg"])
    first, second = (next(t for t in tables if t.row == level) for level in levels[:2])
    return float((second.corner[:2] - first.corner[:2]) @ back) / (levels[1] - levels[0])
