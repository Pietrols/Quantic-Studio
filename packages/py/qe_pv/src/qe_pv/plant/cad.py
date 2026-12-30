"""Outlines from a drawing: the text form of DXF, as every CAD program can save it.

A DXF file is a list of pairs: a number that says what follows, and the value. LWPOLYLINE, POLYLINE and CIRCLE are taken with their layer. An
arc in a polyline (its bulge) and a circle become short straight sides. Single lines are not joined and blocks are not opened; the answer
counts what was left out.
"""
import math

UNITS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 7: 1000.0, 10: 0.9144, 14: 0.1}  # $INSUNITS -> metres (DXF reference of Autodesk)
MOST = 2000
FARTHEST = 1e12  # in any unit of a drawing: far beyond the circumference of the earth in millimetres


class DrawingError(ValueError):
    pass


def _pairs(text):
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if text[:22].startswith("AutoCAD Binary DXF"):
        raise DrawingError("This is a binary DXF. Save it as text (ASCII) DXF")
    out = []
    for k in range(0, len(lines) - 1, 2):
        try:
            out.append((int(lines[k]), lines[k + 1].strip()))
        except ValueError:
            raise DrawingError(f"Line {k + 1} is not a group code. The file is no DXF, or it is damaged") from None
    return out


def _number(text):
    """A coordinate. NaN, infinity and numbers beyond any drawing pass float(), but nothing can be built from them."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not abs(value) < FARTHEST:
        raise DrawingError(f"The drawing is damaged: {text[:30]!r} is no coordinate")
    return value


def _arc(a, b, bulge):
    """Points between two corners on the arc whose bulge is tan(angle / 4); positive runs against the clock."""
    if abs(bulge) < 1e-9:
        return []
    angle, dx, dy = 4 * math.atan(bulge), b[0] - a[0], b[1] - a[1]
    chord = math.hypot(dx, dy)
    if chord == 0:
        return []
    away = chord / 2 / math.tan(angle / 2)
    cx, cy = (a[0] + b[0]) / 2 - away * dy / chord, (a[1] + b[1]) / 2 + away * dx / chord
    start, radius = math.atan2(a[1] - cy, a[0] - cx), chord / 2 / abs(math.sin(angle / 2))
    n = max(2, math.ceil(abs(angle) / math.radians(10)))
    return [[cx + radius * math.cos(start + angle * k / n), cy + radius * math.sin(start + angle * k / n)] for k in range(1, n)]


def read_dxf(text, unit_m=None):
    """{"unit_m", "unit_known", "shapes": [{"layer", "closed", "points": [[x, y]] in metres}], "skipped": {kind: number}}"""
    pairs, unit, shapes, skipped = _pairs(text), None, [], {}
    section, name, here, corner, circle = None, None, None, None, {}

    def finish():
        if here is None or here["paper"]:
            return
        points = []
        if here["mirrored"]:  # drawn on the back of the plane: x runs the other way
            here["corners"] = [[-x, y, -bulge] for x, y, bulge in here["corners"]]
        for k, (x, y, bulge) in enumerate(here["corners"]):
            points.append([x, y])
            after = here["corners"][k + 1] if k + 1 < len(here["corners"]) else here["corners"][0] if here["closed"] else None
            if after:
                points += _arc((x, y), after, bulge)
        if len(points) > 1:
            shapes.append({"layer": here["layer"], "closed": here["closed"], "points": points})

    for k, (code, value) in enumerate(pairs):
        if code == 9 and value == "$INSUNITS" and k + 1 < len(pairs):
            unit = UNITS.get(int(_number(pairs[k + 1][1])))
        if code == 2 and k and pairs[k - 1] == (0, "SECTION"):
            section = value
        if section != "ENTITIES":
            continue
        if code == 0:
            if value == "VERTEX" and here is not None:
                corner = [0.0, 0.0, 0.0]
                here["corners"].append(corner)
            elif value == "SEQEND":
                pass
            else:
                finish()
                here, corner, name = None, None, value
                if value in ("LWPOLYLINE", "POLYLINE"):
                    here = {"layer": "0", "closed": False, "corners": [], "paper": False, "mirrored": False}
                elif value == "CIRCLE":
                    circle = {}
                elif value not in ("SECTION", "ENDSEC", "EOF"):
                    skipped[value] = skipped.get(value, 0) + 1
        elif here is not None:
            if code == 8 and not here["corners"]:
                here["layer"] = value
            elif code == 67 and not here["corners"]:
                here["paper"] = value == "1"  # a frame or a legend of the printed sheet
            elif code == 230:
                here["mirrored"] = _number(value) < 0
            elif code == 70 and not here["corners"]:
                here["closed"] = bool(int(_number(value)) & 1)
            elif name == "LWPOLYLINE" and code == 10:
                corner = [_number(value), 0.0, 0.0]
                here["corners"].append(corner)
            elif corner is not None and code in (10, 20, 42):
                corner[{10: 0, 20: 1, 42: 2}[code]] = _number(value)
        elif name == "CIRCLE" and code in (8, 10, 20, 40, 67):
            circle[code] = value
            if code == 40 and circle.get(67) != "1":
                x, y, r = (_number(circle.get(c, "")) for c in (10, 20, 40))
                shapes.append({"layer": circle.get(8, "0"), "closed": True, "points": [[x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))] for a in range(0, 360, 15)]})
    finish()
    if not shapes:
        raise DrawingError("The drawing has no polyline and no circle. Outlines made of single lines must be joined first (in most programs the command JOIN)")
    if len(shapes) > MOST:
        raise DrawingError(f"The drawing has {len(shapes)} outlines. Save only the layers that matter, at most {MOST}")
    scale = unit_m or unit or 1.0
    for s in shapes:
        s["points"] = [[round(x * scale, 3), round(y * scale, 3)] for x, y in s["points"]]
        if len(s["points"]) > 2 and s["points"][0] == s["points"][-1]:
            s["points"].pop()
            s["closed"] = True
    return {"unit_m": scale, "unit_known": unit is not None, "shapes": shapes, "skipped": skipped}
