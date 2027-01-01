/** One run: what happened over time, and every statement of the scan under the cursor. */
import { useEffect, useMemo, useState } from "react";
import { api, type PlcExport } from "../api";
import { bench } from "../store";
import { cell, Whole } from "./Fields";
import { ChannelResults } from "./Channels";
import { AddHere, OverrideResults, TaskMonitor } from "./Commissioning";
import { newStudy } from "./Dialogs";
import { keptRows, valueAt, valueText, type Kept, type Study } from "./model";
import { Problems } from "./Programs";
import { outcome, plc, usePlc, type PlcRun } from "./store";

type Change = [number, unknown];
export type Signal = { name: string; role: "input" | "output" | "process"; type: string; first: unknown; last: unknown; count: number; kept_to_ms: number | null; changes: Change[] };
const L = 190, R = 110, W = 1000, LANE = 22, MOST = 40, tall = (s: Signal) => (s.type === "BOOL" ? 24 : 44);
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

/** One line of the schedule of a CPU: task, release, start, end, executed statements, and the times on the CPU. The first lines are the runs 0, 1, 2 and so on, because a run gets its number when it ends. */
export type Job = [number, number, number | null, number | null, number, [number, number][]];
const cpuOf = (r: Record<string, any>) => r.kind === "resource", wordOf = (r: Record<string, any>) => (cpuOf(r) ? "run" : "scan");
/** When a scan began and ended, or null for a run after the end of the kept schedule. */
export function spanOf(r: Record<string, any>, k: number): [number, number] | null {
  if (!cpuOf(r)) return [k * r.period_ms, (k + 1) * r.period_ms];
  const row = (r.schedule.rows as Job[])[k];
  return row && k < r.scans && row[2] !== null && row[3] !== null ? [row[2], row[3]] : null;
}
/** The scan under a time of the chart. With a CPU: the run that was on it, or else the last one that had ended. */
export function scanAt(r: Record<string, any>, t: number): number | null {
  if (!cpuOf(r)) return Math.floor(t / r.period_ms);
  const rows = (r.schedule.rows as Job[]).slice(0, r.scans), on = rows.findIndex((row) => row[5].some(([a, b]) => a <= t && t < b));
  if (on >= 0) return on;
  let last: number | null = null;
  rows.forEach((row, k) => { if (row[3]! <= t) last = k; });
  return last;
}

export function Result({ study, name, run }: { study: Study | undefined; name: string; run: PlcRun }) {
  const { state } = usePlc(), r = run.result, e = run.envelope, title = study?.name ?? name, old = !plc.fresh(name, e.run_id);
  const [error, setError] = useState(""), [same, setSame] = useState<Awaited<ReturnType<typeof plc.replay>>>(null);
  const head = (more: React.ReactNode) => <div className="bar"><h2>{title}</h2><span className={`badge${e.valid_result ? "" : " stale"}`}>{outcome(e)}</span>{old && <span className="badge stale">Inputs changed since this run</span>}{more}</div>;
  if (!r) return <section aria-label={`Result of ${title}`}>{head(null)}<p>This run has no result.</p><Problems rows={e.diagnostics} /></section>;
  const save = async (format: PlcExport) => {
    try {
      const url = URL.createObjectURL(await api.automation.export(plc.project, name, e.run_id, format, old)), a = document.createElement("a");
      a.href = url; a.download = `${plc.project}-${name}.${{ markdown: "md", trace: "trace.csv" }[format as string] ?? format}`; a.click(); URL.revokeObjectURL(url); setError("");
    } catch (x) { setError((x as Error).message); }
  };
  const again = async () => { setSame(null); setError(""); try { setSame(await plc.replay(name, e.run_id)); } catch (x) { setError((x as Error).message); } };
  return <section className="plc-result" aria-label={`Result of ${title}`}>
    {head(<span className="running"><button className="primary" onClick={() => void save("pdf")}>Report (PDF)</button><button title="One row for each moment, one column for each signal" onClick={() => void save("trace")}>Commissioning trace (CSV)</button><button title="One row for each change" onClick={() => void save("csv")}>Changes (CSV)</button><button onClick={() => void save("json")}>Everything (JSON)</button><button disabled={!!state.running} title="Calculates the stored inputs of this run once more and compares every value" onClick={() => void again()}>Calculate again and compare</button></span>)}
    {error && <p className="error" role="alert">{error}</p>}
    {same && (same.same ? <p className="message" role="status">Calculated again: every value is the same.</p> : <div className="message" role="alert">Calculated again: {same.differences.length} or more values differ.<ul>{same.differences.map((d) => <li key={d.where}>{d.where}: stored {JSON.stringify(d.stored)}, now {JSON.stringify(d.now)}</li>)}</ul></div>)}
    <div className="tiles"><div className="tile"><b>{cpuOf(r) ? r.scans : `${r.scans} of ${r.scans_asked}`}</b><span>{cpuOf(r) ? "task runs completed" : "scans completed"}</span></div><div className="tile"><b>{cpuOf(r) && r.reached_ms < r.duration_ms ? `${r.reached_ms} of ${r.duration_ms}` : r.reached_ms} ms</b><span>simulated</span></div>{cpuOf(r) ? <div className="tile"><b>{r.load_percent} %</b><span>load of the CPU</span></div> : <div className="tile"><b>{r.period_ms} ms</b><span>from scan to scan</span></div>}</div>
    {e.diagnostics.length > 0 && <Problems rows={e.diagnostics} />}
    {cpuOf(r) && <Tasks r={r} />}
    {r.limits && <Limits r={r} />}
    {r.overrides && <OverrideResults rows={r.overrides} />}
    {r.channels && <ChannelResults rows={r.channels} />}
    {r.restarts && <Restarts r={r} study={old ? undefined : study} />}
    {(r.kind === "controller" || cpuOf(r)) && <Programs r={r} current={!old} />}
    {r.stopped && <Stopped stopped={r.stopped} r={r} current={!old} />}
    {r.scans > 0 && <Timeline r={r} study={name} run={e.run_id} current={!old} />}
  </section>;
}
/** What the CPU did for each task. */
function Tasks({ r }: { r: Record<string, any> }) {
  return <><h3>Tasks</h3><div className="scroll"><table aria-label="Tasks of the run"><thead><tr><th>Task</th><th>Starts</th><th>Priority</th><th>Assumed time</th><th>Released</th><th>Ran</th><th title="Released while its last run had not ended">Skipped</th><th>Interrupted</th><th title="From the release of a task to the end of its run">Worst answer time</th><th title="From the release of a task to its start">Longest wait</th></tr></thead><tbody>{(r.tasks as Record<string, any>[]).map((t) => <tr key={t.task_id}><td>{t.name}</td><td>{t.kind === "cyclic" ? `every ${t.period_ms} ms` : `when ${t.trigger} becomes true`}</td><td className="number">{t.priority}</td><td>{t.run_us} us{t.statement_ns ? ` and ${t.statement_ns} ns for each statement` : ""}</td><td className="number">{t.releases}</td><td className="number">{t.runs}</td><td className="number">{t.skipped}</td><td className="number">{t.interrupted}</td><td className="number">{t.worst_response_ms === null ? "no run ended" : `${t.worst_response_ms} ms, released at ${t.worst_at_ms} ms`}</td><td className="number">{t.longest_delay_ms} ms</td></tr>)}</tbody></table></div><p className="note">A smaller priority number is more urgent. The execution times are assumptions of the study, so the answer times and the load are too.</p></>;
}
/** What the study watched. The first violation has its time. */
function Limits({ r }: { r: Record<string, any> }) {
  const name = (id: string) => (r.tasks as Record<string, any>[]).find((t) => t.task_id === id)?.name, first = (count: number, at: number | null) => <td className={count ? "number stale" : "number"}>{count ? `${count}, first at ${at} ms` : 0}</td>;
  return <><h3>Limits: {r.limits.kept && r.status === "complete" ? "all kept" : r.limits.kept ? "kept until the stop" : "violated"}</h3><div className="scroll"><table aria-label="Limits of the run"><thead><tr><th>Task</th><th>Deadline</th><th>Missed</th><th title="Deadline minus the worst answer time">Smallest margin</th><th>Budget</th><th>Over it</th><th>Watchdog</th><th title="From the start of a run to its end, interruptions included">Longest run</th><th>Queue</th><th>Most in it</th><th>Lost releases</th></tr></thead><tbody>{(r.limits.tasks as Record<string, any>[]).map((t) => <tr key={t.task_id}><td>{name(t.task_id)}</td><td className="number">{t.deadline_ms === null ? "none" : `${t.deadline_ms} ms`}</td>{first(t.missed, t.first_missed_ms)}<td className="number">{t.margin_ms === null ? "" : `${t.margin_ms} ms`}</td><td className="number">{t.budget_us === null ? "none" : `${t.budget_us} us`}</td>{first(t.over_budget, t.first_over_ms)}<td className="number">{t.watchdog_ms === null ? "none" : `${t.watchdog_ms} ms`}</td><td className="number">{t.longest_elapsed_ms} ms</td><td className="number">{t.queue}</td><td className="number">{t.most_queued}</td>{first(t.lost, t.first_lost_ms)}</tr>)}</tbody></table></div></>;
}
/** When the controller was off and why, and what it would keep. */
function Restarts({ r, study }: { r: Record<string, any>; study: Study | undefined }) {
  const kept = r.memory as Kept | null, rows = useMemo(() => (!kept ? [] : keptRows(kept, (id) => (r.programs as Record<string, any>[]).find((p) => p.instance_id === id)?.instance_name ?? id)), [kept]), task = (id: string) => (r.tasks as Record<string, any>[]).find((t) => t.task_id === id)?.name;
  const next = () => { const { id } = newStudy(plc.doc); plc.edit({ studies: [...plc.doc.studies, { ...study!, id, name: `${study!.name}, continued`, restarts: [], events: [], memory: kept! }] }); plc.open({ kind: "study", id }); };
  return <>{r.stops.length > 0 && <><h3>Stops before a restart</h3><table aria-label="Stops of the run"><thead><tr><th>Stopped at</th><th>Task</th><th>Why</th><th>Until</th></tr></thead><tbody>{(r.stops as Record<string, any>[]).map((s) => <tr key={s.time_ms}><td className="number">{s.time_ms} ms</td><td>{task(s.task)}</td><td>{s.message}</td><td className="number">{s.until_ms} ms</td></tr>)}</tbody></table></>}
    {r.restarts.length > 0 && <><h3>Restarts</h3><table aria-label="Restarts of the run"><thead><tr><th>Off at</th><th>On again at</th><th>Kind</th><th>Before it</th><th title="Runs that had not ended and releases that waited">Runs lost</th><th>Values kept</th><th>Contactors that closed again at once</th></tr></thead><tbody>{(r.restarts as Record<string, any>[]).map((o) => <tr key={o.time_ms}><td className="number">{o.time_ms} ms</td><td className="number">{o.on_ms === null ? "not in this study" : `${o.on_ms} ms`}</td><td>{o.mode}</td><td>{o.was}</td><td className="number">{o.dropped}</td><td className="number">{o.kept}</td><td>{o.motors.join(", ") || "none"}</td></tr>)}</tbody></table></>}
    <details open={rows.length > 0 && rows.length <= 12}><summary>Values that a warm restart would keep at the end: {rows.length || (kept ? "nothing is marked" : "too many for a document")}</summary>{rows.length > 0 && <><div className="scroll shelf"><table aria-label="Kept values"><thead><tr><th>Name</th><th>Type</th><th>Value</th></tr></thead><tbody>{rows.slice(0, 500).map((v) => <tr key={v.name}><td>{v.name}</td><td>{v.type}</td><td>{cell(v.value)}</td></tr>)}</tbody></table></div>{rows.length > 500 && <p className="note">The first 500 of {rows.length}.</p>}<button disabled={!study} title={study ? "A copy of this study without its events, as after a warm restart" : "The inputs changed since this run"} onClick={next}>New study that begins with these values</button></>}</details></>;
}
/** The programs in their order, with the work of their heaviest scan. */
function Programs({ r, current }: { r: Record<string, any>; current: boolean }) {
  const taskName = (id: string) => (r.tasks as Record<string, any>[]).find((t) => t.task_id === id)?.name;
  return <><h3>{cpuOf(r) ? "Programs" : `Programs of task ${r.task_name}, in their order`}</h3><table aria-label="Programs of the run"><thead><tr><th>{cpuOf(r) ? "Task" : "Order"}</th><th>Name</th><th>Program</th><th>Most statements in a {wordOf(r)}</th><th>In {wordOf(r)}</th></tr></thead><tbody>{(r.programs as Record<string, any>[]).map((p, k) => <tr key={p.instance_id}>{cpuOf(r) ? <td>{taskName(p.task_id)}</td> : <td className="number">{k + 1}</td>}<td>{p.instance_name}</td><td>{current ? <button className="link" onClick={() => plc.set({ tab: "programs", unitId: p.program_unit_id })}>{p.program_name}</button> : p.program_name}</td><td className="number">{r.work[k].most_statements}{r.work[k].limit ? ` of ${r.work[k].limit.toLocaleString("en-GB")}` : ""}</td><td className="number">{r.work[k].at_scan}</td></tr>)}</tbody></table></>;
}
function Stopped({ stopped, r, current }: { stopped: Record<string, any>; r: Record<string, any>; current: boolean }) {
  const name = (id: string) => (r.programs as Record<string, any>[]).find((p) => p.instance_id === id), who = stopped.program ? name(stopped.program) : null, unit = !current ? null : who ? who.program_unit_id : r.program_unit_id;
  if (cpuOf(r)) {
    const task = (r.tasks as Record<string, any>[]).find((t) => t.task_id === stopped.task)?.name;
    return <><h3>The run that stopped: task {task}, at {stopped.time_ms} ms{who ? `, in ${who.instance_name}` : ""}</h3><p className="note">{stopped.started_ms === null ? "The run had not started." : `It had started at ${stopped.started_ms} ms.`} Its outputs do not count, and the other tasks stop too.{stopped.steps_before ? ` ${stopped.steps_before} earlier statements are not listed.` : ""}</p>{stopped.steps && <Statements steps={stopped.steps} unit={unit} />}</>;
  }
  return <><h3>The scan that stopped: scan {stopped.scan}, at {stopped.time_ms} ms{who ? `, in ${who.instance_name}` : ""}</h3><p className="note">{stopped.finished?.length ? `${stopped.finished.map((id: string) => name(id)?.instance_name).join(", ")} had finished, but nothing of this scan counts outside.` : "Its outputs do not count."}{stopped.steps_before ? ` ${stopped.steps_before} earlier statements are not listed.` : ""}</p><Statements steps={stopped.steps} unit={unit} /></>;
}

function Timeline({ r, study, run, current }: { r: Record<string, any>; study: string; run: string; current: boolean }) {
  const all = r.signals as Signal[], end = r.reached_ms as number, cpu = cpuOf(r), word = wordOf(r), Word = cpu ? "Run" : "Scan", closest = cpu ? Math.min(1, end) : 4 * r.period_ms, tasks = (cpu ? r.tasks : []) as Record<string, any>[], jobs = (cpu ? r.schedule.rows : []) as Job[];
  const [words, setWords] = useState(""), [range, setRange] = useState<[number, number]>([0, end]), [scan, setScan] = useState(0), [table, setTable] = useState(false), [moment, setMoment] = useState<number | null>(null), mine = current ? plc.doc.studies.find((s) => s.id === study) : undefined;
  const shown = useMemo(() => all.filter((s) => s.name.toLowerCase().includes(words.trim().toLowerCase())), [all, words]), rows = useMemo(() => shown.slice(0, MOST), [shown]), [from, to] = range;
  const go = (k: number, kept = false) => { const next = Math.max(0, Math.min(r.scans - 1, k)); setScan(next); setMoment((m) => (kept ? m : null)); const at = spanOf(r, next), wide = to - from; if (at && (at[0] < from || at[1] > to)) { const t = at[0]; const a = Math.max(0, Math.min(end - wide, t - wide / 2)); setRange([a, a + wide]); } };
  // Inputs are read when the scan starts, outputs count when it ends. With a CPU other tasks give values in between, so there all values are those at the end of the run.
  const span = spanOf(r, scan), at = moment ?? span?.[0] ?? 0, read = (s: Signal) => (!span ? "" : cpu ? readAt(s, span[1], end) : s.role === "input" && scan === r.scans - 1 ? readAt(s, end, end) : readAt(s, s.role === "input" ? span[0] : span[1], end));
  const tops = rows.reduce<number[]>((a, s) => [...a, a[a.length - 1]! + tall(s)], [tasks.length * LANE]), H = tops[tops.length - 1]! + 22, x = (t: number) => L + ((t - from) / (to - from)) * (W - L - R);
  const paths = useMemo(() => rows.map((s) => {
    // A raw value may not exist at the start. Its line begins with the first one.
    const known = s.changes.findIndex((c) => c[1] !== null), begin = known > 0 ? Math.max(from, s.changes[known]![0]) : from, gap = ((begin - from) / (to - from)) * (W - L - R);
    const h = tall(s) - 10, numbers = s.type === "BOOL" ? [] : s.changes.filter((c) => c[1] !== null).map((c) => Number(c[1])).filter(Number.isFinite), low = numbers.reduce((a, b) => Math.min(a, b), Infinity), high = numbers.reduce((a, b) => Math.max(a, b), -Infinity);
    return { gap, d: known < 0 || begin >= to ? "" : steps(s.changes, begin, to, W - L - R - gap, (v) => (s.type === "BOOL" ? (v === true ? 0 : h) : high > low && Number.isFinite(Number(v)) ? Math.round((1 - (Number(v) - low) / (high - low)) * h * 10) / 10 : h / 2), s.kept_to_ms), low, high };
  }), [rows, from, to]);
  const zoom = (factor: number) => { const mid = span ? (span[0] + span[1]) / 2 : (from + to) / 2, wide = Math.max(closest, Math.min(end, (to - from) * factor)), a = Math.max(0, Math.min(end - wide, mid - wide / 2)); setRange([a, Math.min(end, a + wide)]); };
  const cut = all.some((s) => s.kept_to_ms !== null);
  return <><h3>What happened</h3>
    <div className="bar"><label>Show signals with <input type="text" aria-label="Show signals with" value={words} onChange={(e) => setWords(e.target.value)} /></label><button onClick={() => zoom(0.5)} disabled={to - from <= closest}>Zoom in</button><button onClick={() => zoom(2)} disabled={from === 0 && to === end}>Zoom out</button><button onClick={() => setRange([0, end])} disabled={from === 0 && to === end}>Whole run</button><button aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Chart" : "Table of changes"}</button></div>
    {shown.length > MOST && <p className="note">The first {MOST} of {shown.length} signals. Type a part of a name to choose others.</p>}
    {cut && <p className="message">This run has more changes than are kept. The lists of some signals end, the first at {Math.min(...all.map((s) => s.kept_to_ms ?? Infinity))} ms; first and last values and the numbers of changes are complete.</p>}
    {cpu && r.schedule.listed_to_ms !== null && <p className="message">This run has more task runs than the schedule keeps. The first missing one was released at {r.schedule.listed_to_ms} ms. The numbers of the tasks above count all runs.</p>}
    {table ? <>{cpu && <Schedule jobs={jobs} tasks={tasks} done={r.scans} />}<Changes rows={rows} /></> : <figure className="chart timing"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${cpu ? "Tasks and signals" : "Signals"} from ${from} to ${to} ms. The table of changes has the same content`} onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(), t = from + (((e.clientX - box.left) / box.width) * W - L) / (W - L - R) * (to - from); if (t >= from && t <= to) { setMoment(Number(t.toFixed(to - from < 100 ? 3 : 0))); const k = scanAt(r, t); if (k !== null) go(k, true); } }}>
      {span && <rect className="scan" x={x(Math.max(from, span[0]))} width={Math.max(1.5, x(Math.min(to, span[1])) - x(Math.max(from, span[0])))} y={0} height={H - 18} />}
      {[...(r.stops ?? []).map((s: Record<string, any>) => [s.time_ms, s.until_ms, "stopped"]), ...(r.restarts ?? []).map((o: Record<string, any>) => [o.time_ms, o.on_ms ?? end, `off, ${o.mode} restart`])].filter(([a, b]) => b >= from && a <= to).map(([a, b, text]) => <g key={`${text}${a}`} className="asleep"><title>{`${text}, from ${a} to ${b} ms`}</title><rect x={x(Math.max(from, a))} width={Math.max(2, x(Math.min(to, b)) - x(Math.max(from, a)))} y={0} height={H - 18} /></g>)}
      {tasks.map((t, n) => <Lane key={t.task_id} task={t} at={n} jobs={jobs} from={from} to={to} until={t.listed_to_ms} x={x} />)}
      {rows.map((s, k) => <g key={s.role + s.name} transform={`translate(0 ${tops[k]! + 5})`}><title>{`${s.name}, ${s.role}, ${s.type}`}</title><line className="rule" x1={0} x2={W} y1={tall(s) - 5} y2={tall(s) - 5} /><text x={0} y={tall(s) / 2} className={s.role}>{s.name.length > 24 ? `${s.name.slice(0, 23)}..` : s.name}{r.units[s.name] ? ` (${r.units[s.name]})` : ""}</text>
        {s.type !== "BOOL" && paths[k]!.high > paths[k]!.low && <><text className="scale" x={L - 6} y={8} textAnchor="end">{Number(paths[k]!.high.toPrecision(5))}</text><text className="scale" x={L - 6} y={tall(s) - 10} textAnchor="end">{Number(paths[k]!.low.toPrecision(5))}</text></>}
        {(r.overrides as Record<string, any>[] | undefined)?.filter((o) => o.label === s.name && o.acted_from_ms !== null && o.acted_from_ms < to && (o.acted_until_ms ?? end) > from).map((o) => { const a = x(Math.max(from, o.acted_from_ms)), b = x(Math.min(to, o.acted_until_ms ?? end)); return <g key={o.acted_from_ms} className="held"><title>{`${s.name} held at ${valueText(o.value)}, from ${o.acted_from_ms} ms to ${o.acted_until_ms === null ? "the end" : `${o.acted_until_ms} ms`}`}</title><rect x={a} width={Math.max(2, b - a)} y={-3} height={tall(s) - 4} />{b - a > 40 && <text className="scale" x={a + 4} y={tall(s) - 9}>held</text>}</g>; })}
        <path className={`trace ${s.role}`} d={paths[k]!.d} transform={`translate(${L + paths[k]!.gap} 0)`} />{s.kept_to_ms !== null && s.kept_to_ms < to && <g className="unknown"><rect x={x(Math.max(from, s.kept_to_ms))} width={W - R - x(Math.max(from, s.kept_to_ms))} y={0} height={tall(s) - 10} />{W - R - x(Math.max(from, s.kept_to_ms)) > 60 && <text className="scale" x={x(Math.max(from, s.kept_to_ms)) + 6} y={tall(s) / 2}>not kept</text>}</g>}<text x={W - R + 8} y={tall(s) / 2} className="now">{read(s).slice(0, 16)}</text></g>)}
      {[0, 0.25, 0.5, 0.75, 1].map((f) => <text key={f} className="scale" x={L + f * (W - L - R)} y={H - 4} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"}>{cpu ? Number((from + f * (to - from)).toFixed(to - from < 10 ? 3 : to - from < 100 ? 1 : 0)) : Math.round(from + f * (to - from))}{f === 1 ? " ms" : ""}</text>)}</svg>
      <p className="note">{cpu ? <>{tasks.length > 0 && "Upper part: a filled bar is a task on the CPU, a frame reaches from its release to its end. "}{(r.restarts?.length || r.stops?.length) ? "In the grey parts the controller did not run. " : ""}{span ? `Values on the right are those at ${span[1]} ms, when the marked run ended. ` : "The time of this run is given below. "}Click in the chart to choose a run.</> : <>Values on the right belong to the marked scan: inputs as it read them at {span![0]} ms, outputs as they count from {span![1]} ms. Click in the chart to choose a scan.</>}</p></figure>}
    {cpu && tasks.length > 0 ? <TaskMonitor r={r} time={at} setTime={setMoment} study={mine} /> : <div className="bar"><AddHere study={mine} time={at} /></div>}
    <div className="bar scanbar"><button aria-label={`Previous ${word}`} disabled={scan === 0} onClick={() => go(scan - 1)}>Previous</button><Whole label={Word} min={0} max={r.scans - 1} value={scan} onChange={(v) => go(v!)} /><button aria-label={`Next ${word}`} disabled={scan >= r.scans - 1} onClick={() => go(scan + 1)}>Next</button><input type="range" aria-label={`${Word} on the time axis`} min={0} max={r.scans - 1} value={scan} onChange={(e) => go(Number(e.target.value))} /></div>
    <Scan r={r} study={study} run={run} scan={scan} current={current} /></>;
}
/** One task over time. Bars that fall on one point of the screen are drawn once. */
function Lane({ task, at, jobs, from, to, until, x }: { task: Record<string, any>; at: number; jobs: Job[]; from: number; to: number; until: number | null; x: (t: number) => number }) {
  const bars = useMemo(() => {
    const frames = new Set<string>(), fills = new Set<string>(), cut = (a: number, b: number) => { const p = Math.round(x(Math.max(from, a)) * 2) / 2; return [p, Math.max(1.5, Math.round(x(Math.min(to, b)) * 2) / 2 - p)] as const; };
    for (const [n, release, , end, , parts] of jobs) {
      if (n !== at || release > to || (end ?? to) < from) continue;
      const [a, w] = cut(release, end ?? to);
      frames.add(`M${a} 3h${w}v14h${-w}z`);
      for (const [b, c] of parts.length ? parts : end === null ? [] : [[end, end] as [number, number]]) if (c >= from && b <= to) { const [p, q] = cut(b, c); fills.add(`M${p} 5h${q}v10h${-q}z`); }
    }
    return { frames: [...frames].join(""), fills: [...fills].join("") };
  }, [jobs, at, from, to]);
  return <g className="lane" transform={`translate(0 ${at * LANE})`}><title>{`Task ${task.name}, priority ${task.priority}`}</title><text x={0} y={LANE / 2}>{task.name.length > 20 ? `${task.name.slice(0, 19)}..` : task.name}<tspan className="scale"> {task.priority}</tspan></text>{until !== null && until < to && <g className="unknown"><rect x={x(Math.max(from, until))} width={W - R - x(Math.max(from, until))} y={1} height={LANE - 4} /></g>}<path className="frame" d={bars.frames} /><path className="busy" d={bars.fills} /><line className="rule" x1={0} x2={W} y1={LANE - 1} y2={LANE - 1} /></g>;
}
function Schedule({ jobs, tasks, done }: { jobs: Job[]; tasks: Record<string, any>[]; done: number }) {
  return <div className="scroll shelf"><table aria-label="Schedule"><thead><tr><th>Run</th><th>Task</th><th>Released, ms</th><th>Started, ms</th><th>Ended, ms</th><th>On the CPU, ms</th><th>Statements</th></tr></thead><tbody>{jobs.slice(0, 1000).map(([n, release, start, end, executed, parts], k) => <tr key={k}><td className="number">{k < done && end !== null ? k : ""}</td><td>{tasks[n]!.name}</td><td className="number">{release}</td><td className="number">{start ?? "waited"}</td><td className="number">{end ?? "not ended"}</td><td>{parts.map(([a, b]) => `${a} to ${b}`).join(", ") || "no time"}</td><td className="number">{executed}</td></tr>)}</tbody></table>{jobs.length > 1000 && <p className="note">The first 1,000 of {jobs.length.toLocaleString("en-GB")} listed runs. The JSON file has all of them.</p>}</div>;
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
  if (looked !== scan) return failed !== null ? <p className="error" role="alert">{cpuOf(r) ? "Run" : "Scan"} {scan} could not be read. {failed}</p> : <p className="note scan-view" role="status">Reading {wordOf(r)} {scan}</p>;
  if (!found) return <p className="message">The statements of this {wordOf(r)} were not kept. {r.detail.scans ? `Kept are ${wordOf(r)}s ${r.detail.from_scan} to ${r.detail.from_scan + r.detail.scans - 1}` : `No ${wordOf(r)} was kept`}, and the last one. Change "Details from" in the study to see others.</p>;
  // The store sorts names; people look for them in the order of the program.
  const place = new Map((r.signals as Signal[]).map((s, k) => [s.name, k])), rank = (name: string) => place.get(name) ?? Infinity;
  const values = (rows: Record<string, unknown>) => <dl>{Object.entries(rows).sort(([a], [b]) => (rank(a) === rank(b) ? 0 : rank(a) - rank(b))).map(([k, v]) => <div key={k} className="pair"><dt>{k}</dt><dd>{cell(v)}</dd></div>)}</dl>;
  const cpu = cpuOf(r), end = cpu ? found.end_ms : found.time_ms + r.period_ms;
  if (r.kind === "controller" || cpu) return <section aria-label={`${cpu ? "Run" : "Scan"} ${found.scan}`} className="scan-view"><h3>{cpu ? `Run ${found.scan}: ${(r.tasks as Record<string, any>[]).find((t) => t.task_id === found.task)?.name}, released at ${found.release_ms} ms, from ${found.time_ms} to ${end} ms` : `Scan ${found.scan}, from ${found.time_ms} to ${end} ms`}</h3>
    {Object.keys(found.sampled).length > 0 && <><h4>From outside at {found.time_ms} ms</h4><div className="columns"><div>{values(found.sampled)}</div></div></>}
    {(found.programs as Record<string, any>[]).map((p, k) => { const about = r.programs.find((x: Record<string, any>) => x.instance_id === p.instance), mine = (rows: Record<string, unknown>) => <dl>{Object.entries(rows).sort(([a], [b]) => about.ports.indexOf(a) - about.ports.indexOf(b)).map(([n, v]) => <div key={n} className="pair"><dt>{n}</dt><dd>{cell(v)}</dd></div>)}</dl>;
      return <section key={p.instance} aria-label={`${about.instance_name} in ${wordOf(r)} ${found.scan}`} className="program-part"><h4>{k + 1} {about.instance_name}</h4><div className="columns"><div><b>Read</b>{mine(p.inputs)}</div><div><b>Wrote</b>{mine(p.outputs)}</div></div><Statements steps={p.steps} unit={current ? about.program_unit_id : null} />{p.steps_omitted > 0 && <p className="note">{p.steps_omitted} more statements ran and are not listed.</p>}</section>; })}
    {Object.keys(found.processes).length > 0 && <><h4>Motor starters from {end} ms</h4><div className="columns">{Object.entries(found.processes as Record<string, any>).map(([k, p]) => <div key={k}><b>{k}</b>{values(p.after)}</div>)}</div></>}</section>;
  return <section aria-label={`Scan ${found.scan}`} className="scan-view"><h3>Scan {found.scan}, from {found.time_ms} to {found.time_ms + r.period_ms} ms</h3>
    <div className="columns"><div><h4>1 Inputs</h4>{values(found.inputs)}</div><div><h4>3 Outputs</h4>{values(found.outputs)}</div>{Object.keys(found.processes).length > 0 && <div><h4>4 Motor starters</h4>{Object.entries(found.processes as Record<string, any>).map(([k, p]) => <div key={k}>{Object.keys(found.processes).length > 1 && <b>{k}</b>}{values(p.after)}</div>)}</div>}</div>
    <h4>2 Statements in their order</h4><Statements steps={found.steps} unit={current ? r.program_unit_id : null} />{found.steps_omitted > 0 && <p className="note">{found.steps_omitted} more statements ran and are not listed.</p>}</section>;
}
/** The working of a scan. A line number leads to the program, as long as the program is still the one that ran. */
function Statements({ steps: rows, unit }: { steps: Record<string, any>[]; unit: string | null }) {
  if (!rows.length) return <p className="note">No statement ran.</p>;
  const go = (line: number) => plc.goTo({ code: "", message: "", severity: "info", element_ref: { element_type: "program_units", element_id: unit!, field: `body:${line}:1` } });
  const power = (s: Record<string, any>) => /^power \d+:(\d+)(a?)$/.exec(s.target ?? ""), ladder = rows.some(power);
  const what = (s: Record<string, any>) => power(s) ? (power(s)![2] ? "power behind the branches" : `element ${power(s)![1]}`) : (s.kind === "call" ? `${s.instance} (${s.block})` : s.kind === "function" ? s.function : s.kind === "condition" ? "IF" : s.kind === "case" ? "CASE" : s.target);
  return <div className="scroll"><table aria-label="Statements"><thead><tr><th>{ladder ? "Rung" : "Line"}</th><th>Statement</th><th>From</th><th>Gives</th></tr></thead><tbody>{rows.slice(0, 500).map((s, k) => <tr key={k}><td className="number">{unit && !s.in ? <button className="link" title={ladder ? "Go to this rung" : "Go to this line"} onClick={() => go(s.line)}>{s.line}</button> : s.line}</td><td>{s.in ? `${s.in}: ` : ""}{what(s)}</td><td className="code">{s.expression ?? cell(s.inputs)}</td><td>{cell(s.value ?? s.outputs)}</td></tr>)}</tbody></table>{rows.length > 500 && <p className="note">The first 500 of {rows.length}.</p>}</div>;
}
