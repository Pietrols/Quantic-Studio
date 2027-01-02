/** Structured Text for the editor: words with their kind, what can be written at a place, and lines that move with the text. Only pure functions. */
import { baseOf, typeText, type DataType, type Model, type TypeRef, type Unit } from "./model";

export type Kind = "comment" | "text" | "number" | "word" | "call" | "type" | "name" | "other";
export type Token = { kind: Kind; start: number; end: number };
/** What the service says an editor can offer for a language. Names of blocks, functions and words are in capitals. */
export type Symbols = { words: string[]; blocks: Record<string, { inputs: Record<string, string>; outputs: Record<string, string> }>; functions: Record<string, string[]>; conversions: string[] };
export const NO_SYMBOLS: Symbols = { words: [], blocks: {}, functions: {}, conversions: [] };

const PIECE = /(\(\*[\s\S]*?(?:\*\)|$)|\/\/[^\n]*)|('(?:\$[^\n]|[^'$\n])*'?)|((?:T|TIME)#[-\w.]*|(?:2|8|16)#\w*|\d[\d_]*(?:\.\d[\d_]*(?:[eE][+-]?\d+)?)?)|([A-Za-z_]\w*)|\s+|./gi;
/** Every piece of the text that is not white space. A comment or text without an end reaches to where the service would look for it. */
export function tokens(text: string, symbols: Symbols): Token[] {
  const words = new Set(symbols.words), calls = new Set([...Object.keys(symbols.functions), ...symbols.conversions]), found: Token[] = [];
  for (const m of text.matchAll(PIECE)) {
    const name = m[4]?.toUpperCase(), start = m.index, end = start + m[0].length;
    const kind: Kind | null = m[1] ? "comment" : m[2] ? "text" : m[3] ? "number" : name ? (words.has(name) ? "word" : calls.has(name) ? "call" : Object.hasOwn(symbols.blocks, name) ? "type" : "name") : /^\s/.test(m[0]) ? null : "other";
    if (kind) found.push({ kind, start, end });
  }
  return found;
}
/** The pieces of each line. A comment over several lines is cut at the ends of the lines. */
export function byLine(text: string, all: Token[]): Token[][] {
  const lines: Token[][] = [], starts = [0];
  for (let i = text.indexOf("\n"); i >= 0; i = text.indexOf("\n", i + 1)) starts.push(i + 1);
  let k = 0;
  starts.forEach((start, n) => {
    const end = n + 1 < starts.length ? starts[n + 1]! - 1 : text.length, row: Token[] = [];
    while (k < all.length && all[k]!.start < end) { const t = all[k]!; row.push({ kind: t.kind, start: Math.max(t.start, start) - start, end: Math.min(t.end, end) - start }); if (t.end > end) break; k += 1; }
    lines.push(row.filter((t) => t.end > t.start));
  });
  return lines;
}

// Completion ------------------------------------------------------------------------------------
/** `insert` replaces the word before the caret. The caret goes to `caret` inside it, or behind it. */
export type Offer = { label: string; detail: string; insert: string; caret?: number };
type Member = { name: string; detail: string; type?: TypeRef };
const unitNamed = (model: Model, name: string) => model.program_units.find((u) => u.name.toUpperCase() === name.toUpperCase());
const ports = (unit: Unit, ...sections: string[]): Member[] => unit.variables.filter((v) => sections.includes(v.section)).map((v) => ({ name: v.name, detail: typeText(v.type), type: v.type }));

/** Inputs, outputs and in-outs of a block type or of a function, or null when the name is neither. */
export function interfaceOf(name: string, model: Model, symbols: Symbols): { inputs: Member[]; outputs: Member[]; shared: Member[] } | null {
  const own = unitNamed(model, name), block = symbols.blocks[name.toUpperCase()], members = (rows: Record<string, string>) => Object.entries(rows).map(([n, t]) => ({ name: n, detail: t, type: t }));
  if (own && own.kind !== "program") return { inputs: ports(own, "input"), outputs: ports(own, "output"), shared: ports(own, "in_out") };
  return block ? { inputs: members(block.inputs), outputs: members(block.outputs), shared: [] } : null;
}
function membersOf(type: TypeRef, model: Model, symbols: Symbols): Member[] {
  const base = baseOf(type, model);
  if (typeof base === "string") return interfaceOf(base, model, symbols)?.outputs ?? [];
  return "kind" in base && base.kind === "structure" ? base.fields.map((f) => ({ name: f.name, detail: typeText(f.type), type: f.type })) : [];
}
/** The type behind a chain such as Sets[2].Low, or null. */
function typeOf(chain: string, unit: Unit, model: Model, symbols: Symbols): TypeRef | null {
  let type: TypeRef | undefined;
  for (const [k, part] of chain.replace(/\s*\.\s*$/, "").split(/\s*\.\s*/).entries()) {
    const m = /^([A-Za-z_]\w*)\s*(\[[^\]]*\])?$/.exec(part.trim());
    if (!m) return null;
    const name = m[1]!.toUpperCase();
    type = k === 0 ? unit.variables.find((v) => v.name.toUpperCase() === name)?.type : membersOf(type!, model, symbols).find((x) => x.name.toUpperCase() === name)?.type;
    if (type === undefined) return null;
    if (m[2]) { const base = baseOf(type, model); if (typeof base !== "object" || !("array" in base)) return null; type = base.of; }
  }
  return type ?? null;
}
/** The name whose parentheses are open at the caret, or null. */
function openCall(text: string, before: Token[]): string | null {
  let depth = 0;
  for (let k = before.length - 1; k >= 0; k -= 1) {
    const t = before[k]!, piece = text.slice(t.start, t.end);
    if (piece === ";") return null;
    if (piece === ")") depth += 1;
    if (piece === "(" && depth-- === 0) { const name = before[k - 1]; return name && ["name", "call", "type"].includes(name.kind) ? text.slice(name.start, name.end) : null; }
  }
  return null;
}
/** A call with a place for every input, such as Delay(IN := , PT := ); */
function template(name: string, type: string, model: Model, symbols: Symbols): Offer | null {
  const found = interfaceOf(type, model, symbols);
  if (!found) return null;
  const given = [...found.inputs, ...found.shared].map((p) => `${p.name} := `), insert = `${name}(${given.join(", ")});`;
  return { label: insert, detail: "call", insert, caret: given.length ? insert.indexOf(":= ") + 3 : insert.length };
}
export const MOST_OFFERS = 60;
/** What can stand at the caret, best first, and where the word before the caret starts. */
export function complete(text: string, caret: number, unit: Unit, model: Model, symbols: Symbols, asked = false): { from: number; offers: Offer[] } | null {
  const all = tokens(text, symbols), inside = all.find((t) => t.start < caret && caret <= t.end);
  if (inside && (inside.kind === "comment" || (inside.kind === "text" && !(caret === inside.end && text[caret - 1] === "'" && inside.end - inside.start > 1)) || inside.kind === "number")) return null;
  const head = text.slice(0, caret), word = /[A-Za-z_]\w*$/.exec(head)?.[0] ?? "", from = caret - word.length;
  const chain = /((?:[A-Za-z_]\w*\s*(?:\[[^\][;]*\])?\s*\.\s*)+)$/.exec(text.slice(0, from))?.[1], key = word.toUpperCase();
  const fits = (name: string) => name.toUpperCase().startsWith(key) && (name.toUpperCase() !== key || name !== word);
  const plain = (m: Member): Offer => ({ label: m.name, detail: m.detail, insert: m.name });
  if (chain) {
    const type = typeOf(chain, unit, model, symbols), offers = type === null ? [] : membersOf(type, model, symbols).filter((m) => fits(m.name)).map(plain);
    return offers.length ? { from, offers } : null;
  }
  if (!word && !asked) return null;
  const before = all.filter((t) => t.end <= from), last = before.at(-1), call = openCall(text, before), first = !last || [";", ":"].includes(text.slice(last.start, last.end)) || (last.kind === "word" && ["THEN", "ELSE", "DO", "REPEAT", "OF"].includes(text.slice(last.start, last.end).toUpperCase())) || last.kind === "comment";
  const offers: Offer[] = [];
  // The names of inputs and outputs come first where a new argument starts.
  if (call && last && ["(", ","].includes(text.slice(last.start, last.end))) {
    const v = unit.variables.find((x) => x.name.toUpperCase() === call.toUpperCase()), base = v && baseOf(v.type, model), found = interfaceOf(typeof base === "string" ? base : call, model, symbols);
    if (found) offers.push(...[...found.inputs, ...found.shared].filter((m) => fits(m.name)).map((m) => ({ label: `${m.name} := `, detail: `input, ${m.detail}`, insert: `${m.name} := ` })), ...found.outputs.filter((m) => fits(m.name)).map((m) => ({ label: `${m.name} => `, detail: `output, ${m.detail}`, insert: `${m.name} => ` })));
  }
  for (const v of unit.variables.filter((x) => fits(x.name) || (first && x.name.toUpperCase() === key))) {
    const base = baseOf(v.type, model), block = typeof base === "string" && first ? template(v.name, base, model, symbols) : null;
    if (block) offers.push(block);
    if (fits(v.name)) offers.push({ label: v.name, detail: typeText(v.type), insert: v.name });
  }
  if (unit.kind === "function" && fits(unit.name)) offers.push({ label: unit.name, detail: `result, ${typeText(unit.return_type)}`, insert: unit.name });
  for (const u of model.program_units) if (u.kind === "function" && u.id !== unit.id && fits(u.name)) offers.push({ label: `${u.name}(${ports(u, "input", "in_out").map((p) => p.name).join(", ")})`, detail: `function, ${typeText(u.return_type)}`, insert: `${u.name}(` });
  for (const [name, args] of Object.entries(symbols.functions)) if (fits(name)) offers.push({ label: `${name}(${args.join(", ")})`, detail: "function", insert: `${name}(` });
  for (const d of model.data_types as DataType[]) if (d.kind === "enumeration") offers.push(...d.values.filter(fits).map((x) => ({ label: x, detail: `value of ${d.name}`, insert: x })));
  offers.push(...symbols.words.filter(fits).map((w) => ({ label: w, detail: "word", insert: w })));
  if (word.length >= 3) offers.push(...symbols.conversions.filter(fits).map((c) => ({ label: `${c}(IN)`, detail: "conversion", insert: `${c}(` })));
  return offers.length ? { from, offers: offers.slice(0, MOST_OFFERS) } : null;
}
/** White space for the line after the caret: the same as on this line, and two more after a word that opens a list of statements. */
export function indentAfter(text: string, caret: number): string {
  const line = text.slice(text.lastIndexOf("\n", caret - 1) + 1, caret), code = line.replace(/\/\/.*$/, "").trimEnd();
  return `${/^[ \t]*/.exec(line)![0]}${/\b(THEN|ELSE|DO|REPEAT|OF)$/i.test(code) ? "  " : ""}`;
}

// Breakpoints -----------------------------------------------------------------------------------
/** Lines after an edit. What stands before or after the change keeps its line of text; a line that was deleted loses its mark. */
export function moveLines(before: string, after: string, lines: number[]): number[] {
  if (before === after) return lines;
  const a = before.split("\n"), b = after.split("\n"), most = Math.min(a.length, b.length);
  let top = 0, tail = 0;
  while (top < most && a[top] === b[top]) top += 1;
  while (tail < most - top && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail += 1;
  const moved = lines.flatMap((line) => (line <= top ? [line] : line > a.length - tail ? [line + b.length - a.length] : line - top <= b.length - tail - top ? [line] : []));
  return [...new Set(moved)].sort((x, y) => x - y);
}
