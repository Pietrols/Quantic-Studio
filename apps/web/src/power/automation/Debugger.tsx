/** Walking through a study: the commands, where the program stands, its values, the watch window and the overrides. */
import { useId, useMemo, useState } from "react";
import { holds, walker, type Answer, type Hold, type TagRow } from "./debugger";
import { OverrideLog } from "./Commissioning";
import { cell, Parsed, Pick } from "./Fields";
import { parseValue, places, runsOf, valueText, type TypeRef, type Unit } from "./model";
import { steps } from "./Result";
import { plc, usePlc } from "./store";

/** A place in a program: a line of text, or an element of a rung. */
export const spotText = (unit: Unit | undefined, span: readonly number[]) => (unit?.body.language === "ld" ? `rung ${span[0]}, element ${span[1]}` : `line ${span[0]}`);
/** Where the session stands, in one sentence. */
export function whereText(a: Answer, units: Unit[] = []): string {
  const time = `${a.time_ms} ms`, who = a.program?.instance_name, spot = a.place ? spotText(units.find((u) => u.id === a.place!.unit_id), a.place.span) : "";
  if (a.status === "finished") return `Finished: ${a.scans} of ${a.scans} scans, ${time}`;
  if (a.status === "fault") return `Stopped by a fault in scan ${a.scan} at ${time}, ${who}, ${a.place?.unit_name} ${spot}: ${a.fault?.message.replace(/^(line|rung) \d+, (column|element) \d+: /, "")}. Nothing of this scan counts outside`;
  if (a.status === "statement") return `${a.reason === "breakpoint" ? "Breakpoint" : "Paused"} before ${spot} of ${a.place!.unit_name}, in ${who}, scan ${a.scan} at ${time}`;
  return a.scan === 0 ? "Before the first scan. Nothing has run yet" : `Between two scans: ${a.scan} of ${a.scans} done, ${time}`;
}
export function DebugBar({ unit }: { unit: Unit | undefined }) {
  const { state: { debug: s, overriding }, doc } = usePlc(), [picked, setPicked] = useState(""), study = walker.studies.find((x) => x.id === picked) ?? walker.studyFor(unit), old = walker.old;
  if (!s) return <div className="bar debug-bar"><b>Debug</b>{walker.studies.length ? <><Pick hidden label="Study to walk through" value={study?.id ?? ""} options={walker.studies.map((x) => [x.id, x.name])} onChange={setPicked} /><button disabled={!study} onClick={() => void walker.start(study!.id)}>Start</button><span className="note">Runs the study step by step. Click the number of a line or rung to stop there.</span></>
    : <span className="note">A session walks through a study. <button className="link" onClick={() => { plc.set({ tab: "studies" }); plc.open({ kind: "study" }); }}>Make a study first</button></span>}</div>;
  const can = walker.canMove, go = (command: Parameters<typeof walker.go>[0]) => () => void walker.go(command), busy = s.busy === "continue";
  return <><div className="bar debug-bar" role="toolbar" aria-label="Debug"><b>{doc.studies.find((x) => x.id === s.study)?.name ?? "Deleted study"}</b>
      {busy ? <button className="primary" disabled={s.pausing} onClick={() => walker.pause()}>Pause</button> : <button className="primary" disabled={!can} title="To the next breakpoint or the end of the study" onClick={go("continue")}>Continue</button>}
      <button disabled={!can} title="One statement, also inside functions and blocks (F8)" onClick={go("into")}>Step into</button><button disabled={!can} title="One statement; a call counts as one (F10)" onClick={go("over")}>Step over</button><button disabled={!can} title="Back to the statement after the call (Shift+F10)" onClick={go("out")}>Step out</button><button disabled={!can} title="To the end of this scan" onClick={go("scan")}>Next scan</button>
      <button disabled={!!s.busy || !s.back.length || old} title="To the position before the last command" onClick={() => walker.back()}>Back</button><button disabled={!!s.busy || !doc.studies.some((x) => x.id === s.study)} onClick={() => void walker.start(s.study)}>Start again</button><button onClick={() => walker.stop()}>End session</button><button aria-pressed={overriding} title="Only when this is on, signals can be held at a value. Switching it off releases all" onClick={() => walker.allow(!overriding)}>Allow overrides</button>
      <span className="running" role="status">{s.busy ? `Running, scan ${s.now.scan} of ${s.now.scans}` : ""}</span></div>
    {old && <p className="message" role="alert">The program or the study changed after this session began. The values below belong to the old one. Start again to go on.</p>}
    <Holds />
    {s.error && <p className="error" role="alert">{s.error}</p>}
    <p className={`where ${s.now.status}`} role="status" aria-label="Position">{whereText(s.now, s.doc.model.program_units)}</p></>;
}

/** One override in words. At the end and after a fault no scan follows, so nothing can wait for one. */
export function holdText(h: Hold, last: boolean): string {
  const held = `${h.name} = ${cell(h.held)}`, wanted = `${h.name} = ${cell(h.wanted)}`;
  if (h.state === "acts") return `${wanted} acts`;
  if (h.state === "waits") return `${wanted} ${last ? "would act after a new start" : "acts from the next scan"}`;
  if (h.state === "changes") return `${held} still acts, ${last ? "a new start has" : "from the next scan"} ${cell(h.wanted)}`;
  return `${held} is released but still acts ${last ? "at this position" : "until the next scan"}`;
}
function Holds() {
  const { state: { debug: s, forces } } = usePlc(), rows = s ? holds(s.now, forces) : [], last = !!s && (!s.now.state || s.now.status === "finished");
  if (!rows.length) return null;
  return <p className="message forced" role="status" aria-label="Overrides"><b>{rows.length} override{rows.length === 1 ? "" : "s"}, only in this session:</b> {rows.map((h) => holdText(h, last)).join("; ")}. {forces.length > 0 && <button className="link" onClick={() => walker.release()}>Release all</button>}</p>;
}

/** The type of a target as the project declares it, so that a value can be typed in its form. */
function typeOfTarget(row: TagRow): TypeRef {
  const s = walker.session!, m = s.doc.model;
  if (row.port !== undefined) return places(m).flatMap((p) => p.resource.program_instances).filter((i) => i.id === row.target_id).flatMap((i) => m.program_units.find((u) => u.id === i.unit_id)?.variables ?? []).find((v) => v.id === row.port)?.type ?? "BOOL";
  return places(m).flatMap((p) => p.resource.tags).find((t) => t.id === row.target_id)?.type ?? "BOOL";
}
function Tags({ rows, old }: { rows: TagRow[]; old: boolean }) {
  const { state: { debug, forces, overriding } } = usePlc(), states = new Map(holds(debug!.now, forces).map((h) => [h.name, h.state]));
  const [words, setWords] = useState(""), m = walker.session!.doc.model, list = rows.filter((r) => r.name.toLowerCase().includes(words.trim().toLowerCase()));
  return <details open><summary>Tags outside ({rows.length})</summary>{rows.length > 12 && <input type="text" aria-label="Show tags with" placeholder="Show tags with" value={words} onChange={(e) => setWords(e.target.value)} />}
    <table aria-label="Tags of the session"><thead><tr><th>Name</th><th>Value</th><th>Override</th></tr></thead><tbody>{list.slice(0, 200).map((r) => { const f = walker.forceOf(r), state = states.get(r.name);
      return <tr key={`${r.target_id}.${r.port ?? ""}.${r.name}`} className={r.forced ? "forced" : ""}><td>{r.name}<small>{r.role === "process" ? "motor starter" : r.role}</small></td><td className="code">{cell(r.value)}{r.forced && <small>held at {cell(r.held)}</small>}</td>
        <td>{r.by ? "by the study" : r.role === "process" || r.role === "channel" || !overriding ? "" : !f ? <button disabled={old} aria-label={`Hold ${r.name}`} title="Holds this value from the next scan until you release it" onClick={() => walker.force(r, r.value)}>Hold</button>
          : <span className="hold">{r.type === "BOOL" ? <Pick hidden label={`Held value of ${r.name}`} value={String(f.value)} options={[["true", "TRUE"], ["false", "FALSE"]]} onChange={(v) => walker.force(r, v === "true")} /> : <Parsed<unknown> hidden label={`Held value of ${r.name}`} value={f.value} show={valueText} parse={(t) => parseValue(t, typeOfTarget(r), m)} onChange={(v) => { if (v !== undefined) walker.force(r, v); }} />}
            <button aria-label={`Release ${r.name}`} onClick={() => walker.release(r)}>Release</button>{state !== "acts" && <small>from the next scan</small>}</span>}{state === "ends" && <small>released, acts until the next scan</small>}</td></tr>; })}</tbody></table>
    {list.length > 200 && <p className="note">The first 200 of {list.length}.</p>}</details>;
}
function Watch() {
  const { state: { debug: s, watched } } = usePlc(), [text, setText] = useState(""), id = useId(), names = useMemo(() => walker.names(), [s!.doc]), add = () => { walker.watch(text); setText(""); };
  return <details open><summary>Watch ({watched.length})</summary>{watched.length > 0 && <table aria-label="Watch"><thead><tr><th>Name</th><th>Value</th><th /></tr></thead><tbody>{watched.map((name) => { const w = s!.now.watch.find((x) => x.name === name); return <tr key={name}><td>{name}{w?.type && <small>{w.type}</small>}</td><td className="code">{!w ? (s!.now.state ? "with the next step" : "not known at a fault, go back one step") : w.error ? <span className="error">{w.error}</span> : cell(w.value)}</td><td><button aria-label={`Stop watching ${name}`} onClick={() => walker.unwatch(name)}>Remove</button></td></tr>; })}</tbody></table>}
    <div className="bar"><input type="text" aria-label="Name to watch" list={id} spellCheck={false} placeholder="Tag, or Program.Variable" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") add(); }} /><datalist id={id}>{names.map((n) => <option key={n} value={n} />)}</datalist><button disabled={!text.trim()} onClick={add}>Watch</button></div></details>;
}
export function DebugPanel() {
  const { state: { debug: s } } = usePlc();
  if (!s) return null;
  const now = s.now, frame = now.frames[s.frame] ?? now.frames[0], program = frame?.path.split(".")[0], open = now.status === "statement" || now.status === "fault", old = walker.old;
  return <aside className={`debug-panel${old ? " old" : ""}`} aria-label="Debug session">
    {now.frames.length > 0 && <details open><summary>{open ? "Open calls" : "Programs"} ({now.frames.length})</summary><ol className="calls">{now.frames.map((f, k) => <li key={f.path}><button className={k === s.frame ? "current" : ""} aria-current={k === s.frame} onClick={() => walker.look(k)}>{f.path}<small>{f.unit_name}{f.span ? `, ${spotText(s.doc.model.program_units.find((u) => u.id === f.unit_id), f.span)}` : ""}</small></button></li>)}</ol></details>}
    {frame && <details open><summary>Variables of {frame.path}</summary><table aria-label={`Variables of ${frame.path}`}><thead><tr><th>Name</th><th>Value</th><th /></tr></thead><tbody>{frame.variables.map((v) => { const full = `${program}.${v.name}`; return <tr key={v.name}><td>{v.name}<small>{v.type}</small></td><td className="code">{cell(v.value)}</td><td>{frame.path === program && v.section !== "in_out" && <button disabled={old} aria-label={`Watch ${full}`} onClick={() => walker.watch(full)}>Watch</button>}</td></tr>; })}</tbody></table></details>}
    <Watch /><Tags rows={now.tags} old={old} /><OverrideLog /></aside>;
}

const W = 900, L = 200, R = 120;
/** The watched single values over the time that the session has walked. */
export function Trail() {
  const { state: { debug: s, watched } } = usePlc();
  if (!s) return null;
  const now = s.now, rows = watched.map((name) => ({ name, type: now.watch.find((w) => w.name === name)?.type ?? "", points: s.trails[name] ?? [] })).filter((r) => r.points.length);
  if (!rows.length) return null;
  const from = Math.min(...rows.map((r) => r.points[0]![0])), to = Math.max(from + now.period_ms, now.time_ms), inner = W - L - R, tall = (r: { type: string }) => (r.type === "BOOL" ? 24 : 40), tops = rows.reduce<number[]>((a, r) => [...a, a.at(-1)! + tall(r)], [0]), H = tops.at(-1)! + 20;
  return <figure className="chart timing trail"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Watched values from ${from} to ${to} ms`}>{rows.map((r, k) => {
    const h = tall(r) - 10, numbers = r.points.map((p) => Number(p[1])).filter(Number.isFinite), low = numbers.reduce((a, b) => Math.min(a, b), Infinity), high = numbers.reduce((a, b) => Math.max(a, b), -Infinity);
    const y = (v: unknown) => (r.type === "BOOL" ? (v === true ? 0 : h) : high > low && Number.isFinite(Number(v)) ? Math.round((1 - (Number(v) - low) / (high - low)) * h * 10) / 10 : h / 2), x = ((Math.max(from, r.points[0]![0]) - from) / (to - from)) * inner;
    return <g key={r.name} transform={`translate(0 ${tops[k]! + 5})`}><title>{r.name}</title><line className="rule" x1={0} x2={W} y1={tall(r) - 5} y2={tall(r) - 5} /><text x={0} y={h / 2 + 2}>{r.name.length > 28 ? `${r.name.slice(0, 27)}..` : r.name}</text>
      <path className="trace output" transform={`translate(${L + x} 0)`} d={steps(r.points, Math.max(from, r.points[0]![0]), to, inner - x, y)} /><text className="now" x={W - R + 8} y={h / 2 + 2}>{valueText(r.points.at(-1)![1]).slice(0, 14)}</text></g>; })}
    <text className="scale" x={L} y={H - 4}>{from}</text><text className="scale" x={W - R} y={H - 4} textAnchor="end">{to} ms</text></svg></figure>;
}
