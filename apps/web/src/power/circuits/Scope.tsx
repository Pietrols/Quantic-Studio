/** The picture of the signals: axes one above the other over one time axis. It carries its colours and sizes itself, so the exported file looks the same. */
import { useLayoutEffect, useRef, useState, type PointerEvent, type RefObject } from "react";
import type { Trace } from "../api";
import { markText, pathOf, shifted, span, ticks, timeUnit, zoomed, type Range } from "./scope";

export type Curve = { label: string; unit: string; axis: number; look: number; first: Trace | undefined; second: Trace | undefined };
const L = 74, R = 14, T = 22, B = 40, GAP = 24, DASHES = ["", "8 4", "2 3", "10 3 2 3"];
/** Colour and dashes belong to the signal; the name above the axis stands beside a piece of its line. */
export const look = (k: number) => ({ stroke: `var(--series-${(k % 5) + 1})`, strokeDasharray: DASHES[(Math.floor(k / 5) + k) % 4] });
const unitText = (u: string) => (u === "1" ? "" : u.replaceAll("*", " "));
type Props = { curves: Curve[]; range: Range; whole: Range; cursors: [number | null, number | null]; onRange: (r: Range) => void; onCursor: (which: 0 | 1, t: number) => void; picture: RefObject<SVGSVGElement | null>; onSize: (width: number) => void; title: string; note: string };

export function Scope({ curves, range, whole, cursors, onRange, onCursor, picture, onSize, title, note }: Props) {
  const holder = useRef<HTMLDivElement>(null), [size, setSize] = useState({ w: 900, h: 420 }), [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  useLayoutEffect(() => {
    const node = holder.current!, measure = () => { const w = node.clientWidth || 900, h = node.clientHeight || 420; setSize((old) => (old.w === w && old.h === h ? old : { w, h })); };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(measure);
    watch.observe(node);
    return () => watch.disconnect();
  }, []);
  useLayoutEffect(() => onSize(size.w), [size.w]);
  const axes = [...new Set(curves.map((c) => c.axis))].sort((a, b) => a - b), n = Math.max(1, axes.length), tall = Math.max(96, (size.h - T - B - (n - 1) * GAP) / n), H = T + B + n * tall + (n - 1) * GAP, W = size.w, foot = H - B;
  const x = (t: number) => L + ((t - range[0]) / (range[1] - range[0])) * (W - L - R), back = (p: number) => range[0] + ((Math.min(Math.max(p, L), W - R) - L) / (W - L - R)) * (range[1] - range[0]);
  const at = (e: { clientX: number }) => { const box = picture.current!.getBoundingClientRect(); return back(((e.clientX - box.left) / (box.width || W)) * W); };
  const live = useRef({ at, range, whole, onRange });
  live.current = { at, range, whole, onRange };
  useLayoutEffect(() => {
    const node = picture.current!, wheel = (e: WheelEvent) => {
      const { at: place, range: r, whole: all, onRange: put } = live.current;
      if (e.ctrlKey || e.metaKey) { e.preventDefault(); put(zoomed(r, all, e.deltaY > 0 ? 1.25 : 0.8, place(e))); } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { e.preventDefault(); put(shifted(r, all, (e.deltaX / node.clientWidth) * (r[1] - r[0]))); }
    };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, []);
  const down = (e: PointerEvent) => { if (e.button !== 0) return; const t = at(e); picture.current?.setPointerCapture?.(e.pointerId); setDrag({ from: t, to: t }); };
  const up = (e: PointerEvent) => {
    if (!drag) return;
    if (Math.abs(x(drag.to) - x(drag.from)) > 6) onRange([Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)]); else onCursor(e.shiftKey ? 1 : 0, drag.from);
    setDrag(null);
  };
  const key = (e: React.KeyboardEvent) => {
    const wide = range[1] - range[0], way = { ArrowLeft: -1, ArrowRight: 1 }[e.key], which = e.shiftKey ? 1 : 0;
    if (e.ctrlKey || e.metaKey) return;
    if (way) onCursor(which, Math.min(Math.max((cursors[which] ?? (range[0] + range[1]) / 2) + (way * wide) / (e.altKey ? 1000 : 100), whole[0]), whole[1]));
    else if (e.key === "+" || e.key === "=") onRange(zoomed(range, whole, 0.5, cursors[0] !== null && cursors[0] >= range[0] && cursors[0] <= range[1] ? cursors[0] : undefined));
    else if (e.key === "-") onRange(zoomed(range, whole, 2));
    else if (e.key === "PageUp" || e.key === "PageDown") onRange(shifted(range, whole, (e.key === "PageDown" ? 0.8 : -0.8) * wide));
    else if (e.key === "Home") onRange(whole);
    else return;
    e.preventDefault();
  };
  const [unit, factor] = timeUnit(range), across = ticks(range[0] / factor, range[1] / factor, Math.max(3, Math.floor((W - L - R) / 90))), step = across.length > 1 ? across[1]! - across[0]! : 1;
  return <div className="scope" ref={holder}>
    <svg ref={picture} xmlns="http://www.w3.org/2000/svg" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="application" tabIndex={0} aria-label={`${title}. ${curves.map((c) => c.label).join(", ") || "No signal"} from ${markText(range[0] / factor, step / 100)} to ${markText(range[1] / factor, step / 100)} ${unit}. Arrow keys move cursor A, with Shift cursor B; plus and minus zoom; Page keys shift; Home shows the whole run`}
      fontFamily="'Segoe UI', 'Liberation Sans', Arial, sans-serif" fontSize="11" onPointerDown={down} onPointerMove={(e) => { if (drag) setDrag({ ...drag, to: at(e) }); }} onPointerUp={up} onPointerCancel={() => setDrag(null)} onDoubleClick={() => onRange(whole)} onKeyDown={key}>
      <rect width={W} height={H} fill="var(--canvas)" />
      {axes.map((axis, k) => {
        const own = curves.filter((c) => c.axis === axis), top = T + k * (tall + GAP), bottom = top + tall, [low, high] = span(own.flatMap((c) => [c.first, c.second].filter((s): s is Trace => !!s)), range), y = (v: number) => bottom - ((v - low) / (high - low)) * tall;
        const up_ = ticks(low, high, Math.max(2, Math.floor(tall / 34))), dy = up_.length > 1 ? up_[1]! - up_[0]! : 1, units = [...new Set(own.map((c) => unitText(c.unit)).filter(Boolean))].join(", "), clip = `scope-clip-${k}`;
        let left = L;
        return <g key={axis} data-axis={axis}>
          <clipPath id={clip}><rect x={L} y={top} width={W - L - R} height={tall} /></clipPath>
          {across.map((v) => <line key={v} x1={x(v * factor)} x2={x(v * factor)} y1={top} y2={bottom} stroke="var(--tab)" />)}
          {up_.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke={v === 0 ? "var(--line)" : "var(--tab)"} /><text x={L - 6} y={y(v) + 4} textAnchor="end" fill="var(--muted)">{markText(v, dy)}</text></g>)}
          <g clipPath={`url(#${clip})`} fill="none" strokeLinejoin="round">{own.map((c) => c.second && <path key={`2${c.label}`} data-curve={`2 ${c.label}`} d={pathOf(c.second, x, y)} strokeWidth="1" strokeOpacity=".65" {...look(c.look)} />)}{own.map((c) => c.first && <path key={c.label} data-curve={c.label} d={pathOf(c.first, x, y)} strokeWidth="2" {...look(c.look)} />)}</g>
          <rect x={L} y={top} width={W - L - R} height={tall} fill="none" stroke="var(--strong-line)" />
          {own.map((c) => { const px = left; left += 38 + 6.4 * c.label.length; return <g key={c.label}><line x1={px} x2={px + 22} y1={top - 8} y2={top - 8} strokeWidth="2" {...look(c.look)} /><text x={px + 27} y={top - 4} fill="var(--text)">{c.label}</text></g>; })}
          {units && <text transform={`translate(12 ${(top + bottom) / 2}) rotate(-90)`} textAnchor="middle" fill="var(--text)">{units}</text>}
        </g>;
      })}
      {across.map((v) => <text key={v} x={x(v * factor)} y={foot + 15} textAnchor="middle" fill="var(--muted)">{markText(v, step)}</text>)}
      <text x={(L + W - R) / 2} y={H - 8} textAnchor="middle" fill="var(--text)">{`time in ${unit}`}</text>{note && <text x={W - R} y={H - 8} textAnchor="end" fill="var(--error)">{note}</text>}
      {cursors.map((t, k) => t !== null && t >= range[0] && t <= range[1] && <g key={k} data-cursor={"AB"[k]}><line x1={x(t)} x2={x(t)} y1={T} y2={foot} stroke="var(--ink)" strokeWidth="1.2" strokeDasharray={k ? "5 4" : ""} /><rect x={x(t) - 8} y={foot - 15} width="16" height="15" fill="var(--ink)" /><text x={x(t)} y={foot - 4} textAnchor="middle" fill="var(--canvas)" fontWeight="700">{"AB"[k]}</text></g>)}
      {drag && Math.abs(x(drag.to) - x(drag.from)) > 6 && <rect x={Math.min(x(drag.from), x(drag.to))} y={T} width={Math.abs(x(drag.to) - x(drag.from))} height={foot - T} fill="var(--accent-soft)" fillOpacity=".5" stroke="var(--accent)" strokeDasharray="4 3" />}
    </svg></div>;
}
/** The picture as a file of its own: the colours of the page are written into it. */
export function svgText(node: SVGSVGElement): string {
  const style = getComputedStyle(document.documentElement);
  return `<?xml version="1.0" encoding="UTF-8"?>\n${new XMLSerializer().serializeToString(node).replace(/var\((--[\w-]+)\)/g, (_, name: string) => style.getPropertyValue(name).trim() || "#000000")}`;
}
export async function pngOf(node: SVGSVGElement, scale = 2): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svgText(node)], { type: "image/svg+xml" })), image = new Image();
  try {
    await new Promise((done, fail) => { image.onload = done; image.onerror = () => fail(new Error("The picture could not be drawn")); image.src = url; });
    const canvas = document.createElement("canvas");
    canvas.width = node.width.baseVal.value * scale; canvas.height = node.height.baseVal.value * scale;
    canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("The picture could not be written"))), "image/png"));
  } finally { URL.revokeObjectURL(url); }
}
