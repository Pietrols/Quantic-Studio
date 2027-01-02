/** Ladder rungs (CC-25) as data: finding, changing and lighting them up. Only pure functions; docs/specs/plc-ladder.md has the rules.
 * While a rung is edited, its condition and every branch is a series, so that there is always a place to put the next element. */
import { PARTS, allIds, type Model, type Unit } from "./model";

export type Contact = { id: string; contact: "open" | "closed"; operand: string };
export const OPS = ["=", "<>", "<", "<=", ">", ">="] as const;
export type Compare = { id: string; compare: (typeof OPS)[number]; left: string; right: string };
export type Block = { id: string; block: string; power_in: string; power_out: string; arguments: Record<string, string> };
export type Part = Contact | Compare | Block;
export type Node = { series: Node[] } | { parallel: Node[] } | Part;
export type Coil = { id: string; coil: "normal" | "negated" | "set" | "reset"; operand: string };
export type Calculation = { id: string; calculate: string; value: string };
export type Output = Coil | Calculation;
export type Element = Part | Output;
export type Rung = { id: string; comment?: string; condition: Node; outputs: Output[] };
type Series = { series: Node[] };
/** What stands at a place that is not filled in yet. */
export const EMPTY = "?";
export const isOutput = (e: Element): e is Output => "coil" in e || "calculate" in e;
const group = (n: Node): Node[] | null => ("series" in n ? n.series : "parallel" in n ? n.parallel : null);

// Reading ---------------------------------------------------------------------------------------
/** The elements of a condition from left to right and from top to bottom: the order in which they run. */
export const parts = (n: Node): Part[] => group(n)?.flatMap(parts) ?? [n as Part];
export const elementsOf = (r: Rung): Element[] => [...parts(r.condition), ...r.outputs];
/** The rung that holds an ID, and the number of the element in it. Both count from 1; 0 is the rung itself. */
export function findElement(rungs: Rung[], id: string): { rung: number; element: number } | null {
  for (const [k, r] of rungs.entries()) {
    if (r.id === id) return { rung: k + 1, element: 0 };
    const at = elementsOf(r).findIndex((e) => e.id === id);
    if (at >= 0) return { rung: k + 1, element: at + 1 };
  }
  return null;
}
/** Where a rung carries power, by the places that let it pass. A wire has the power of the part before it. */
export function flow(r: Rung, number: number, lit: [number, number][]): { on: Set<Node | Output>; arrives: Set<Node | Output> } {
  const open = new Set(lit.filter(([n]) => n === number).map(([, e]) => e)), on = new Set<Node | Output>(), arrives = new Set<Node | Output>();
  let element = 0;
  const walk = (n: Node, power: boolean): boolean => {
    if (power) arrives.add(n);
    let out: boolean;
    if ("series" in n) out = n.series.reduce((p, x) => walk(x, p), power);
    else if ("parallel" in n) out = n.parallel.map((x) => walk(x, power)).some(Boolean);
    else out = open.has((element += 1));
    if (out) on.add(n);
    return out;
  };
  if (walk(r.condition, true)) for (const o of r.outputs) { arrives.add(o); on.add(o); }
  return { on, arrives };
}

// The form that is edited -------------------------------------------------------------------------
const asSeries = (n: Node): Series => ("series" in n ? n : { series: [n] });
/** The same rung without a series in a series, a parallel of one branch, or a parallel that is all of a branch. */
export function tidy(n: Node): Series {
  const flat = asSeries(n).series.flatMap((x): Node[] => {
    if ("series" in x) return tidy(x).series;
    if (!("parallel" in x)) return [x];
    const ways = x.parallel.flatMap((w): Series[] => { const s = tidy(w), only = s.series.length === 1 ? s.series[0]! : null; return only && "parallel" in only ? only.parallel.map(asSeries) : [s]; });
    return ways.length > 1 ? [{ parallel: ways }] : (ways[0]?.series ?? []);
  });
  return { series: flat };
}
/** Changes the series that directly holds the element `id`. */
function inSeries(n: Series, id: string, change: (list: Node[], at: number) => Node[]): Series {
  const at = n.series.findIndex((x) => "id" in x && x.id === id);
  if (at >= 0) return { series: change(n.series, at) };
  return { series: n.series.map((x) => ("parallel" in x ? { parallel: x.parallel.map((w) => inSeries(asSeries(w), id, change)) } : x)) };
}
const replaced = <T,>(list: T[], at: number, count: number, ...more: T[]): T[] => [...list.slice(0, at), ...more, ...list.slice(at + count)];
const holds = (n: Node, id: string): boolean => parts(n).some((p) => p.id === id);
export const inRung = (rungs: Rung[], id: string, change: (r: Rung) => Rung): Rung[] => rungs.map((r) => (r.id === id ? change(r) : r));
const rungOf = (rungs: Rung[], id: string): Rung | undefined => rungs.find((r) => r.id === id || elementsOf(r).some((e) => e.id === id));
const conditioned = (r: Rung, change: (c: Series) => Series): Rung => ({ ...r, condition: tidy(change(tidy(r.condition))) });

/** Puts a part behind the selected one. Behind a rung it becomes the first, behind an output the last of the condition. */
export function insert(rungs: Rung[], at: string, part: Part): Rung[] {
  const r = rungOf(rungs, at);
  if (!r) return rungs;
  return inRung(rungs, r.id, () => conditioned(r, (c) => (r.id === at ? { series: [part, ...c.series] } : r.outputs.some((o) => o.id === at) ? { series: [...c.series, part] } : inSeries(c, at, (list, k) => replaced(list, k + 1, 0, part)))));
}
/** Puts a part in a new branch below the selected ones, from `from` to `to`. An element that is all of its branch gets a further branch below it. */
export function branch(rungs: Rung[], from: string, to: string, part: Part): Rung[] {
  const r = rungOf(rungs, from);
  if (!r || !holds(r.condition, from) || !holds(r.condition, to)) return rungs;
  const around = (c: Series): Series => {
    const a = c.series.findIndex((x) => holds(x, from)), b = c.series.findIndex((x) => holds(x, to));
    const inner = c.series[a]!;
    if (a === b && "parallel" in inner) {
      const ways = inner.parallel.map(asSeries), i = ways.findIndex((w) => holds(w, from)), j = ways.findIndex((w) => holds(w, to));
      if (i !== j) return { series: replaced(c.series, a, 1, { parallel: [...ways, { series: [part] }] }) }; // two branches: one more beside them
      const own = ways[i]!, whole = own.series.length === 1 && !("parallel" in own.series[0]!) || holds(own.series[0]!, from) && holds(own.series.at(-1)!, to) && from !== to && !own.series.some((x) => "parallel" in x);
      return { series: replaced(c.series, a, 1, { parallel: whole ? replaced(ways, i + 1, 0, { series: [part] }) : replaced(ways, i, 1, around(own)) }) };
    }
    const low = Math.min(a, b), high = Math.max(a, b);
    return { series: replaced(c.series, low, high - low + 1, { parallel: [{ series: c.series.slice(low, high + 1) }, { series: [part] }] }) };
  };
  return inRung(rungs, r.id, () => conditioned(r, around));
}
/** Puts an output below the selected one, or last. */
export function addOutput(rungs: Rung[], at: string, out: Output): Rung[] {
  const r = rungOf(rungs, at);
  if (!r) return rungs;
  const k = r.outputs.findIndex((o) => o.id === at);
  return inRung(rungs, r.id, () => ({ ...r, outputs: replaced(r.outputs, k < 0 ? r.outputs.length : k + 1, 0, out) }));
}
/** Takes an element away, and a branch that has nothing left. The last output of a rung stays, without its target. */
export function removeElement(rungs: Rung[], id: string): Rung[] {
  const r = rungOf(rungs, id);
  if (!r || r.id === id) return rungs;
  if (r.outputs.some((o) => o.id === id)) return inRung(rungs, r.id, () => ({ ...r, outputs: r.outputs.length > 1 ? r.outputs.filter((o) => o.id !== id) : [{ id, coil: "normal", operand: EMPTY }] }));
  const less = (c: Series): Series => ({ series: c.series.flatMap((x): Node[] => {
    if ("id" in x) return x.id === id ? [] : [x];
    if (!("parallel" in x)) return [less(x)];
    return [{ parallel: x.parallel.flatMap((w) => { const s = asSeries(w), next = less(s); return s.series.length && !next.series.length ? [] : [next]; }) }];
  }) });
  return inRung(rungs, r.id, () => conditioned(r, less));
}
/** Another version of an element at the same place. */
export function setElement(rungs: Rung[], element: Element): Rung[] {
  const swap = (n: Node): Node => ("series" in n ? { series: n.series.map(swap) } : "parallel" in n ? { parallel: n.parallel.map(swap) } : n.id === element.id ? (element as Part) : n);
  const r = rungOf(rungs, element.id);
  return !r ? rungs : inRung(rungs, r.id, () => (isOutput(element) ? { ...r, outputs: r.outputs.map((o) => (o.id === element.id ? element : o)) } : { ...r, condition: swap(r.condition) }));
}

// Rungs -------------------------------------------------------------------------------------------
/** Gives the next free IDs, each only once. */
export function numbering(model: Model, stem: string): () => string {
  const taken = allIds(model);
  let n = 0;
  return () => { do n += 1; while (taken.has(`${stem}-${n}`)); taken.add(`${stem}-${n}`); return `${stem}-${n}`; };
}
export const newRung = (id: () => string): Rung => ({ id: id(), condition: { series: [{ id: id(), contact: "open", operand: EMPTY }] }, outputs: [{ id: id(), coil: "normal", operand: EMPTY }] });
export const addRung = (rungs: Rung[], after: string | null, rung: Rung): Rung[] => { const k = after === null ? rungs.length - 1 : rungs.findIndex((r) => r.id === after); return replaced(rungs, k + 1, 0, rung); };
export function moveRung(rungs: Rung[], id: string, by: -1 | 1): Rung[] {
  const k = rungs.findIndex((r) => r.id === id), to = k + by, row = rungs[k];
  return !row || to < 0 || to >= rungs.length ? rungs : replaced(replaced(rungs, k, 1), to, 0, row);
}
export function copyRung(rungs: Rung[], id: string, fresh: () => string): Rung[] {
  const again = (n: Node): Node => ("series" in n ? { series: n.series.map(again) } : "parallel" in n ? { parallel: n.parallel.map(again) } : { ...n, id: fresh() });
  const r = rungs.find((x) => x.id === id);
  return !r ? rungs : addRung(rungs, id, { ...r, id: fresh(), condition: again(r.condition), outputs: r.outputs.map((o) => ({ ...o, id: fresh() })) });
}

/** A project that uses a part of CC-25 says so in its version. One that does not keeps the version that it has. */
export function versioned(model: Model): Model {
  return model.schema_version === "1.0.0" && (model.program_units.some((u: Unit) => u.body.language === "ld") || model.controllers.some((c) => c.io_modules.some((m) => m.channels.some((x) => PARTS.some((p) => x[p] !== undefined))))) ? { ...model, schema_version: "1.1.0" } : model;
}

/** The value of an operand that is a plain name, or a name with a field, among the values that a debug session shows. */
export function valueOf(operand: string, variables: { name: string; value: unknown }[]): unknown {
  if (!/^\s*[A-Za-z_]\w*(\s*\.\s*[A-Za-z_]\w*)*\s*$/.test(operand)) return undefined;
  const [first, ...rest] = operand.split(".").map((w) => w.trim().toUpperCase());
  let value = variables.find((v) => v.name.toUpperCase() === first)?.value;
  for (const key of rest) value = value && typeof value === "object" ? Object.entries(value).find(([k]) => k.toUpperCase() === key)?.[1] : undefined;
  return value !== null && typeof value === "object" ? undefined : value;
}

/** Rungs with a breakpoint after an edit. The lines of a ladder program are the IDs of its rungs, so a mark follows its rung by ID when
 * rungs are moved, and is lost with a deleted rung. Lines of text can only keep what stands before or after a change. */
export function moveRungs(before: string, after: string, lines: number[]): number[] {
  if (before === after) return lines;
  const was = before.split("\n"), now = after.split("\n");
  const moved = lines.flatMap((line) => { const at = now.indexOf(was[line - 1] ?? ""); return at < 0 ? [] : [at + 1]; });
  return [...new Set(moved)].sort((x, y) => x - y);
}
