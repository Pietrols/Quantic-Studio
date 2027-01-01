import { useState, type PointerEvent } from "react";
import { format } from "../preferences";
import { look, Numbers, short, title, type ChartData } from "./Chart";

const W = 760, H = 500, L = 62, R = 190, T = 14, B = 44, LINE = 14;

/** Round steps of 1, 2 or 5 for a range of values. */
export function steps(low: number, high: number, count: number) {
  const raw = (high - low) / count, unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].find((m) => m * unit >= raw * (1 - 1e-9))! * unit, found: number[] = [];
  for (let n = Math.ceil(low / step - 1e-9); n * step <= high + step * 1e-9; n += 1) found.push(Number((n * step).toPrecision(12)));
  return found;
}
/** One scale for both axes, so that a circle stays round. The lines decide what is in view; a point far away must not squeeze them. */
export function view(data: ChartData) {
  const lines = data.series.filter((s) => !s.points && s.x.length), base = lines.length ? lines : data.series, xs = base.flatMap((s) => s.x), ys = base.flatMap((s) => s.y);
  const x0 = Math.min(0, ...xs), x1 = Math.max(0, ...xs), y0 = Math.min(0, ...ys), y1 = Math.max(0, ...ys), wide = W - L - R, high = H - T - B;
  const per = (1.12 * Math.max((x1 - x0) / wide, (y1 - y0) / high)) || 1 / high, left = (x0 + x1 - wide * per) / 2, low = (y0 + y1 - high * per) / 2;
  return { x: (v: number) => L + (v - left) / per, y: (v: number) => H - B - (v - low) / per, back: (px: number, py: number) => [left + (px - L) * per, low + (H - B - py) * per] as const,
    ticksX: steps(left, left + wide * per, 6), ticksY: steps(low, low + high * per, 6), inside: (a: number, b: number) => a >= left && a <= left + wide * per && b >= low && b <= low + high * per };
}

/** Two values of the same kind against each other, such as resistance and reactance, with lines and single named points. */
export function Plane({ data }: { data: ChartData }) {
  const [at, setAt] = useState<readonly [number, number] | null>(null), v = view(data), lines = data.series.map((s, k) => ({ ...s, k })).filter((s) => s.x.length && !s.points);
  const points = data.series.filter((s) => s.points && s.x.length).map((s) => ({ name: s.name, a: s.x[0]!, b: s.y[0]! })), near = points.filter((p) => v.inside(p.a, p.b)), far = points.filter((p) => !v.inside(p.a, p.b));
  const move = (e: PointerEvent<SVGSVGElement>) => { const box = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - box.left) / box.width) * W, py = ((e.clientY - box.top) / box.height) * H; setAt(px >= L && px <= W - R && py >= T && py <= H - B ? v.back(px, py) : null); };
  // Names of neighbouring points stand below each other.
  const names: { p: (typeof near)[number]; x: number; y: number }[] = [];
  for (const p of [...near].sort((a, b) => b.b - a.b)) {
    const x = v.x(p.a) + 9; let y = v.y(p.b) + 4;
    for (const n of names) if (Math.abs(n.x - x) < 130 && y < n.y + LINE && y > n.y - LINE) y = n.y + LINE;
    names.push({ p, x, y });
  }
  const polar = (a: number, b: number) => `${data.x.label} ${format(a, 3)}, ${data.y.label.toLowerCase()} ${format(b, 3)}, together ${format(Math.hypot(a, b), 3)} ${data.x.unit} at ${format((Math.atan2(b, a) * 180) / Math.PI, 1)} degree`;
  return (
    <figure className="chart"><figcaption>{data.title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${data.title}. ${title(data.y)} over ${title(data.x)} with ${data.series.map((s) => s.name).join(", ")}`} onPointerMove={move} onPointerLeave={() => setAt(null)}>
        {v.ticksY.map((t) => <g key={t}><line className={t === 0 ? "cross" : "rule"} x1={L} x2={W - R} y1={v.y(t)} y2={v.y(t)} /><text x={L - 6} y={v.y(t) + 4} textAnchor="end">{short(t)}</text></g>)}
        {v.ticksX.map((t) => <g key={t}><line className={t === 0 ? "cross" : "rule"} y1={T} y2={H - B} x1={v.x(t)} x2={v.x(t)} /><text x={v.x(t)} y={H - B + 16} textAnchor="middle">{short(t)}</text></g>)}
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle">{title(data.x)}</text><text transform={`translate(13 ${(T + H - B) / 2}) rotate(-90)`} textAnchor="middle">{title(data.y)}</text>
        {lines.map((s) => <polyline key={s.k} fill="none" strokeWidth={2} strokeLinejoin="round" {...look(s.k)} points={s.x.map((a, j) => `${v.x(a).toFixed(1)},${v.y(s.y[j]!).toFixed(1)}`).join(" ")} />)}
        {lines.map((s, n) => <g key={s.k}><line x1={W - R + 10} x2={W - R + 34} y1={T + 8 + n * 18} y2={T + 8 + n * 18} strokeWidth={2} {...look(s.k)} /><text x={W - R + 40} y={T + 12 + n * 18}>{s.name.length > 22 ? `${s.name.slice(0, 21)}.` : s.name}<title>{s.name}</title></text></g>)}
        {names.map(({ p, x, y }) => <g key={p.name} className="spot"><path d={`M${v.x(p.a) - 5} ${v.y(p.b) - 5}l10 10m0-10l-10 10`} /><text x={x} y={y}>{p.name.length > 22 ? `${p.name.slice(0, 21)}.` : p.name}<title>{p.name}</title></text></g>)}
      </svg>
      <p className="reading" aria-live="off">{at ? polar(...at) : "Point at the diagram to read values."}</p>
      {far.map((p) => <p key={p.name} className="note">Outside this view: {p.name}, {polar(p.a, p.b)}.</p>)}
      <Numbers data={data} />
    </figure>
  );
}
