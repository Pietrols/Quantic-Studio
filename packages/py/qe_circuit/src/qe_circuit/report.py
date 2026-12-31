"""Plot and page of working, without a plotting library."""
from __future__ import annotations

import math
from html import escape

COLOURS = ("#1a1a1a", "#b03a2e", "#2e7d32", "#b9770e", "#6c3483", "#7b5e3b", "#616a6b", "#a93268")   # no blue (PLAN.md section 7.3)
DASHES = ("", "7 3", "2 3", "9 3 2 3")


def nice(low, high, count=6):
    """Round tick values that cover a range."""
    if high <= low:
        pad = abs(low) * 0.1 or 1.0
        low, high = low - pad, high + pad
    raw = (high - low) / count
    power = 10.0 ** math.floor(math.log10(raw))
    step = next(s * power for s in (1, 2, 2.5, 5, 10) if s * power >= raw * (1 - 1e-9))
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [k * step for k in range(first, last + 1)]


def svg(title, curves, x_label="t in s", y_label="", width=900, height=420, log_x=False):
    """`curves` is a list of (label, [(x, y), ...]). Curves differ by colour and by dash."""
    left, right, top, bottom = 80, 20, 40, 50 + 18 * math.ceil(len(curves) / 3)
    points = [(x, y) for _, c in curves for x, y in c if math.isfinite(x) and math.isfinite(y)]
    if not points:
        points = [(0.0, 0.0), (1.0, 1.0)]
    fx = (lambda v: math.log10(v)) if log_x else (lambda v: v)
    xs, ys = [fx(p[0]) for p in points], [p[1] for p in points]
    tx = list(range(math.floor(min(xs)), math.ceil(max(xs)) + 1)) if log_x else nice(min(xs), max(xs), 8)
    ty = nice(min(ys), max(ys))
    x0, x1 = (min(xs), max(xs)) if max(xs) > min(xs) else (tx[0], tx[-1])
    w, h = width - left - right, height - top - bottom

    def px(v):
        return left + (fx(v) - x0) / (x1 - x0) * w

    def py(v):
        return top + h - (v - ty[0]) / (ty[-1] - ty[0]) * h
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="Arial, sans-serif" font-size="12">',
           f"<title>{escape(title)}</title>", f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
           f'<text x="{left}" y="24" font-size="15" fill="#1a1a1a">{escape(title)}</text>']
    for v in tx:
        if x0 - 1e-9 <= v <= x1 + 1e-9:
            x = left + (v - x0) / (x1 - x0) * w
            text = f"{10.0 ** v:g}" if log_x else f"{v:.10g}"
            out.append(f'<path d="M{x:.1f} {top}V{top + h}" stroke="#dddddd"/><text x="{x:.1f}" y="{top + h + 16}" text-anchor="middle" fill="#444444">{text}</text>')
    for v in ty:
        out.append(f'<path d="M{left} {py(v):.1f}H{left + w}" stroke="#dddddd"/><text x="{left - 6}" y="{py(v) + 4:.1f}" text-anchor="end" fill="#444444">{v:.10g}</text>')
    out.append(f'<text x="{left + w / 2}" y="{top + h + 34}" text-anchor="middle" fill="#444444">{escape(x_label)}</text>')
    if y_label:
        out.append(f'<text transform="translate(16 {top + h / 2}) rotate(-90)" text-anchor="middle" fill="#444444">{escape(y_label)}</text>')
    for n, (label, curve) in enumerate(curves):
        colour, dash = COLOURS[n % len(COLOURS)], DASHES[n // len(COLOURS) % len(DASHES)] if len(curves) > len(COLOURS) else DASHES[n % len(DASHES)]
        path, pen = [], False
        for x, y in curve:
            if math.isfinite(x) and math.isfinite(y):
                path.append(f"{'L' if pen else 'M'}{px(x):.2f} {py(y):.2f}")
            pen = math.isfinite(x) and math.isfinite(y)
        out.append(f'<path d="{"".join(path)}" fill="none" stroke="{colour}" stroke-width="1.6" stroke-dasharray="{dash}"/>')
        kx, ky = left + (n % 3) * w / 3, top + h + 52 + 18 * (n // 3)
        out.append(f'<path d="M{kx} {ky - 4}h28" stroke="{colour}" stroke-width="2" stroke-dasharray="{dash}"/><text x="{kx + 34}" y="{ky}" fill="#1a1a1a">{escape(label)}</text>')
    return "\n".join([*out, "</svg>"]) + "\n"


def markdown(result, title, measures=()):
    """The page of working of a result."""
    p, s = result["provenance"], result["solver"]
    out = [f"# {title}", "", f"Status: **{result['status']}**. Study: {result['study']}. Engine: {p['solver_name']} {p['solver_version']}.",
           f"Input fingerprint: `{p['input_hash_sha256']}`", "", "## Solver", "", "| Setting | Value |", "| --- | --- |"]
    out += [f"| {k.replace('_', ' ')} | {v:.9g} |" if isinstance(v, float) else f"| {k.replace('_', ' ')} | {v} |" for k, v in s.items() if v is not None]
    if result["fidelity"]:
        out += ["", "## What the model leaves out", "", *(f"- {f}" for f in result["fidelity"])]
    if result["diagnostics"]:
        out += ["", "## Messages", ""]
        for d in result["diagnostics"]:
            ref = d.get("element_ref")
            out.append(f"- **{d['severity']}** `{d['code']}`" + (f" at `{ref['element_id']}`, field `{ref['field']}`" if ref else "") + f": {d['message']}")
    if measures:
        out += ["", "## Readings", "", "| Signal | Reading | Value |", "| --- | --- | --- |", *(f"| {a} | {b} | {c} |" for a, b, c in measures)]
    groups = {}
    for row in result["working"]:
        groups.setdefault(row["title"], []).append(row)
    if groups:
        out += ["", "## Working"]
    for name, rows in groups.items():
        out += ["", f"### {name}", "", "| Element | Equation | Numbers put in | Result |", "| --- | --- | --- | --- |"]
        out += ["| " + " | ".join(str(r.get(k, "")).replace("|", "\\|") for k in ("element", "equation", "substituted", "result")) + " |" for r in rows]
    return "\n".join(out) + "\n"
