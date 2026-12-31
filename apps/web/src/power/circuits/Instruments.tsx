/** What the instruments of the circuit show: one card for each, with the study that they were read from. */
import { useEffect, useRef, useState } from "react";
import type { Meter } from "../api";
import { describe } from "../store";
import { decades, readAt, roundSpan } from "./bode";
import { codeValue, engineering, words } from "./model";
import { circ, outcome, STUDY, useCircuits, when, type Listed, type Study } from "./store";

const STATE: Record<Meter["state"], string> = { repeats: "over whole periods at the end of the run", steady: "over the last tenth of the run, where it stands still", moving: "not at rest yet", rest: "at rest", frequency: "with small signals around the point of rest" };
const text = (r: Listed) => `${when(r.envelope.run_id)}, ${STUDY[r.envelope.command_id as Study]}, ${outcome(r.envelope)}${circ.fresh(circ.id, r.envelope.run_id) ? "" : ", older inputs"}`;

export function Instruments() {
  const { state } = useCircuits(), id = circ.id, runs = (state.runs[id] ?? []).filter((r) => r.envelope.lifecycle === "completed"), shown = state.meters?.circuit === id ? state.meters.run : null, all = circ.circuit!.model.systems.flatMap((s) => s.elements.map((e) => e.type));
  const some = all.some((t) => circ.isMeter(t)), plotter = all.includes("bode_plotter"), busy = !!state.running, found = shown?.result?.values?.instruments as Meter[] | undefined, fresh = shown && circ.fresh(id, shown.envelope.run_id);
  const start = (study: Study) => () => void circ.run(study, true);
  return <div className="instruments">
    <div className="bar"><button className="primary" disabled={busy || !some} title="Direct voltages and currents, with capacitors charged and coils at rest" onClick={start("operating_point")}>Measure at rest</button><button disabled={busy || !some} title="A run over time, read at its end" onClick={start("transient")}>Measure over a run</button><button disabled={busy || !plotter} title={plotter ? "Size and phase over the frequency" : "This needs a Bode plotter in the circuit"} onClick={start("ac")}>Measure over the frequency</button>
      {runs.length > 0 && <label>Readings of <select aria-label="Readings of" value={shown?.envelope.run_id ?? ""} onChange={(e) => void circ.readMeters(e.target.value)}>{!shown && <option value="">Choose</option>}{runs.map((r) => <option key={r.envelope.run_id} value={r.envelope.run_id}>{text(r)}</option>)}</select></label>}</div>
    {!some && <p className="empty">This circuit has no instrument. The library has a voltmeter, an ammeter, an oscilloscope, a power meter and a Bode plotter under Instruments.</p>}
    {shown && !fresh && <p className="message">These readings belong to older inputs: the circuit changed since. Measure again.</p>}
    {shown && shown.envelope.diagnostics.length > 0 && <ul className="notices">{shown.envelope.diagnostics.map((d, k) => <li key={k} className={d.severity}>{describe(d)}</li>)}</ul>}
    {some && !shown && !runs.length && <p className="empty">Nothing was measured yet.</p>}
    {shown && shown.result && !found?.length && shown.envelope.valid_result && <p className="empty">This run has no readings of instruments.</p>}
    {!!found?.length && <div className="cards">{found.map((m) => <Card key={m.element} meter={m} old={!fresh} />)}</div>}
  </div>;
}
const place = (m: Meter) => m.element.split("/").slice(1).join("/");
function Card({ meter: m, old }: { meter: Meter; old: boolean }) {
  const groups = [...new Set(m.rows.map((r) => r.of))], name = place(m);
  return <section className={`card${old ? " old" : ""}${m.curve ? " wide" : ""}`} aria-label={`${m.title} ${name}`}>
    <h2>{name} <span className="note">{m.title}</span></h2>
    <p className="face">{old && <span className="badge stale">Older inputs</span>}{m.face.map((t) => <span key={t}>{t}</span>)}</p>
    <table><tbody>{groups.flatMap((g) => [g && <tr key={g} className="of"><th colSpan={2} scope="rowgroup">{words(g)}</th></tr>, ...m.rows.filter((r) => r.of === g).map((r) => <tr key={`${g}${r.name}`}><th scope="row">{r.name}</th><td>{r.text}</td></tr>)])}</tbody></table>
    <p className="note">Read {STATE[m.state]}.</p>{m.note && <p className="message">{m.note}</p>}
    {m.type === "oscilloscope" && m.state !== "rest" && <button onClick={() => circ.set({ page: "results" })}>Show the curves</button>}
    {m.curve && <Bode meter={m} />}</section>;
}

const L = 60, R = 16, T = 20, GAP = 30, B = 36;
/** Size above, phase below, over one axis of the frequency in decades. */
export function Bode({ meter }: { meter: Meter }) {
  const c = meter.curve!, f = c.frequency_hz, low = f[0]!, high = f[f.length - 1]!, holder = useRef<HTMLDivElement>(null), [W, setW] = useState(720), [at, setAt] = useState<number | null>(null), [typed, setTyped] = useState(""), H = 400, tall = (H - T - GAP - B) / 2, name = place(meter);
  useEffect(() => { const node = holder.current!, measure = () => setW(node.clientWidth || 720); measure(); if (typeof ResizeObserver === "undefined") return; const watch = new ResizeObserver(measure); watch.observe(node); return () => watch.disconnect(); }, []);
  const x = (hz: number) => L + (Math.log(hz / low) / Math.log(high / low)) * (W - L - R), back = (p: number) => low * (high / low) ** Math.min(1, Math.max(0, (p - L) / (W - L - R)));
  const go = (hz: number | null) => { const v = hz === null ? null : Math.min(high, Math.max(low, hz)); setAt(v); setTyped(v === null ? "" : engineering(v, "hertz")); };
  const read = at === null ? null : readAt(c, at), wish = typed.trim() ? codeValue(typed.trim(), "hertz") ?? Number(typed) : null, bad = wish !== null && !(wish >= low * (1 - 1e-4) && wish <= high * (1 + 1e-4));
  const parts = [{ key: "size", title: "size in dB", values: c.decibel, span: roundSpan(c.decibel, [1, 2, 5, 10, 20, 40, 100]), top: T, value: read?.decibel }, { key: "phase", title: "phase in degrees", values: c.phase_deg, span: roundSpan(c.phase_deg, [5, 15, 45, 90, 180, 360]), top: T + tall + GAP, value: read?.phase }];
  const key = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey) return;
    const way = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (way) go((at ?? Math.sqrt(low * high)) * (high / low) ** (way / (e.shiftKey ? 20 : 200)));
    else if (e.key.toLowerCase() === "c" && meter.corners?.length) { const list = meter.corners.map((k) => k.frequency_hz); go(list[(list.findIndex((v) => v === at) + 1) % list.length]!); }
    else if (e.key === "Escape") go(null);
    else return;
    e.preventDefault();
  };
  const take = () => { if (!bad) go(wish); };
  return <div className="bode" ref={holder}>
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="application" tabIndex={0} aria-label={`Bode diagram of ${name} from ${engineering(low, "hertz")} to ${engineering(high, "hertz")}. ${read ? `At ${engineering(at!, "hertz")}: ${read.decibel.toFixed(2)} dB, ${read.phase.toFixed(1)} degrees` : "No cursor"}. Arrow keys move the cursor, C goes to a corner frequency`} fontSize="11"
      onPointerDown={(e) => { const b = e.currentTarget.getBoundingClientRect(); go(back(((e.clientX - b.left) / (b.width || W)) * W)); }} onKeyDown={key}>
      <rect width={W} height={H} fill="var(--canvas)" />
      {parts.map(({ key: k, title, values, span, top, value }) => {
        const y = (v: number) => top + ((span.high - v) / (span.high - span.low)) * tall, marks = Array.from({ length: Math.round((span.high - span.low) / span.step) + 1 }, (_, n) => span.low + n * span.step);
        return <g key={k} data-part={k}>{decades(low, high, W - L - R).map((d) => <line key={d.value} x1={x(d.value)} x2={x(d.value)} y1={top} y2={top + tall} stroke={d.main ? "var(--line)" : "var(--tab)"} />)}{marks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--tab)" /><text x={L - 6} y={y(v) + 4} textAnchor="end" fill="var(--muted)">{v}</text></g>)}
          {k === "size" && meter.corners?.map((m) => <g key={m.side} data-corner={m.side}><line x1={x(m.frequency_hz)} x2={x(m.frequency_hz)} y1={T} y2={H - B} stroke="var(--ink)" strokeDasharray="2 4" /><circle cx={x(m.frequency_hz)} cy={y(readAt(c, m.frequency_hz)!.decibel)} r="4" fill="var(--canvas)" stroke="var(--ink)" strokeWidth="1.6" /><text x={x(m.frequency_hz) + (x(m.frequency_hz) > W - 130 ? -7 : 7)} y={T + tall - 7} textAnchor={x(m.frequency_hz) > W - 130 ? "end" : "start"} fill="var(--text)">{engineering(m.frequency_hz, "hertz")}, -3 dB</text></g>)}
          <path d={values.map((v, n) => `${n ? "L" : "M"}${x(f[n]!).toFixed(1)} ${y(v).toFixed(1)}`).join("")} fill="none" stroke={k === "size" ? "var(--series-1)" : "var(--series-2)"} strokeWidth="2" />
          <rect x={L} y={top} width={W - L - R} height={tall} fill="none" stroke="var(--strong-line)" /><text x={L} y={top - 6} fill="var(--text)">{title}</text>{at !== null && value !== undefined && <circle cx={x(at)} cy={y(value)} r="3.5" fill="var(--ink)" />}</g>;
      })}
      {decades(low, high, W - L - R).map((d) => <text key={d.value} x={x(d.value)} y={H - B + 15} textAnchor="middle" fill="var(--muted)">{engineering(d.value, "hertz")}</text>)}
      <text x={(L + W - R) / 2} y={H - 5} textAnchor="middle" fill="var(--text)">frequency</text>
      {at !== null && <line x1={x(at)} x2={x(at)} y1={T} y2={H - B} stroke="var(--ink)" strokeWidth="1.2" />}
    </svg>
    <p className="bar"><label>Frequency <input type="text" spellCheck={false} className="time" aria-label={`Frequency of the cursor of ${name}`} aria-invalid={bad} title={bad ? `Between ${engineering(low, "hertz")} and ${engineering(high, "hertz")}` : "For example 1k5"} placeholder="1k" value={typed} onChange={(e) => setTyped(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); }} /></label> <output aria-live="polite">{read ? `${read.decibel.toFixed(2)} dB (factor ${engineering(10 ** (read.decibel / 20))}), phase ${read.phase.toFixed(1)} deg` : "Click the diagram or enter a frequency"}</output></p></div>;
}
