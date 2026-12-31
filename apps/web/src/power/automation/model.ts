/** The PLC part of a project: CC-22 model and its studies. Only pure functions; the document itself lives in the workbench. */
export type Simple = string | { string_length: number };
export type TypeRef = Simple | { array: { low: number; high: number }[]; of: Simple };
export type Section = "input" | "output" | "in_out" | "internal" | "temporary" | "external";
export type Variable = { id: string; name: string; section: Section; type: TypeRef; initial?: unknown; constant?: boolean; retain?: boolean; unit?: string; description?: string };
export type Unit = { id: string; name: string; kind: "program" | "function" | "function_block"; variables: Variable[]; body: { language: "st"; text: string }; return_type?: TypeRef; description?: string };
export type DataType = { id: string; name: string; description?: string } & ({ kind: "enumeration"; values: string[]; initial?: string } | { kind: "structure"; fields: { name: string; type: TypeRef; initial?: unknown; unit?: string }[] } | { kind: "alias"; type: TypeRef; initial?: unknown });
export type Tag = { id: string; name: string; type: TypeRef; initial?: unknown; retain?: boolean; unit?: string; description?: string };
export type Task = { id: string; name: string; kind: "cyclic" | "event"; period_ms?: number; trigger_tag_id?: string; priority: number; watchdog_ms?: number };
export type Instance = { id: string; name: string; unit_id: string; task_id: string; connections: { variable_id: string; tag_id: string }[] };
export type Resource = { id: string; name: string; tags: Tag[]; tasks: Task[]; program_instances: Instance[] };
export type Controller = { id: string; name: string; profile: { profile_id: string; version: string }; resources: Resource[]; io_modules: { id: string; name: string; channels: { id: string; name: string; direction: string; signal: string; tag_id: string | null }[] }[] };
export type Process = { id: string; kind: "motor_starter"; wiring: { coil: string; contactor_feedback: string; overload_ok: string }; initial: { contactor_closed: boolean; overload_tripped: boolean } };
export type Model = { schema_version: string; project_id: string; name: string; data_types: DataType[]; program_units: Unit[]; controllers: Controller[]; devices: { id: string; label: string; tag_ids: string[] }[]; processes: Process[] };
export type StudyEvent = { time_ms: number; target_id: string; port?: string; value: unknown };
export type Study = { id: string; name: string; kind: "scan"; instance_id: string; duration_ms: number; detail_from_ms: number; events: StudyEvent[] };
export type AutomationDoc = { schema_version: string; model: Model; studies: Study[] };
export type Profile = { profile_id: string; version: string; name?: string; types: string[]; library: { blocks: string[]; functions?: string[] } } & Record<string, any>;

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

/** Deletes a tag with its connections, channels and events. A motor starter needs its tags, so it is named instead. */
export function removeTag(doc: AutomationDoc, id: string): AutomationDoc | Error {
  const user = doc.model.processes.find((p) => Object.values(p.wiring).includes(id));
  if (user) return new Error(`The motor starter ${user.id} is wired to this tag. Change the starter first`);
  const task = places(doc.model).flatMap((p) => p.resource.tasks).find((t) => t.trigger_tag_id === id);
  if (task) return new Error(`Task ${task.name} starts with this tag. Change the task first`);
  const controllers = doc.model.controllers.map((c) => ({ ...c, io_modules: c.io_modules.map((m) => ({ ...m, channels: m.channels.map((x) => (x.tag_id === id ? { ...x, tag_id: null } : x)) })),
    resources: c.resources.map((r) => ({ ...r, tags: without(r.tags, id), program_instances: r.program_instances.map((i) => ({ ...i, connections: i.connections.filter((x) => x.tag_id !== id) })) })) }));
  const devices = doc.model.devices.map((d) => ({ ...d, tag_ids: d.tag_ids.filter((t) => t !== id) }));
  return { ...doc, model: { ...doc.model, controllers, devices }, studies: doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => e.target_id !== id) })) };
}
/** Deletes a variable of a program unit with its connections and events. */
export function removeVariable(doc: AutomationDoc, unitId: string, id: string): AutomationDoc {
  const model = { ...doc.model, program_units: doc.model.program_units.map((u) => (u.id === unitId ? { ...u, variables: without(u.variables, id) } : u)),
    controllers: doc.model.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => ({ ...r, program_instances: r.program_instances.map((i) => ({ ...i, connections: i.connections.filter((x) => x.variable_id !== id) })) })) })) };
  return { ...doc, model, studies: doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => e.target_id !== id) })) };
}

/** Everything whose value a study can change: tags at inputs, open inputs, and the relay of a motor starter. */
export type Target = { key: string; id: string; port?: string; label: string; type: TypeRef };
export function targetsOf(model: Model, instanceId: string): Target[] {
  const found = instanceOf(model, instanceId);
  if (!found?.unit) return [];
  const { instance, unit, resource } = found, tagOf = new Map(instance.connections.map((c) => [c.variable_id, c.tag_id]));
  const coils = new Set(unit.variables.filter((v) => v.section === "output").map((v) => tagOf.get(v.id)));
  const mine = model.processes.filter((p) => coils.has(p.wiring.coil)), driven = new Set(mine.flatMap((p) => [p.wiring.contactor_feedback, p.wiring.overload_ok]));
  const rows = new Map<string, Target>();
  for (const v of unit.variables.filter((x) => x.section === "input")) {
    const tag = resource.tags.find((t) => t.id === tagOf.get(v.id));
    if (tag ? driven.has(tag.id) : tagOf.has(v.id)) continue;
    const target = tag ? { key: tag.id, id: tag.id, label: tag.name, type: tag.type } : { key: v.id, id: v.id, label: `${v.name} (no tag)`, type: v.type };
    rows.set(target.key, target);
  }
  for (const p of mine) for (const [port, text] of [["overload_event", "overload trips"], ["overload_reset", "overload reset pressed"]] as const) rows.set(`${p.id}|${port}`, { key: `${p.id}|${port}`, id: p.id, port, label: `${p.id}: ${text}`, type: "BOOL" });
  return [...rows.values()];
}
export const keyOf = (e: StudyEvent) => (e.port === undefined ? e.target_id : `${e.target_id}|${e.port}`);

/** Studies of a running program after its connections changed. An event stays with its input: an open input is named by the variable, a connected one by its tag. */
export function followLinks(studies: Study[], unit: Unit | undefined, before: Instance | undefined, after: Instance): Study[] {
  if (!unit || !before || before.unit_id !== after.unit_id) return studies;
  const name = (i: Instance, v: Variable) => i.connections.find((c) => c.variable_id === v.id)?.tag_id ?? v.id, inputs = unit.variables.filter((v) => v.section === "input");
  const still = new Set(inputs.map((v) => name(after, v))), moved = new Map(inputs.map((v) => [name(before, v), name(after, v)] as const).filter(([a, b]) => a !== b && !still.has(a)));
  return moved.size ? studies.map((s) => (s.instance_id === after.id ? { ...s, events: s.events.map((e) => (e.port === undefined && moved.has(e.target_id) ? { ...e, target_id: moved.get(e.target_id)! } : e)) } : s)) : studies;
}
/** What decides a result. Names, descriptions, devices and cards of a controller do not, as on the server. */
export function inputKey(doc: AutomationDoc, studyId: string): string | null {
  const study = doc.studies.find((s) => s.id === studyId);
  if (!study) return null;
  const plain = ({ name: _n, description: _d, ...rest }: Record<string, any>) => rest;
  const { id: _i, name: _s, ...what } = study, m = doc.model;
  const controllers = m.controllers.map((c) => ({ id: c.id, profile: c.profile, resources: c.resources.map((r) => ({ id: r.id, tags: r.tags.map(plain), tasks: r.tasks.map(plain), program_instances: r.program_instances.map(plain) })) }));
  return JSON.stringify([m.data_types, m.program_units, controllers, m.processes, what]);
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
