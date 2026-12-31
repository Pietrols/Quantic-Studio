/** The arithmetic of the scope: scales, marks and what differs between two models. */
import type { Trace } from "../api";
import { valueText, type Model } from "./model";

export type Range = [number, number];
/** Marks at 1, 2 or 5 times a power of ten, about `n` of them. */
export function ticks(low: number, high: number, n: number): number[] {
  const raw = (high - low) / Math.max(1, n);
  if (!(raw > 0) || !Number.isFinite(raw)) return [low];
  const unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((m) => m * unit).find((s) => s >= raw * (1 - 1e-9))!, out: number[] = [];
  for (let k = Math.ceil(low / step - 1e-9); k * step <= high + step * 1e-9 && out.length < 100; k += 1) out.push(k * step + 0);
  return out;
}
/** Text of a mark, with as many digits as the step needs. */
export function markText(v: number, step: number): string {
  if (v === 0 || Math.abs(v) < step * 1e-6) return "0";
  const digits = Math.max(0, -Math.floor(Math.log10(step) + 1e-9)), size = Math.abs(v);
  return size >= 1e6 || (size < 1e-3 && digits > 4) ? v.toExponential(Math.min(12, Math.max(0, Math.floor(Math.log10(size) + 1e-9) - Math.floor(Math.log10(step) + 1e-9)))).replace("e+", "e") : v.toFixed(Math.min(12, digits));
}
/** A reading with five digits. */
export function reading(v: number | null | undefined): string {
  if (v === null || v === undefined) return "none";
  if (v === 0) return "0";
  const size = Math.abs(v);
  return size >= 1e6 || size < 1e-3 ? v.toExponential(4).replace("e+", "e").replace(/\.?0+e/, "e") : String(Number(v.toPrecision(5)));
}
const UNITS: [string, number][] = [["s", 1], ["ms", 1e-3], ["\u00b5s", 1e-6], ["ns", 1e-9], ["ps", 1e-12]];
export const timeUnit = ([a, b]: Range): [string, number] => UNITS.find(([, f]) => (b - a) / f >= 0.5) ?? UNITS[UNITS.length - 1]!;
/** A time as text with the unit that fits its size. */
export function timeText(v: number | null | undefined) {
  if (v === null || v === undefined) return "none";
  const [unit, f] = v === 0 ? UNITS[0]! : UNITS.find(([, x]) => Math.abs(v) / x >= 0.5) ?? UNITS[UNITS.length - 1]!;
  return `${reading(v / f)} ${unit}`;
}
/** Least and greatest value inside the time range, with a little air. The first and last row may lie outside; they only count when nothing else is there. */
export function span(traces: Trace[], [a, b]: Range): Range {
  let low = Infinity, high = -Infinity;
  const take = (all: boolean) => { for (const s of traces) for (let k = 0; k < s.t.length; k += 1) if (all || (s.t[k]! >= a && s.t[k]! <= b)) { const v = s.y[k]!; if (v < low) low = v; if (v > high) high = v; } };
  take(false);
  if (low > high) take(true);
  if (low > high) return [-1, 1];
  const air = high > low ? (high - low) * 0.06 : Math.max(Math.abs(high) * 0.1, 1e-12) || 1;
  return high === low && high === 0 ? [-1, 1] : [low - air, high + air];
}
export function pathOf(s: Trace, x: (t: number) => number, y: (v: number) => number): string {
  let out = "";
  for (let k = 0; k < s.t.length; k += 1) out += `${k ? "L" : "M"}${x(s.t[k]!).toFixed(1)} ${y(s.y[k]!).toFixed(1)}`;
  return out;
}
/** Axis of each signal, 0 for hidden: signals of the same unit together, at most five on an axis and four axes. */
export function usualAxes(signals: { label: string; unit: string }[]): Record<string, number> {
  const axes: { unit: string; n: number }[] = [];
  return Object.fromEntries(signals.map((s) => {
    let k = axes.findIndex((a) => a.unit === s.unit && a.n < 5);
    if (k < 0 && axes.length < 4) k = axes.push({ unit: s.unit, n: 0 }) - 1;
    if (k >= 0) axes[k]!.n += 1;
    return [s.label, k + 1];
  }));
}
/** Zoom by a factor around a time, or a shift, always inside the run. */
export function zoomed([a, b]: Range, whole: Range, factor: number, at = (a + b) / 2): Range {
  const w = Math.min(whole[1] - whole[0], Math.max((b - a) * factor, (whole[1] - whole[0]) * 1e-9)), left = at - ((at - a) / (b - a)) * w;
  return shifted([left, left + w], whole, 0);
}
export function shifted([a, b]: Range, whole: Range, by: number): Range {
  const w = Math.min(b - a, whole[1] - whole[0]), left = Math.min(Math.max(a + by, whole[0]), whole[1] - w);
  return [left, left + w];
}
/** What differs between two models, as one line for each place. */
export function modelDifferences(a: Model, b: Model): { where: string; first: string; second: string }[] {
  const flat = (m: Model) => {
    const out = new Map<string, string>();
    for (const p of m.parameters ?? []) out.set(`parameter ${p.name}`, `${valueText(p.value)}${p.unit ? ` ${p.unit}` : ""}`);
    for (const [k, v] of Object.entries(m.solver)) out.set(`run: ${k}`, valueText(v));
    for (const s of m.systems) {
      const at = m.systems.length > 1 ? `${s.id}/` : "";
      for (const e of s.elements) { out.set(`${at}${e.id}`, e.type); for (const [k, v] of Object.entries(e.parameters ?? {})) out.set(`${at}${e.id}: ${k}`, valueText(v)); }
      for (const l of s.lines ?? []) for (const e of l.to) out.set(`line to ${at}${e.element}.${e.port}`, `from ${l.from.element}.${l.from.port}`);
    }
    return out;
  };
  const x = flat(a), y = flat(b);
  return [...new Set([...x.keys(), ...y.keys()])].filter((k) => x.get(k) !== y.get(k)).map((where) => ({ where, first: x.get(where) ?? "not there", second: y.get(where) ?? "not there" }));
}
