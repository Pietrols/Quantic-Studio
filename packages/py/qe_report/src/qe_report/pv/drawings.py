"""Drawings of a solar plant without any drawing program: the layout as DXF, the single-line diagram as SVG.

The DXF is the plain text form of release 12. Every CAD program reads it. Units are metres, x to the east and y to the north, and each
kind of thing has its own layer.
"""
from html import escape

LAYERS = {"AREA": 8, "OBSTACLE": 1, "MODULE": 7, "MODULE_IDLE": 9, "STRING": 3, "COMBINER": 30, "INVERTER": 1, "METER": 2, "TEXT": 7}


def _pair(code, value):
    return f"{code}\n{value}\n"


def _outline(layer, points, closed=True):
    out = _pair(0, "POLYLINE") + _pair(8, layer) + _pair(66, 1) + _pair(70, 1 if closed else 0) + _pair(10, 0.0) + _pair(20, 0.0) + _pair(30, 0.0)
    for x, y in points:
        out += _pair(0, "VERTEX") + _pair(8, layer) + _pair(10, f"{x:.4f}") + _pair(20, f"{y:.4f}") + _pair(30, 0.0)
    return out + _pair(0, "SEQEND") + _pair(8, layer)


def _text(x, y, height, words):
    plain = words.encode("ascii", "replace").decode()
    return _pair(0, "TEXT") + _pair(8, "TEXT") + _pair(10, f"{x:.4f}") + _pair(20, f"{y:.4f}") + _pair(30, 0.0) + _pair(40, height) + _pair(1, plain)


def _square(x, y, size):
    return [(x - size, y - size), (x + size, y - size), (x + size, y + size), (x - size, y + size)]


def layout_dxf(result, design=None):
    """`design` adds the outlines of areas and obstacles, when they still belong to the result."""
    d = result["drawing"]
    at = {name: k for k, name in enumerate(d["module_columns"])}
    text = _pair(0, "SECTION") + _pair(2, "HEADER") + _pair(9, "$ACADVER") + _pair(1, "AC1009") + _pair(0, "ENDSEC")
    text += _pair(0, "SECTION") + _pair(2, "TABLES") + _pair(0, "TABLE") + _pair(2, "LAYER") + _pair(70, len(LAYERS))
    for name, colour in LAYERS.items():
        text += _pair(0, "LAYER") + _pair(2, name) + _pair(70, 0) + _pair(62, colour) + _pair(6, "CONTINUOUS")
    parts = [text + _pair(0, "ENDTAB") + _pair(0, "ENDSEC") + _pair(0, "SECTION") + _pair(2, "ENTITIES")]
    if design:
        parts += [_outline("AREA", s["polygon"]) for s in design["segments"]] + [_outline("OBSTACLE", k["polygon"]) for k in design["keepouts"]]
        if design["meter_at"]:
            parts += [_outline("METER", _square(*design["meter_at"], 0.6)), _text(design["meter_at"][0] + 0.8, design["meter_at"][1], 0.6, "Meter")]
    middle = []
    for m in d["modules"]:
        x, y, ax, ay, ux, uy = (m[at[k]] for k in ("x", "y", "along_x", "along_y", "up_x", "up_y"))
        parts.append(_outline("MODULE" if m[at["string"]] >= 0 else "MODULE_IDLE", [(x, y), (x + ax, y + ay), (x + ax + ux, y + ay + uy), (x + ux, y + uy)]))
        middle.append((x + (ax + ux) / 2, y + (ay + uy) / 2))
    for k, s in enumerate(d["strings"]):
        parts.append(_outline("STRING", [middle[m] for m in s["modules"]], closed=False))
        parts.append(_text(*middle[s["modules"][0]], 0.3, f"{s['inverter'] + 1}.{s['input']}.{k + 1}"))
    for k, c in enumerate(d["combiners"]):
        parts += [_outline("COMBINER", _square(*c["at"], 0.3)), _text(c["at"][0] + 0.4, c["at"][1], 0.4, f"CB{k + 1}")]
    for k, i in enumerate(d["inverters"]):
        parts += [_outline("INVERTER", _square(*i["at"], 0.5)), _text(i["at"][0] + 0.7, i["at"][1], 0.6, f"INV{k + 1}")]
    return "".join(parts) + _pair(0, "ENDSEC") + _pair(0, "EOF")


def single_line_svg(result, name):
    """Modules, inputs, inverters, busbar, transformer and meter. Inverters that are alike share one branch with their number."""
    d, zones = result["drawing"], {z["zone"]: z for z in result["zones"]}
    material = {m["item"]: m["detail"] for m in result["material"]}
    groups = {}
    for i in d["inverters"]:
        strings = [d["strings"][k] for k in i["strings"]]
        inputs = {}
        for s in strings:
            inputs.setdefault(s["input"], []).append(len(s["modules"]))
        key = (i["zone"], i["inverter_id"], tuple(sorted((len(v), v[0]) for v in inputs.values())), any(s["combiner"] >= 0 for s in strings))
        groups.setdefault(key, []).append(i)
    wide, left = 230, 40
    width = max(left * 2 + wide * len(groups), 660)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 620" width="{width}" height="620" font-family="Arial, sans-serif" font-size="12" fill="none" stroke="#222" stroke-width="1.5">',
           f"<title>{escape(name)}: single-line diagram</title>", f'<rect width="{width}" height="620" fill="#fff" stroke="none"/>']

    def words(x, y, *lines, anchor="start", bold=False):
        for k, line in enumerate(lines):
            out.append(f'<text x="{x}" y="{y + 15 * k}" text-anchor="{anchor}" fill="#222" stroke="none"{" font-weight=\'bold\'" if bold and k == 0 else ""}>{escape(str(line))}</text>')

    words(left, 28, name, bold=True)
    words(left, 46, f"{result['plant']['dc_kw']:.1f} kWp, {result['plant']['ac_kw']:.1f} kW")
    centres = []
    for n, ((zone, kind, inputs, boxes), members) in enumerate(groups.items()):
        x = left + wide * n + 50
        centres.append(x)
        strings = sum(count for count, _ in inputs)
        size = zones[zone]["modules_in_series"]
        out += [f'<rect x="{x - 24}" y="80" width="48" height="34"/>', f'<path d="M{x - 24} 80 L{x} 98 L{x + 24} 80"/>', f'<path d="M{x} 114 V{160 if boxes else 210}"/>']
        words(x + 34, 92, f"{strings} strings", f"of {size} modules")
        if boxes:
            out += [f'<rect x="{x - 14}" y="160" width="28" height="22"/>', f'<path d="M{x} 182 V210"/>']
            words(x + 34, 175, "Combiner boxes")
        out += [f'<rect x="{x - 24}" y="210" width="48" height="48"/>', f'<path d="M{x - 24} 258 L{x + 24} 210"/>', f'<path d="M{x - 16} 222 h14 M{x - 16} 227 h14"/>', f'<path d="M{x + 3} 247 q4 -8 8 0 t8 0"/>', f'<path d="M{x} 258 V330"/>', f'<path d="M{x - 6} 288 L{x + 6} 300 M{x + 6} 288 L{x - 6} 300"/>']
        words(x + 34, 225, f"{len(members)} x {kind}"[:28], f"zone {zone}", f"{len(inputs)} inputs in use")
        words(x + 34, 292, "Breaker")
    centre = width / 2
    out.append(f'<path d="M{min(centres[0], centre) - 30} 330 H{max(centres[-1], centre) + 30}" stroke-width="4"/>')
    y = 330
    if "Transformer" in material:
        out += [f'<path d="M{centre} {y} V{y + 50}"/>', f'<circle cx="{centre}" cy="{y + 66}" r="16"/>', f'<circle cx="{centre}" cy="{y + 88}" r="16"/>']
        words(centre + 30, y + 80, f"Transformer {material['Transformer']}")
        y += 104
    out += [f'<path d="M{centre} {y} V{y + 50}"/>', f'<rect x="{centre - 20}" y="{y + 50}" width="40" height="26"/>', f'<path d="M{centre} {y + 76} V{y + 110} M{centre - 7} {y + 100} L{centre} {y + 112} L{centre + 7} {y + 100}"/>']
    words(centre, y + 67, "kWh", anchor="middle")
    words(centre + 30, y + 67, "Meter")
    words(centre + 30, y + 112, "Network")
    words(left, 600, "Draft for discussion. Protection, earthing and isolation must be designed by a responsible engineer.")
    return "\n".join([*out, "</svg>"]) + "\n"
