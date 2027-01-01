/** The PLC part of a project: CC-22 model and its studies. Only pure functions; the document itself lives in the workbench. */
import type { Rung } from "./ladder";
import type { Symbols } from "./st";

export type Simple = string | { string_length: number };
export type TypeRef = Simple | { array: { low: number; high: number }[]; of: Simple };
export type Section = "input" | "output" | "in_out" | "internal" | "temporary" | "external";
export type Variable = { id: string; name: string; section: Section; type: TypeRef; initial?: unknown; constant?: boolean; retain?: boolean; unit?: string; description?: string };
export type Unit = { id: string; name: string; kind: "program" | "function" | "function_block"; variables: Variable[]; body: { language: "st"; text: string } | Ladder; return_type?: TypeRef; description?: string };
/** A program of rungs (CC-25). */
export type Ladder = { language: "ld"; rungs: Rung[] };
export type DataType = { id: string; name: string; description?: string } & ({ kind: "enumeration"; values: string[]; initial?: string } | { kind: "structure"; fields: { name: string; type: TypeRef; initial?: unknown; unit?: string }[] } | { kind: "alias"; type: TypeRef; initial?: unknown });
export type Tag = { id: string; name: string; type: TypeRef; initial?: unknown; retain?: boolean; unit?: string; description?: string };
export type Task = { id: string; name: string; kind: "cyclic" | "event"; period_ms?: number; trigger_tag_id?: string; priority: number; watchdog_ms?: number };
export type Instance = { id: string; name: string; unit_id: string; task_id: string; connections: { variable_id: string; tag_id: string }[] };
export type Resource = { id: string; name: string; tags: Tag[]; tasks: Task[]; program_instances: Instance[] };
/** Two points of a straight line: raw_low is low, raw_high is high. */
export type Scaling = { raw_low: number; raw_high: number; low: number; high: number; unit?: string };
export type Limits = { under?: number; over?: number; answer: "last" | "low" | "high" | "value"; value?: number };
export type Channel = { id: string; name: string; direction: string; signal: string; tag_id: string | null; scaling?: Scaling; limits?: Limits; filter_ms?: number; deadband?: number; stale_after_ms?: number; quality_tag_id?: string };
export type IoModule = { id: string; name: string; channels: Channel[] };
export const PARTS = ["scaling", "limits", "filter_ms", "deadband", "stale_after_ms", "quality_tag_id"] as const;
/** A channel that does something to its value. Any other one only connects a wire with a tag. */
export const analog = (c: Channel) => c.tag_id !== null && PARTS.some((p) => c[p] !== undefined);
export type Controller = { id: string; name: string; profile: { profile_id: string; version: string }; resources: Resource[]; io_modules: IoModule[] };
export type Process = { id: string; kind: "motor_starter"; wiring: { coil: string; contactor_feedback: string; overload_ok: string }; initial: { contactor_closed: boolean; overload_tripped: boolean } };
/** A contact or a lamp in the field, with the tags that belong to it. */
export type Device = { id: string; label: string; tag_ids: string[] };
export type Model = { schema_version: string; project_id: string; name: string; data_types: DataType[]; program_units: Unit[]; controllers: Controller[]; devices: Device[]; processes: Process[] };
export type StudyEvent = { time_ms: number; target_id: string; port?: string; value: unknown };
/** A tag, or an open input or output, that a study holds at a value. Without until_ms it holds it to the end. */
export type Override = { target_id: string; port?: string; value: unknown; from_ms: number; until_ms?: number };
/** Assumed execution time of a task: a fixed part and a part for each executed statement. */
export type Cost = { task_id: string; run_us: number; statement_ns: number };
/** What a study watches of a task. Without a deadline a cyclic task has its period. Only an event task has a queue. */
export type Limit = { task_id: string; deadline_ms?: number; budget_us?: number; queue?: number };
/** The controller is switched off at a time and on again after `off_ms`. warm keeps the values marked retain, cold keeps nothing. */
export type Restart = { time_ms: number; mode: "warm" | "cold"; off_ms: number };
/** Values that a controller kept at the end of a run. Another study can begin with them. */
export type Kept = { memory_version: string; source: string; tags: { id: string; name: string; type: string; value: unknown }[]; programs: { instance_id: string; values: { path: string; type: string; value?: unknown; state?: { block: Record<string, unknown> } }[] }[] };
/** `scan` runs one program alone and has an instance_id. `controller` runs all programs of a task together and has a task_id.
 * `resource` runs all tasks of a CPU by their priority and has a resource_id and the execution times of its tasks. With `limits`, also an
 * empty list, it watches deadlines, budgets, queues and the watchdog times of the tasks. */
export type Study = { id: string; name: string; kind: "scan" | "controller" | "resource"; instance_id?: string; task_id?: string; resource_id?: string; costs?: Cost[]; limits?: Limit[]; restarts?: Restart[]; memory?: Kept; overrides?: Override[]; duration_ms: number; detail_from_ms: number; events: StudyEvent[] };
export type AutomationDoc = { schema_version: string; model: Model; studies: Study[] };
export type Profile = { profile_id: string; version: string; name?: string; types: string[]; library: { blocks: string[]; functions?: string[] }; symbols?: Symbols } & Record<string, any>;

export const EMPTY_AUTOMATION: AutomationDoc = { schema_version: "1.0.0", studies: [], model: { schema_version: "1.0.0", project_id: "automation", name: "Automation", data_types: [], program_units: [], controllers: [], devices: [], processes: [] } };
/** Errors of the form of a document: a missing field, or one of the wrong kind. No screen could show such a document. */
export const SHAPE = new Set(["SCHEMA_INVALID", "SCHEMA_VERSION", "NESTING", "NONFINITE"]);
export const SECTIONS: [Section, string][] = [["input", "input"], ["output", "output"], ["in_out", "in-out"], ["internal", "internal"], ["temporary", "temporary"]];
const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;

// Text of types and values ------------------------------------------------------------------
export function typeText(type: TypeRef | undefined): string {
  if (type === undefined) return "";
  if (typeof type === "string") return type;
  if ("string_length" in type) return `STRING[${type.string_length}]`;
  return `ARRAY[${type.array.map((b) => `${b.low}..${b.high}`).join(", ")}] OF ${typeText(type.of)}`;
}
export function parseType(text: string): TypeRef | Error {
  const t = text.trim(), array = /^array\s*\[(.+?)\]\s*of\s+(.+)$/i.exec(t);
  if (array) {
    const of = parseType(array[2]!), bounds = array[1]!.split(",").map((p) => /^\s*(-?\d+)\s*\.\.\s*(-?\d+)\s*$/.exec(p));
    if (of instanceof Error) return of;
    if (typeof of === "object" && "array" in of) return new Error("An array of arrays is written as ARRAY[1..3, 1..4] OF type");
    if (bounds.some((b) => !b)) return new Error("Bounds are written as 1..10");
    return { array: bounds.map((b) => ({ low: Number(b![1]), high: Number(b![2]) })), of };
  }
  const string = /^string\s*[[(]\s*(\d+)\s*[\])]$/i.exec(t);
  if (string) return { string_length: Number(string[1]) };
  return NAME.test(t) ? t : new Error("Write a type such as BOOL, INT, TON, STRING[20] or ARRAY[1..10] OF REAL");
}
export const parseName = (text: string): string | Error => (NAME.test(text.trim()) ? text.trim() : new Error("Letters, digits and underscore; the first is no digit"));

/** The type without its aliases: an elementary name in capitals, the row of a declared type, or a composed type. */
export function baseOf(type: TypeRef, model: Model): string | DataType | Exclude<TypeRef, string> {
  let now = type;
  for (let n = 0; n < 20 && typeof now === "string"; n += 1) {
    const name = now.toUpperCase(), row: DataType | undefined = model.data_types.find((d) => d.name.toUpperCase() === name);
    if (!row) return name;
    if (row.kind !== "alias") return row;
    now = row.type;
  }
  return now as Exclude<TypeRef, string>;
}
const WHOLE = new Set(["SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT", "BYTE", "WORD", "DWORD", "LWORD"]);
const UNITS_MS: Record<string, number> = { d: 86400000, h: 3600000, m: 60000, s: 1000, ms: 1 };
export function duration(text: string): number | Error {
  const t = text.trim().toLowerCase().replaceAll("_", "").replace(/^(t|time)#/, "");
  if (/^\d+$/.test(t)) return Number.isSafeInteger(Number(t)) ? Number(t) : new Error("This time is too long");
  const parts = [...t.matchAll(/(\d+(?:\.\d+)?)(ms|d|h|m|s)/g)], total = parts.reduce((sum, p) => sum + Number(p[1]) * UNITS_MS[p[2]!]!, 0);
  if (!parts.length || parts.map((p) => p[0]).join("") !== t) return new Error("Milliseconds, or a time such as T#1s500ms");
  return Number.isInteger(Number(total.toFixed(6))) ? Number(total.toFixed(6)) : new Error("A time has whole milliseconds");
}
export function valueText(value: unknown): string {
  if (value === undefined || value === null) return "";
  return typeof value === "boolean" ? (value ? "TRUE" : "FALSE") : typeof value === "object" ? JSON.stringify(value) : String(value);
}
/** What the user typed as a value of this type. The service checks the range; here only the kind of value matters. */
export function parseValue(text: string, type: TypeRef, model: Model): unknown | Error {
  const base = baseOf(type, model), t = text.trim();
  if (typeof base === "object" && !("string_length" in base)) {
    if ("kind" in base && base.kind === "enumeration") return base.values.find((v) => v.toLowerCase() === t.toLowerCase()) ?? new Error(`One of ${base.values.join(", ")}`);
    try { return JSON.parse(t) as unknown; } catch { return new Error("kind" in base ? 'Fields as JSON, for example {"Low": 1.5}' : "A list as JSON, for example [1, 2, 3]"); }
  }
  if (typeof base === "object" || base === "STRING") return text;
  if (base === "BOOL") return /^(true|1)$/i.test(t) ? true : /^(false|0)$/i.test(t) ? false : new Error("TRUE or FALSE");
  if (base === "TIME") return duration(t);
  if (WHOLE.has(base)) {
    const hex = /^16#([0-9a-f]+(?:_[0-9a-f]+)*)$/i.exec(t), whole = hex ? BigInt(`0x${hex[1]!.replaceAll("_", "")}`) : /^-?\d+$/.test(t) ? BigInt(t) : null;
    if (whole === null) return new Error("A whole number");
    return whole <= BigInt(Number.MAX_SAFE_INTEGER) && whole >= -BigInt(Number.MAX_SAFE_INTEGER) ? Number(whole) : String(whole);
  }
  if (base === "REAL" || base === "LREAL") { const n = t.replace(",", "."), v = Number(n); return /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(n) && Number.isFinite(v) ? v : new Error("A number"); }
  return new Error(`${base} takes no value`);
}

// Finding and changing rows -------------------------------------------------------------------
export function allIds(model: Model): Set<string> {
  const ids = new Set<string>(), walk = (node: unknown) => {
    if (Array.isArray(node)) node.forEach(walk);
    else if (node && typeof node === "object") { if (typeof (node as { id?: unknown }).id === "string") ids.add((node as { id: string }).id); Object.values(node).forEach(walk); }
  };
  walk(model);
  return ids;
}
export function freshId(model: Model, stem: string, more: string[] = []): string {
  const taken = allIds(model);
  more.forEach((id) => taken.add(id));
  let n = 1;
  while (taken.has(`${stem}-${n}`)) n += 1;
  return `${stem}-${n}`;
}
export function freshName(names: string[], stem: string): string {
  const taken = new Set(names.map((n) => n.toUpperCase()));
  let n = 1;
  while (taken.has(`${stem}${n}`.toUpperCase())) n += 1;
  return `${stem}${n}`;
}
/** Replaces the row with this id, or adds it at the end. */
export const putIn = <T extends { id: string }>(rows: T[], row: T): T[] => (rows.some((r) => r.id === row.id) ? rows.map((r) => (r.id === row.id ? row : r)) : [...rows, row]);
export const without = <T extends { id: string }>(rows: T[], id: string): T[] => rows.filter((r) => r.id !== id);
export const inResource = (model: Model, resourceId: string, change: (r: Resource) => Resource): Model => ({ ...model, controllers: model.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => (r.id === resourceId ? change(r) : r)) })) });

export type Place = { controller: Controller; resource: Resource };
export const places = (model: Model): Place[] => model.controllers.flatMap((controller) => controller.resources.map((resource) => ({ controller, resource })));
export function instanceOf(model: Model, id: string) {
  for (const place of places(model)) {
    const instance = place.resource.program_instances.find((i) => i.id === id);
    if (instance) return { ...place, instance, unit: model.program_units.find((u) => u.id === instance.unit_id), task: place.resource.tasks.find((t) => t.id === instance.task_id) };
  }
  return null;
}
export function newController(model: Model): Controller {
  const id = freshId(model, "controller"), resource = freshId(model, "cpu"), task = freshId(model, "task");
  return { id, name: `PLC ${model.controllers.length + 1}`, profile: { profile_id: "quantic-st-1.0", version: "1.0.0" }, io_modules: [], resources: [{ id: resource, name: "CPU", tags: [], tasks: [{ id: task, name: "Main", kind: "cyclic", period_ms: 100, priority: 1 }], program_instances: [] }] };
}

function unlink({ quality_tag_id: quality, ...channel }: Channel, id: string): Channel {
  return { ...channel, tag_id: channel.tag_id === id ? null : channel.tag_id, ...(quality && quality !== id ? { quality_tag_id: quality } : {}) };
}
const heldOnly = (s: Study, keep: (o: Override) => boolean) => (s.overrides ? { overrides: s.overrides.filter(keep) } : {});
/** Deletes a tag with its connections, channels and events. A motor starter needs its tags, so it is named instead. */
export function removeTag(doc: AutomationDoc, id: string): AutomationDoc | Error {
  const user = doc.model.processes.find((p) => Object.values(p.wiring).includes(id));
  if (user) return new Error(`The motor starter ${user.id} is wired to this tag. Change the starter first`);
  const task = places(doc.model).flatMap((p) => p.resource.tasks).find((t) => t.trigger_tag_id === id);
  if (task) return new Error(`Task ${task.name} starts with this tag. Change the task first`);
  const controllers = doc.model.controllers.map((c) => ({ ...c, io_modules: c.io_modules.map((m) => ({ ...m, channels: m.channels.map((x) => unlink(x, id)) })),
    resources: c.resources.map((r) => ({ ...r, tags: without(r.tags, id), program_instances: r.program_instances.map((i) => ({ ...i, connections: i.connections.filter((x) => x.tag_id !== id) })) })) }));
  const devices = doc.model.devices.map((d) => ({ ...d, tag_ids: d.tag_ids.filter((t) => t !== id) }));
  return { ...doc, model: { ...doc.model, controllers, devices }, studies: doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => e.target_id !== id), ...heldOnly(s, (o) => o.target_id !== id) })) };
}
/** Channels are gone: the events that they had go too. */
export const removeChannels = (doc: AutomationDoc, ids: string[]): AutomationDoc => ({ ...doc, studies: doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => !ids.includes(e.target_id)) })) });
/** Deletes a variable of a program unit with its connections and events. */
export function removeVariable(doc: AutomationDoc, unitId: string, id: string): AutomationDoc {
  const model = { ...doc.model, program_units: doc.model.program_units.map((u) => (u.id === unitId ? { ...u, variables: without(u.variables, id) } : u)),
    controllers: doc.model.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => ({ ...r, program_instances: r.program_instances.map((i) => ({ ...i, connections: i.connections.filter((x) => x.variable_id !== id) })) })) })) };
  // The port of an event is a variable only when its target is a running program. A motor starter has ports of its own.
  const mine = new Set(places(doc.model).flatMap((p) => p.resource.program_instances).filter((i) => i.unit_id === unitId).map((i) => i.id));
  return { ...doc, model, studies: doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => e.target_id !== id && !(e.port === id && mine.has(e.target_id))), ...heldOnly(s, (o) => !(o.port === id && mine.has(o.target_id))) })) };
}

/** The lines of a program: its statements, or the IDs of its rungs, so that a breakpoint stays at its line or rung when others come and go. */
export const textOf = (unit: Unit) => (unit.body.language === "st" ? unit.body.text : unit.body.rungs.map((r) => r.id).join("\n"));
export function taskOf(model: Model, id: string | undefined) {
  for (const place of places(model)) {
    const task = place.resource.tasks.find((t) => t.id === id);
    if (task) return { ...place, task, instances: place.resource.program_instances.filter((i) => i.task_id === task.id) };
  }
  return null;
}
export type Runs = Pick<Study, "kind" | "instance_id" | "task_id" | "resource_id">;
/** The programs that a study runs, in their order, with the task that calls them. A study of a CPU has no single task. */
export function runsOf(model: Model, study: Runs) {
  if (study.kind === "controller") return taskOf(model, study.task_id);
  if (study.kind === "resource") { const place = places(model).find((p) => p.resource.id === study.resource_id); return place ? { ...place, task: undefined, instances: place.resource.program_instances } : null; }
  const found = study.instance_id ? instanceOf(model, study.instance_id) : null;
  return found && { controller: found.controller, resource: found.resource, task: found.task, instances: [found.instance] };
}
/** What a study runs, in words, or null when it is gone. */
export function runText(model: Model, study: Study): string | null {
  const found = runsOf(model, study);
  if (found && study.kind === "resource") return `all tasks of ${found.controller.name}${found.controller.resources.length > 1 ? `, ${found.resource.name}` : ""}: ${found.resource.tasks.map((t) => t.name).join(", ")}`;
  return !found ? null : study.kind === "controller" ? `${found.task!.name}, ${found.instances.length} program${found.instances.length === 1 ? "" : "s"}` : found.instances[0]!.name;
}

/** Everything whose value a study can change: tags at inputs, open inputs, and the relay of a motor starter. */
export type Target = { key: string; id: string; port?: string; label: string; type: TypeRef };
export function targetsOf(model: Model, study: Runs): Target[] {
  const found = runsOf(model, study), whole = study.kind !== "scan";
  if (!found) return [];
  const programs = found.instances.map((instance) => ({ instance, unit: model.program_units.find((u) => u.id === instance.unit_id), tagOf: new Map(instance.connections.map((c) => [c.variable_id, c.tag_id])) }));
  const at = (section: Section) => programs.flatMap((p, k) => (p.unit?.variables.filter((v) => v.section === section) ?? []).map((v) => ({ ...p, k, v, tag: p.tagOf.get(v.id) })));
  // An event changes something when one task reads the tag before a program of the same task writes it.
  const outputs = at("output"), inputs = at("input"), writes = new Set(outputs.map((r) => r.tag)), early = (r: { instance: Instance; tag: string | undefined; k: number }) => !outputs.some((w) => w.tag === r.tag && w.instance.task_id === r.instance.task_id && w.k < r.k);
  const mine = model.processes.filter((p) => writes.has(p.wiring.coil)), driven = new Set(mine.flatMap((p) => [p.wiring.contactor_feedback, p.wiring.overload_ok]));
  const rows = new Map<string, Target>();
  // The tags that start tasks come first: often nothing else can start such a task.
  if (study.kind === "resource") for (const task of found.resource.tasks) { const tag = found.resource.tags.find((t) => t.id === task.trigger_tag_id); if (task.kind === "event" && tag && !driven.has(tag.id)) rows.set(tag.id, { key: tag.id, id: tag.id, label: `${tag.name} (starts ${task.name})`, type: tag.type }); }
  // An analog channel gives its tags their values, so what happens outside is a raw value.
  const channels = whole ? found.controller.io_modules.flatMap((m) => m.channels).filter((c) => c.direction === "input" && analog(c)) : [], given = new Set(channels.flatMap((c) => [c.tag_id, c.quality_tag_id ?? null]));
  const used = new Set([...programs.flatMap((p) => p.instance.connections.map((c) => c.tag_id)), ...found.resource.tasks.flatMap((t) => t.trigger_tag_id ?? [])]);
  for (const c of channels) if ([c.tag_id, c.quality_tag_id].some((t) => t && used.has(t))) {
    rows.set(c.id, { key: c.id, id: c.id, label: `${c.name}: raw value`, type: "LREAL" });
    if (c.scaling) rows.set(`${c.id}.value`, { key: `${c.id}.value`, id: c.id, port: "value", label: `${c.name}: value${c.scaling.unit ? ` in ${c.scaling.unit}` : ""}`, type: "LREAL" });
    rows.set(`${c.id}.updates`, { key: `${c.id}.updates`, id: c.id, port: "updates", label: `${c.name}: new values arrive`, type: "BOOL" });
  }
  for (const row of inputs) {
    const { instance, v, tag: id } = row, tag = found.resource.tags.find((t) => t.id === id);
    if (tag ? rows.has(tag.id) || given.has(tag.id) || driven.has(tag.id) || !early(row) : id !== undefined) continue;
    const target: Target = tag ? { key: tag.id, id: tag.id, label: tag.name, type: tag.type } : whole ? { key: `${instance.id}.${v.id}`, id: instance.id, port: v.id, label: `${instance.name}.${v.name} (no tag)`, type: v.type } : { key: v.id, id: v.id, label: `${v.name} (no tag)`, type: v.type };
    rows.set(target.key, target);
  }
  for (const p of mine) for (const [port, text] of [["overload_event", "overload trips"], ["overload_reset", "overload reset pressed"]] as const) rows.set(`${p.id}.${port}`, { key: `${p.id}.${port}`, id: p.id, port, label: `${p.id}: ${text}`, type: "BOOL" });
  return [...rows.values()];
}
/** A first value for an event or an override: TRUE, 0, an empty text or the first name. */
export function firstValue(type: TypeRef, model: Model): unknown {
  const base = baseOf(type, model);
  return base === "BOOL" ? true : base === "STRING" || (typeof base === "object" && "string_length" in base) ? "" : typeof base === "object" && "kind" in base && base.kind === "enumeration" ? base.values[0] : 0;
}
/** One key for a target. No ID holds a ".", so an ID with a port is never taken for another ID. */
export const keyOf = (e: { target_id: string; port?: string }) => (e.port === undefined ? e.target_id : `${e.target_id}.${e.port}`);

/** Studies after the connections of a running program changed. An event stays with its input: a connected one is named by its tag, an open one by
 * the variable, and in a study of a whole task by the running program with the variable as port. */
export function followLinks(studies: Study[], model: Model, before: Instance | undefined, after: Instance): Study[] {
  const inputs = (i: Instance) => model.program_units.find((u) => u.id === i.unit_id)?.variables.filter((v) => v.section === "input") ?? [];
  if (!before || before.unit_id !== after.unit_id) return studies;
  return studies.map((s) => {
    const whole = s.kind !== "scan", cpu = s.kind === "resource" ? runsOf(model, s) : null;
    if (cpu ? !cpu.instances.some((i) => i.id === after.id) : whole ? s.task_id !== after.task_id : s.instance_id !== after.id) return s;
    const target = (i: Instance, v: Variable) => { const tag = i.connections.find((c) => c.variable_id === v.id)?.tag_id; return tag !== undefined ? { target_id: tag } : whole ? { target_id: i.id, port: v.id } : { target_id: v.id }; };
    const key = (e: { target_id: string; port?: string }) => keyOf(e as StudyEvent);
    const others = whole ? (cpu ?? taskOf(model, s.task_id))?.instances.filter((i) => i.id !== after.id) ?? [] : [];
    const still = new Set([...[after, ...others].flatMap((i) => inputs(i).map((v) => key(target(i, v)))), ...(cpu?.resource.tasks.flatMap((t) => t.trigger_tag_id ?? []) ?? [])]);
    const moved = new Map(inputs(after).map((v) => [key(target(before, v)), target(after, v)] as const).filter(([old, now]) => old !== key(now) && !still.has(old)));
    return moved.size ? { ...s, events: s.events.map(({ time_ms, target_id, port, value }) => { const to = moved.get(key({ target_id, ...(port === undefined ? {} : { port }) })); return { time_ms, ...(to ?? { target_id, ...(port === undefined ? {} : { port }) }), value }; }) } : s;
  });
}
/** The same study for one program, for a whole task or for a CPU (`i|id`, `t|id` or `r|id`). Events of open inputs are named in the way of the new kind. */
export function runAs(study: Study, model: Model, choice: string): Study {
  const id = choice.slice(2), { kind: _k, instance_id: _i, task_id: _t, resource_id: _r, costs, limits, restarts, memory, overrides, events, ...rest } = study, whole = !choice.startsWith("i|");
  const owner = study.kind === "scan" ? study.instance_id : undefined, open = new Set(instanceOf(model, owner ?? "")?.unit?.variables.map((v) => v.id) ?? []);
  const turned = events.map((e) => (whole && owner && e.port === undefined && open.has(e.target_id) ? { time_ms: e.time_ms, target_id: owner, port: e.target_id, value: e.value } : !whole && e.port !== undefined && e.target_id === id ? { time_ms: e.time_ms, target_id: e.port, value: e.value } : e));
  return { ...rest, ...(choice.startsWith("r|") ? { kind: "resource", resource_id: id, ...(study.resource_id === id ? { costs: costs ?? [], ...(limits ? { limits } : {}), ...(restarts ? { restarts } : {}), ...(memory ? { memory } : {}) } : { costs: [], limits: [], restarts: [] }) } : whole ? { kind: "controller", task_id: id } : { kind: "scan", instance_id: id }), ...(whole && overrides ? { overrides } : {}), events: turned } as Study;
}
/** Kept values as rows for people: name, type and value. Of a timer or counter its own state counts. The row of a function block only names its type. */
export function keptRows(kept: Kept, nameOf: (instance: string) => string): { name: string; type: string; value: unknown }[] {
  return [...kept.tags.map((t) => ({ name: t.name, type: t.type, value: t.value })), ...kept.programs.flatMap((p) => p.values.filter((v) => "value" in v || v.state).map((v) => ({ name: `${nameOf(p.instance_id)}.${v.path}`, type: v.type, value: v.state ? v.state.block : v.value })))];
}
/** The running program one place earlier or later among the programs of its task. The order of the list is the order of the calls. */
export function moveInstance(resource: Resource, id: string, by: -1 | 1): Resource {
  const rows = [...resource.program_instances], me = rows.findIndex((i) => i.id === id), same = rows.map((_, k) => k).filter((k) => rows[k]!.task_id === rows[me]?.task_id), other = same[same.indexOf(me) + by];
  if (me < 0 || other === undefined) return resource;
  [rows[me], rows[other]] = [rows[other]!, rows[me]!];
  return { ...resource, program_instances: rows };
}
/** What decides a result. Names, descriptions, devices and cards of a controller do not, as on the server. */
export function inputKey(doc: AutomationDoc, studyId: string): string | null {
  const study = doc.studies.find((s) => s.id === studyId);
  if (!study) return null;
  const plain = ({ name: _n, description: _d, ...rest }: Record<string, any>) => rest;
  const { id: _i, name: _s, ...what } = study, m = doc.model;
  const controllers = m.controllers.map((c) => ({ id: c.id, profile: c.profile, resources: c.resources.map((r) => ({ id: r.id, tags: r.tags.map(plain), tasks: r.tasks.map(plain), program_instances: r.program_instances.map(plain) })), channels: c.io_modules.flatMap((x) => x.channels.filter(analog).map(plain)) }));
  return JSON.stringify([m.data_types, m.program_units, controllers, m.processes, what]);
}

/** Blocks that the service offers. A project gets a copy of their units. */
export type Library = { library_id: string; version: string; blocks: { name: string; about: string; types: string[]; units: string[] }[]; data_types: DataType[]; program_units: Unit[] };
/** Puts a block into the project, with the types and units that it needs and the project does not have yet. */
export function addBlock(doc: AutomationDoc, library: Library, name: string): AutomationDoc | Error {
  const block = library.blocks.find((b) => b.name === name)!, here = allIds(doc.model), missing = <T extends { id: string; name: string }>(rows: T[], names: string[]) => rows.filter((r) => names.includes(r.name) && !here.has(r.id));
  return merge(doc, { ...EMPTY_AUTOMATION.model, data_types: missing(library.data_types, block.types), program_units: missing(library.program_units, block.units) }, []);
}
/** Adds an imported model to a project that may hold others already. */
export function merge(doc: AutomationDoc, model: Model, studies: Study[]): AutomationDoc | Error {
  const here = allIds(doc.model), clash = [...allIds(model)].find((id) => here.has(id));
  if (clash) return new Error(`This project already has an element with the ID ${clash}. Import the file into a new project`);
  const names = new Set([...doc.model.program_units, ...doc.model.data_types].map((u) => u.name.toUpperCase())), twice = [...model.program_units, ...model.data_types].find((u) => names.has(u.name.toUpperCase()));
  if (twice) return new Error(`This project already has a program or type with the name ${twice.name}`);
  const m = doc.model, taken = new Set(doc.studies.map((s) => s.id));
  const own = studies.map((s) => { let id = s.id; for (let n = 2; taken.has(id); n += 1) id = `${s.id}-${n}`; taken.add(id); return { ...s, id }; });
  return { ...doc, studies: [...doc.studies, ...own], model: { ...m, data_types: [...m.data_types, ...model.data_types], program_units: [...m.program_units, ...model.program_units], controllers: [...m.controllers, ...model.controllers], devices: [...m.devices, ...model.devices], processes: [...m.processes, ...model.processes] } };
}
/** Value of a signal at a time, from its list of changes. */
export function valueAt(changes: [number, unknown][], time: number): unknown {
  let low = 0, high = changes.length - 1;
  while (low < high) { const middle = (low + high + 1) >> 1; if (changes[middle]![0] <= time) low = middle; else high = middle - 1; }
  return changes[low]?.[1];
}
