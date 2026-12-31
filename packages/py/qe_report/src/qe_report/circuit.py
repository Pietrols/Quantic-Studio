"""Report of one circuit run: a page to check with paper and pencil. Presentation only: every number comes from the run.

`record` is what qe_circuit.project.record gives, `result` a CC-24 result. The page is one A4 sheet. What does not fit is counted on
the page; the Markdown report has everything.
"""
from __future__ import annotations

import io
import math
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf import PDFRenderError, _fonts

# The colours of the workbench (apps/web/src/power/theme/tokens.css): warm, no blue (PLAN.md section 7.3). Dashes say the same without colour.
INK, MUTED, RULE, SOFT, ALARM = (colors.HexColor(c) for c in ("#22201d", "#5d5850", "#bdb9b3", "#f2f1ef", "#a02318"))
SERIES = [colors.HexColor(c) for c in ("#b8500f", "#2f7d4f", "#8a2f6d", "#a8840a", "#c23b3b")]
DASHES = (None, (6, 3), (1.5, 2), (7, 2, 1.5, 2))
MOST_CURVES = 5
UNKNOWN = "none"


def number(value, digits=6):
    return UNKNOWN if value is None else f"{value:.{digits}g}" if isinstance(value, float) else str(value)


def unit(text):
    return "" if text in ("", "1") else " " + text.replace("**", "^").replace("*", " ")


def step_working(signal, band):
    """[(reading, formula, numbers put in, result)] of one step response."""
    s = signal["step"]
    if s is None:
        return []
    u, end, first = unit(signal["unit"]), s["final"], s["first"]
    size, edge = end - first, band * abs(end - first)
    rows = [("Overshoot", "(peak - end) / (end - first)", f"({number(s['peak'])} - {number(end)}) / ({number(end)} - {number(first)})", f"{number(s['overshoot_percent'])} %")
            if s["peak"] is not None else ("Overshoot", "(peak - end) / (end - first)", f"never beyond {number(end)}{u}", "0 %")]
    if s["peak_time_s"] is not None:
        rows.append(("Peak after", "t(peak) - t(start)", f"{number(s['start_s'] + s['peak_time_s'])} s - {number(s['start_s'])} s", f"{number(s['peak_time_s'])} s"))
    if s["rise_time_s"] is not None:
        rows.append(("Rise time", "t(90 %) - t(10 %)", f"{number(s['ninety_s'])} s - {number(s['ten_s'])} s, at {number(first + 0.9 * size)}{u} and {number(first + 0.1 * size)}{u}", f"{number(s['rise_time_s'])} s"))
    rows.append(("Settling time", f"last time outside end +/- {100 * band:g} %", f"outside {number(end - edge)} to {number(end + edge)}{u}", "not settled" if s["settling_time_s"] is None else f"{number(s['settling_time_s'])} s"))
    return rows


def warnings(result, envelope, freshness):
    out = []
    if not envelope["valid_result"]:
        out.append("THE RUN ENDED BEFORE ITS STOP TIME. Its values are evidence of what happened, not a result.")
    if freshness != "current":
        out.append("OLDER INPUTS. The circuit was changed after this run.")
    return out + [f"{d['severity']}: {d['message']}" for d in result["diagnostics"] if d["severity"] != "info"]


def settings(result):
    s = result["solver"]
    names = {"relative_tolerance": "relative tolerance", "absolute_tolerance": "absolute tolerance", "step_s": "step in s", "steps": "steps", "rejected_steps": "steps repeated", "events": "events"}
    return f"Method {s['method']}, " + ", ".join(f"{text} {number(s[key])}" for key, text in names.items() if s.get(key) is not None) + f". Reached t = {number(result.get('reached_s'))} s."


def origin(result, envelope):
    p = result["provenance"]
    return [f"Engine {p['solver_name']} {p['solver_version']}, calculated {p['timestamp'][:19].replace('T', ' ')} UTC, run {envelope['run_id']}.", f"Input fingerprint {p['input_hash_sha256']}"]


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ") or " "


def render_circuit_report(model, result, envelope, record, freshness="current"):
    """Everything, as Markdown in the dialect of qe_report.pdf."""
    def table(head, rows):
        return ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |", *("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows), ""]

    out = [f"# {model['name']}", ""]
    out += [line for text in warnings(result, envelope, freshness) for line in (f"> {text}", "")]
    if model.get("description"):
        out += [" ".join(model["description"].split()), ""]
    if record["parameters"]:
        out += ["## Parameters", "", *table(("Name", "Value", "Meaning"), [(p["name"], p["value"] + unit(p["unit"]), p["description"]) for p in record["parameters"]])]
    out += ["## Blocks", "", *table(("Block", "Kind", "Equation", "Values", "Fed by"), [(b["id"], b["title"], b["equation"], b["values"], b["fed_by"]) for b in record["blocks"]])]
    if record["signals"]:
        rows = [(s["label"] + unit(s["unit"]), *(number(s["summary"][k]) for k in ("minimum", "maximum", "mean", "effective", "final"))) for s in record["signals"] if s["summary"]]
        out += ["## Readings", "", *table(("Signal", "Least", "Greatest", "Mean", "Effective", "Final"), rows)]
        steps = [(s["label"], *row) for s in record["signals"] for row in step_working(s, record["band"])]
        if steps:
            out += ["## Step response", "", *table(("Signal", "Reading", "Formula", "Numbers put in", "Result"), steps)]
        for s in record["signals"]:
            if s["goal"] is not None and s["step"]:
                out += [f"End of the step of {s['label']} as given by the user: {number(s['goal'])}{unit(s['unit'])}. Last value of the run: {number(s['summary']['final'])}{unit(s['unit'])}.", ""]
    working = {}
    for row in result["working"]:
        working.setdefault(row["title"], []).append(row)
    for title, rows in working.items():
        out += [f"## Working, {title}", "", *table(("Block", "Equation", "Numbers put in", "Result"), [(r.get("element", ""), r["equation"], r["substituted"], r["result"]) for r in rows])]
    if result["fidelity"]:
        out += ["## What the model leaves out", "", *(f"- {f}" for f in result["fidelity"]), ""]
    return "\n".join([*out, "## Calculation", "", settings(result), "", *origin(result, envelope), ""])


# The page --------------------------------------------------------------------------------------------------------------------------------


def _ticks(low, high, count):
    raw = (high - low) / count
    power = 10.0 ** math.floor(math.log10(raw))
    step = next(k * power for k in (1, 2, 5, 10) if k * power >= raw * (1 - 1e-9))
    return [k * step for k in range(math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9) + 1)]


def _plot(record, width, height):
    """Signals of one unit share an axis; at most three axes one above the other."""
    units, known = [], record["signals"][:MOST_CURVES]
    for s in known:
        if s["unit"] not in units and len(units) < 3:
            units.append(s["unit"])
    shown = [(k, s) for k, s in enumerate(known) if s["unit"] in units]
    curves = {c["label"]: c for c in record["curves"]}
    d, left, foot, gap = Drawing(width, height), 44, 24, 16
    tall = (height - foot - gap * len(units)) / len(units)
    times = [t for _, s in shown for t in curves[s["label"]]["t"]]
    t0, t1 = min(times), max(times)
    t1 = t1 if t1 > t0 else t0 + 1

    def x(t):
        return left + (t - t0) / (t1 - t0) * (width - left - 4)

    def text(px, py, words, anchor="start", colour=MUTED, size=6.5):
        d.add(String(px, py, words, fontName="QEReport", fontSize=size, fillColor=colour, textAnchor=anchor))

    for n, name in enumerate(units):
        own, bottom = [(k, s) for k, s in shown if s["unit"] == name], height - gap - tall - n * (tall + gap)
        values = [v for _, s in own for v in curves[s["label"]]["y"]]
        low, high = min(values), max(values)
        air = (high - low) * 0.05 or abs(high) * 0.1 or 1.0
        low, high = low - air, high + air
        d.add(Rect(left, bottom, width - left - 4, tall, strokeColor=RULE, strokeWidth=0.6, fillColor=None))
        for v in _ticks(low, high, max(2, round(tall / 22))):
            y = bottom + (v - low) / (high - low) * tall
            d.add(Line(left, y, width - 4, y, strokeColor=RULE, strokeWidth=0.25))
            text(left - 4, y - 2.2, f"{v + 0.0:.6g}", "end")
        for t in _ticks(t0, t1, 8):
            d.add(Line(x(t), bottom, x(t), bottom + tall, strokeColor=RULE, strokeWidth=0.25))
            if n == len(units) - 1:
                text(x(t), bottom - 9, f"{t + 0.0:.6g}", "middle")
        place = left
        for k, s in own:
            curve = curves[s["label"]]
            points = [p for t, y in zip(curve["t"], curve["y"], strict=True) for p in (x(t), bottom + (y - low) / (high - low) * tall)]
            style = {"strokeColor": SERIES[k % 5], "strokeDashArray": DASHES[k % 4]}
            d.add(PolyLine(points, strokeWidth=1.1, **style))
            words = s["label"] + (f" in {name}" if name != "1" else "")
            d.add(Line(place, bottom + tall + 6, place + 18, bottom + tall + 6, strokeWidth=1.4, **style))
            text(place + 22, bottom + tall + 4, words, colour=INK)
            place += 34 + pdfmetrics.stringWidth(words, "QEReport", 6.5)
    text(left + (width - left) / 2, 3, "time in s", "middle")
    return d, len(record["signals"]) - len(shown)


def render_circuit_page(model, result, envelope, record, freshness="current") -> bytes:
    """One A4 page as PDF, or PDFRenderError. Tables become shorter until the page holds them, and the page says how many rows are missing."""
    try:
        _fonts()
        body = ParagraphStyle("Body", fontName="QEReport", fontSize=7, leading=9, textColor=INK, spaceAfter=3)
        head = ParagraphStyle("Head", parent=body, fontName="QEReportBold", fontSize=8.5, leading=11, spaceBefore=5, spaceAfter=2)
        title = ParagraphStyle("Title", parent=head, fontSize=14, leading=17, spaceBefore=0, spaceAfter=4)
        alarm = ParagraphStyle("Alarm", parent=body, fontName="QEReportBold", textColor=ALARM)
        cell, top = ParagraphStyle("Cell", parent=body, fontSize=6.3, leading=7.7, spaceAfter=0), ParagraphStyle("Top", parent=body, fontName="QEReportBold", fontSize=6.3, leading=7.7, spaceAfter=0)
        after = ParagraphStyle("After", parent=body, spaceBefore=4)
        width = A4[0] - 2 * 40
        glyphs = set(pdfmetrics.getFont("QEReport").face.charToGlyph) & set(pdfmetrics.getFont("QEReportBold").face.charToGlyph)

        def words(text, style, bold=False):
            missing = sorted({ord(c) for c in str(text) if not c.isspace() and ord(c) not in glyphs})
            if missing:
                raise PDFRenderError("Report font cannot represent " + ", ".join(f"U+{c:04X}" for c in missing))
            return Paragraph(f"<b>{escape(str(text))}</b>" if bold else escape(str(text)), style)

        def table(names, rows, weights):
            total = sum(weights)
            return Table([[words(n, top) for n in names], *([words(c, cell) for c in row] for row in rows)], colWidths=[width * w / total for w in weights], repeatRows=1, hAlign="LEFT", style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))

        def story(most):
            out, short = [words(model["name"], title)], []

            def part(name, names, rows, weights):
                if rows:
                    out.extend([words(name, head), table(names, rows[:most], weights)])
                    if len(rows) > most:
                        short.append(f"{len(rows) - most} more rows of {name.split(',')[0].lower()}")

            notes = warnings(result, envelope, freshness)
            out.extend(words(text, alarm) for text in notes[:4])
            if len(notes) > 4:
                short.append(f"{len(notes) - 4} more messages")
            if model.get("description"):
                out.append(words(" ".join(model["description"].split())[:400], body))
            if record["signals"]:
                drawing, missing = _plot(record, width, 190)
                out.extend([Spacer(1, 2), drawing])
                if missing:
                    short.append(f"{missing} more signals in the picture")
            part("Step response", ("Signal", "Reading", "Formula", "Numbers put in", "Result"), [(s["label"], *row) for s in record["signals"] for row in step_working(s, record["band"])], (2, 1.8, 3.6, 5.2, 1.8))
            for s in record["signals"]:
                if s["goal"] is not None and s["step"]:
                    out.append(words(f"End of the step of {s['label']} as given: {number(s['goal'])}{unit(s['unit'])}. Last value of the run: {number(s['summary']['final'])}{unit(s['unit'])}.", after))
            part("Readings", ("Signal", "Least", "Greatest", "Mean", "Effective", "Final"),
                 [(s["label"] + unit(s["unit"]), *(number(s["summary"][k]) for k in ("minimum", "maximum", "mean", "effective", "final"))) for s in record["signals"] if s["summary"]], (3, 2, 2, 2, 2, 2))
            part("Parameters", ("Name", "Value", "Meaning"), [(p["name"], p["value"] + unit(p["unit"]), p["description"]) for p in record["parameters"]], (2, 3, 8))
            part("Blocks", ("Block", "Kind", "Equation", "Values", "Fed by"), [(b["id"], b["title"], b["equation"], b["values"], b["fed_by"]) for b in record["blocks"]], (2.4, 2.2, 3.8, 3.8, 3.4))
            last = [r for r in result["working"] if r["title"] == result["working"][-1]["title"]] if result["working"] else []
            if last:
                part(f"Working, all signals at {last[0]['title']}", ("Block", "Numbers put in", "Result"), [(r.get("element", ""), r["substituted"], r["result"]) for r in last], (2.6, 7, 4))
            for f in result["fidelity"][:3]:
                out.append(words(f"The model leaves out: {f}", body))
            if short:
                out.append(words("Not on this page: " + ", ".join(short) + ". The Markdown report has everything.", alarm))
            out.extend([words("Calculation", head), words(settings(result), body), *(words(line, body) for line in origin(result, envelope))])
            return out

        def build(most):
            stream, pages = io.BytesIO(), []

            def frame(canvas, document):
                pages.append(1)
                canvas.saveState()
                canvas.setFont("QEReport", 6.5)
                canvas.setFillColor(MUTED)
                canvas.drawString(40, A4[1] - 24, "QUANTIC STUDIO | CIRCUIT RUN")
                canvas.drawRightString(A4[0] - 40, A4[1] - 24, model["model_id"])
                canvas.restoreState()

            SimpleDocTemplate(stream, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=34, bottomMargin=26, title=f"Quantic Studio: {model['name']}", author="Quantic Studio").build(story(most), onFirstPage=frame, onLaterPages=frame)
            return stream.getvalue(), len(pages)

        for most in (1000, 24, 18, 14, 10, 7, 5, 3, 2, 1):
            data, pages = build(most)
            if pages == 1:
                return data
        raise PDFRenderError("The report does not fit one page; use the Markdown report")
    except PDFRenderError:
        raise
    except Exception as exc:
        raise PDFRenderError(f"Could not render the circuit report: {exc}") from exc


__all__ = ["render_circuit_page", "render_circuit_report"]
