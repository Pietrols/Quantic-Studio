/** Diagram geometry: automatic placement, connection points and orthogonal wires. No engineering data lives here. */
import { CLASSES, classOf, find, rowsOf, terminalsOf, type Network, type Side } from "../model";

export type Point = { x: number; y: number };
export type Sym = { id: string; element_id: string; symbol: string; x: number; y: number; rotation: number; mirror: boolean; side_anchors: Record<string, Point> };
export type Diagram = { id: string; name: string; symbols: Sym[]; connections: { id: string; from_symbol_id: string; to_symbol_id: string; points: Point[] }[] };
export type Diagrams = { schema_version: string; diagrams: Diagram[] };
export type Wire = { side: Side; from: Sym; to: Sym; port: Point; points: Point[]; up: boolean };

export const GRID = 10;
export const HALF = 22;
const SLOT = 104, LEVEL = 200, ONE_PORT = 76, GAP = 200;
export const snap = (v: number) => Math.round(v / GRID) * GRID;
export const reach = (bar: Sym) => bar.side_anchors.right?.x ?? 80;
const clamp = (v: number, low: number, high: number) => Math.min(Math.max(v, low), high);

export function makeSymbol(taken: Set<string>, element: string, symbol: string, x: number, y: number, half?: number): Sym {
  let id = `sym-${element}`;
  for (let n = 2; taken.has(id); n += 1) id = `sym-${element}-${n}`;
  taken.add(id);
  return { id, element_id: element, symbol, x: snap(x), y: snap(y), rotation: 0, mirror: false, side_anchors: half ? { right: { x: snap(half), y: 0 } } : {} };
}

/** Wires of one equipment symbol to the nearest drawn copy of each terminal. Ports face the busbar they go to. */
export function wiresOf(sym: Sym, network: Network, bars: Map<string, Sym[]>): Wire[] {
  const found = find(network, sym.element_id);
  if (!found || sym.symbol === "terminals") return [];
  const ends = terminalsOf(found.key, found.row).flatMap(({ side, terminal }) => {
    const copies = bars.get(terminal) ?? [];
    const near = [...copies].sort((a, b) => Math.hypot(a.x - sym.x, a.y - sym.y) - Math.hypot(b.x - sym.x, b.y - sym.y))[0];
    return near ? [{ side, bar: near, up: near.y < sym.y }] : [];
  });
  return ends.map((end) => {
    const same = ends.filter((e) => e.up === end.up).sort((a, b) => a.bar.x - b.bar.x);
    const port = { x: sym.x + (same.indexOf(end) - (same.length - 1) / 2) * 24, y: sym.y + (end.up ? -HALF : HALF) };
    const x = clamp(port.x, end.bar.x - reach(end.bar) + 6, end.bar.x + reach(end.bar) - 6);
    const middle = (port.y + end.bar.y) / 2;
    const points = x === port.x ? [port, { x, y: end.bar.y }] : [port, { x: port.x, y: middle }, { x, y: middle }, { x, y: end.bar.y }];
    return { side: end.side, from: sym, to: end.bar, port, points, up: end.up };
  });
}
export function barsOf(diagram: Diagram) {
  const bars = new Map<string, Sym[]>();
  for (const s of diagram.symbols) if (s.symbol === "terminals") bars.set(s.element_id, [...(bars.get(s.element_id) ?? []), s]);
  return bars;
}
/** Wires of the whole diagram. Two horizontal runs never share a line, because that would look like a connection. */
export function routesOf(symbols: Sym[], network: Network, bars: Map<string, Sym[]>): Map<string, Wire[]> {
  const lanes = new Map<number, [number, number][]>();
  return new Map(symbols.map((s) => [s.id, wiresOf(s, network, bars).map((wire) => {
    const [port, first, second, end] = wire.points;
    if (!first || !second || !end || !port) return wire;
    const low = Math.min(first.x, second.x), high = Math.max(first.x, second.x), room = Math.abs(end.y - port.y) / 2 - 8;
    for (let k = 0; ; k += 1) {
      // With no free lane left the first one is used again; moving a symbol then gives the wire room.
      const shift = Math.ceil(k / 2) * 8 * (k % 2 ? 1 : -1), full = Math.abs(shift) > room, y = Math.round((first.y + (full ? 0 : shift)) / 8) * 8;
      if (!full && lanes.get(y)?.some(([a, b]) => a <= high + 4 && b >= low - 4)) continue;
      lanes.set(y, [...(lanes.get(y) ?? []), [low, high]]);
      return { ...wire, points: [port, { x: first.x, y }, { x: second.x, y }, end] };
    }
  })]));
}
/** The stored connection list follows the electrical model, so it can never disagree with it. */
export function withConnections(diagram: Diagram, network: Network): Diagram {
  const bars = barsOf(diagram);
  const routes = routesOf(diagram.symbols, network, bars);
  const connections = diagram.symbols.flatMap((s) => routes.get(s.id)!.map((w) => ({ id: `${s.id}:${w.side}`, from_symbol_id: s.id, to_symbol_id: w.to.id, points: w.points })));
  return { ...diagram, connections };
}

/** Distance of every terminal from a source, so supply is drawn at the top and load at the bottom. */
function levelsOf(network: Network) {
  const next = new Map<string, string[]>(network.terminals.map((t: { id: string }) => [t.id, []]));
  for (const { key, sides } of CLASSES) if (sides.length > 1)
    for (const row of rowsOf(network, key)) {
      const ids = terminalsOf(key, row).map((c) => c.terminal);
      // A coupler joins busbars of one board; keep both on one level through their other connections.
      if (key !== "switches") for (const a of ids) for (const b of ids) if (a !== b) next.get(a)?.push(b);
    }
  const levels = new Map<string, number>();
  const spread = (seeds: string[]) => {
    const queue = seeds.filter((id) => next.has(id) && !levels.has(id));
    for (const id of queue) levels.set(id, 0);
    while (queue.length) {
      const id = queue.shift()!;
      for (const other of next.get(id)!) if (!levels.has(other)) { levels.set(other, levels.get(id)! + 1); queue.push(other); }
    }
  };
  spread(rowsOf(network, "external_grids").map((r) => r.bus.terminal));
  // Without a grid the reference machine is the top. All machines at once would put a transmission network on one line.
  if (!levels.size) spread(rowsOf(network, "synchronous_machines").filter((r) => r.control === "slack").map((r) => r.bus.terminal));
  spread(rowsOf(network, "synchronous_machines").map((r) => r.bus.terminal));
  for (const t of network.terminals) spread([t.id]);
  return levels;
}

export function autoLayout(network: Network, id = "main", name = "Single-line diagram"): Diagram {
  const levels = levelsOf(network), taken = new Set<string>(), symbols: Sym[] = [];
  const above = new Map<string, string[]>(), below = new Map<string, string[]>();
  const add = (map: Map<string, string[]>, t: string, e: string) => map.set(t, [...(map.get(t) ?? []), e]);
  const branches: { key: string; id: string; low: string; high: string; flat: boolean }[] = [];
  for (const { key, sides } of CLASSES) for (const row of rowsOf(network, key)) {
    const ids = terminalsOf(key, row).map((c) => c.terminal).filter((t) => levels.has(t));
    if (sides.length === 1 && ids[0]) add(["loads", "asynchronous_machines", "shunts", "earthing_transformers"].includes(key) ? below : above, ids[0], row.id);
    if (sides.length > 1 && ids.length > 1) {
      const sorted = [...ids].sort((a, b) => levels.get(a)! - levels.get(b)!);
      const high = sorted[0]!, low = sorted[sorted.length - 1]!;
      const flat = levels.get(high) === levels.get(low);
      branches.push({ key, id: row.id, low, high, flat });
      if (!flat) { add(above, low, row.id); add(below, high, row.id); }
    }
  }
  const bars = new Map<string, Sym>();
  const deepest = Math.max(0, ...levels.values());
  const halfOf = (t: string) => Math.max(80, (Math.max((above.get(t) ?? []).length, (below.get(t) ?? []).length) * SLOT) / 2);
  // A level wider than this goes on several rows, so that a large network fills a sheet instead of a ribbon.
  const all = [...levels.keys()].reduce((a, t) => a + 2 * halfOf(t) + GAP, 0), widest = Math.max(3000, Math.sqrt(all * LEVEL * 2));
  let y = 0;
  for (let level = 0; level <= deepest; level += 1) {
    const members = [...levels].filter(([, l]) => l === level).map(([t]) => t);
    const wish = new Map(members.map((t) => {
      const parents = branches.filter((b) => b.low === t && bars.has(b.high)).map((b) => bars.get(b.high)!.x);
      return [t, parents.length ? parents.reduce((a, b) => a + b, 0) / parents.length : 0];
    }));
    members.sort((a, b) => wish.get(a)! - wish.get(b)!);
    const total = members.reduce((a, t) => a + 2 * halfOf(t) + GAP, -GAP), count = Math.ceil(total / widest);
    // Neighbours in the wished order go below each other, so every row spans the whole width.
    for (let k = 0; k < count; k += 1) {
      const row = members.filter((_, n) => n % count === k), width = row.reduce((a, t) => a + 2 * halfOf(t) + GAP, -GAP);
      let x = -width / 2;
      for (const t of row) {
        const half = halfOf(t), sym = makeSymbol(taken, t, "terminals", x + half, y, half);
        bars.set(t, sym);
        symbols.push(sym);
        x += 2 * half + GAP;
      }
      y += LEVEL;
    }
  }
  const slot = (list: string[], bar: Sym, e: string) => bar.x - reach(bar) + SLOT / 2 + list.indexOf(e) * SLOT;
  for (const [map, sign] of [[above, -1], [below, 1]] as const) for (const [t, list] of map) {
    const bar = bars.get(t)!;
    // Equipment hangs from the right-hand slots; branches leave from the left-hand ones.
    list.sort((a, b) => Number(!branches.some((r) => r.id === a)) - Number(!branches.some((r) => r.id === b)));
    for (const e of list) {
      const found = find(network, e)!;
      if (classOf(found.key).sides.length === 1) symbols.push(makeSymbol(taken, e, found.key, slot(list, bar, e), bar.y + sign * ONE_PORT));
    }
  }
  for (const b of branches) {
    const low = bars.get(b.low)!, high = bars.get(b.high)!;
    if (b.flat) symbols.push(makeSymbol(taken, b.id, b.key, (low.x + high.x) / 2 + (high.x < low.x ? reach(high) - reach(low) : reach(low) - reach(high)) / 2, low.y - 62));
    else symbols.push(makeSymbol(taken, b.id, b.key, slot(above.get(b.low)!, low, b.id), low.y - LEVEL / 2));
  }
  return withConnections({ id, name, symbols, connections: [] }, network);
}

/** Free place for a new symbol beside the terminals it connects to. */
export function placeFor(key: string, terminals: string[], diagram: Diagram): Point {
  const bars = barsOf(diagram), found = terminals.flatMap((t) => bars.get(t)?.slice(0, 1) ?? []);
  if (!found.length) return { x: 0, y: 0 };
  let x: number, y: number;
  if (found.length === 1) {
    const under = ["loads", "asynchronous_machines", "shunts", "earthing_transformers"].includes(key);
    x = found[0]!.x - reach(found[0]!) + SLOT / 2;
    y = found[0]!.y + (under ? ONE_PORT : -ONE_PORT);
  } else {
    x = found.reduce((a, s) => a + s.x, 0) / found.length;
    y = found.reduce((a, s) => a + s.y, 0) / found.length;
  }
  while (diagram.symbols.some((s) => s.symbol !== "terminals" && Math.abs(s.x - x) < 60 && Math.abs(s.y - y) < 60)) x += SLOT;
  return { x: snap(x), y: snap(y) };
}
/** The corners of the drawing with room for the names, whose text is `k` times as large as the drawing. */
export function boundsOf(diagram: Diagram, k = 1) {
  if (!diagram.symbols.length) return { x: -400, y: -250, w: 800, h: 500 };
  const xs = diagram.symbols.flatMap((s) => (s.symbol === "terminals" ? [s.x - reach(s) - 90 * k, s.x + reach(s) + 90 * k] : [s.x - 60 * k, s.x + 60 * k]));
  const ys = diagram.symbols.map((s) => s.y);
  const x = Math.min(...xs) - 10, y = Math.min(...ys) - 40;
  return { x, y, w: Math.max(...xs) + 10 - x, h: Math.max(...ys) + 45 - y };
}
