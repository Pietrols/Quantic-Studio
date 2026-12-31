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
/** `way` is "out" for a logic terminal that only drives. */
export type Port = { id: string; kind: PortKind; way?: "out" };
export type FieldKind = "real" | "integer" | "logical" | "vector" | "matrix" | "choice" | "text" | "time" | "any";
export type Field = { name: string; unit: string; kind: FieldKind; required: boolean; help: string; default?: unknown; default_text?: string; low?: number; high?: number; above?: number; below?: number; choices?: string[] };
/** One row of the engine's catalogue. `shaped` says that the ports follow from the fields. */
export type Kind = { type: string; title: string; group: string; signal: boolean; ports: Port[]; shaped: boolean; fields: Field[]; equation: string; fidelity: string; typical?: Record<string, number> };

export const EMPTY_CIRCUITS: CircuitsDoc = { schema_version: "1.0.0", circuits: [] };
export const ID = /^[A-Za-z0-9_][A-Za-z0-9_ .-]{0,119}$/, NAME = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;
export const endKey = (e: End) => `${e.element}/${e.port}`;
const same = (a: End, b: End) => a.element === b.element && a.port === b.port;

export function freshId(taken: Set<string>, wish: string) {
  if (!taken.has(wish)) return wish;
  const [, stem, last] = /^(.*?)(\d*)$/.exec(wish)!;
  for (let n = last ? Number(last) + 1 : 2; ; n += 1) if (!taken.has(`${stem}${n}`)) return `${stem}${n}`;
}
const linked = (s: System) => new Set([...(s.lines ?? []), ...(s.nodes ?? [])].map((l) => l.id));
/** Lines are numbered from 0, so the same drawing made in the same order has the same IDs and the same fingerprint. */
const freshLine = (s: System) => { const taken = linked(s); for (let n = 0; ; n += 1) if (!taken.has(`l${n}`)) return `l${n}`; };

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
  const nodes = s.nodes?.map((n) => { const terminals = n.terminals.filter((e) => !gone(e) && !wires.has(endKey(e))); return terminals.length === n.terminals.length ? n : { ...n, terminals }; }).filter(keeps);
  const kept = new Set([...lines, ...(nodes ?? [])].map((l) => l.id)), sheet = sheetOf(c, system);
  const next = change(c, system, { elements: s.elements.filter((e) => !elements.has(e.id)), lines, ...(nodes ? { nodes } : {}) }, { symbols: sheet.symbols.filter((x) => !elements.has(x.element)), ...(sheet.routes ? { routes: sheet.routes.filter((r) => kept.has(r.connection)) } : {}) });
  const kept_ = next.model.record && system === next.model.root_system ? { ...next, model: { ...next.model, record: next.model.record.filter((r) => (r.system_path ?? next.model.root_system) !== next.model.root_system || !elements.has(r.element)) } } : next;
  return withoutOrphans(kept_);
}
/** Sheets that no block shows any more go with the last block that did. */
function withoutOrphans(c: Circuit): Circuit {
  const used = new Set([c.model.root_system]);
  for (const id of used) for (const e of systemOf(c, id)?.elements ?? []) if (e.system) used.add(e.system);
  return c.model.systems.every((s) => used.has(s.id)) ? c : { model: { ...c.model, systems: c.model.systems.filter((s) => used.has(s.id)) as Model["systems"] }, diagram: { ...c.diagram, sheets: c.diagram.sheets.filter((s) => used.has(s.system)) } };
}
/** Joins an output with an input. The reason is given when that is not possible. */
export function connect(c: Circuit, system: string, a: End & { kind: PortKind }, b: End & { kind: PortKind }): Circuit | string {
  const s = systemOf(c, system), [from, to] = a.kind === "input" ? [b, a] : [a, b], signal = (k: PortKind) => k === "input" || k === "output";
  if (same(a, b)) return "A port cannot be joined to itself";
  if (signal(a.kind) !== signal(b.kind)) return "A signal and a physical terminal cannot be joined. A sensor or a controlled source is the bridge between them";
  if (!signal(a.kind)) return joinTerminals(c, system, a, b);
  if (from.kind === "input") return "Two inputs cannot be joined. One of them needs a line from an output";
  if (to.kind === "output") return "Two outputs cannot be joined, because each of them sets its own value. Use a sum to add them";
  const held = (s.lines ?? []).find((l) => l.to.some((e) => same(e, to)));
  if (held) return `Input ${to.port} of ${to.element} already has a line from ${held.from.element}. Delete that line first`;
  const target = { element: to.element, port: to.port }, old = (s.lines ?? []).find((l) => same(l.from, from));
  const lines = old ? s.lines!.map((l) => (l === old ? { ...l, to: [...l.to, target] as Line["to"] } : l)) : [...(s.lines ?? []), { id: freshLine(s), from: { element: from.element, port: from.port }, to: [target] as Line["to"] }];
  return change(c, system, { lines }, null);
}
// Nets -------------------------------------------------------------------------------------
/** A net that nobody named has a number. It goes when fewer than two terminals are left; a named one stays with a single terminal. */
export const numbered = (id: string) => /^n\d+$/.test(id);
const keeps = (n: Node) => n.terminals.length > (numbered(n.id) ? 1 : 0);
export const nodeAt = (s: System, e: End) => s.nodes?.find((n) => n.terminals.some((t) => same(t, e)));
const freshNode = (s: System) => { const taken = linked(s); for (let n = 1; ; n += 1) if (!taken.has(`n${n}`)) return `n${n}`; };
const physical = (k: PortKind): Node["kind"] => k as Node["kind"];
const KINDS_TEXT: Record<string, string> = { electrical: "an electrical terminal", rotational: "a shaft", digital: "a logic terminal" };
function withNodes(c: Circuit, system: string, nodes: Node[], renamed: Map<string, string> = new Map()): Circuit {
  const sheet = sheetOf(c, system), live = new Set(nodes.map((n) => n.id)), lines = new Set(systemOf(c, system).lines?.map((l) => l.id));
  const routes = sheet.routes?.map((r) => ({ ...r, connection: renamed.get(r.connection) ?? r.connection })).filter((r, k, all) => (live.has(r.connection) || lines.has(r.connection)) && all.findIndex((x) => x.connection === r.connection) === k);
  return change(c, system, { nodes }, routes ? { routes } : null);
}
export function joinTerminals(c: Circuit, system: string, a: End & { kind: PortKind }, b: End & { kind: PortKind }): Circuit | string {
  if (a.kind !== b.kind) return `${KINDS_TEXT[a.kind]} and ${KINDS_TEXT[b.kind]} cannot be joined`.replace(/^./, (x) => x.toUpperCase()) + (a.kind === "digital" || b.kind === "digital" ? ". A pin between logic and circuit is the bridge" : ". A machine is the bridge");
  const s = systemOf(c, system), x = nodeAt(s, a), y = nodeAt(s, b), ends = [a, b].map(({ element, port }) => ({ element, port }));
  if (x && x === y) return `${a.element} and ${b.element} are on net ${x.id} already`;
  if (x && y) {
    if (!numbered(x.id) && !numbered(y.id)) return `Nets ${x.id} and ${y.id} both have a name. Give one of them the name of the other`;
    // The name that somebody gave stays; of two numbers the lower one.
    const first = !numbered(x.id) || (numbered(y.id) && Number(x.id.slice(1)) < Number(y.id.slice(1))), [keep, go] = first ? [x, y] : [y, x];
    return withNodes(c, system, s.nodes!.filter((n) => n !== go).map((n) => (n === keep ? { ...n, terminals: [...n.terminals, ...go.terminals] } : n)), new Map([[go.id, keep.id]]));
  }
  const held = x ?? y;
  return withNodes(c, system, held ? s.nodes!.map((n) => (n === held ? { ...n, terminals: [...n.terminals, ends[x ? 1 : 0]!] } : n)) : [...(s.nodes ?? []), { id: freshNode(s), kind: physical(a.kind), terminals: ends }]);
}
/** Gives the net at a terminal a name. A name that exists joins the two nets: this is what a label does. No text gives it a number again. */
export function nameNet(c: Circuit, system: string, end: End & { kind: PortKind }, name: string): Circuit | string {
  const s = systemOf(c, system), here = nodeAt(s, end), wish = name.trim(), other = wish && s.nodes?.find((n) => n.id === wish && n !== here), terminal = { element: end.element, port: end.port };
  if (wish && !ID.test(wish)) return "Letters, digits, spaces, dots and dashes, beginning with a letter or digit";
  if (here && here.id === wish) return c;
  if (wish && s.lines?.some((l) => l.id === wish)) return "A signal line has this name";
  if (other) {
    if (other.kind !== end.kind) return `Net ${wish} joins ${KINDS_TEXT[other.kind]}s, and this is ${KINDS_TEXT[end.kind]}`;
    return withNodes(c, system, s.nodes!.filter((n) => n !== here).map((n) => (n === other ? { ...n, terminals: [...n.terminals, ...(here ? here.terminals : [terminal])] } : n)), here ? new Map([[here.id, wish]]) : undefined);
  }
  if (numbered(wish)) return `${wish} is a number that the drawing gives by itself. Choose another name`;
  if (!here) return wish ? withNodes(c, system, [...(s.nodes ?? []), { id: wish, kind: physical(end.kind), terminals: [terminal] }]) : c;
  const id = wish || freshNode(s);
  return withNodes(c, system, s.nodes!.map((n) => (n === here ? { ...n, id } : n)).filter(keeps), new Map([[here.id, id]]));
}
/** A net without points in its route is drawn as labels at its terminals. The contract has no other place for this, and a route without points means nothing else. */
export const labelled = (sheet: Sheet, id: string) => !!sheet.routes?.some((r) => r.connection === id && !r.points.length);
export function showNet(c: Circuit, system: string, id: string, labels: boolean): Circuit {
  const sheet = sheetOf(c, system), rest = (sheet.routes ?? []).filter((r) => r.connection !== id);
  return labelled(sheet, id) === labels ? c : change(c, system, null, { routes: labels ? [...rest, { connection: id, points: [] }] : rest });
}
/** Pins of a part with the same letters and a number, such as d0 to d7. */
export function groups(ports: Port[]): { stem: string; pins: { n: number; port: Port }[] }[] {
  const by = new Map<string, { n: number; port: Port }[]>();
  for (const port of ports) { const m = /^(.*?)(\d+)$/.exec(port.id); if (m && port.kind !== "input" && port.kind !== "output") by.set(m[1]!, [...(by.get(m[1]!) ?? []), { n: Number(m[2]), port }]); }
  return [...by].filter(([, pins]) => pins.length > 1).map(([stem, pins]) => ({ stem, pins: pins.sort((a, b) => a.n - b.n) }));
}
/** Joins pin after pin of two groups with nets NAME0, NAME1 and so on, shown as labels. */
export function joinBus(c: Circuit, system: string, a: End[], b: End[], kind: PortKind, name: string): Circuit | string {
  let out = c;
  for (let k = 0; k < Math.min(a.length, b.length); k += 1) for (const end of [a[k]!, b[k]!]) {
    const next = nameNet(out, system, { ...end, kind }, `${name}${k}`);
    if (typeof next === "string") return `${end.element} ${end.port}: ${next}`;
    out = showNet(next, system, `${name}${k}`, true);
  }
  return out;
}
/** New names for many elements at once; a name may go to an element while its old owner gets another one. `path` is the way to this sheet. */
export function renameAll(c: Circuit, system: string, names: Map<string, string>, path: string): Circuit {
  const s = systemOf(c, system), end = <T extends End>(e: T): T => (names.has(e.element) ? { ...e, element: names.get(e.element)! } : e);
  const out = change(c, system, {
    elements: s.elements.map((e) => (names.has(e.id) ? { ...e, id: names.get(e.id)! } : e)), ...(s.lines ? { lines: s.lines.map((l) => ({ ...l, from: end(l.from), to: l.to.map(end) as Line["to"] })) } : {}),
    ...(s.nodes ? { nodes: s.nodes.map((n) => ({ ...n, terminals: n.terminals.map(end) })) } : {}),
  }, { symbols: sheetOf(c, system).symbols.map((x) => (names.has(x.element) ? { ...x, element: names.get(x.element)! } : x)) });
  return out.model.record ? { ...out, model: { ...out.model, record: out.model.record.map((r) => ((r.system_path ?? out.model.root_system) === path ? end(r) : r)) } } : out;
}
/** Numbers from left to right and from top to bottom, for each letter by itself. Elements with other names keep them. */
export function renumbered(symbols: Sym[], prefixOf: (id: string) => string | null): Map<string, string> {
  const rows = symbols.flatMap((x) => { const prefix = prefixOf(x.element); return prefix && x.element.startsWith(prefix) && /^\d+$/.test(x.element.slice(prefix.length)) ? [{ ...x, prefix }] : []; });
  // Symbols that stand nearly above each other are one column.
  rows.sort((a, b) => Math.round(a.x / 60) - Math.round(b.x / 60) || a.y - b.y || a.x - b.x);
  const count = new Map<string, number>(), out = new Map<string, string>();
  for (const r of rows) { const n = (count.get(r.prefix) ?? 0) + 1; count.set(r.prefix, n); if (r.element !== `${r.prefix}${n}`) out.set(r.element, `${r.prefix}${n}`); }
  return out;
}
/** A new empty sheet, and the block that shows it here. */
export function addSheet(c: Circuit, system: string, name: string, x: number, y: number): { circuit: Circuit; id: string } {
  const id = freshId(new Set(c.model.systems.map((s) => s.id)), name), added = addElement(c, system, "subsystem", x, y, { id: name, system: id });
  return { id: added.id, circuit: { model: { ...added.circuit.model, systems: [...added.circuit.model.systems, { id, elements: [], lines: [] }] as Model["systems"] }, diagram: { ...added.circuit.diagram, sheets: [...added.circuit.diagram.sheets, { system: id, symbols: [] }] } } };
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
export type Clip = { elements: Element[]; symbols: Sym[]; lines: Line[]; nodes: (Node & { labels: boolean })[] };
export function clip(c: Circuit, system: string, ids: Set<string>, symbols: Sym[]): Clip {
  const s = systemOf(c, system);
  return { elements: s.elements.filter((e) => ids.has(e.id)), symbols: symbols.filter((x) => ids.has(x.element)), lines: (s.lines ?? []).flatMap((l) => { const to = l.to.filter((e) => ids.has(e.element)); return ids.has(l.from.element) && to.length ? [{ ...l, to: to as Line["to"] }] : []; }),
    nodes: (s.nodes ?? []).flatMap((n) => { const terminals = n.terminals.filter((e) => ids.has(e.element)); return keeps({ ...n, terminals }) ? [{ ...n, terminals, labels: labelled(sheetOf(c, system), n.id) }] : []; }) };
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
  for (const { labels, ...n } of what.nodes) {
    const s = systemOf(out, system), terminals = n.terminals.map(name), old = numbered(n.id) ? undefined : s.nodes?.find((x) => x.id === n.id && x.kind === n.kind);
    // A copy belongs to the net with the same name, as a second label would.
    const id = old ? old.id : linked(s).has(n.id) ? freshNode(s) : n.id;
    out = withNodes(out, system, old ? s.nodes!.map((x) => (x === old ? { ...x, terminals: [...x.terminals, ...terminals] } : x)) : [...(s.nodes ?? []), { ...n, id, terminals }]);
    if (labels) out = showNet(out, system, id, true);
  }
  return { circuit: out, ids: [...names.values()] };
}

/** Values as they are printed on parts: 4k7, 100n, 0R1, 2u2, 3V3. The letter stands for the decimal point and the size. */
const SIZES: Record<string, number> = { G: 9, M: 6, k: 3, K: 3, m: -3, u: -6, "\u00b5": -6, "\u03bc": -6, n: -9, p: -12, f: -15 }, POINTS: Record<string, number> = { ...SIZES, R: 0, V: 0, A: 0, F: 0, H: 0 };
export const SYMBOLS: Record<string, string> = { ohm: "\u03a9", farad: "F", henry: "H", volt: "V", ampere: "A", hertz: "Hz", siemens: "S", watt: "W", kelvin: "K", meter: "m" };
export function codeValue(text: string, unit = "1"): number | null {
  const symbol = SYMBOLS[unit], ends = symbol ? [symbol, unit, ...(unit === "ohm" ? ["\u2126", "Ohm"] : [])] : [], found = ends.find((s) => text.length > s.length && text.endsWith(s) && !/^[-+]?[\d.]+$/.test(text.slice(0, -s.length)));
  const t = found ? text.slice(0, -found.length).trimEnd() : text, plain = ends.find((s) => text.endsWith(s) && /^[-+]?(\d+\.?\d*|\.\d+)$/.test(text.slice(0, -s.length)));
  if (plain) return Number(text.slice(0, -plain.length));
  const inside = /^([-+]?\d+)([A-Za-z\u00b5\u03bc])(\d+)$/.exec(t), after = /^([-+]?(?:\d+\.?\d*|\.\d+))([A-Za-z\u00b5\u03bc])$/.exec(t);
  if (inside && inside[2]! in POINTS) return Number(`${inside[1]}.${inside[3]}e${POINTS[inside[2]!]}`);
  if (after && (after[2]! in SIZES || (after[2] === "R" && unit === "ohm"))) return Number(`${after[1]}e${POINTS[after[2]!]}`);
  return null;
}
const PREFIXES: [number, string][] = [[1e9, "G"], [1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "\u00b5"], [1e-9, "n"], [1e-12, "p"], [1e-15, "f"]];
/** 4700, ohm: 4.7 kΩ, the same rule as in the bill of materials of the engine. */
export function engineering(value: number, unit = "1"): string {
  const symbol = SYMBOLS[unit];
  if (!symbol) return `${Number(value.toPrecision(5))}${unit === "1" ? "" : ` ${unit.replaceAll("**", "^").replaceAll("*", " ")}`}`;
  if (value === 0) return `0 ${symbol}`;
  const v = Number(value.toPrecision(5)), [size, prefix] = PREFIXES.find(([f]) => Math.abs(v) >= f * (1 - 1e-9)) ?? PREFIXES[PREFIXES.length - 1]!, text = String(Number((v / size).toPrecision(5)));
  return Math.abs(v / size) < 1e-4 || Math.abs(v / size) >= 1e5 ? `${v.toExponential()} ${symbol}` : `${text} ${prefix}${symbol}`;
}
/** Fields that say what a part is, in the order in which they are looked for. */
const MAIN = ["resistance", "capacitance", "inductance", "voltage", "ratio", "gain", "transconductance", "transresistance", "frequency"];
/** Parts that only read. What stands beside them on the sheet is the reading, and not their inner resistance. */
export const METERS = new Set(["voltmeter", "ammeter", "oscilloscope", "power_meter", "bode_plotter"]);
/** The line under the name of a part: its value, or the name of its type. */
export function valueLine(e: Element, fields: Field[]): string {
  const p = e.parameters ?? {}, shown = (name: string) => { const v = p[name], unit = fields.find((f) => f.name === name)?.unit; return typeof v === "number" ? engineering(v, unit) : valueText(v); };
  if (e.type === "voltage_source" || e.type === "current_source") {
    const shape = typeof p.shape === "string" && p.shape !== "constant" ? p.shape : "";
    return shape ? [shape, ...["amplitude", "low", "high", "frequency"].filter((k) => p[k] !== undefined).map(shown)].join(" ") : p.dc !== undefined ? shown("dc") : p.ac !== undefined ? `ac ${shown("ac")}` : "";
  }
  if (e.type === "signal_generator") return p.shape === undefined || p.shape === "constant" ? shown("dc") : [p.shape, ...["amplitude", "low", "high", "frequency"].filter((k) => p[k] !== undefined).map(shown)].join(" ");
  const main = MAIN.find((k) => p[k] !== undefined && !METERS.has(e.type) && !["bjt", "mosfet", "diode", "opamp"].includes(e.type));
  return e.name || (main ? shown(main) : "");
}

// Values as text ---------------------------------------------------------------------------
const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;
export function valueText(v: unknown): string {
  if (v === undefined || v === null) return "";
  if (Array.isArray(v)) return v.some(Array.isArray) ? `[${v.map((r) => (Array.isArray(r) ? r.map(valueText).join(" ") : valueText(r))).join("; ")}]` : `[${v.map(valueText).join(" ")}]`;
  if (typeof v === "object") return "value" in v && "unit" in v ? `${valueText(v.value)} ${String(v.unit)}` : JSON.stringify(v);
  return v === true ? "true" : v === false ? "false" : String(v);
}
/** What the user typed as a value of the contract: a number, a code such as 4k7, a number with its unit, or an expression. Empty text means the default. */
export function parseValue(field: Pick<Field, "kind"> & { unit?: string }, text: string): Value | undefined {
  const t = text.trim();
  if (!t) return undefined;
  if (field.kind === "choice" || field.kind === "text") return text;
  if (field.kind === "logical" && (t === "true" || t === "false")) return t === "true";
  if (NUMBER.test(t) && Number.isFinite(Number(t))) return Number(t);
  const code = codeValue(t, field.unit);
  if (code !== null && Number.isFinite(code)) return code;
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
  const rank = (k: Kind) => { const t = k.title.toLowerCase(); return t === whole ? -1 : t.startsWith(whole) ? 0 : wanted.every((w) => t.includes(w)) ? 1 : k.type.includes(whole) ? 2 : 3; };
  const found = kinds.filter((k) => { const all = `${k.title} ${k.type} ${k.group} ${k.equation}`.toLowerCase(); return wanted.every((w) => all.includes(w)); });
  return wanted.length ? found.map((k) => [rank(k), k] as const).sort((a, b) => a[0] - b[0]).map(([, k]) => k) : found;
}
