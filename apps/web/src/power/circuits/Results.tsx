/** Runs of a circuit: the scope, two cursors, readings, a second run beside the first, and the files. */
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Reading, type Same, type Trace } from "../api";
import { bench, describe } from "../store";
import type { Model } from "./model";
import { Scope, look, pngOf, svgText, type Curve } from "./Scope";
import { modelDifferences, reading, shifted, timeText, usualAxes, zoomed, type Range } from "./scope";
import { circ, outcome, useCircuits, type Listed, type Shown } from "./store";

type FileKind = "pdf" | "md" | "csv" | "svg" | "png";
const when = (id: string) => { const m = /(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z/.exec(id); return m ? new Date(Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!, +m[6]!)).toLocaleString("en-GB") : id; };
const messages = (e: unknown) => (e instanceof ApiError ? e.diagnostics.map(describe).join("; ") : (e as Error).message);
const text = (r: Listed) => `${when(r.envelope.run_id)}, ${outcome(r.envelope)}${circ.fresh(circ.id, r.envelope.run_id) ? "" : ", older inputs"}`;

export function Results() {
  const { state } = useCircuits(), id = circ.id, runs = state.runs[id] ?? [], { shown, beside } = state;
  useEffect(() => { void circ.refreshRuns(id); }, [id, bench.state.saved?.circuits]);
  // The newest run with waveforms opens by itself.
  useEffect(() => { const first = runs.find((r) => r.envelope.lifecycle === "completed"); if (!shown && first) void circ.show(first.envelope.run_id); }, [runs, shown?.run.envelope.run_id]);
  if (!runs.length && !shown) return <div className="empty"><p>This circuit has no stored run yet. A scope block or a list of signals says what is recorded.</p><button className="primary" disabled={!!state.running} onClick={() => void circ.run()}>Run</button></div>;
  return <div className="circuit-results">
    <div className="bar"><label>Run <select aria-label="Run" value={shown?.run.envelope.run_id ?? ""} onChange={(e) => void circ.show(e.target.value)}>{!shown && <option value="">Choose</option>}{runs.map((r) => <option key={r.envelope.run_id} value={r.envelope.run_id}>{text(r)}</option>)}</select></label>
      <label>Beside it <select aria-label="Beside it" value={beside?.run.envelope.run_id ?? ""} onChange={(e) => (e.target.value ? void circ.show(e.target.value, "beside") : circ.set({ beside: null }))}><option value="">No second run</option>{runs.filter((r) => r.envelope.run_id !== shown?.run.envelope.run_id && r.envelope.lifecycle === "completed").map((r) => <option key={r.envelope.run_id} value={r.envelope.run_id}>{text(r)}</option>)}</select></label></div>
    {shown && <Run key={shown.run.envelope.run_id} shown={shown} beside={beside} />}</div>;
}
/** Answers in the order of the questions: a late one never replaces a newer one. */
function useAnswer<T>(ask: (() => Promise<T>) | null, keys: unknown[], wait = 0): [T | null, string] {
  const [found, setFound] = useState<T | null>(null), [error, setError] = useState("");
  useEffect(() => {
    if (!ask) { setFound(null); return; }
    let wanted = true;
    const timer = setTimeout(() => { ask().then((v) => { if (wanted) { setFound(v); setError(""); } }, (e: unknown) => { if (wanted) setError(messages(e)); }); }, wait);
    return () => { wanted = false; clearTimeout(timer); };
  }, keys);
  return [found, error];
}
function Run({ shown, beside }: { shown: Shown; beside: Shown | null }) {
  const { state } = useCircuits(), { run, circuit } = shown, e = run.envelope, w = run.waveforms, project = bench.state.project!, name = circ.circuit!.model.name;
  const fresh = circ.fresh(circuit, e.run_id), whole: Range = [w?.start_s ?? 0, w && w.stop_s !== null && w.stop_s > (w.start_s ?? 0) ? w.stop_s : (w?.start_s ?? 0) + 1];
  const [range, setRange] = useState<Range>(whole), [cursors, setCursors] = useState<[number | null, number | null]>([null, null]), [axes, setAxes] = useState<Record<string, number>>(() => state.axes[circuit] ?? {}), [width, setWidth] = useState(900), [band, setBand] = useState(0.02), [part, setPart] = useState(false), [ends, setEnds] = useState<Record<string, number>>({});
  const [error, setError] = useState(""), [same, setSame] = useState<Same | null>(null), [ask, setAsk] = useState<null | (() => void)>(null), picture = useRef<SVGSVGElement>(null);
  const signals = w?.signals ?? [], usual = useMemo(() => usualAxes(signals), [w]), axisOf = (label: string) => axes[label] ?? usual[label] ?? 0, labels = signals.map((s) => s.label), drawn = labels.filter((l) => axisOf(l) > 0).slice(0, 50);
  const other = beside && beside.circuit === circuit && beside.run.waveforms ? beside.run : null, otherLabels = drawn.filter((l) => other?.waveforms!.signals.some((s) => s.label === l)), points = Math.min(4000, Math.max(200, Math.round(width))), a = e.run_id, b = other?.envelope.run_id;
  const [first, wrong] = useAnswer(w && drawn.length ? () => api.circuits.view(project, circuit, a, drawn, points, range[0], range[1]) : null, [a, drawn.join("\n"), points, range[0], range[1]], 60);
  const [second, wrong2] = useAnswer(other && otherLabels.length ? () => api.circuits.view(project, circuit, b!, otherLabels, points, range[0], range[1]) : null, [b, otherLabels.join("\n"), points, range[0], range[1]], 60);
  const question = { start_s: part ? range[0] : null, stop_s: part ? range[1] : null, band, at: cursors.filter((t): t is number => t !== null) }, asked = JSON.stringify([question, ends]);
  /** Readings of all signals in one question; a signal with an end value of its own is asked for by itself. */
  const readAll = async (id: string, list: string[]) => {
    const own = list.filter((l) => l in ends), rest = list.filter((l) => !(l in ends));
    const found = await Promise.all([...(rest.length ? [api.circuits.readings(project, circuit, id, rest, question)] : []), ...own.map((l) => api.circuits.readings(project, circuit, id, [l], { ...question, final: ends[l]! }))]);
    return { signals: found.flatMap((f) => f.signals) };
  };
  const [read, wrong3] = useAnswer(w && drawn.length ? () => readAll(a, drawn) : null, [a, drawn.join("\n"), asked], 150);
  const [read2] = useAnswer(other && otherLabels.length ? () => readAll(b!, otherLabels) : null, [b, otherLabels.join("\n"), asked], 150);
  const [models] = useAnswer<[Model, Model]>(other ? async () => { const [x, y] = await Promise.all([a, b!].map((r) => api.circuits.model(project, circuit, r))); return [x!.model, y!.model]; } : null, [a, b]);
  const trace = (list: { signals: Trace[] } | null, label: string) => list?.signals.find((s) => s.label === label);
  const curves: Curve[] = drawn.map((label) => ({ label, unit: signals.find((s) => s.label === label)!.unit, axis: axisOf(label), look: labels.indexOf(label), first: trace(first, label), second: other ? trace(second, label) : undefined }));
  const move = (which: 0 | 1, t: number) => setCursors((c) => (which ? [c[0], t] : [t, c[1]]));
  const put = (label: string, axis: number) => { const next = { ...axes, [label]: axis }; setAxes(next); circ.set({ axes: { ...circ.state.axes, [circuit]: next } }); };
  const file = async (what: FileKind) => {
    setAsk(null); setError("");
    try {
      const blob = what === "pdf" || what === "md" ? await api.circuits.report(project, circuit, a, what === "pdf" ? "pdf" : "markdown", { goals: ends, band }, !fresh) : what === "csv" ? await api.circuits.csv(project, circuit, a, [], !fresh) : what === "svg" ? new Blob([svgText(picture.current!)], { type: "image/svg+xml" }) : await pngOf(picture.current!);
      const url = URL.createObjectURL(blob), link = document.createElement("a");
      link.href = url; link.download = `${project}-${circuit}${fresh ? "" : "-older-inputs"}.${what}`; link.click(); URL.revokeObjectURL(url);
    } catch (x) { setError(messages(x)); }
  };
  /** An older run is a file for the archive, not for today's report: the user says that this is meant. */
  const save = (what: FileKind) => { if (fresh) void file(what); else setAsk(() => () => void file(what)); };
  const again = async () => { setSame(null); setError(""); try { setSame(await circ.replay(circuit, a)); } catch (x) { setError(messages(x)); } };
  const note = !e.valid_result ? "run stopped before the end" : fresh ? "" : "older inputs", faults = [error, wrong, wrong2, wrong3].filter(Boolean);
  return <section className="run" aria-label={`Run of ${name}`}>
    <div className="bar"><span className={`badge${e.valid_result ? "" : " stale"}`}>{outcome(e)}</span>{!fresh && <span className="badge stale">Inputs changed since this run</span>}{w && <span className="note">{`${w.rows} recorded rows, ${e.engine} ${e.engine_version}`}</span>}
      <span className="running"><button className="primary" disabled={!w} title="One page: curves, readings and their working. Values under Goes to are used" onClick={() => save("pdf")}>Report (PDF)</button><button disabled={!w} title="Everything, as text" onClick={() => save("md")}>Report (Markdown)</button><button disabled={!w} onClick={() => save("csv")}>Values (CSV)</button><button disabled={!w} onClick={() => save("svg")}>Picture (SVG)</button><button disabled={!w} onClick={() => save("png")}>Picture (PNG)</button><button disabled={!w || !!state.running} title="Calculates the stored model of this run once more and compares every number" onClick={() => void again()}>Calculate again and compare</button></span></div>
    {ask && <p className="message" role="alert">This run belongs to older inputs. <button onClick={ask}>Export it all the same</button> <button onClick={() => setAsk(null)}>Cancel</button></p>}
    {faults.length > 0 && <p className="error" role="alert">Error: {faults.join("; ")}</p>}
    {same && (same.same ? <p className="message" role="status">Calculated again: every number is the same.</p> : <div className="message" role="alert">Calculated again: {same.differences.length} differences. <ul>{same.differences.slice(0, 8).map((d) => <li key={d.where}>{d.where}: {String(d.stored)} stored, {String(d.now)} now</li>)}</ul></div>)}
    {e.diagnostics.length > 0 && <ul className="notices">{e.diagnostics.map((d, k) => <li key={k} className={d.severity}>{describe(d)}</li>)}</ul>}
    {w && <>
      <Scope curves={curves} range={range} whole={whole} cursors={cursors} onRange={setRange} onCursor={move} picture={picture} onSize={setWidth} title={`Signals of ${name}`} note={note} />
      <div className="bar scope-tools"><button onClick={() => setRange(whole)}>Whole run</button><button aria-label="Zoom in in time" onClick={() => setRange(zoomed(range, whole, 0.5, cursors[0] ?? undefined))}>+</button><button aria-label="Zoom out in time" onClick={() => setRange(zoomed(range, whole, 2))}>-</button><button onClick={() => setRange(shifted(range, whole, -0.5 * (range[1] - range[0])))}>Earlier</button><button onClick={() => setRange(shifted(range, whole, 0.5 * (range[1] - range[0])))}>Later</button><span className="gap" />
        {([0, 1] as const).map((k) => <Cursor key={k} name={"AB"[k]!} value={cursors[k]} whole={whole} onChange={(t) => setCursors((c) => (k ? [c[0], t] : [t, c[1]]))} />)}{cursors[0] !== null && cursors[1] !== null && <span>B - A = {timeText(cursors[1] - cursors[0])}{cursors[1] !== cursors[0] && `, 1 / (B - A) = ${reading(1 / Math.abs(cursors[1] - cursors[0]))} Hz`}</span>}
        <span className="gap" /><label className="check"><input type="checkbox" checked={part} onChange={(x) => setPart(x.target.checked)} /> Read only the part on the screen</label><label>Band <select aria-label="Band for the settling time" value={band} onChange={(x) => setBand(Number(x.target.value))}><option value={0.02}>2 %</option><option value={0.05}>5 %</option></select></label></div>
      <Readings signals={signals} axisOf={axisOf} put={put} read={read?.signals ?? []} second={other ? read2?.signals ?? [] : null} cursors={cursors} ends={ends} onEnd={(label, v) => setEnds((old) => { const { [label]: _, ...others } = old; return v === null ? others : { ...others, [label]: v }; })} />
      {other && models && <Differences models={models} />}
    </>}</section>;
}
function Cursor({ name, value, whole, onChange }: { name: string; value: number | null; whole: Range; onChange: (t: number | null) => void }) {
  const shown = value === null ? "" : String(Number(value.toPrecision(8))), [typed, setTyped] = useState(shown), t = typed.trim() ? Number(typed) : null, bad = t !== null && !(t >= whole[0] && t <= whole[1]);
  useEffect(() => setTyped(shown), [shown]);
  const take = () => { if (!bad && typed !== shown) onChange(t); };
  return <label>Cursor {name} <input type="text" inputMode="decimal" className="time" aria-label={`Time of cursor ${name} in seconds`} aria-invalid={bad} title={bad ? `Between ${whole[0]} and ${whole[1]} s` : undefined} value={typed} onChange={(e) => setTyped(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); }} /> s</label>;
}
function EndValue({ label, value, onChange }: { label: string; value: number | null; onChange: (v: number | null) => void }) {
  const shown = value === null ? "" : String(value), [typed, setTyped] = useState(shown), v = typed.trim() ? Number(typed) : null, bad = v !== null && !Number.isFinite(v);
  const take = () => { if (!bad && v !== value) onChange(v); };
  return <input type="text" inputMode="decimal" className="time" placeholder="last value" aria-label={`Value that ${label} goes to`} aria-invalid={bad} value={typed} onChange={(e) => setTyped(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); }} />;
}
function Readings({ signals, axisOf, put, read, second, cursors, ends, onEnd }: { ends: Record<string, number>; onEnd: (label: string, v: number | null) => void; signals: { label: string; unit: string }[]; axisOf: (l: string) => number; put: (l: string, axis: number) => void; read: Reading[]; second: Reading[] | null; cursors: [number | null, number | null] }) {
  const has = cursors.map((t) => t !== null), side = (r: Reading | undefined, k: 0 | 1) => (has[k] ? r?.at[k && has[0] ? 1 : 0] : undefined);
  const cell = (r: Reading | undefined, k: 0 | 1) => { const v = side(r, k); return !v ? "" : v.before === null ? "none" : v.before === v.after ? reading(v.before) : `${reading(v.before)} to ${reading(v.after)}`; };
  const row = (r: Reading | undefined, unit: string, end: React.ReactNode) => {
    const a = side(r, 0)?.after, b = side(r, 1)?.after, s = r?.summary, p = r?.step, u = unit === "1" ? "" : ` ${unit.replaceAll("*", " ")}`;
    const none = r?.rows ? "no step" : "";
    return <>{(has[0] || has[1]) && <><td>{cell(r, 0)}</td><td>{cell(r, 1)}</td><td>{typeof a === "number" && typeof b === "number" ? reading(b - a) : ""}</td></>}
      {s ? <><td>{reading(s.minimum)}{u}</td><td>{reading(s.maximum)}{u}</td><td>{reading(s.mean)}{u}</td><td>{reading(s.effective)}{u}</td><td>{reading(s.final)}{u}</td></> : <td colSpan={5}>{r ? "No recorded row in this part" : ""}</td>}
      <td>{end}</td><td>{p ? (p.overshoot_percent === null ? "none" : `${reading(p.overshoot_percent)} %`) : none}</td><td>{p ? timeText(p.peak_time_s) : none}</td><td>{p ? timeText(p.rise_time_s) : none}</td><td>{p ? (p.settling_time_s === null ? "not settled" : timeText(p.settling_time_s)) : none}</td></>;
  };
  return <div className="readings"><table><caption>Readings from the recorded values</caption><thead><tr><th>Signal</th><th>Axis</th>{(has[0] || has[1]) && <><th>at A</th><th>at B</th><th>B - A</th></>}<th>Least</th><th>Greatest</th><th>Mean</th><th>Effective</th><th>Final</th><th title="The value that the signal goes to. Without one, the last value counts">Goes to</th><th title="Above the final value, in percent of the step">Overshoot</th><th>Peak after</th><th title="From 10 to 90 percent of the step">Rise time</th><th title="From then on within the band around the final value">Settling time</th></tr></thead>
    <tbody>{signals.map((s, k) => { const r = read.find((x) => x.label === s.label), axis = axisOf(s.label); return [
      <tr key={s.label}><th scope="row"><svg width="30" height="10" aria-hidden="true"><line x1="0" x2="28" y1="5" y2="5" strokeWidth="2" {...look(k)} /></svg> {s.label}</th><td><select aria-label={`Axis of ${s.label}`} value={axis} onChange={(e) => put(s.label, Number(e.target.value))}><option value={0}>hidden</option>{[1, 2, 3, 4].map((n) => <option key={n}>{n}</option>)}</select></td>{axis > 0 && row(r, s.unit, <EndValue label={s.label} value={ends[s.label] ?? null} onChange={(v) => onEnd(s.label, v)} />)}</tr>,
      second && axis > 0 && <tr key={`2${s.label}`} className="second"><th scope="row" colSpan={2}>second run, thin line</th>{row(second.find((x) => x.label === s.label), s.unit, "")}</tr>]; })}</tbody></table>
    <p className="note">Overshoot, rise and settling time count from the first value to the value that the signal goes to. If the run ends before the signal is at rest, enter that value under Goes to: the last one would be a little wrong, and with it the overshoot. A signal that ends where it began has no step to read.</p></div>;
}
function Differences({ models }: { models: [Model, Model] }) {
  const rows = modelDifferences(...models);
  return <details open className="differences"><summary>{rows.length ? `What differs between the two models: ${rows.length}` : "The two runs have the same model"}</summary>{rows.length > 0 && <table><thead><tr><th>Where</th><th>This run</th><th>Second run</th></tr></thead><tbody>{rows.slice(0, 100).map((r) => <tr key={r.where}><td>{r.where}</td><td>{r.first}</td><td>{r.second}</td></tr>)}</tbody></table>}</details>;
}
