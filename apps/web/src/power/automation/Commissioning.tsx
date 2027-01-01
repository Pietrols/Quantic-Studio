/** Signal list, field devices, overrides and the task monitor: what one needs when a controller is put into service. */
import { useMemo, useState } from "react";
import { bench } from "../store";
import { newStudy } from "./Dialogs";
import { Actions, Check, Parsed, Pick, Text, cell } from "./Fields";
import { baseOf, duration, freshId, keyOf, parseValue, putIn, typeText, valueText, without, firstValue, type Controller, type Device, type Override, type Resource, type Study } from "./model";
import { RowDialog, removeSafely } from "./RowDialog";
import { asStudy, boolTags, heldRows, holdable, relaysOf, signalList, taskStates } from "./signals";
import { plc, usePlc } from "./store";

export function SignalList({ controller, resource }: { controller: Controller; resource: Resource }) {
  const { doc } = usePlc(), [words, setWords] = useState(""), rows = useMemo(() => signalList(doc.model, controller, resource), [doc.model, controller, resource]), odd = rows.filter((r) => r.conflict).length;
  const list = rows.filter((r) => [r.tag.name, ...r.from, ...r.to, ...r.devices, r.remark].join(" ").toLowerCase().includes(words.trim().toLowerCase()));
  return <details><summary>Where each signal comes from and goes to{odd ? `: ${odd} with several sources` : ""}</summary><div className="bar"><label>Show signals with <input type="text" aria-label="Show list rows with" value={words} onChange={(e) => setWords(e.target.value)} /></label></div>
    <div className="scroll"><table aria-label={`Signal list of ${controller.name}`}><thead><tr><th>Tag</th><th>Type</th><th>Comes from</th><th>Goes to</th><th>Field device</th><th>Remark</th></tr></thead><tbody>{list.slice(0, 500).map((r) => <tr key={r.tag.id}><td>{r.tag.name}</td><td>{typeText(r.tag.type)}</td><td>{r.from.join("; ")}</td><td>{r.to.join("; ")}</td><td>{r.devices.join("; ")}</td><td className={r.conflict ? "stale" : ""}>{r.remark}</td></tr>)}</tbody></table></div>{list.length > 500 && <p className="note">The first 500 of {list.length}.</p>}</details>;
}
export function Devices() {
  const { doc } = usePlc(), m = doc.model, names = new Map(boolTags(m).map((t) => [t.tag.id, t.label]));
  return <section className="devices"><h3>Field devices</h3>{m.devices.length > 0 && <table aria-label="Field devices"><thead><tr><th>Name</th><th>Tags</th><th /></tr></thead><tbody>{m.devices.map((d) => <tr key={d.id} onDoubleClick={() => plc.open({ kind: "device", id: d.id })}><td>{d.label}</td><td>{d.tag_ids.map((t) => names.get(t) ?? "gone").join(", ")}</td>
    <Actions><button aria-label={`Edit ${d.label}`} onClick={() => plc.open({ kind: "device", id: d.id })}>Edit</button><button aria-label={`Delete ${d.label}`} onClick={() => void removeSafely({ ...doc, model: { ...m, devices: without(m.devices, d.id) } }, d.label)}>Delete</button></Actions></tr>)}</tbody></table>}
    <p><button onClick={() => plc.open({ kind: "device" })}>New field device</button></p></section>;
}
export function DeviceDialog({ row }: { row: Device | undefined }) {
  const m = plc.doc.model, tags = boolTags(m).filter((t) => baseOf(t.tag.type, m) === "BOOL" || row?.tag_ids.includes(t.tag.id));
  return <RowDialog title={row ? `Field device: ${row.label}` : "New field device"} isNew={!row} initial={row ?? { id: freshId(m, "device"), label: "", tag_ids: [] }} draft={(d) => ({ ...plc.doc, model: { ...plc.doc.model, devices: putIn(plc.doc.model.devices, d) } })}>{(d, set, error) => <>
    <Text live label="Name" value={d.label} error={error("label")} hint="For example the number on the drawing and what it is: S1, start button" onChange={(label) => set({ ...d, label: label! })} />
    <fieldset><legend>Tags</legend>{tags.map(({ tag, label }) => <Check key={tag.id} label={label} value={d.tag_ids.includes(tag.id)} onChange={(on) => set({ ...d, tag_ids: on ? [...d.tag_ids, tag.id] : d.tag_ids.filter((t) => t !== tag.id) })} />)}{!tags.length && <p className="note">This project has no BOOL tag yet.</p>}
      {error("tag_ids") && <p className="error">Error: {error("tag_ids")}</p>}<small>A device is a name for contacts and lamps in the field. It changes nothing in a calculation.</small></fieldset></>}</RowDialog>;
}

/** The overrides of a study in its dialog. */
export function Overrides({ s, set, error }: { s: Study; set: (s: Study) => void; error: (...fields: string[]) => string | undefined }) {
  const m = plc.doc.model, targets = holdable(m, s), rows = s.overrides ?? [], put = (next: Override[]) => { const { overrides: _o, ...rest } = s; set(next.length ? { ...rest, overrides: next } : rest); }, change = (k: number, row: Override) => put(rows.map((r, j) => (j === k ? row : r)));
  return <fieldset><legend>Overrides</legend>{rows.length > 0 && <table aria-label="Overrides"><thead><tr><th>From, ms</th><th>Until, ms</th><th>What</th><th>Held at</th><th /></tr></thead><tbody>{rows.map((r, k) => { const t = targets.find((x) => x.key === keyOf(r)), bool = t && baseOf(t.type, m) === "BOOL"; return <tr key={k}>
    <td><Parsed<number> live hidden label={`Start of override ${k + 1}`} value={r.from_ms} show={(v) => String(v)} parse={duration} error={error(`overrides.${k}.from_ms`)} onChange={(v) => change(k, { ...r, from_ms: v! })} /></td>
    <td><Parsed<number> live hidden optional label={`End of override ${k + 1}`} value={r.until_ms} show={(v) => (v === undefined ? "" : String(v))} parse={duration} error={error(`overrides.${k}.until_ms`)} hint={r.until_ms === undefined ? "to the end" : ""} onChange={(v) => { const { until_ms: _u, ...rest } = r; change(k, v === undefined ? rest : { ...rest, until_ms: v }); }} /></td>
    <td><Pick hidden label={`Target of override ${k + 1}`} value={keyOf(r)} error={t ? error(`overrides.${k}.target_id`) : "gone"} options={targets.map((x) => [x.key, x.label])} onChange={(v) => { const n = targets.find((x) => x.key === v); if (!n) return; const { port: _p, ...rest } = r; change(k, { ...rest, target_id: n.id, ...(n.port ? { port: n.port } : {}), value: t && typeText(t.type) === typeText(n.type) ? r.value : firstValue(n.type, m) }); }} /></td>
    <td>{!t ? valueText(r.value) : bool ? <Pick hidden label={`Value of override ${k + 1}`} value={String(r.value)} options={[["true", "TRUE"], ["false", "FALSE"]]} onChange={(v) => change(k, { ...r, value: v === "true" })} /> : <Parsed<unknown> key={keyOf(r)} live hidden label={`Value of override ${k + 1}`} value={r.value} show={valueText} parse={(x) => parseValue(x, t.type, m)} error={error(`overrides.${k}.value`)} onChange={(v) => change(k, { ...r, value: v })} />}</td>
    <td><button aria-label={`Delete override ${k + 1}`} onClick={() => put(rows.filter((_, j) => j !== k))}>Delete</button></td></tr>; })}</tbody></table>}
    <button disabled={!targets.length} onClick={() => { const t = targets[0]!; put([...rows, { target_id: t.id, ...(t.port ? { port: t.port } : {}), value: firstValue(t.type, m), from_ms: 0 }]); }}>Add override</button>
    <small>Holds a signal at a value, whatever the programs and the plant give. The result and the report say so. An event changes what comes from outside; an override hides it.</small></fieldset>;
}
/** What was held in a run. */
export function OverrideResults({ rows }: { rows: Record<string, any>[] }) {
  return <section aria-label="Overrides of the run"><h3>Held by hand</h3>
    <table aria-label="What was held"><thead><tr><th>Signal</th><th>Held at</th><th>Acted from</th><th>Until</th><th title="How often the programs, the plant or a channel gave it another value meanwhile">Something else wanted</th></tr></thead><tbody>{rows.map((r, k) => <tr key={k}><td>{r.label}</td><td>{cell(r.value)}</td><td className="number">{r.acted_from_ms === null ? "never" : `${r.acted_from_ms} ms`}</td><td className="number">{r.acted_from_ms === null ? "" : r.acted_until_ms === null ? "the end" : `${r.acted_until_ms} ms`}</td><td>{r.differed ? `${r.differed} times, first at ${r.first_differed_ms} ms` : "never"}</td></tr>)}</tbody></table></section>;
}
/** What a session has held so far. It can become a study. */
export function OverrideLog() {
  const { state: { debug: s }, doc } = usePlc();
  if (!s || !s.held.length) return null;
  const rows = heldRows(s.held), T = s.now.period_ms, study = s.doc.studies.find((x) => x.id === s.study);
  const keep = () => {
    const { overrides, left } = asStudy(study!, s.held, T, relaysOf(s.doc.model)), { id } = newStudy(plc.doc);
    plc.edit({ studies: [...plc.doc.studies, { ...study!, id, name: `${study!.name}, with overrides`.slice(0, 200), overrides }] });
    bench.say("info", `The overrides of the session are kept in a new study.${left.length ? ` Not ${left.join(", ")}: a relay gets an event instead` : ""}`);
    plc.set({ tab: "studies" }); plc.open({ kind: "study", id });
  };
  return <details open><summary>Overrides so far ({rows.length})</summary><table aria-label="Overrides so far"><thead><tr><th>Name</th><th>Held at</th><th>From scan</th><th>Until scan</th></tr></thead><tbody>{rows.slice(-50).map((r, k) => <tr key={k}><td>{r.name}</td><td className="code">{cell(r.value)}</td><td className="number">{r.from}</td><td className="number">{r.until ?? "now"}</td></tr>)}</tbody></table>{rows.length > 50 && <p className="note">The last 50 of {rows.length}.</p>}
    <button disabled={study?.kind !== "controller" || !doc.studies.some((x) => x.id === s.study)} title={study?.kind === "controller" ? "Makes a copy of this study that holds the same signals at the same times" : "Only a study of a task can hold signals. Open this study, let it run the task, and walk through it again"} onClick={keep}>Keep as a study</button></details>;
}

/** What each task did at a moment of the run, and what can be added to the study there. */
export function TaskMonitor({ r, time, setTime, study }: { r: Record<string, any>; time: number; setTime: (t: number) => void; study: Study | undefined }) {
  const rows = useMemo(() => taskStates(r, time), [r, time]), ms = (v: number | null) => (v === null ? "-" : `${v} ms`);
  return <><h3>Tasks at a moment</h3><div className="bar"><Parsed<number> live label="Moment" unit="ms" value={time} show={(v) => String(v)} parse={(t) => { const v = Number(t.trim().replace(",", ".")); return t.trim() && Number.isFinite(v) && v >= 0 && v <= r.reached_ms ? v : new Error(`0 to ${r.reached_ms}`); }} onChange={(v) => setTime(v!)} /><AddHere study={study} time={time} /></div>
    <div className="scroll"><table aria-label="Tasks at the moment"><thead><tr><th>Task</th><th>State</th><th>Since</th><th>Waiting releases</th><th>Last run ended</th><th>Next release</th></tr></thead><tbody>{rows.map((t) => <tr key={t.name}><td>{t.name}</td><td>{t.state}</td><td className="number">{ms(t.since)}</td><td className="number">{t.queued}</td><td className="number">{ms(t.last)}</td><td className="number">{ms(t.next)}</td></tr>)}</tbody></table></div>
    <p className="note">The CPU was busy for {r.load_percent} % of the time. Of two things at one moment the later one counts.</p></>;
}
/** A copy of the study with one more thing at a moment. */
export function AddHere({ study, time }: { study: Study | undefined; time: number }) {
  const m = plc.doc.model;
  const at = Math.round(time), targets = study ? holdable(m, study) : [];
  if (!study || study.kind === "scan") return null;
  const add = (change: Partial<Study>, what: string) => { const { id } = newStudy(plc.doc); plc.edit({ studies: [...plc.doc.studies, { ...study, ...change, id, name: `${study.name}, ${what} at ${at} ms`.slice(0, 200) }] }); plc.open({ kind: "study", id }); };
  return <>{study.kind === "resource" && <button disabled={at < 1} onClick={() => add({ restarts: [...(study.restarts ?? []), { time_ms: at, mode: "warm" as const, off_ms: 0 }].sort((a, b) => a.time_ms - b.time_ms) }, "restart")}>Restart here, in a new study</button>}
    <button disabled={!targets.length} onClick={() => { const t = targets[0]!; add({ overrides: [...(study.overrides ?? []), { target_id: t.id, ...(t.port ? { port: t.port } : {}), value: firstValue(t.type, m), from_ms: at }] }, "override"); }}>Hold a signal from here, in a new study</button></>;
}
