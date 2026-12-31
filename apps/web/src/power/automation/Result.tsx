/** One run: what happened over time, and every statement of the scan under the cursor. */
import { useEffect, useMemo, useState } from "react";
import { api, type PlcExport } from "../api";
import { bench } from "../store";
import { Whole } from "./Fields";
import { valueAt, valueText, type Study } from "./model";
import { Problems } from "./Programs";
import { outcome, plc, usePlc, type PlcRun } from "./store";

type Change = [number, unknown];
export type Signal = { name: string; role: "input" | "output" | "process"; type: string; first: unknown; last: unknown; count: number; kept_to_ms: number | null; changes: Change[] };
const L = 190, R = 110, W = 1000, MOST = 40, tall = (s: Signal) => (s.type === "BOOL" ? 24 : 44);
/** Steps of one signal between two times as an SVG path. It ends where the kept changes end (`until`), because nobody knows the value after that. Changes that fall on one point of the screen become one upright line. */
export function steps(changes: Change[], from: number, to: number, width: number, y: (v: unknown) => number, until: number | null = null): string {
  if (until !== null && until <= from) return "";
  const x = (t: number) => Math.round(((t - from) / (to - from)) * width * 2) / 2;
  let now = y(valueAt(changes, from)), path = `M0 ${now}`, at = -1, low = now, high = now, count = 0;
  const flush = () => { if (at >= 0) path += `H${at}${count > 1 ? `V${low}V${high}` : ""}V${now}`; };
  for (const [t, v] of changes) {
    if (t <= from || t > to) continue;
    const px = x(t), next = y(v);
    if (px !== at) { flush(); at = px; low = high = now; count = 0; }
    count += 1; now = next; low = Math.min(low, next); high = Math.max(high, next);
  }
  flush();
  return `${path}H${until === null || until > to ? width : x(until)}`;
}
/** The value of a signal at a time, or a word when its change was not kept. The last value is always known. */
export function readAt(s: Signal, time: number, end: number): string {
  if (s.kept_to_ms !== null && time >= s.kept_to_ms) return time >= end ? valueText(s.last) : "not kept";
  return valueText(valueAt(s.changes, time));
}
const cell = (v: unknown) => (typeof v === "object" && v !== null ? Object.entries(v).map(([k, x]) => `${k} = ${valueText(x)}`).join(", ") : valueText(v));

export function Result({ study, name, run }: { study: Study | undefined; name: string; run: PlcRun }) {
  const { state } = usePlc(), r = run.result, e = run.envelope, title = study?.name ?? name, old = !plc.fresh(name, e.run_id);
  const [error, setError] = useState(""), [same, setSame] = useState<Awaited<ReturnType<typeof plc.replay>>>(null);
  const head = (more: React.ReactNode) => <div className="bar"><h2>{title}</h2><span className={`badge${e.valid_result ? "" : " stale"}`}>{outcome(e)}</span>{old && <span className="badge stale">Inputs changed since this run</span>}{more}</div>;
  if (!r) return <section aria-label={`Result of ${title}`}>{head(null)}<p>This run has no result.</p><Problems rows={e.diagnostics} /></section>;
  const save = async (format: PlcExport) => {
    try {
      const url = URL.createObjectURL(await api.automation.export(plc.project, name, e.run_id, format, old)), a = document.createElement("a");
      a.href = url; a.download = `${plc.project}-${name}.${format === "markdown" ? "md" : format}`; a.click(); URL.revokeObjectURL(url); setError("");
    } catch (x) { setError((x as Error).message); }
  };
  const again = async () => { setSame(null); setError(""); try { setSame(await plc.replay(name, e.run_id)); } catch (x) { setError((x as Error).message); } };
  return <section className="plc-result" aria-label={`Result of ${title}`}>
    {head(<span className="running"><button className="primary" onClick={() => void save("pdf")}>Report (PDF)</button><button onClick={() => void save("csv")}>Changes (CSV)</button><button onClick={() => void save("json")}>Everything (JSON)</button><button disabled={!!state.running} title="Calculates the stored inputs of this run once more and compares every value" onClick={() => void again()}>Calculate again and compare</button></span>)}
    {error && <p className="error" role="alert">{error}</p>}
    {same && (same.same ? <p className="message" role="status">Calculated again: every value is the same.</p> : <div className="message" role="alert">Calculated again: {same.differences.length} or more values differ.<ul>{same.differences.map((d) => <li key={d.where}>{d.where}: stored {JSON.stringify(d.stored)}, now {JSON.stringify(d.now)}</li>)}</ul></div>)}
    <div className="tiles"><div className="tile"><b>{r.scans} of {r.scans_asked}</b><span>scans completed</span></div><div className="tile"><b>{r.reached_ms} ms</b><span>simulated</span></div><div className="tile"><b>{r.period_ms} ms</b><span>from scan to scan</span></div></div>
    {e.diagnostics.length > 0 && <Problems rows={e.diagnostics} />}
    {r.kind === "controller" && <Programs r={r} current={!old} />}
    {r.stopped && <Stopped stopped={r.stopped} r={r} current={!old} />}
    {r.scans > 0 && <Timeline r={r} study={name} run={e.run_id} current={!old} />}
  </section>;
}
/** The programs of a task in their order, with the work of their heaviest scan. */
function Programs({ r, current }: { r: Record<string, any>; current: boolean }) {
  return <><h3>Programs of task {r.task_name}, in their order</h3><table aria-label="Programs of the run"><thead><tr><th>Order</th><th>Name</th><th>Program</th><th>Most statements in a scan</th><th>In scan</th></tr></thead><tbody>{(r.programs as Record<string, any>[]).map((p, k) => <tr key={p.instance_id}><td className="number">{k + 1}</td><td>{p.instance_name}</td><td>{current ? <button className="link" onClick={() => plc.set({ tab: "programs", unitId: p.program_unit_id })}>{p.program_name}</button> : p.program_name}</td><td className="number">{r.work[k].most_statements}{r.work[k].limit ? ` of ${r.work[k].limit.toLocaleString("en-GB")}` : ""}</td><td className="number">{r.work[k].at_scan}</td></tr>)}</tbody></table></>;
}
function Stopped({ stopped, r, current }: { stopped: Record<string, any>; r: Record<string, any>; current: boolean }) {
  const name = (id: string) => (r.programs as Record<string, any>[]).find((p) => p.instance_id === id), who = stopped.program ? name(stopped.program) : null, unit = !current ? null : who ? who.program_unit_id : r.program_unit_id;
  return <><h3>The scan that stopped: scan {stopped.scan}, at {stopped.time_ms} ms{who ? `, in ${who.instance_name}` : ""}</h3><p className="note">{stopped.finished?.length ? `${stopped.finished.map((id: string) => name(id)?.instance_name).join(", ")} had finished, but nothing of this scan counts outside.` : "Its outputs do not count."}{stopped.steps_before ? ` ${stopped.steps_before} earlier statements are not listed.` : ""}</p><Statements steps={stopped.steps} unit={unit} /></>;
}

function Timeline({ r, study, run, current }: { r: Record<string, any>; study: string; run: string; current: boolean }) {
  const all = r.signals as Signal[], end = r.reached_ms as number, T = r.period_ms as number;
  const [words, setWords] = useState(""), [range, setRange] = useState<[number, number]>([0, end]), [scan, setScan] = useState(0), [table, setTable] = useState(false);
  const shown = useMemo(() => all.filter((s) => s.name.toLowerCase().includes(words.trim().toLowerCase())), [all, words]), rows = useMemo(() => shown.slice(0, MOST), [shown]), [from, to] = range;
  const go = (k: number) => { const next = Math.max(0, Math.min(r.scans - 1, k)); setScan(next); const t = next * T, wide = to - from; if (t < from || t + T > to) { const a = Math.max(0, Math.min(end - wide, t - wide / 2)); setRange([a, a + wide]); } };
  // Inputs are read when the scan starts, outputs count when it ends.
  const read = (s: Signal) => (s.role === "input" && scan === r.scans - 1 ? readAt(s, end, end) : readAt(s, s.role === "input" ? scan * T : (scan + 1) * T, end));
  const tops = rows.reduce<number[]>((a, s) => [...a, a[a.length - 1]! + tall(s)], [0]), H = tops[tops.length - 1]! + 22, x = (t: number) => L + ((t - from) / (to - from)) * (W - L - R);
  const paths = useMemo(() => rows.map((s) => {
    const h = tall(s) - 10, numbers = s.type === "BOOL" ? [] : s.changes.map((c) => Number(c[1])).filter(Number.isFinite), low = numbers.reduce((a, b) => Math.min(a, b), Infinity), high = numbers.reduce((a, b) => Math.max(a, b), -Infinity);
    return { d: steps(s.changes, from, to, W - L - R, (v) => (s.type === "BOOL" ? (v === true ? 0 : h) : high > low && Number.isFinite(Number(v)) ? Math.round((1 - (Number(v) - low) / (high - low)) * h * 10) / 10 : h / 2), s.kept_to_ms), low, high };
  }), [rows, from, to]);
  const zoom = (factor: number) => { const mid = (scan + 0.5) * T, wide = Math.max(4 * T, Math.min(end, (to - from) * factor)), a = Math.max(0, Math.min(end - wide, mid - wide / 2)); setRange([a, Math.min(end, a + wide)]); };
  const cut = all.some((s) => s.kept_to_ms !== null);
  return <><h3>What happened</h3>
    <div className="bar"><label>Show signals with <input type="text" aria-label="Show signals with" value={words} onChange={(e) => setWords(e.target.value)} /></label><button onClick={() => zoom(0.5)} disabled={to - from <= 4 * T}>Zoom in</button><button onClick={() => zoom(2)} disabled={from === 0 && to === end}>Zoom out</button><button onClick={() => setRange([0, end])} disabled={from === 0 && to === end}>Whole run</button><button aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Chart" : "Table of changes"}</button></div>
    {shown.length > MOST && <p className="note">The first {MOST} of {shown.length} signals. Type a part of a name to choose others.</p>}
    {cut && <p className="message">This run has more changes than are kept. The lists of some signals end, the first at {Math.min(...all.map((s) => s.kept_to_ms ?? Infinity))} ms; first and last values and the numbers of changes are complete.</p>}
    {table ? <Changes rows={rows} /> : <figure className="chart timing"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Signals from ${from} to ${to} ms. The table of changes has the same content`} onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(), t = from + (((e.clientX - box.left) / box.width) * W - L) / (W - L - R) * (to - from); if (t >= from && t <= to) go(Math.floor(t / T)); }}>
      <rect className="scan" x={x(Math.max(from, scan * T))} width={Math.max(1.5, x(Math.min(to, (scan + 1) * T)) - x(Math.max(from, scan * T)))} y={0} height={H - 18} />
      {rows.map((s, k) => <g key={s.role + s.name} transform={`translate(0 ${tops[k]! + 5})`}><title>{`${s.name}, ${s.role}, ${s.type}`}</title><line className="rule" x1={0} x2={W} y1={tall(s) - 5} y2={tall(s) - 5} /><text x={0} y={tall(s) / 2} className={s.role}>{s.name.length > 24 ? `${s.name.slice(0, 23)}..` : s.name}{r.units[s.name] ? ` (${r.units[s.name]})` : ""}</text>
        {s.type !== "BOOL" && paths[k]!.high > paths[k]!.low && <><text className="scale" x={L - 6} y={8} textAnchor="end">{Number(paths[k]!.high.toPrecision(5))}</text><text className="scale" x={L - 6} y={tall(s) - 10} textAnchor="end">{Number(paths[k]!.low.toPrecision(5))}</text></>}
        <path className={`trace ${s.role}`} d={paths[k]!.d} transform={`translate(${L} 0)`} />{s.kept_to_ms !== null && s.kept_to_ms < to && <g className="unknown"><rect x={x(Math.max(from, s.kept_to_ms))} width={W - R - x(Math.max(from, s.kept_to_ms))} y={0} height={tall(s) - 10} />{W - R - x(Math.max(from, s.kept_to_ms)) > 60 && <text className="scale" x={x(Math.max(from, s.kept_to_ms)) + 6} y={tall(s) / 2}>not kept</text>}</g>}<text x={W - R + 8} y={tall(s) / 2} className="now">{read(s).slice(0, 16)}</text></g>)}
      {[0, 0.25, 0.5, 0.75, 1].map((f) => <text key={f} className="scale" x={L + f * (W - L - R)} y={H - 4} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"}>{Math.round(from + f * (to - from))}{f === 1 ? " ms" : ""}</text>)}</svg>
      <p className="note">Values on the right belong to the marked scan: inputs as it read them at {scan * T} ms, outputs as they count from {(scan + 1) * T} ms. Click in the chart to choose a scan.</p></figure>}
    <div className="bar scanbar"><button aria-label="Previous scan" disabled={scan === 0} onClick={() => go(scan - 1)}>Previous</button><Whole label="Scan" min={0} max={r.scans - 1} value={scan} onChange={(v) => go(v!)} /><button aria-label="Next scan" disabled={scan >= r.scans - 1} onClick={() => go(scan + 1)}>Next</button><input type="range" aria-label="Scan on the time axis" min={0} max={r.scans - 1} value={scan} onChange={(e) => go(Number(e.target.value))} /></div>
    <Scan r={r} study={study} run={run} scan={scan} current={current} /></>;
}
function Changes({ rows }: { rows: Signal[] }) {
  const list = useMemo(() => rows.flatMap((s) => s.changes.slice(1).map(([t, v]) => ({ t, s, v }))).sort((a, b) => a.t - b.t), [rows]);
  return <div className="scroll shelf"><table aria-label="Changes"><thead><tr><th>Time, ms</th><th>Signal</th><th>Role</th><th>New value</th></tr></thead><tbody>{list.slice(0, 1000).map(({ t, s, v }, k) => <tr key={k}><td className="number">{t}</td><td>{s.name}</td><td>{s.role}</td><td>{valueText(v)}</td></tr>)}</tbody></table>{list.length > 1000 && <p className="note">The first 1,000 of {list.length.toLocaleString("en-GB")}. The CSV file has all of them.</p>}</div>;
}
function Scan({ r, study, run, scan, current }: { r: Record<string, any>; study: string; run: string; scan: number; current: boolean }) {
  const [found, setFound] = useState<Record<string, any> | null>(null), [looked, setLooked] = useState(-1), [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    let mine = true;
    setFailed(null);
    const project = bench.state.project!, kept = r.detail.from_scan !== null && scan >= r.detail.from_scan && scan < r.detail.from_scan + r.detail.scans;
    if (!kept) { setFound(r.last_scan?.scan === scan ? r.last_scan : null); setLooked(scan); return; }
    const timer = setTimeout(async () => {
      try { const { scans } = await api.automation.scans(project, study, run, scan, 1); if (mine) { setFound(scans[0]?.scan === scan ? scans[0] : null); setLooked(scan); } } catch (e) { if (mine) { setFailed((e as Error).message); plc.complain(e); } }
    }, 60);
    return () => { mine = false; clearTimeout(timer); };
  }, [scan, run]);
  // Never the statements of another scan under the number that is chosen now.
  if (looked !== scan) return failed !== null ? <p className="error" role="alert">Scan {scan} could not be read. {failed}</p> : <p className="note scan-view" role="status">Reading scan {scan}</p>;
  if (!found) return <p className="message">The statements of this scan were not kept. {r.detail.scans ? `Kept are scans ${r.detail.from_scan} to ${r.detail.from_scan + r.detail.scans - 1}` : "No scan was kept"}, and the last one. Change "Details from" in the study to see others.</p>;
  // The store sorts names; people look for them in the order of the program.
  const place = new Map((r.signals as Signal[]).map((s, k) => [s.name, k])), rank = (name: string) => place.get(name) ?? Infinity;
  const values = (rows: Record<string, unknown>) => <dl>{Object.entries(rows).sort(([a], [b]) => (rank(a) === rank(b) ? 0 : rank(a) - rank(b))).map(([k, v]) => <div key={k} className="pair"><dt>{k}</dt><dd>{cell(v)}</dd></div>)}</dl>;
  if (r.kind === "controller") return <section aria-label={`Scan ${found.scan}`} className="scan-view"><h3>Scan {found.scan}, from {found.time_ms} to {found.time_ms + r.period_ms} ms</h3>
    {Object.keys(found.sampled).length > 0 && <><h4>From outside at {found.time_ms} ms</h4><div className="columns"><div>{values(found.sampled)}</div></div></>}
    {(found.programs as Record<string, any>[]).map((p, k) => { const about = r.programs[k], mine = (rows: Record<string, unknown>) => <dl>{Object.entries(rows).sort(([a], [b]) => about.ports.indexOf(a) - about.ports.indexOf(b)).map(([n, v]) => <div key={n} className="pair"><dt>{n}</dt><dd>{cell(v)}</dd></div>)}</dl>;
      return <section key={p.instance} aria-label={`${about.instance_name} in scan ${found.scan}`} className="program-part"><h4>{k + 1} {about.instance_name}</h4><div className="columns"><div><b>Read</b>{mine(p.inputs)}</div><div><b>Wrote</b>{mine(p.outputs)}</div></div><Statements steps={p.steps} unit={current ? about.program_unit_id : null} />{p.steps_omitted > 0 && <p className="note">{p.steps_omitted} more statements ran and are not listed.</p>}</section>; })}
    {Object.keys(found.processes).length > 0 && <><h4>Motor starters from {found.time_ms + r.period_ms} ms</h4><div className="columns">{Object.entries(found.processes as Record<string, any>).map(([k, p]) => <div key={k}><b>{k}</b>{values(p.after)}</div>)}</div></>}</section>;
  return <section aria-label={`Scan ${found.scan}`} className="scan-view"><h3>Scan {found.scan}, from {found.time_ms} to {found.time_ms + r.period_ms} ms</h3>
    <div className="columns"><div><h4>1 Inputs</h4>{values(found.inputs)}</div><div><h4>3 Outputs</h4>{values(found.outputs)}</div>{Object.keys(found.processes).length > 0 && <div><h4>4 Motor starters</h4>{Object.entries(found.processes as Record<string, any>).map(([k, p]) => <div key={k}>{Object.keys(found.processes).length > 1 && <b>{k}</b>}{values(p.after)}</div>)}</div>}</div>
    <h4>2 Statements in their order</h4><Statements steps={found.steps} unit={current ? r.program_unit_id : null} />{found.steps_omitted > 0 && <p className="note">{found.steps_omitted} more statements ran and are not listed.</p>}</section>;
}
/** The working of a scan. A line number leads to the program, as long as the program is still the one that ran. */
function Statements({ steps: rows, unit }: { steps: Record<string, any>[]; unit: string | null }) {
  if (!rows.length) return <p className="note">No statement ran.</p>;
  const go = (line: number) => plc.goTo({ code: "", message: "", severity: "info", element_ref: { element_type: "program_units", element_id: unit!, field: `body:${line}:1` } });
  const what = (s: Record<string, any>) => (s.kind === "call" ? `${s.instance} (${s.block})` : s.kind === "function" ? s.function : s.kind === "condition" ? "IF" : s.kind === "case" ? "CASE" : s.target);
  return <div className="scroll"><table aria-label="Statements"><thead><tr><th>Line</th><th>Statement</th><th>From</th><th>Gives</th></tr></thead><tbody>{rows.slice(0, 500).map((s, k) => <tr key={k}><td className="number">{unit && !s.in ? <button className="link" title="Go to this line" onClick={() => go(s.line)}>{s.line}</button> : s.line}</td><td>{s.in ? `${s.in}: ` : ""}{what(s)}</td><td className="code">{s.expression ?? cell(s.inputs)}</td><td>{cell(s.value ?? s.outputs)}</td></tr>)}</tbody></table>{rows.length > 500 && <p className="note">The first 500 of {rows.length}.</p>}</div>;
}
