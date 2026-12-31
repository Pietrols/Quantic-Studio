/** Where blocks, ports and lines are on the sheet. Pure functions in units of the drawing: one unit is one pixel at 100 %. */
import { LOOKS, boxSides, isGate } from "./parts";
import { endKey, labelled, valueText, type Sheet, type Element, type End, type Port, type Sym, type System } from "./model";

export const GRID = 10, STUB = 20;
export type Point = { x: number; y: number };
export type Box = { x: number; y: number; w: number; h: number };
export type Shape = { w: number; h: number; round: boolean };
/** A port on the sheet: `dx`, `dy` point away from the block. */
export type Spot = Port & Point & { dx: number; dy: number };
export const snap = (v: number) => Math.round(v / GRID) * GRID + 0;

const even = (v: number) => Math.ceil(v / 20) * 20;
/** Text inside a block, for its width. */
export function faceText(e: Element, title: string): string {
  const p = e.parameters ?? {}, given = (n: string, other: string) => (p[n] === undefined ? other : valueText(p[n]));
  switch (e.type) {
    case "gain": return given("gain", "1");
    case "constant": return given("value", "1");
    case "function": return given("expression", "f(u)");
    case "transfer_function": return longest(polynomial(p.numerator, "s", "1"), polynomial(p.denominator, "s", "D(s)"));
    case "discrete_transfer_function": return longest(polynomial(p.numerator, "z", "1"), polynomial(p.denominator, "z", "D(z)"));
    case "compare": case "logic": return given("operator", "").replace("==", "=") || title;
    case "min_max": return given("function", "min");
    case "pid": case "discrete_pid": return "PID";
    case "state_space": return "x' = A x + B u";
    case "discrete_state_space": return "x+ = A x + B u";
    case "subsystem": return e.name || e.system || e.id;
    case "transport_delay": return "e^(-T s)";
    case "discrete_filter": return "N(1/z) / D(1/z)";
    default: return ICONS.has(e.type) ? "" : title;
  }
}
const longest = (a: string, b: string) => (a.length >= b.length ? a : b);
/** Types that show a small picture and no text. */
export const ICONS = new Set(["step", "ramp", "sine", "pulse", "clock", "noise", "time_table", "scope", "saturation", "dead_zone", "relay", "sign", "absolute", "integrator", "discrete_integrator", "unit_delay", "zero_order_hold", "switch", "lookup_table", "lookup_table_2d", "rate_limiter", "sum", "product", "mux", "terminator", "friction_mass", "inport", "outport", "enable", "trigger", "selector"]);
/** Coefficients from the highest power down, as [1 2 K] or a list, written as a polynomial. */
export function polynomial(value: unknown, variable: string, empty: string): string {
  if (value === undefined) return empty;
  const text = valueText(value).trim(), inner = /^\[([^[\];]*)\]$/.exec(text)?.[1], name = `${empty.length > 1 ? empty[0] : "N"}(${variable})`;
  if (inner === undefined) return /^[\w.]+$/.test(text) ? text : name;
  const parts = (inner.includes(",") ? inner.split(",") : inner.split(/\s+/)).map((s) => s.trim()).filter(Boolean);
  if (!parts.length || parts.some((s) => !/^-?[\w.]+$/.test(s))) return parts.length === 1 ? parts[0]! : name;
  const terms = parts.flatMap((c, k) => {
    const power = parts.length - 1 - k, x = power === 0 ? "" : power === 1 ? variable : `${variable}^${power}`;
    if (/^-?0*\.?0*$/.test(c)) return [];
    const sign = c.startsWith("-"), size = sign ? c.slice(1) : c;
    return [{ sign, text: x && Number(size) === 1 ? x : [size, x].filter(Boolean).join(" ") }];
  });
  return terms.length ? terms.map((t, k) => (k ? (t.sign ? " - " : " + ") : t.sign ? "-" : "") + t.text).join("") : "0";
}
/** A part without a symbol of its own: a box with its terminals by name. */
export const isBox = (e: Element, ports: Port[]) => !LOOKS[e.type] && !isGate(e.type) && ports.some((p) => p.kind !== "input" && p.kind !== "output");
const SHORT: Record<string, string> = { setpoint: "r", measurement: "y", row: "row", column: "col", control: "on" };
/** Names written inside at the ports, where the place alone does not say which input is which. */
export function portNames(e: Element, ports: Port[]): Map<string, string> {
  if (isBox(e, ports)) return new Map(ports.map((p) => [p.id, p.id]));
  if (!["pid", "discrete_pid", "function", "subsystem", "lookup_table_2d", "switch"].includes(e.type) || ports.length < 3) return new Map();
  return new Map(ports.filter((p) => p.kind !== "output" || e.type === "subsystem").map((p) => [p.id, SHORT[p.id] ?? p.id]));
}
export function shapeOf(e: Element, ports: Port[], title: string): Shape {
  const own = LOOKS[e.type];
  if (own) return { w: own.w, h: own.h, round: false };
  if (isGate(e.type)) return { w: 60, h: Math.max(40, even(20 * (ports.length - 1))), round: false };
  if (isBox(e, ports)) {
    const [left, right] = boxSides(ports), wide = (list: Port[]) => Math.max(0, ...list.map((p) => p.id.length)) * 6.5, text = faceText(e, title);
    return { w: Math.max(80, even(wide(left) + wide(right) + 30), even(Math.min(150, 6.5 * text.length + 12))), h: Math.max(40, even(20 * Math.max(left.length, right.length) + 20)), round: false };
  }
  const ins = ports.filter((p) => p.kind !== "output").length, outs = ports.filter((p) => p.kind === "output").length, rows = Math.max(ins, outs, 1);
  if (e.type === "sum" && ins <= 3) return { w: 40, h: 40, round: true };
  if (e.type === "mux") return { w: 20, h: Math.max(40, 20 * rows), round: false };
  if (e.type === "inport" || e.type === "outport") return { w: 40, h: 20, round: false };
  if (e.type === "terminator") return { w: 20, h: 20, round: false };
  const text = faceText(e, title), beside = Math.max(0, ...[...portNames(e, ports).values()].map((t) => t.length)) * 12;
  return { w: Math.min(240, Math.max(60, even(7 * text.length + (e.type === "gain" ? 36 : 16) + beside))), h: Math.max(40, even(20 * rows)), round: false };
}
/** Turns a place beside the centre of a symbol: first the mirror, then the turn to the right. */
export function turned(p: Point, s: Pick<Sym, "rotation" | "mirrored">): Point {
  const x = s.mirrored ? -p.x : p.x, y = p.y;
  switch (s.rotation ?? 0) { case 90: return { x: -y + 0, y: x }; case 180: return { x: -x + 0, y: -y + 0 }; case 270: return { x: y, y: -x + 0 }; default: return { x: x + 0, y }; }
}
export function spotsOf(e: Element, ports: Port[], sym: Sym, title: string): Spot[] {
  const { w, h, round } = shapeOf(e, ports, title), ins = ports.filter((p) => p.kind !== "output"), outs = ports.filter((p) => p.kind === "output");
  const at = (p: Port, x: number, y: number, dx: number, dy: number): Spot => { const a = turned({ x, y }, sym), d = turned({ x: dx, y: dy }, sym); return { ...p, x: sym.x + a.x, y: sym.y + a.y, dx: d.x, dy: d.y }; };
  const row = (k: number, n: number) => (k - (n - 1) / 2) * 20, own = LOOKS[e.type];
  if (own) return ports.map((p, k) => { const [px, py, dx, dy] = own.pins[p.id] ?? [-w / 2, row(k, ports.length), -1, 0]; return at(p, px, py, dx, dy); });
  if (isGate(e.type)) { const inputs = ports.filter((p) => p.id !== "out"); return ports.map((p) => (p.id === "out" ? at(p, 30, 0, 1, 0) : at(p, -30, row(inputs.indexOf(p), inputs.length), -1, 0))); }
  // The title of a box stands above its rows of terminals.
  if (isBox(e, ports)) return boxSides(ports).flatMap((list, s) => list.map((p, k) => at(p, s ? w / 2 : -w / 2, row(k, Math.round((h - 20) / 20)) + 10, s ? 1 : -1, 0)));
  return [
    ...ins.map((p, k) => (round && k === 1 ? at(p, 0, h / 2, 0, 1) : round && k === 2 ? at(p, 0, -h / 2, 0, -1) : at(p, -w / 2, round ? 0 : row(k, ins.length), -1, 0))),
    ...outs.map((p, k) => at(p, w / 2, row(k, outs.length), 1, 0)),
  ];
}
export function boxOf(e: Element, ports: Port[], sym: Sym, title: string): Box {
  const s = shapeOf(e, ports, title), flat = (sym.rotation ?? 0) % 180 === 0, w = flat ? s.w : s.h, h = flat ? s.h : s.w;
  return { x: sym.x - w / 2, y: sym.y - h / 2, w, h };
}
export function boundsOf(boxes: Box[]): Box {
  if (!boxes.length) return { x: -400, y: -250, w: 800, h: 500 };
  const x = Math.min(...boxes.map((b) => b.x)) - 60, y = Math.min(...boxes.map((b) => b.y)) - 60;
  return { x, y, w: Math.max(...boxes.map((b) => b.x + b.w)) + 60 - x, h: Math.max(...boxes.map((b) => b.y + b.h)) + 60 - y };
}

// Lines ----------------------------------------------------------------------------------
type Leg = [Point, Point];
const legs = (path: Point[]): Leg[] => path.slice(1).map((p, k) => [path[k]!, p]);
const between = (v: number, a: number, b: number) => v >= Math.min(a, b) && v <= Math.max(a, b);
export function tidy(path: Point[]): Point[] {
  const out: Point[] = [];
  for (const p of path) {
    const a = out[out.length - 1], b = out[out.length - 2];
    if (a && a.x === p.x && a.y === p.y) continue;
    if (a && b && ((a.x === b.x && a.x === p.x && between(a.y, b.y, p.y)) || (a.y === b.y && a.y === p.y && between(a.x, b.x, p.x)))) out.pop();
    out.push(p);
  }
  return out;
}
const through = ([a, b]: Leg, r: Box) => Math.max(a.x, b.x) > r.x && Math.min(a.x, b.x) < r.x + r.w && Math.max(a.y, b.y) > r.y && Math.min(a.y, b.y) < r.y + r.h;
/** Length that a leg shares with other lines on the same track. */
const shared = ([a, b]: Leg, others: Leg[]) => others.reduce((sum, [c, d]) => {
  if (a.x === b.x && c.x === d.x && a.x === c.x) return sum + Math.max(0, Math.min(Math.max(a.y, b.y), Math.max(c.y, d.y)) - Math.max(Math.min(a.y, b.y), Math.min(c.y, d.y)));
  if (a.y === b.y && c.y === d.y && a.y === c.y) return sum + Math.max(0, Math.min(Math.max(a.x, b.x), Math.max(c.x, d.x)) - Math.max(Math.min(a.x, b.x), Math.min(c.x, d.x)));
  return sum;
}, 0);
/** A line with right angles from one port to another. Of the simple shapes the one that crosses the fewest blocks, lies on no other line, and is short. */
export function route(from: Spot, to: Spot, blocks: Box[], own: Leg[] = [], others: Leg[] = []): Point[] {
  // Ports that stand close to each other get short leads, so that no wire has to go back.
  const tries = Math.abs(from.x - to.x) + Math.abs(from.y - to.y) < 5 * STUB ? [STUB, 10, 0] : [STUB];
  let best: Point[] = [], least = Infinity;
  for (const stub of tries) { const found = attempt(from, to, blocks, own, others, stub, least - (stub < STUB && best.length ? 45 : 0)); if (found) { best = found.path; least = found.cost; } }
  return best;
}
function attempt(from: Spot, to: Spot, blocks: Box[], own: Leg[], others: Leg[], stub: number, limit: number): { path: Point[]; cost: number } | null {
  const a = { x: from.x + from.dx * stub, y: from.y + from.dy * stub }, b = { x: to.x + to.dx * stub, y: to.y + to.dy * stub };
  const near = blocks.filter((r) => r.x < Math.max(a.x, b.x) + 60 && r.x + r.w > Math.min(a.x, b.x) - 60);
  const xs = new Set([a.x, b.x, snap((a.x + b.x) / 2), ...near.flatMap((r) => [r.x - STUB, r.x + r.w + STUB])]), ys = new Set([a.y, b.y, snap((a.y + b.y) / 2), ...near.flatMap((r) => [r.y - STUB, r.y + r.h + STUB, r.y - 30, r.y + r.h + 30])]);
  // A track beside each of them, for when another line is already there.
  for (const set of [xs, ys]) for (const v of [...set]) { set.add(v - 10); set.add(v + 10); }
  const ways: Point[][] = [[{ x: b.x, y: a.y }], [{ x: a.x, y: b.y }], ...[...xs].map((x) => [{ x, y: a.y }, { x, y: b.y }]), ...[...ys].map((y) => [{ x: a.x, y }, { x: b.x, y }])];
  // The shortest first: as soon as the length alone costs more than the best, nothing better follows. Sharing its own line saves at most half of the length.
  const tried = ways.map((way) => { const path = tidy([from, a, ...way, b, to].map(({ x, y }) => ({ x, y }))); return { path, length: legs(path).reduce((n, [p, q]) => n + Math.abs(q.x - p.x) + Math.abs(q.y - p.y), 0) }; }).sort((p, q) => p.length - q.length);
  let best: Point[] | null = null, least = limit;
  for (const { path, length } of tried) {
    if (length * (own.length ? 0.5 : 1) >= least) break;
    const all = legs(path);
    let cost = 0;
    for (let k = 0; k < all.length && cost < least; k += 1) {
      const leg = all[k]!, last = all[k - 1];
      const back = last && (leg[1].x - leg[0].x) * (last[1].x - last[0].x) + (leg[1].y - leg[0].y) * (last[1].y - last[0].y) < 0;
      cost += Math.abs(leg[1].x - leg[0].x) + Math.abs(leg[1].y - leg[0].y) + 30 + (back ? 4000 : 0) + 2000 * blocks.filter((r) => through(leg, r)).length + 40 * shared(leg, others) - 0.5 * shared(leg, own);
    }
    // A line leaves and enters a port in its own direction, also with a short lead.
    const first = all[0], last = all[all.length - 1];
    if (!stub && first && last && ((first[1].x - first[0].x) * from.dx + (first[1].y - first[0].y) * from.dy <= 0 || (last[0].x - last[1].x) * to.dx + (last[0].y - last[1].y) * to.dy <= 0)) cost += 500;
    if (cost < least) { least = cost; best = path; }
  }
  return best && { path: best, cost: least };
}
/** `net` says that the wire joins terminals and has no direction. */
export type Wire = { line: string; from: End; to: End; path: Point[]; forks: Point[]; net?: boolean };
/** The last point that a path has in common with lines drawn before: there the line branches. */
export function fork(path: Point[], before: Leg[]): Point | null {
  let last: Point | null = null;
  const on = (p: Point) => before.some(([a, b]) => (a.x === b.x ? p.x === a.x && between(p.y, a.y, b.y) : p.y === a.y && between(p.x, a.x, b.x)));
  for (const [a, b] of legs(path)) {
    const n = Math.max(1, Math.round((Math.abs(b.x - a.x) + Math.abs(b.y - a.y)) / 5));
    for (let k = 0; k <= n; k += 1) {
      const p = { x: a.x + ((b.x - a.x) * k) / n, y: a.y + ((b.y - a.y) * k) / n };
      if (!on(p)) return last;
      last = p;
    }
  }
  return last;
}
/** The wires of a net: each terminal is led to the nearest one that is joined already, along wires that are there. */
function netWires(id: string, ends: { e: End; spot: Spot }[], blocks: Box[], drawn: Leg[]): { wires: Wire[]; legs: Leg[] } {
  const wires: Wire[] = [], own: Leg[] = [], far = (a: Spot, b: Spot) => Math.abs(a.x - b.x) + Math.abs(a.y - b.y), touched = new Map<string, number>();
  const inside = ends.slice(0, 1), rest = ends.slice(1);
  while (rest.length) {
    let best = [0, 0], least = Infinity;
    rest.forEach((r, i) => inside.forEach((n, j) => { const d = far(r.spot, n.spot); if (d < least) { least = d; best = [i, j]; } }));
    const [next] = rest.splice(best[0]!, 1), from = inside[best[1]!]!, path = route(from.spot, next!.spot, blocks, own, drawn), forks: Point[] = [], split = own.length ? fork(path, own) : null;
    const start = `${from.spot.x},${from.spot.y}`, met = touched.get(start) ?? 0;
    // A dot where three ways meet: a branch in the middle of a wire, or the second wire at one terminal.
    if (split && (split.x !== from.spot.x || split.y !== from.spot.y)) forks.push(split); else if (met) forks.push({ x: from.spot.x, y: from.spot.y });
    touched.set(start, met + 1); touched.set(`${next!.spot.x},${next!.spot.y}`, 1);
    wires.push({ line: id, from: from.e, to: next!.e, path, forks, net: true });
    own.push(...legs(path)); inside.push(next!);
  }
  return { wires, legs: own };
}
export type Label = { net: string; end: End; spot: Spot };
/** Nets that are drawn as labels: one at each terminal. */
export function labelsOf(system: System, sheet: Sheet, spots: Map<string, Spot[]>): Label[] {
  return (system.nodes ?? []).flatMap((n) => (labelled(sheet, n.id) || n.terminals.length < 2 ? n.terminals.flatMap((end) => { const spot = spots.get(end.element)?.find((p) => p.id === end.port); return spot ? [{ net: n.id, end, spot }] : []; }) : []));
}
export function wiresOf(system: System, spots: Map<string, Spot[]>, boxes: Map<string, Box>, sheet?: Sheet): Wire[] {
  const blocks = [...boxes.values()], out: Wire[] = [], drawn: Leg[] = [];
  for (const line of system.lines ?? []) {
    const from = spots.get(line.from.element)?.find((p) => p.id === line.from.port), own: Leg[] = [];
    if (!from) continue;
    // The nearest input first: the longer branches then follow the line that is there.
    const ends = line.to.flatMap((e) => { const spot = spots.get(e.element)?.find((p) => p.id === e.port); return spot ? [{ e, spot }] : []; }).sort((p, q) => Math.hypot(p.spot.x - from.x, p.spot.y - from.y) - Math.hypot(q.spot.x - from.x, q.spot.y - from.y));
    for (const { e, spot } of ends) {
      const path = route(from, spot, blocks, own, drawn), split = own.length ? fork(path, own) : null;
      out.push({ line: line.id, from: line.from, to: e, path, forks: split ? [split] : [] });
      own.push(...legs(path));
    }
    drawn.push(...own);
  }
  for (const node of system.nodes ?? []) {
    if (sheet && labelled(sheet, node.id)) continue;
    const ends = node.terminals.flatMap((e) => { const spot = spots.get(e.element)?.find((p) => p.id === e.port); return spot ? [{ e, spot }] : []; }), net = netWires(node.id, ends, blocks, drawn);
    out.push(...net.wires); drawn.push(...net.legs);
  }
  return out;
}
export const wireKey = (w: Wire) => endKey(w.to);
export const pathText = (path: Point[]) => path.map((p, k) => `${k ? "L" : "M"}${p.x} ${p.y}`).join("");

// A drawing for elements without one ----------------------------------------------------------
/** Columns by distance from the sources; lines that go back in a loop do not count. Symbols that exist stay where they are. */
export function arrange(system: System, have: Sym[], size: (e: Element) => Shape): Sym[] {
  const placed = new Set(have.map((s) => s.element)), rest = system.elements.filter((e) => !placed.has(e.id));
  if (!rest.length) return have;
  const next = new Map<string, string[]>(), column = new Map<string, number>(), open = new Set<string>();
  for (const l of system.lines ?? []) next.set(l.from.element, [...(next.get(l.from.element) ?? []), ...l.to.map((e) => e.element)]);
  // A net has no direction: its first part comes before the others.
  for (const n of system.nodes ?? []) if (n.terminals.length > 1) next.set(n.terminals[0]!.element, [...(next.get(n.terminals[0]!.element) ?? []), ...n.terminals.slice(1).map((e) => e.element).filter((id) => id !== n.terminals[0]!.element)]);
  const fed = new Set((system.lines ?? []).flatMap((l) => l.to.map((e) => e.element)));
  // Depth first gives the order; an end that is still open closes a loop.
  const order: string[] = [], back = new Set<string>();
  const visit = (start: string) => {
    const stack: [string, number][] = [[start, 0]];
    open.add(start);
    while (stack.length) {
      const top = stack[stack.length - 1]!, [id, k] = top, ends = next.get(id) ?? [];
      if (k >= ends.length) { stack.pop(); open.delete(id); order.push(id); continue; }
      top[1] += 1;
      const to = ends[k]!;
      if (open.has(to)) back.add(`${id}\n${to}`);
      else if (!order.includes(to)) { open.add(to); stack.push([to, 0]); }
    }
  };
  for (const e of [...system.elements.filter((x) => !fed.has(x.id)), ...system.elements]) if (!order.includes(e.id)) visit(e.id);
  for (const id of order.reverse()) {
    const c = column.get(id) ?? 0;
    column.set(id, c);
    for (const to of next.get(id) ?? []) if (!back.has(`${id}\n${to}`)) column.set(to, Math.max(column.get(to) ?? 0, c + 1));
  }
  const top = have.length ? Math.max(...have.map((s) => s.y)) + 120 : 0, rows = new Map<number, number>(), out = [...have];
  const widest = Math.max(...rest.map((e) => size(e).w));
  for (const id of order) {
    const e = rest.find((x) => x.id === id);
    if (!e) continue;
    const c = column.get(id)!, y = rows.get(c) ?? 0, h = size(e).h;
    rows.set(c, y + h + 60);
    out.push({ element: id, x: snap(c * (widest + 60)), y: snap(top + y + (y ? h / 2 : 0)) });
  }
  return out;
}
/** A free place near `at` for a new block. */
export function freePlace(at: Point, boxes: Box[], size: { w: number; h: number }): Point {
  let p = { x: snap(at.x), y: snap(at.y) };
  const hit = () => boxes.some((b) => p.x - size.w / 2 - 20 < b.x + b.w && p.x + size.w / 2 + 20 > b.x && p.y - size.h / 2 - 30 < b.y + b.h && p.y + size.h / 2 + 30 > b.y);
  for (let k = 0; k < 400 && hit(); k += 1) p = { x: p.x, y: p.y + 20 };
  return p;
}
