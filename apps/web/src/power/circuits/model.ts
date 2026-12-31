/** Circuits in the browser: types of CC-24 and every change of a drawing as a function from the old circuit to the new one. */
import type { SimulationDiagramV1, SimulationModelV1 } from "@quantic/contracts";

export type Model = SimulationModelV1;
export type System = Model["systems"][number];
export type Element = System["elements"][number];
export type Value = NonNullable<Element["parameters"]>[string];
export type Line = NonNullable<System["lines"]>[number];
export type Node = NonNullable<System["nodes"]>[number];
export type End = { element: string; port: string };
export type Parameter = NonNullable<Model["parameters"]>[number];
export type Solver = Model["solver"];
export type Diagram = SimulationDiagramV1;
export type Sheet = Diagram["sheets"][number];
export type Sym = Sheet["symbols"][number];
export type Circuit = { model: Model; diagram: Diagram };
export type CircuitsDoc = { schema_version: "1.0.0"; circuits: Circuit[] };
export type PortKind = "input" | "output" | "electrical" | "rotational" | "digital";
export type Port = { id: string; kind: PortKind };
export type FieldKind = "real" | "integer" | "logical" | "vector" | "matrix" | "choice" | "text" | "time" | "any";
export type Field = { name: string; unit: string; kind: FieldKind; required: boolean; help: string; default?: unknown; default_text?: string; low?: number; high?: number; above?: number; below?: number; choices?: string[] };
/** One row of the engine's catalogue. `shaped` says that the ports follow from the fields. */
export type Kind = { type: string; title: string; group: string; signal: boolean; ports: Port[]; shaped: boolean; fields: Field[]; equation: string; fidelity: string };

export const EMPTY_CIRCUITS: CircuitsDoc = { schema_version: "1.0.0", circuits: [] };
export const ID = /^[A-Za-z0-9_][A-Za-z0-9_ .-]{0,119}$/, NAME = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;
export const endKey = (e: End) => `${e.element}/${e.port}`;
const same = (a: End, b: End) => a.element === b.element && a.port === b.port;

export function freshId(taken: Set<string>, wish: string) {
  if (!taken.has(wish)) return wish;
  const [, stem, last] = /^(.*?)(\d*)$/.exec(wish)!;
  for (let n = last ? Number(last) + 1 : 2; ; n += 1) if (!taken.has(`${stem}${n}`)) return `${stem}${n}`;
}
/** Lines are numbered from 0, so the same drawing made in the same order has the same IDs and the same fingerprint. */
const freshLine = (s: System) => { const taken = new Set([...(s.lines ?? []), ...(s.nodes ?? [])].map((l) => l.id)); for (let n = 0; ; n += 1) if (!taken.has(`l${n}`)) return `l${n}`; };

// Circuits of the document -------------------------------------------------------------
export function newCircuit(doc: CircuitsDoc, name: string): Circuit {
  const wish = name.normalize("NFKD").replace(/[^A-Za-z0-9_.-]+/g, "-").replace(/^[^A-Za-z0-9]+|-+$/g, "").slice(0, 60).toLowerCase() || "circuit";
  const id = freshId(new Set(doc.circuits.map((c) => c.model.model_id)), wish);
  return {
    model: { schema_version: "1.0.0", model_id: id, name, parameters: [], root_system: "main", systems: [{ id: "main", elements: [], lines: [] }], solver: { method: "rk45", stop_s: 10 } },
    diagram: { schema_version: "1.0.0", model_id: id, sheets: [{ system: "main", symbols: [] }] },
  };
}
export const put = (doc: CircuitsDoc, id: string, next: Circuit | null): CircuitsDoc => ({ ...doc, circuits: next === null ? doc.circuits.filter((c) => c.model.model_id !== id) : doc.circuits.map((c) => (c.model.model_id === id ? next : c)) });
export function copyCircuit(doc: CircuitsDoc, c: Circuit): Circuit {
  const id = freshId(new Set(doc.circuits.map((x) => x.model.model_id)), `${c.model.model_id}-copy`);
  return { model: { ...c.model, model_id: id, name: `${c.model.name} copy` }, diagram: { ...c.diagram, model_id: id } };
}
/** A model from a file: a model of CC-24, or a model together with its drawing. */
export function fromFile(doc: CircuitsDoc, value: unknown): Circuit {
  const v = value as Record<string, any> | null, model = (v?.model ?? v) as Model | null;
  if (!model || typeof model !== "object" || !Array.isArray(model.systems) || typeof model.model_id !== "string") throw new Error("This file holds no simulation model: it needs model_id and systems");
  const id = freshId(new Set(doc.circuits.map((c) => c.model.model_id)), model.model_id.replace(/[^A-Za-z0-9_.-]+/g, "-"));
  return { model: { ...model, model_id: id }, diagram: v?.diagram ? { ...v.diagram, model_id: id } : { schema_version: "1.0.0", model_id: id, sheets: [] } };
}

// One sheet ------------------------------------------------------------------------------
export const systemOf = (c: Circuit, id = c.model.root_system): System => c.model.systems.find((s) => s.id === id)!;
export const sheetOf = (c: Circuit, id = c.model.root_system): Sheet => c.diagram.sheets.find((s) => s.system === id) ?? { system: id, symbols: [] };
function change(c: Circuit, system: string, next: Partial<System> | null, sheet: Partial<Sheet> | null): Circuit {
  const old = sheetOf(c, system), sheets = c.diagram.sheets.some((s) => s.system === system) ? c.diagram.sheets : [...c.diagram.sheets, old];
  return {
    model: next ? { ...c.model, systems: c.model.systems.map((s) => (s.id === system ? { ...s, ...next } : s)) as Model["systems"] } : c.model,
    diagram: sheet ? { ...c.diagram, sheets: sheets.map((s) => (s.system === system ? { ...s, ...sheet } : s)) } : c.diagram,
  };
}
export function addElement(c: Circuit, system: string, type: string, x: number, y: number, more: Partial<Element> = {}): { circuit: Circuit; id: string } {
  const s = systemOf(c, system), id = freshId(new Set(s.elements.map((e) => e.id)), more.id ?? type);
  return { id, circuit: change(c, system, { elements: [...s.elements, { type, parameters: {}, ...more, id }] }, { symbols: [...sheetOf(c, system).symbols, { element: id, x, y }] }) };
}
export function removeParts(c: Circuit, system: string, elements: Set<string>, wires: Set<string> = new Set()): Circuit {
  const s = systemOf(c, system), gone = (e: End) => elements.has(e.element);
  const lines = (s.lines ?? []).flatMap((l) => { const to = l.to.filter((e) => !gone(e) && !wires.has(endKey(e))); return gone(l.from) || !to.length ? [] : [to.length === l.to.length ? l : { ...l, to: to as Line["to"] }]; });
  const nodes = s.nodes?.map((n) => ({ ...n, terminals: n.terminals.filter((e) => !gone(e) && !wires.has(endKey(e))) })).filter((n) => n.terminals.length > 1);
  const kept = new Set([...lines, ...(nodes ?? [])].map((l) => l.id)), sheet = sheetOf(c, system);
  const next = change(c, system, { elements: s.elements.filter((e) => !elements.has(e.id)), lines, ...(nodes ? { nodes } : {}) }, { symbols: sheet.symbols.filter((x) => !elements.has(x.element)), ...(sheet.routes ? { routes: sheet.routes.filter((r) => kept.has(r.connection)) } : {}) });
  return next.model.record && system === next.model.root_system ? { ...next, model: { ...next.model, record: next.model.record.filter((r) => r.system_path || !elements.has(r.element)) } } : next;
}
/** Joins an output with an input. The reason is given when that is not possible. */
export function connect(c: Circuit, system: string, a: End & { kind: PortKind }, b: End & { kind: PortKind }): Circuit | string {
  const s = systemOf(c, system), [from, to] = a.kind === "input" ? [b, a] : [a, b], signal = (k: PortKind) => k === "input" || k === "output";
  if (same(a, b)) return "A port cannot be joined to itself";
  if (signal(a.kind) !== signal(b.kind)) return "A signal and a physical terminal cannot be joined. A sensor or a controlled source is the bridge between them";
  if (!signal(a.kind)) return "Terminals of circuit parts are joined on a schematic sheet";
  if (from.kind === "input") return "Two inputs cannot be joined. One of them needs a line from an output";
  if (to.kind === "output") return "Two outputs cannot be joined, because each of them sets its own value. Use a sum to add them";
  const held = (s.lines ?? []).find((l) => l.to.some((e) => same(e, to)));
  if (held) return `Input ${to.port} of ${to.element} already has a line from ${held.from.element}. Delete that line first`;
  const target = { element: to.element, port: to.port }, old = (s.lines ?? []).find((l) => same(l.from, from));
  const lines = old ? s.lines!.map((l) => (l === old ? { ...l, to: [...l.to, target] as Line["to"] } : l)) : [...(s.lines ?? []), { id: freshLine(s), from: { element: from.element, port: from.port }, to: [target] as Line["to"] }];
  return change(c, system, { lines }, null);
}
/** An element with new fields or a new name. Lines to ports that no longer exist go with it: ask `lostWires` first. */
export function replaceElement(c: Circuit, system: string, id: string, next: Element, ports: Port[]): Circuit {
  const cut = new Set(lostWires(c, system, id, ports).map(endKey)), known = new Set(ports.map((p) => p.id));
  let out = removeParts(c, system, new Set(), cut);
  const s = systemOf(out, system), rename = <T extends End>(e: T): T => (e.element === id ? { ...e, element: next.id } : e);
  out = change(out, system, {
    elements: s.elements.map((e) => (e.id === id ? next : e)),
    lines: (s.lines ?? []).filter((l) => l.from.element !== id || known.has(l.from.port)).map((l) => ({ ...l, from: rename(l.from), to: l.to.map(rename) as Line["to"] })),
    ...(s.nodes ? { nodes: s.nodes.map((n) => ({ ...n, terminals: n.terminals.map(rename) })) } : {}),
  }, { symbols: sheetOf(out, system).symbols.map((x) => (x.element === id ? { ...x, element: next.id } : x)) });
  return out.model.record && system === out.model.root_system ? { ...out, model: { ...out.model, record: out.model.record.map((r) => (r.system_path ? r : rename(r))) } } : out;
}
/** Input ends whose line goes away when element `id` has only `ports`. */
export function lostWires(c: Circuit, system: string, id: string, ports: Port[]): End[] {
  const known = new Set(ports.map((p) => p.id)), s = systemOf(c, system);
  return [...(s.lines ?? []).flatMap((l) => (l.from.element === id && !known.has(l.from.port) ? l.to : l.to.filter((e) => e.element === id && !known.has(e.port)))), ...(s.nodes ?? []).flatMap((n) => n.terminals.filter((e) => e.element === id && !known.has(e.port)))];
}
export const place = (c: Circuit, system: string, symbols: Sym[]) => { const by = new Map(symbols.map((s) => [s.element, s])), old = sheetOf(c, system).symbols, have = new Set(old.map((s) => s.element)); return change(c, system, null, { symbols: [...old.map((s) => by.get(s.element) ?? s), ...symbols.filter((s) => !have.has(s.element))] }); };

// Copy and paste -------------------------------------------------------------------------
export type Clip = { elements: Element[]; symbols: Sym[]; lines: Line[] };
export function clip(c: Circuit, system: string, ids: Set<string>, symbols: Sym[]): Clip {
  const s = systemOf(c, system);
  return { elements: s.elements.filter((e) => ids.has(e.id)), symbols: symbols.filter((x) => ids.has(x.element)), lines: (s.lines ?? []).flatMap((l) => { const to = l.to.filter((e) => ids.has(e.element)); return ids.has(l.from.element) && to.length ? [{ ...l, to: to as Line["to"] }] : []; }) };
}
export function paste(c: Circuit, system: string, what: Clip, dx: number, dy: number): { circuit: Circuit; ids: string[] } {
  const names = new Map<string, string>();
  let out = c;
  for (const e of what.elements) {
    const at = what.symbols.find((x) => x.element === e.id) ?? { x: 0, y: 0 };
    const added = addElement(out, system, e.type, at.x + dx, at.y + dy, structuredClone(e));
    names.set(e.id, added.id);
    out = place(added.circuit, system, [{ ...at, element: added.id, x: at.x + dx, y: at.y + dy }]);
  }
  const name = (e: End) => ({ ...e, element: names.get(e.element)! });
  for (const l of what.lines) { const s = systemOf(out, system); out = change(out, system, { lines: [...(s.lines ?? []), { ...l, id: freshLine(s), from: name(l.from), to: l.to.map(name) as Line["to"] }] }, null); }
  return { circuit: out, ids: [...names.values()] };
}

// Values as text ---------------------------------------------------------------------------
const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;
export function valueText(v: unknown): string {
  if (v === undefined || v === null) return "";
  if (Array.isArray(v)) return v.some(Array.isArray) ? `[${v.map((r) => (Array.isArray(r) ? r.map(valueText).join(" ") : valueText(r))).join("; ")}]` : `[${v.map(valueText).join(" ")}]`;
  if (typeof v === "object") return "value" in v && "unit" in v ? `${valueText(v.value)} ${String(v.unit)}` : JSON.stringify(v);
  return v === true ? "true" : v === false ? "false" : String(v);
}
/** What the user typed as a value of the contract: a number, a number with its unit, or an expression. Empty text means the default. */
export function parseValue(field: Pick<Field, "kind">, text: string): Value | undefined {
  const t = text.trim();
  if (!t) return undefined;
  if (field.kind === "choice" || field.kind === "text") return text;
  if (field.kind === "logical" && (t === "true" || t === "false")) return t === "true";
  if (NUMBER.test(t) && Number.isFinite(Number(t))) return Number(t);
  const [, number, unit] = /^(\S+)\s+([A-Za-z%µ][^\s=]*)$/.exec(t) ?? [];
  return number && unit && NUMBER.test(number) ? { value: Number(number), unit } : t;
}
/** What can be said about a plain number without the engine. Expressions are checked by the service. */
export function limitFault(field: Field, v: Value | undefined): string | null {
  if (v === undefined) return field.required ? "A value is needed" : null;
  if (typeof v !== "number") return null;
  if (field.kind === "integer" && !Number.isInteger(v)) return "A whole number";
  if (field.low !== undefined && v < field.low) return `At least ${field.low}`;
  if (field.high !== undefined && v > field.high) return `At most ${field.high}`;
  if (field.above !== undefined && v <= field.above) return `Greater than ${field.above}`;
  if (field.below !== undefined && v >= field.below) return `Less than ${field.below}`;
  return null;
}
export const words = (name: string) => { const t = name.replaceAll("_", " "); return t[0]!.toUpperCase() + t.slice(1); };
export function limitsText(f: Field) {
  const low = f.above !== undefined ? `greater than ${f.above}` : f.low !== undefined ? `at least ${f.low}` : "", high = f.below !== undefined ? `less than ${f.below}` : f.high !== undefined ? `at most ${f.high}` : "";
  return [low, high].filter(Boolean).join(", ");
}

/** Everything that decides a result, for the question whether a run is still current. Names and the drawing do not count. */
const keys = new WeakMap<Model, string>();
export function inputKey(model: Model) {
  if (!keys.has(model)) keys.set(model, JSON.stringify(plain(model)));
  return keys.get(model)!;
}
function plain(v: unknown): unknown {
  if (Array.isArray(v)) {
    const rows = v.map(plain), key = (r: any) => (r && typeof r === "object" && "id" in r ? r.id : null);
    return rows.length && rows.every((r) => typeof key(r) === "string") ? [...rows].sort((a, b) => (key(a) < key(b) ? -1 : 1))
      : rows.length && rows.every((r: any) => r && typeof r === "object" && Object.keys(r).sort().join() === "element,port") ? [...rows].sort((a: any, b: any) => (endKey(a) < endKey(b) ? -1 : 1)) : rows;
  }
  if (!v || typeof v !== "object") return v;
  const named = "value" in v && "name" in v;
  return Object.fromEntries(Object.entries(v).filter(([k]) => k !== "description" && (k !== "name" || named)).sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, x]) => [k, plain(x)]));
}
/** The library: every word of the search is in the name, type, group or equation. Names that begin with the text come first. */
export function search(kinds: Kind[], text: string): Kind[] {
  const whole = text.trim().toLowerCase(), wanted = whole.split(/\s+/).filter(Boolean);
  const rank = (k: Kind) => { const t = k.title.toLowerCase(); return t.startsWith(whole) ? 0 : wanted.every((w) => t.includes(w)) ? 1 : k.type.includes(whole) ? 2 : 3; };
  const found = kinds.filter((k) => { const all = `${k.title} ${k.type} ${k.group} ${k.equation}`.toLowerCase(); return wanted.every((w) => all.includes(w)); });
  return wanted.length ? found.map((k) => [rank(k), k] as const).sort((a, b) => a[0] - b[0]).map(([, k]) => k) : found;
}
