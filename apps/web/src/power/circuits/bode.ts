/** The arithmetic of the Bode picture: a scale in decades, whole decibel marks, and the values between the points. */
import type { BodeCurve } from "../api";

/** Marks of a scale in decades: every power of ten, and 2 and 5 between them when there is room. */
export function decades(low: number, high: number, room: number): { value: number; main: boolean }[] {
  const out: { value: number; main: boolean }[] = [], from = Math.floor(Math.log10(low) + 1e-9), to = Math.ceil(Math.log10(high) - 1e-9), wide = room / Math.max(1e-9, Math.log10(high / low)), every = Math.max(1, Math.ceil(34 / wide));
  for (let k = from; k <= to; k += 1) for (const m of wide > 130 ? [1, 2, 5] : [1]) {
    const value = m * 10 ** k;
    if (value >= low * (1 - 1e-9) && value <= high * (1 + 1e-9) && (m > 1 || k % every === 0)) out.push({ value, main: m === 1 });
  }
  return out;
}
/** Lower and upper end and step of an axis, at round numbers: 20 or 45 where that fits. */
export function roundSpan(values: number[], steps: number[], most = 7): { low: number; high: number; step: number } {
  let low = Infinity, high = -Infinity;
  for (const v of values) { if (v < low) low = v; if (v > high) high = v; }
  const step = steps.find((s) => (Math.ceil(high / s - 1e-9) - Math.floor(low / s + 1e-9)) <= most) ?? steps[steps.length - 1]!, a = Math.floor(low / step + 1e-9) * step + 0, b = Math.ceil(high / step - 1e-9) * step;
  return { low: a, high: b > a ? b + 0 : a + step, step };
}
/** Size and phase at one frequency, on the line between two points over the logarithm of the frequency. Null outside the range. */
export function readAt(c: BodeCurve, hz: number): { decibel: number; phase: number } | null {
  const f = c.frequency_hz, n = f.length;
  if (!n || !(hz >= f[0]! * (1 - 1e-12) && hz <= f[n - 1]! * (1 + 1e-12))) return null;
  let k = f.findIndex((v) => v >= hz);
  if (k < 0) k = n - 1;
  if (k === 0) return { decibel: c.decibel[0]!, phase: c.phase_deg[0]! };
  const part = Math.log(hz / f[k - 1]!) / Math.log(f[k]! / f[k - 1]!), mix = (v: number[]) => v[k - 1]! + part * (v[k]! - v[k - 1]!);
  return { decibel: mix(c.decibel), phase: mix(c.phase_deg) };
}
