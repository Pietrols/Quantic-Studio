/** The dialogs of the PLC part, one for each kind of element. */
import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { Modal } from "../dialogs/Modal";
import { bench } from "../store";
import { ChannelDialog, ModuleDialog } from "./Channels";
import { DeviceDialog, Overrides } from "./Commissioning";
import { Check, Parsed, Pick, Text, Whole, having } from "./Fields";
import { newRung, numbering, versioned } from "./ladder";
import { SECTIONS, addBlock, duration, followLinks, freshId, freshName, inResource, keptRows, keyOf, merge, newController, parseName, parseType, parseValue, places, putIn, runAs, runsOf, targetsOf, taskOf, typeText, valueText, type AutomationDoc, type Controller, type Cost, type Restart, type DataType, type Instance, type Library, type Model, type Process, type Profile, type Study, type StudyEvent, type Tag, type Task, type TypeRef, type Unit, type Variable } from "./model";
import { RowDialog, useOpen } from "./RowDialog";
import { plc, usePlc } from "./store";

export const profileOf = (profiles: Profile[], model: Model, unitId?: string): Profile | undefined => {
  const user = places(model).find((p) => !unitId || p.resource.program_instances.some((i) => i.unit_id === unitId))?.controller.profile ?? { profile_id: "quantic-st-1.0" };
  return profiles.find((p) => p.profile_id === user.profile_id) ?? profiles[0];
};
export const typeNames = (model: Model, profile: Profile | undefined, blocks = true) => [...(profile?.types ?? ["BOOL", "INT", "REAL", "TIME"]), ...model.data_types.map((t) => t.name), ...(blocks ? [...(profile?.library.blocks ?? []), ...model.program_units.filter((u) => u.kind === "function_block").map((u) => u.name)] : [])];
const withModel = (model: Partial<Model>): AutomationDoc => ({ ...plc.doc, model: { ...plc.doc.model, ...model } });
const words = (text: string | undefined) => text?.trim() || undefined;

export function PlcDialogs() {
  const { state, doc } = usePlc(), d = state.dialog, m = doc.model;
  if (!d) return null;
  const key = `${d.kind}:${d.id ?? "new"}`, place = places(m).find((p) => p.resource.id === d.parent);
  switch (d.kind) {
    case "controller": return <ControllerDialog key={key} row={m.controllers.find((c) => c.id === d.id)} />;
    case "task": return place ? <TaskDialog key={key} parent={place.resource.id} tags={place.resource.tags} row={place.resource.tasks.find((t) => t.id === d.id)} /> : null;
    case "tag": return place ? <TagDialog key={key} parent={place.resource.id} row={place.resource.tags.find((t) => t.id === d.id)} /> : null;
    case "instance": return place ? <InstanceDialog key={key} parent={place.resource.id} wanted={d.unit} row={place.resource.program_instances.find((i) => i.id === d.id)} /> : null;
    case "module": return m.controllers.some((c) => c.id === d.parent) ? <ModuleDialog key={key} parent={d.parent!} row={m.controllers.flatMap((c) => c.io_modules).find((x) => x.id === d.id)} /> : null;
    case "channel": return m.controllers.some((c) => c.io_modules.some((x) => x.id === d.parent)) ? <ChannelDialog key={key} parent={d.parent!} row={m.controllers.flatMap((c) => c.io_modules).flatMap((x) => x.channels).find((x) => x.id === d.id)} /> : null;
    case "device": return <DeviceDialog key={key} row={m.devices.find((x) => x.id === d.id)} />;
    case "process": return <ProcessDialog key={key} row={m.processes.find((p) => p.id === d.id)} />;
    case "unit": return <UnitDialog key={key} row={m.program_units.find((u) => u.id === d.id)} />;
    case "variable": return <VariableDialog key={key} unit={m.program_units.find((u) => u.id === d.parent)} id={d.id} />;
    case "type": return <TypeDialog key={key} row={m.data_types.find((t) => t.id === d.id)} />;
    case "study": return <StudyDialog key={key} row={doc.studies.find((s) => s.id === d.id)} />;
    case "model": return <RowDialog key={key} title="The whole PLC model" isNew={false} initial={{ id: "model", ...doc }} draft={({ id: _, ...row }) => row as AutomationDoc} />;
    case "import": return <ImportDialog key={key} />;
    case "library": return <LibraryDialog key={key} />;
  }
}
const heading = (row: { id: string; name?: string } | undefined, what: string, name?: string) => (row ? `${what}: ${name ?? row.name ?? row.id}` : `New ${what.toLowerCase()}`);

function ControllerDialog({ row }: { row: Controller | undefined }) {
  const { state, doc } = usePlc(), m = doc.model;
  return <RowDialog title={heading(row, "Controller")} isNew={!row} initial={row ?? newController(m)} draft={(c) => withModel({ controllers: putIn(m.controllers, c) })}>{(c, set, error) => <>
    <Text live label="Name" value={c.name} error={error("name")} onChange={(name) => set({ ...c, name: name! })} />
    <Pick label="Language" value={c.profile.profile_id} error={error("profile", "profile.profile_id", "profile.version")} options={state.profiles.map((p) => [p.profile_id, p.profile_id === "quantic-st-0.1" ? "Structured Text, first set (0.1)" : p.profile_id === "quantic-st-1.0" ? "Structured Text 1.0" : p.profile_id])} hint="Use 1.0 for new programs. 0.1 keeps programs of the first PLC workspace as they were" onChange={(id) => { const p = state.profiles.find((x) => x.profile_id === id); if (p) set({ ...c, profile: { profile_id: id, version: p.version } }); }} />
    {c.resources.map((r, k) => <Text live key={r.id} label={c.resources.length > 1 ? `Processor ${k + 1}` : "Processor"} value={r.name} onChange={(name) => set({ ...c, resources: c.resources.map((x) => (x.id === r.id ? { ...x, name: name! } : x)) })} />)}
    <p className="note">Tags, tasks, programs and cards of the controller are on the page behind this dialog.</p></>}</RowDialog>;
}
function TaskDialog({ row, parent, tags }: { row: Task | undefined; parent: string; tags: Tag[] }) {
  const m = plc.doc.model;
  return <RowDialog title={heading(row, "Task")} isNew={!row} initial={row ?? ({ id: freshId(m, "task"), name: "Task", kind: "cyclic", period_ms: 100, priority: 1 } as Task)} draft={(t) => withModel(inResource(m, parent, (r) => ({ ...r, tasks: putIn(r.tasks, t) })))}>{(t, set, error) => <>
    <Text live label="Name" value={t.name} error={error("name")} onChange={(name) => set({ ...t, name: name! })} />
    <Pick label="Runs" value={t.kind} options={[["cyclic", "again and again"], ["event", "when a tag becomes true"]]} hint={t.kind === "event" ? "Once each time the tag goes from FALSE to TRUE. Only a study of all tasks of the controller starts it" : ""} onChange={(kind) => { const { period_ms: _p, trigger_tag_id: _t, ...rest } = t; set((kind === "cyclic" ? { ...rest, kind, period_ms: 100 } : { ...rest, kind: "event", trigger_tag_id: tags.find((x) => x.type === "BOOL")?.id ?? "" }) as Task); }} />
    {t.kind === "cyclic" ? <Whole live label="Period" unit="ms" min={1} max={60000} value={t.period_ms} error={error("period_ms")} onChange={(period_ms) => set({ ...t, period_ms: period_ms! })} />
      : <Pick label="Tag" value={t.trigger_tag_id ?? ""} error={error("trigger_tag_id")} options={tags.filter((x) => typeText(x.type).toUpperCase() === "BOOL").map((x) => [x.id, x.name])} onChange={(trigger_tag_id) => set({ ...t, trigger_tag_id })} />}
    <Whole live label="Priority" min={0} max={31} value={t.priority} error={error("priority")} hint="0 is the most urgent. A more urgent task interrupts the others" onChange={(priority) => set({ ...t, priority: priority! })} />
    <Whole live optional label="Watchdog" unit="ms" min={1} max={60000} value={t.watchdog_ms} error={error("watchdog_ms")} hint="Empty: none. A run that takes longer, interruptions included, stops the controller in a study that watches the limits" onChange={(v) => set(having(t, "watchdog_ms", v))} /></>}</RowDialog>;
}
/** Type, start value and unit, the same for tags and variables. */
function Declared<T extends Tag | Variable>({ row, set, error, types, start }: { row: T; set: (r: T) => void; error: (...f: string[]) => string | undefined; types: string[]; start: boolean }) {
  const m = plc.doc.model;
  return <><Parsed<TypeRef> live label="Type" value={row.type} show={typeText} parse={parseType} list={types} error={error("type")} hint="For example BOOL, INT, REAL, TIME, STRING[20], ARRAY[1..10] OF REAL" onChange={(type) => set(having({ ...row, type: type! }, "initial", undefined))} />
    {start && <Parsed<unknown> live optional key={typeText(row.type)} label="Start value" value={row.initial} show={valueText} parse={(t) => parseValue(t, row.type, m)} error={error("initial")} hint="Empty: FALSE, 0 or an empty text" onChange={(v) => set(v === false ? { ...row, initial: false } : having(row, "initial", v))} />}
    <Text live optional label="Unit" value={row.unit} error={error("unit")} hint="Only for numbers, for example kPa, degC, m^3/h or %" onChange={(v) => set(having(row, "unit", words(v)))} />
    <Check label="Keeps its value" value={!!row.retain} hint="Through a warm restart of the controller, in a study with restarts" onChange={(v) => set(having(row, "retain", v))} />
    <Text live optional label="Description" value={row.description} error={error("description")} onChange={(v) => set(having(row, "description", words(v)))} /></>;
}
function TagDialog({ row, parent }: { row: Tag | undefined; parent: string }) {
  const { state } = usePlc(), m = plc.doc.model, place = places(m).find((p) => p.resource.id === parent)!;
  return <RowDialog title={heading(row, "Tag")} isNew={!row} initial={row ?? ({ id: freshId(m, "tag"), name: freshName(place.resource.tags.map((t) => t.name), "Tag"), type: "BOOL" } as Tag)} draft={(t) => withModel(inResource(m, parent, (r) => ({ ...r, tags: putIn(r.tags, t) })))}>{(t, set, error) => <>
    <Text live label="Name" value={t.name} parse={parseName} error={error("name")} onChange={(name) => set({ ...t, name: name! })} />
    <Declared row={t} set={set} error={error} start types={typeNames(m, state.profiles.find((p) => p.profile_id === place.controller.profile.profile_id), false)} /></>}</RowDialog>;
}
function VariableDialog({ unit, id }: { unit: Unit | undefined; id: string | undefined }) {
  const { state } = usePlc(), m = plc.doc.model, row = unit?.variables.find((v) => v.id === id);
  if (!unit) return null;
  return <RowDialog title={heading(row, "Variable")} isNew={!row} initial={row ?? newVariable(m, unit)} draft={(v) => withModel({ program_units: putIn(m.program_units, { ...unit, variables: putIn(unit.variables, v) }) })}>{(v, set, error) => <>
    <Text live label="Name" value={v.name} parse={parseName} error={error("name")} onChange={(name) => set({ ...v, name: name! })} />
    <Pick label="Section" value={v.section} options={SECTIONS} error={error("section")} hint="Input and output are the connections of the program. Internal keeps its value from scan to scan; temporary starts again in each scan" onChange={(section) => set({ ...v, section: section as Variable["section"] })} />
    <Declared row={v} set={set} error={error} start types={typeNames(m, profileOf(state.profiles, m, unit.id))} />
    <Check label="Constant" value={!!v.constant} onChange={(c) => set(having(v, "constant", c))} /></>}</RowDialog>;
}
export const newVariable = (m: Model, unit: Unit, section: Variable["section"] = "internal"): Variable => ({ id: freshId(m, "variable"), name: freshName(unit.variables.map((v) => v.name), section === "input" ? "In" : section === "output" ? "Out" : "Var"), section, type: "BOOL" });

function InstanceDialog({ row, parent, wanted }: { row: Instance | undefined; parent: string; wanted: string | undefined }) {
  const m = plc.doc.model, place = places(m).find((p) => p.resource.id === parent)!, programs = m.program_units.filter((u) => u.kind === "program");
  const start = (): Instance => { const u = programs.find((p) => p.id === wanted) ?? programs.find((p) => !places(m).some((x) => x.resource.program_instances.some((i) => i.unit_id === p.id))) ?? programs[0]; return { id: freshId(m, "instance"), name: u ? freshName(place.resource.program_instances.map((i) => i.name), `${u.name}_`) : "Program_1", unit_id: u?.id ?? "", task_id: place.resource.tasks[0]?.id ?? "", connections: [] }; };
  return <RowDialog title={heading(row, "Running program")} isNew={!row} initial={row ?? start()} draft={(i) => ({ ...withModel(inResource(m, parent, (r) => ({ ...r, program_instances: putIn(r.program_instances, i) }))), studies: followLinks(plc.doc.studies, m, row, i) })}>{(i, set, error) => {
    const unit = m.program_units.find((u) => u.id === i.unit_id), ports = unit?.variables.filter((v) => ["input", "output", "in_out"].includes(v.section)) ?? [];
    const connect = (variable: string, tag: string) => set({ ...i, connections: [...i.connections.filter((c) => c.variable_id !== variable), ...(tag ? [{ variable_id: variable, tag_id: tag }] : [])] });
    return <><Pick label="Program" value={i.unit_id} error={error("unit_id")} options={programs.map((u) => [u.id, u.name])} onChange={(unit_id) => set({ ...i, unit_id, connections: [] })} />
      <Pick label="Task" value={i.task_id} error={error("task_id")} options={place.resource.tasks.map((t) => [t.id, t.kind === "cyclic" ? `${t.name}, every ${t.period_ms} ms` : `${t.name}, on an event`])} onChange={(task_id) => set({ ...i, task_id })} />
      <Text live label="Name" value={i.name} parse={parseName} error={error("name")} onChange={(name) => set({ ...i, name: name! })} />
      <fieldset><legend>Connections to tags</legend>{ports.length ? <table><thead><tr><th>Variable</th><th>Section</th><th>Type</th><th>Tag</th></tr></thead><tbody>{ports.map((v) => { const fits = place.resource.tags.filter((t) => typeText(t.type).toUpperCase() === typeText(v.type).toUpperCase() || i.connections.some((c) => c.variable_id === v.id && c.tag_id === t.id));
        return <tr key={v.id}><td>{v.name}</td><td>{v.section}</td><td>{typeText(v.type)}</td><td><Pick hidden label={`Tag of ${v.name}`} empty="none" value={i.connections.find((c) => c.variable_id === v.id)?.tag_id ?? ""} options={fits.map((t) => [t.id, t.name])} onChange={(tag) => connect(v.id, tag)} /></td></tr>; })}</tbody></table> : <p className="note">This program has no inputs or outputs.</p>}<small>Only tags of the same type are listed. An input without a tag can still be set by a study.</small></fieldset></>; }}</RowDialog>;
}
function ProcessDialog({ row }: { row: Process | undefined }) {
  const m = plc.doc.model, tags = places(m).flatMap((p) => p.resource.tags.filter((t) => typeText(t.type).toUpperCase() === "BOOL").map((t) => [t.id, `${t.name} (${p.controller.name})`] as [string, string]));
  return <RowDialog title={heading(row, "Motor starter")} isNew={!row} initial={row ?? ({ id: freshId(m, "motor"), kind: "motor_starter", wiring: { coil: "", contactor_feedback: "", overload_ok: "" }, initial: { contactor_closed: false, overload_tripped: false } } as Process)} draft={(p) => withModel({ processes: putIn(m.processes, p) })}>{(p, set, error) => <>
    {([["coil", "Coil", "The output that pulls the contactor"], ["contactor_feedback", "Contactor feedback", "TRUE one scan after the contactor closed"], ["overload_ok", "Overload healthy", "FALSE after the overload relay tripped"]] as const).map(([port, label, hint]) => <Pick key={port} label={label} hint={hint} value={p.wiring[port]} options={tags} error={error(`wiring.${port}`, ...(port === "coil" ? ["wiring"] : []))} onChange={(tag) => set({ ...p, wiring: { ...p.wiring, [port]: tag } })} />)}
    <Check label="Closed at the start" value={p.initial.contactor_closed} onChange={(v) => set({ ...p, initial: { ...p.initial, contactor_closed: v } })} />
    <Check label="Tripped at the start" value={p.initial.overload_tripped} onChange={(v) => set({ ...p, initial: { ...p.initial, overload_tripped: v } })} />
    <p className="note">A simple model for learning: the contactor follows the coil one scan later and opens on overload. It has no motor dynamics.</p></>}</RowDialog>;
}
function UnitDialog({ row }: { row: Unit | undefined }) {
  const { state } = usePlc(), m = plc.doc.model;
  return <RowDialog title={heading(row, "Program unit")} isNew={!row} initial={row ?? ({ id: freshId(m, "program"), name: freshName(m.program_units.map((u) => u.name), "Program"), kind: "program", variables: [], body: { language: "st", text: "" } } as Unit)} draft={(u) => ({ ...plc.doc, model: versioned({ ...m, program_units: putIn(m.program_units, u) }) })} done={(u) => plc.set({ tab: "programs", unitId: u.id })}>{(u, set, error) => <>
    <Text live label="Name" value={u.name} parse={parseName} error={error("name")} onChange={(name) => set({ ...u, name: name! })} />
    <Pick label="Kind" value={u.kind} error={error("kind")} options={[["program", "program: runs in a task"], ["function_block", "function block: keeps its values between calls"], ["function", "function: gives one value, keeps nothing"]]} onChange={(kind) => set(having({ ...u, kind: kind as Unit["kind"] }, "return_type", kind === "function" ? (u.return_type ?? "BOOL") : undefined))} />
    {!row && <Pick label="Language" value={u.body.language} options={[["st", "Structured Text: statements"], ["ld", "Ladder: rungs with contacts and coils"]]} hint="It stays: a program is not turned into the other language" onChange={(language) => set({ ...u, body: language === "ld" ? { language, rungs: [newRung(numbering(m, "e"))] } : { language: "st", text: "" } })} />}
    {u.kind === "function" && <Parsed<TypeRef> live label="Gives a" value={u.return_type} show={typeText} parse={parseType} list={typeNames(m, profileOf(state.profiles, m), false)} error={error("return_type")} onChange={(return_type) => set({ ...u, return_type: return_type! })} />}
    <Text live optional label="Description" value={u.description} onChange={(v) => set(having(u, "description", words(v)))} />
    <p className="note">Variables and statements or rungs are on the page Programs.</p></>}</RowDialog>;
}
function TypeDialog({ row }: { row: DataType | undefined }) {
  const { state } = usePlc(), m = plc.doc.model, names = typeNames(m, profileOf(state.profiles, m), false);
  const turn = (t: DataType, kind: string): DataType => ({ id: t.id, name: t.name, ...(kind === "enumeration" ? { kind, values: ["Off", "On"] } : kind === "structure" ? { kind, fields: [{ name: "Value", type: "REAL" }] } : { kind: "alias", type: "REAL" }) }) as DataType;
  return <RowDialog title={heading(row, "Data type")} isNew={!row} initial={row ?? turn({ id: freshId(m, "type"), name: freshName(m.data_types.map((t) => t.name), "Type") } as DataType, "enumeration")} draft={(t) => withModel({ data_types: putIn(m.data_types, t) })}>{(t, set, error) => <>
    <Text live label="Name" value={t.name} parse={parseName} error={error("name")} onChange={(name) => set({ ...t, name: name! })} />
    <Pick label="Kind" value={t.kind} options={[["enumeration", "list of names"], ["structure", "group of fields"], ["alias", "another name for a type"]]} onChange={(kind) => { if (kind) set(turn(t, kind)); }} />
    {t.kind === "enumeration" && <Parsed<string[]> live label="Names" value={t.values} show={(v) => (v ?? []).join(", ")} parse={(text) => { const list = text.split(",").map((x) => x.trim()).filter(Boolean), bad = list.find((x) => parseName(x) instanceof Error); return !list.length ? new Error("At least one name") : bad ? new Error(`${bad}: letters, digits and underscore`) : list; }} error={error("values")} hint="With commas between them. The first is the start value" onChange={(values) => set({ ...t, values: values! })} />}
    {t.kind === "alias" && <Parsed<TypeRef> live label="Type" value={t.type} show={typeText} parse={parseType} list={names} error={error("type")} onChange={(type) => set({ ...t, type: type! })} />}
    {t.kind === "structure" && <fieldset><legend>Fields</legend><table><thead><tr><th>Name</th><th>Type</th><th>Start value</th><th>Unit</th><th /></tr></thead><tbody>{t.fields.map((f, k) => { const put = (next: typeof f) => set({ ...t, fields: t.fields.map((x, j) => (j === k ? next : x)) }); return <tr key={k}>
      <td><Text live hidden label={`Name of field ${k + 1}`} value={f.name} parse={parseName} onChange={(name) => put({ ...f, name: name! })} /></td><td><Parsed<TypeRef> live hidden label={`Type of field ${k + 1}`} value={f.type} show={typeText} parse={parseType} list={names} onChange={(type) => put(having({ ...f, type: type! }, "initial", undefined))} /></td>
      <td><Parsed<unknown> key={typeText(f.type)} live hidden optional label={`Start value of field ${k + 1}`} value={f.initial} show={valueText} parse={(x) => parseValue(x, f.type, m)} onChange={(v) => put(v === false ? { ...f, initial: false } : having(f, "initial", v))} /></td><td><Text live hidden optional label={`Unit of field ${k + 1}`} value={f.unit} onChange={(v) => put(having(f, "unit", words(v)))} /></td>
      <td><button aria-label={`Delete field ${k + 1}`} disabled={t.fields.length < 2} onClick={() => set({ ...t, fields: t.fields.filter((_, j) => j !== k) })}>Delete</button></td></tr>; })}</tbody></table>
      <button onClick={() => set({ ...t, fields: [...t.fields, { name: freshName(t.fields.map((f) => f.name), "Field"), type: "REAL" }] })}>Add field</button></fieldset>}</>}</RowDialog>;
}

export const newStudy = (doc: AutomationDoc): Study => { // Stored runs stay when a study is deleted, so a new study does not take the ID of one that has runs.
  const taken = new Set([...doc.studies.map((s) => s.id), ...Object.keys(plc.state.runs)]); let n = 1; while (taken.has(`study-${n}`)) n += 1; const first = places(doc.model).flatMap((p) => p.resource.program_instances)[0], task = taskOf(doc.model, first?.task_id);
  const place = places(doc.model).find((p) => p.resource.program_instances.some((i) => i.id === first?.id)), tasks = new Set(place?.resource.program_instances.map((i) => i.task_id));
  // Programs of one controller work together, so more than one is best looked at together.
  return { id: `study-${n}`, name: `Study ${n}`, ...(tasks.size > 1 ? { kind: "resource", resource_id: place!.resource.id, costs: [], limits: [], restarts: [] } : task && task.instances.length > 1 && task.task.kind === "cyclic" ? { kind: "controller", task_id: task.task.id } : { kind: "scan", instance_id: first?.id ?? "" }), duration_ms: 1000, detail_from_ms: 0, events: [] }; };
const putRow = <T extends { task_id: string }>(rows: T[], row: T) => (rows.some((x) => x.task_id === row.task_id) ? rows.map((x) => (x.task_id === row.task_id ? row : x)) : [...rows, row]);
function StudyDialog({ row }: { row: Study | undefined }) {
  const { doc } = usePlc(), m = doc.model, all = [
    ...places(m).filter((p) => p.resource.program_instances.length).map((p) => [`r|${p.resource.id}`, `All tasks of ${p.controller.name}${p.controller.resources.length > 1 ? `, ${p.resource.name}` : ""}, by their priority`] as [string, string]),
    ...places(m).flatMap((p) => p.resource.tasks.map((t) => [t, p.resource.program_instances.filter((i) => i.task_id === t.id).length, p.controller.name] as const)).filter(([, count]) => count).map(([t, count, name]) => [`t|${t.id}`, `Task ${t.name}: ${count === 1 ? "its program" : `its ${count} programs together`} (${name})`] as [string, string]),
    ...places(m).flatMap((p) => p.resource.program_instances.map((i) => [`i|${i.id}`, `${i.name} alone (${p.controller.name})`] as [string, string]))];
  return <RowDialog title={heading(row, "Study")} isNew={!row} taken={(id) => doc.studies.some((s) => s.id === id)} initial={row ?? newStudy(doc)} draft={(s) => ({ ...doc, studies: putIn(doc.studies, s) })}>{(s, set, error) => {
    const targets = targetsOf(m, s), runs = runsOf(m, s), cpu = s.kind === "resource", period = runs?.task?.period_ms, cost = (id: string) => s.costs?.find((x) => x.task_id === id) ?? { task_id: id, run_us: 0, statement_ns: 0 }, put = (k: number, e: StudyEvent) => set({ ...s, events: s.events.map((x, j) => (j === k ? e : x)) });
    const zero = (type: TypeRef) => (typeText(type).toUpperCase() === "BOOL" ? true : /^STRING/i.test(typeText(type)) ? "" : 0), at = Math.max(0, ...s.events.map((e) => e.time_ms));
    const add = () => { const t = targets[0]!; set({ ...s, events: [...s.events, { time_ms: at, target_id: t.id, ...(t.port ? { port: t.port } : {}), value: zero(t.type) }] }); };
    return <><Text live label="Name" value={s.name} error={error("name")} onChange={(name) => set({ ...s, name: name! })} />
      <Pick label="What runs" value={cpu ? `r|${s.resource_id}` : s.kind === "controller" ? `t|${s.task_id}` : `i|${s.instance_id}`} options={all} error={error("instance_id", "task_id", "resource_id")} hint={`${period ? `One scan every ${period} ms. ` : ""}${cpu ? "Each task runs when it is released, and a more urgent one interrupts" : s.kind === "controller" ? "The programs run one after the other in each scan and share their tags" : "Tags that other programs write keep their start value"}`} onChange={(choice) => { if (choice) set(runAs(s, m, choice)); }} />
      <Parsed<number> live label="Simulated time" unit="ms" value={s.duration_ms} show={(v) => String(v)} parse={duration} error={error("duration_ms")} hint="Milliseconds, or a time such as T#5s" onChange={(v) => set({ ...s, duration_ms: v! })} />
      <Parsed<number> live label="Details from" unit="ms" value={s.detail_from_ms} show={(v) => String(v)} parse={duration} error={error("detail_from_ms")} hint="From here each scan or task run is kept with every statement, as long as there is room" onChange={(v) => set({ ...s, detail_from_ms: v! })} />
      {cpu && runs && <fieldset><legend>Assumed execution times</legend><table aria-label="Execution times"><thead><tr><th>Task</th><th>Starts</th><th>Priority</th><th>Each run, us</th><th>Each statement, ns</th></tr></thead><tbody>{runs.resource.tasks.map((t) => { const k = s.costs?.findIndex((x) => x.task_id === t.id) ?? -1, put = (c: Partial<Cost>) => { const next = { ...cost(t.id), ...c }, others = s.costs?.filter((x) => x.task_id !== t.id) ?? []; set({ ...s, costs: next.run_us || next.statement_ns ? putRow(s.costs ?? [], next) : others }); }; return <tr key={t.id}><td>{t.name}</td><td>{t.kind === "cyclic" ? `every ${t.period_ms} ms` : `when ${runs.resource.tags.find((x) => x.id === t.trigger_tag_id)?.name ?? "?"} becomes true`}</td><td className="number">{t.priority}</td>
        <td><Whole live hidden label={`Microseconds of each run of ${t.name}`} min={0} max={60000000} value={cost(t.id).run_us} error={error(`costs.${k}.run_us`)} onChange={(v) => put({ run_us: v! })} /></td><td><Whole live hidden label={`Nanoseconds of each statement of ${t.name}`} min={0} max={1000000} value={cost(t.id).statement_ns} error={error(`costs.${k}.statement_ns`)} onChange={(v) => put({ statement_ns: v! })} /></td></tr>; })}</tbody></table><small>Your assumptions, not times of a real controller. With 0 a task ends at the moment when it starts.</small></fieldset>}
      {cpu && runs && <fieldset><legend>Limits</legend><Check label="Watch the tasks" value={!!s.limits} hint="Deadlines, budgets, watchdogs and lost events" onChange={(on) => { const { limits: _l, ...rest } = s; set(on ? { ...rest, limits: [] } : rest); }} />
        {s.limits && <table aria-label="Limits"><thead><tr><th>Task</th><th>Deadline, ms</th><th>Budget, us</th><th>Queue</th><th>Watchdog</th></tr></thead><tbody>{runs.resource.tasks.map((t) => { const k = s.limits!.findIndex((x) => x.task_id === t.id), row = s.limits![k] ?? { task_id: t.id }, put = (key: "deadline_ms" | "budget_us" | "queue", v: number | undefined) => { const next = having(row, key, v || undefined); set({ ...s, limits: Object.keys(next).length > 1 ? putRow(s.limits!, next) : s.limits!.filter((x) => x.task_id !== t.id) }); }; return <tr key={t.id}><td>{t.name}</td>
          <td><Whole live hidden optional label={`Deadline of ${t.name}`} min={1} max={1000000} value={row.deadline_ms} error={error(`limits.${k}.deadline_ms`)} hint={row.deadline_ms ? "" : t.kind === "cyclic" ? `its period, ${t.period_ms} ms` : "none"} onChange={(v) => put("deadline_ms", v)} /></td>
          <td><Whole live hidden optional label={`Budget of ${t.name}`} min={1} max={60000000} value={row.budget_us} error={error(`limits.${k}.budget_us`)} hint={row.budget_us ? "" : "none"} onChange={(v) => put("budget_us", v)} /></td>
          <td>{t.kind === "event" ? <Whole live hidden label={`Queue of ${t.name}`} min={0} max={100} value={row.queue ?? 0} error={error(`limits.${k}.queue`)} onChange={(v) => put("queue", v)} /> : "-"}</td><td>{t.watchdog_ms ? `${t.watchdog_ms} ms` : "none"}</td></tr>; })}</tbody></table>}
        <small>A deadline counts from the release of a task to its end. A budget is time on the CPU without interruptions. The watchdog time belongs to the task and is set on the page of the controller.</small></fieldset>}
      {cpu && runs && <fieldset><legend>Restarts</legend>{!!s.restarts?.length && <table aria-label="Restarts"><thead><tr><th>Switched off at, ms</th><th>Off for, ms</th><th>On again</th><th /></tr></thead><tbody>{s.restarts.map((r, k) => { const put = (c: Partial<Restart>) => set({ ...s, restarts: s.restarts!.map((x, j) => (j === k ? { ...x, ...c } : x)) }); return <tr key={k}>
          <td><Parsed<number> live hidden label={`Time of restart ${k + 1}`} value={r.time_ms} show={(v) => String(v)} parse={duration} error={error(`restarts.${k}.time_ms`)} onChange={(v) => put({ time_ms: v! })} /></td><td><Parsed<number> live hidden label={`Time off of restart ${k + 1}`} value={r.off_ms} show={(v) => String(v)} parse={duration} error={error(`restarts.${k}.off_ms`)} onChange={(v) => put({ off_ms: v! })} /></td>
          <td><Pick hidden label={`Kind of restart ${k + 1}`} value={r.mode} options={[["warm", "warm: keeps what is marked"], ["cold", "cold: keeps nothing"]]} onChange={(mode) => put({ mode: mode as "warm" | "cold" })} /></td><td><button aria-label={`Delete restart ${k + 1}`} onClick={() => set({ ...s, restarts: s.restarts!.filter((_, j) => j !== k) })}>Delete</button></td></tr>; })}</tbody></table>}
        <button onClick={() => { const last = s.restarts?.at(-1); set({ ...s, restarts: [...(s.restarts ?? []), { time_ms: last ? last.time_ms + last.off_ms + 100 : Math.max(1, Math.floor(s.duration_ms / 2)), mode: "warm", off_ms: 0 }] }); }}>Add restart</button><small>A warm restart keeps the tags and variables that are marked "Keeps its value". While the controller is off, no task runs and the contactors are open.</small>
        {s.memory && <p className="message">Begins like after a warm restart, with {keptRows(s.memory, () => "").length} kept values of {s.memory.source}. <button onClick={() => { const { memory: _m, ...rest } = s; set(rest); }}>Begin with the start values instead</button></p>}</fieldset>}
      {s.kind !== "scan" && <Overrides s={s} set={set} error={error} />}
      <fieldset><legend>What happens</legend>{s.events.length > 0 && <table aria-label="Events"><thead><tr><th>Time, ms</th><th>What</th><th>New value</th><th /></tr></thead><tbody>{s.events.map((e, k) => { const t = targets.find((x) => x.key === keyOf(e)), bool = t && typeText(t.type).toUpperCase() === "BOOL"; return <tr key={k}>
        <td><Parsed<number> live hidden label={`Time of event ${k + 1}`} value={e.time_ms} show={(v) => String(v)} parse={duration} error={error(`events.${k}.time_ms`)} onChange={(v) => put(k, { ...e, time_ms: v! })} /></td>
        <td><Pick hidden label={`Target of event ${k + 1}`} value={keyOf(e)} error={t ? error(`events.${k}.target_id`) : "gone"} options={targets.map((x) => [x.key, x.label])} onChange={(v) => { const n = targets.find((x) => x.key === v); if (n) put(k, { time_ms: e.time_ms, target_id: n.id, ...(n.port ? { port: n.port } : {}), value: t && typeText(t.type) === typeText(n.type) ? e.value : n.port === "updates" ? false : zero(n.type) }); }} /></td>
        <td>{!t ? valueText(e.value) : bool ? <Pick hidden label={`Value of event ${k + 1}`} value={String(e.value)} options={[["true", "TRUE"], ["false", "FALSE"]]} onChange={(v) => put(k, { ...e, value: v === "true" })} /> : <Parsed<unknown> key={keyOf(e)} live hidden label={`Value of event ${k + 1}`} value={e.value} show={valueText} parse={(x) => parseValue(x, t.type, m)} error={error(`events.${k}.value`)} onChange={(v) => put(k, { ...e, value: v })} />}</td>
        <td><button aria-label={`Delete event ${k + 1}`} onClick={() => set({ ...s, events: s.events.filter((_, j) => j !== k) })}>Delete</button></td></tr>; })}</tbody></table>}
        <button disabled={!targets.length} onClick={add}>Add event</button><small>{targets.length ? `${cpu ? "A task sees an event when it starts at this time or later." : "A program sees an event in the first scan that starts at this time or later."} A pushbutton needs two events: pressed and released.` : "Nothing here has an input, so nothing can happen from outside."}</small></fieldset></>; }}</RowDialog>;
}

/** Files of the first PLC workspace, or a model or document of this one. The kind is read from the content, not from the name. */
/** The blocks of the service. They are Structured Text, so adding one is adding a program unit. */
function LibraryDialog() {
  const { doc } = usePlc(), [all, setAll] = useState<Library[] | null>(null), [error, setError] = useState(""), close = () => plc.set({ dialog: null }), open = useOpen();
  useEffect(() => { api.automation.library().then((r) => { if (open.current) setAll(r.libraries); }, (e: Error) => { if (open.current) setError(e.message); }); }, [open]);
  const add = (library: Library, name: string) => {
    const next = addBlock(plc.doc, library, name);
    if (next instanceof Error) { setError(next.message); return; }
    plc.edit(next); plc.set({ dialog: null, tab: "programs", unitId: library.program_units.find((u) => u.name === name)!.id });
    bench.say("info", `${name} of the library ${library.library_id} ${library.version} added. Declare a variable of the type ${name} in your program to use it`);
  };
  return <Modal wide title="Add from the library" onClose={close} actions={<button onClick={close}>Close</button>}>
    <p className="note">A block comes into your project as Structured Text that you can read, test and walk through. Your project keeps its copy, whatever later versions do.</p>
    {all?.map((l) => <table key={l.library_id} aria-label={`Library ${l.library_id} ${l.version}`}><thead><tr><th>Block</th><th>What it does</th><th>Library</th><th /></tr></thead><tbody>{l.blocks.map((b) => { const here = doc.model.program_units.some((u) => u.id === l.program_units.find((x) => x.name === b.name)?.id); return <tr key={b.name}><td>{b.name}</td><td>{b.about}</td><td>{l.library_id} {l.version}</td><td>{here ? "in this project" : <button onClick={() => add(l, b.name)}>Add {b.name}</button>}</td></tr>; })}</tbody></table>)}
    {!all && !error && <p>Loading</p>}{error && <p role="alert" className="error">Error: {error}</p>}</Modal>;
}
function ImportDialog() {
  const [files, setFiles] = useState<File[]>([]), [error, setError] = useState(""), [busy, setBusy] = useState(false), close = () => plc.set({ dialog: null }), open = useOpen();
  const go = async () => {
    setBusy(true); setError("");
    const project = plc.project, before = plc.doc;
    const same = () => { if (plc.doc !== before) throw new Error("The project changed while the files were read. Press Import again"); return open.current && project === bench.state.project; };
    try {
      const values = await Promise.all(files.map(async (f) => { try { return JSON.parse(await f.text()) as Record<string, any>; } catch { throw new Error(`${f.name} is not a JSON file`); } }));
      const has = (key: string) => values.find((v) => v && typeof v === "object" && key in v), old = has("controller_id"), model = has("program_units"), whole = values.find((v) => v?.model?.program_units);
      let next: { model: Model; studies: Study[]; diagnostics?: { message: string; severity: string }[] };
      if (old) next = await api.automation.import(project, old, has("bindings"), has("samples"));
      else if (whole) next = { model: whole.model, studies: whole.studies ?? [] };
      else if (model) next = { model: model as Model, studies: [] };
      else throw new Error("None of these files holds a PLC model");
      if (!same()) return;
      const merged = merge(plc.doc, next.model, next.studies);
      if (merged instanceof Error) throw merged;
      const wrong = (await api.validate(project, "automation", merged)).diagnostics.filter((d) => d.severity === "error");
      if (wrong.length) throw new ApiError(422, wrong);
      if (!same()) return;
      plc.edit(merged);
      plc.set({ dialog: null, tab: next.studies.length ? "studies" : "programs", unitId: next.model.program_units[0]?.id ?? "" });
      next.diagnostics?.forEach((d) => bench.say(d.severity === "error" ? "error" : "warning", d.message));
      bench.say("info", `Imported ${next.model.program_units.length} program unit${next.model.program_units.length === 1 ? "" : "s"} and ${next.studies.length} stud${next.studies.length === 1 ? "y" : "ies"}. Not saved yet`);
    } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  return <Modal title="Import a PLC model" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!files.length || busy} onClick={() => void go()}>{busy ? "Importing" : "Import"}</button></>}>
    <div className="option"><label htmlFor="plc-files">Files</label><input id="plc-files" disabled={busy} type="file" multiple accept=".json" onChange={(e) => setFiles([...(e.target.files ?? [])])} /><small>From the first PLC workspace: the controller file, and with it the study file and the events file to bring the study too. Or automation.json of another project. Choose them together.</small></div>
    {files.length > 0 && <ul>{files.map((f) => <li key={f.name}>{f.name}</li>)}</ul>}{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}
