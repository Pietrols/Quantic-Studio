import { useState, type PointerEvent } from "react";
import { format } from "../preferences";
import { Plane } from "./Plane";

export type Axis = { label: string; unit: string; log: boolean };
export type ChartData = { title: string; x: Axis; y: Axis; series: { name: string; x: number[]; y: number[]; points?: boolean }[]; equal?: boolean };
const W = 760, H = 330, L = 62, R = 150, T = 14, B = 44;
const DASHES = ["", "7 4", "2 3"];
/** Colour belongs to the series, dashes and direct labels say the same without colour. */
export const look = (k: number) => ({ stroke: `var(--series-${(k % 5) + 1})`, strokeDasharray: DASHES[(Math.floor(k / 5) + k) % 3] });

function scale(values: number[], log: boolean, from: number, to: number) {
  let low = Math.min(...values), high = Math.max(...values);
  if (log) { low = 10 ** Math.floor(Math.log10(low)); high = 10 ** Math.ceil(Math.log10(high)); if (low === high) high *= 10; }
  else { low = Math.min(0, low); high = high > low ? high : low + 1; }
  const f = log ? Math.log10 : (v: number) => v, a = f(low), b = f(high);
  let ticks: number[] = [];
  if (log) for (let e = a; e <= b + 1e-9; e += 1) ticks.push(10 ** e);
  else {
    const raw = (high - low) / 5, unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].find((m) => m * unit >= raw)! * unit;
    high = Math.ceil(high / step - 1e-9) * step;
    for (let v = Math.ceil(low / step) * step; v <= high + step * 1e-6; v += step) ticks.push(Number(v.toPrecision(12)));
  }
  const top = log ? b : high;
  return { at: (v: number) => from + ((f(v) - a) / (top - a)) * (to - from), back: (p: number) => { const v = a + ((p - from) / (to - from)) * (top - a); return log ? 10 ** v : v; }, ticks };
}
export const title = (a: Axis) => (a.unit ? `${a.label} (${a.unit})` : a.label);
export const short = (v: number) => (v !== 0 && (Math.abs(v) >= 1e6 || Math.abs(v) < 1e-2) ? v.toExponential(0) : String(Number(v.toPrecision(4))));

/** The values behind the picture. */
export function Numbers({ data }: { data: ChartData }) {
  const series = data.series.map((s, k) => ({ ...s, k })).filter((s) => s.x.length);
  return <details><summary>Numbers</summary><div className="scroll">{series.map((s) => { const step = Math.max(1, Math.ceil(s.x.length / 25)); return <table key={s.k}><caption>{s.name}</caption><thead><tr><th>{title(data.x)}</th><th>{title(data.y)}</th></tr></thead><tbody>{s.x.map((v, j) => [v, s.y[j]!] as const).filter((_, j) => j % step === 0 || j === s.x.length - 1).map(([a, b], j) => <tr key={j}><td>{format(a, 3)}</td><td>{format(b, 3)}</td></tr>)}</tbody></table>; })}</div></details>;
}

export const Chart = ({ data }: { data: ChartData }) => (data.equal ? <Plane data={data} /> : <Lines data={data} />);
/** Line chart with a crosshair that lists every series, end labels, and the numbers as a table. */
function Lines({ data }: { data: ChartData }) {
  const [x, setX] = useState<number | null>(null), series = data.series.map((s, k) => ({ ...s, k })).filter((s) => s.x.length);
  if (!series.length) return <p className="note">{data.title}: nothing to draw.</p>;
  const across = scale(series.flatMap((s) => s.x), data.x.log, L, W - R), up = scale(series.flatMap((s) => s.y), data.y.log, H - B, T);
  const near = (s: { x: number[]; y: number[] }, at: number) => { let best = 0; s.x.forEach((v, j) => { if (Math.abs(across.at(v) - across.at(at)) < Math.abs(across.at(s.x[best]!) - across.at(at))) best = j; }); return best; };
  const move = (e: PointerEvent<SVGSVGElement>) => { const box = e.currentTarget.getBoundingClientRect(), p = ((e.clientX - box.left) / box.width) * W; setX(p >= L && p <= W - R ? across.back(p) : null); };
  // End labels keep at least one line of distance, in the order of the line ends.
  const ends = series.map((s) => ({ s, y: up.at(s.y[s.y.length - 1]!), px: across.at(s.x[s.x.length - 1]!) })).sort((a, b) => a.y - b.y);
  ends.forEach((e, k) => { if (k && e.y < ends[k - 1]!.y + 14) e.y = ends[k - 1]!.y + 14; });
  const read = x === null ? [] : series.map((s) => { const j = near(s, x); return { s, vx: s.x[j]!, vy: s.y[j]! }; }).filter((r) => Math.abs(across.at(r.vx) - across.at(x)) < 12);
  return (
    <figure className="chart"><figcaption>{data.title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${data.title}. ${title(data.y)} over ${title(data.x)} for ${series.map((s) => s.name).join(", ")}`} onPointerMove={move} onPointerLeave={() => setX(null)}>
        {up.ticks.map((v) => <g key={v}><line className="rule" x1={L} x2={W - R} y1={up.at(v)} y2={up.at(v)} /><text x={L - 6} y={up.at(v) + 4} textAnchor="end">{short(v)}</text></g>)}
        {across.ticks.map((v) => <g key={v}>{data.x.log && <line className="rule" y1={T} y2={H - B} x1={across.at(v)} x2={across.at(v)} />}<text x={across.at(v)} y={H - B + 16} textAnchor="middle">{short(v)}</text></g>)}
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle">{title(data.x)}</text><text transform={`translate(13 ${(T + H - B) / 2}) rotate(-90)`} textAnchor="middle">{title(data.y)}</text>
        {series.filter((s) => s.points).flatMap((s) => s.x.map((v, j) => <path key={`${s.k}-${j}`} className="single" d={`M${across.at(v) - 5} ${up.at(s.y[j]!) - 5}l10 10m0-10l-10 10`} />))}
        {series.filter((s) => !s.points).map((s) => <polyline key={s.k} fill="none" strokeWidth={2} strokeLinejoin="round" {...look(s.k)} points={s.x.map((v, j) => `${across.at(v).toFixed(1)},${up.at(s.y[j]!).toFixed(1)}`).join(" ")} />)}
        {series.length > 1 && ends.map(({ s, y }) => <g key={s.k}>{s.points ? <path className="single" d={`M${W - R + 14} ${y - 5}l10 10m0-10l-10 10`} /> : <line x1={W - R + 8} x2={W - R + 30} y1={y} y2={y} strokeWidth={2} {...look(s.k)} />}<text x={W - R + 35} y={y + 4}>{s.name.length > 17 ? `${s.name.slice(0, 16)}.` : s.name}<title>{s.name}</title></text></g>)}
        {x !== null && read.length > 0 && <><line className="cross" x1={across.at(x)} x2={across.at(x)} y1={T} y2={H - B} />{read.map((r) => <circle key={r.s.k} cx={across.at(r.vx)} cy={up.at(r.vy)} r={4} fill={look(r.s.k).stroke} className="mark" />)}</>}
      </svg>
      <p className="reading" aria-live="off">{read.length ? <>{title(data.x)} {short(read[0]!.vx)}: {read.map((r) => `${series.length > 1 ? `${r.s.name} ` : ""}${format(r.vy, 3)} ${data.y.unit}`.trim()).join(", ")}</> : "Point at the chart to read values."}</p>
      <Numbers data={data} />
    </figure>
  );
}
