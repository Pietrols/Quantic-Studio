/** Places names and result boxes so that they can be read and cover nothing. Pure geometry in drawing units.
 *
 *  Text keeps its size on the screen when the drawing is zoomed out: with s pixels per unit the text is drawn k = 1 / s times larger.
 *  Labels are placed one after the other, the most important first, and grow afterwards where there is room. Each has a list of places beside its own element, best one first.
 *  A place that touches a symbol, a busbar or an earlier label is out. A value also keeps CLEAR of the wires and symbols of all other elements: it stands closer
 *  to its own element than to any other one, so it cannot be read as the value of a neighbour. Without such a place it is tried with fewer lines, then with the
 *  name of its element in the box, and is then left out, because a value that can be misread is worse than none. */
import type { Point } from "./layout";

export type Rect = { x: number; y: number; w: number; h: number };
export type Part = Rect & { owner?: string };
export type Wire = { owner?: string; points: Point[] };
export type Ask = { id: string; rank: number; /** The element that the label belongs to. */ owner?: string; /** From complete to short. */ variants: string[][]; /** Top left corner of a label of this size, best place first. */ places: (w: number, h: number) => Point[]; glyph: number; /** A name: it says itself whose it is, so it may cross a wire. It is drawn smaller when nothing is free and is never left out. */ always?: boolean;
  /** The main value with the name of its element, for a place where the value alone could be misread. */ named?: string };
export type Placed = Rect & { id: string; lines: string[]; k: number };

export const LINE = 12, PAD = 3, LARGEST = 3.2;
/** Room between a value and other elements. Its own wire is 6 units away and its own symbol or busbar 4 or 5. */
export const CLEAR = 8;
/** How much larger than the drawing its text is. Beyond LARGEST a large network would be nothing but text. */
export const factorOf = (scale: number) => Math.min(LARGEST, Math.max(1, Math.round(20 / scale) / 20));
/** Below this size on the screen a value cannot be read, so it is not drawn. */
export const legible = (scale: number) => factorOf(scale) * scale >= 0.8;
export const touch = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
/** The smallest rectangle around two others. */
export const around = (a: Rect, b: Rect): Rect => {
  const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
};

/** Rectangles by cells of a grid, so a network with thousands of symbols is not compared pair by pair. */
class Cells {
  private cells = new Map<string, Part[]>();
  private *keys(r: Rect) {
    for (let i = Math.floor(r.x / 120); i <= Math.floor((r.x + r.w) / 120); i += 1) for (let j = Math.floor(r.y / 120); j <= Math.floor((r.y + r.h) / 120); j += 1) yield `${i},${j}`;
  }
  add(r: Part) { for (const key of this.keys(r)) { const list = this.cells.get(key); if (list) list.push(r); else this.cells.set(key, [r]); } }
  drop(r: Rect) { for (const key of this.keys(r)) { const list = this.cells.get(key)!; list.splice(list.indexOf(r), 1); } }
  hits(r: Rect, except?: string) { const found = new Set<Rect>(); for (const key of this.keys(r)) for (const other of this.cells.get(key) ?? []) if (touch(r, other) && (except === undefined || other.owner !== except)) found.add(other); return found.size; }
}

export function place(asks: Ask[], solid: Part[], wires: Wire[], k: number, area?: Rect): { placed: Map<string, Placed>; /** Values that are left out or shown in part. */ hidden: string[] } {
  const taken = new Cells(), others = new Cells(), lines = new Cells(), placed = new Map<string, Placed>(), hidden: string[] = [];
  solid.forEach((r) => { taken.add(r); others.add(r); });
  for (const { owner, points } of wires) points.slice(1).forEach((p, n) => { const q = points[n]!; lines.add({ x: Math.min(p.x, q.x) - 1, y: Math.min(p.y, q.y) - 1, w: Math.abs(p.x - q.x) + 2, h: Math.abs(p.y - q.y) + 2, owner }); });
  const sizeOf = (text: string[], glyph: number, by: number) => ({ w: (Math.max(...text.map((l) => l.length)) * glyph + 2 * PAD) * by, h: (text.length * LINE + PAD) * by });
  // Fit shows `area`, so a label outside of it would be cut off.
  const outside = (r: Rect) => !!area && (r.x < area.x || r.y < area.y || r.x + r.w > area.x + area.w || r.y + r.h > area.y + area.h);
  const near = (r: Rect): Rect => ({ x: r.x - CLEAR, y: r.y - CLEAR, w: r.w + 2 * CLEAR, h: r.h + 2 * CLEAR });
  const misread = (r: Rect, owner = "") => lines.hits(r) > 0 || lines.hits(near(r), owner) > 0 || others.hits(near(r), owner) > 0;
  type Best = Rect & { lines: string[]; cost: number };
  const search = (ask: Ask, by: number, from = 0, variants = ask.variants, free = !!ask.always): Best | null => {
    let best: Best | null = null;
    variants.forEach((text, short) => {
      if (short < from) return;
      const { w, h } = sizeOf(text, ask.glyph, by);
      ask.places(w, h).forEach((p, n) => {
        // A shorter name is only worth it when the complete one would cross several wires or has no place at all.
        const at = { ...p, w, h }, cost = n + 40 * short;
        if ((best && cost >= best.cost) || outside(at) || taken.hits(at)) return;
        if (!free && misread(at, ask.owner)) return;
        const total = cost + (free ? 12 * lines.hits(at) : 0);
        if (!best || total < best.cost) best = { ...at, lines: text, cost: total };
      });
    });
    return best;
  };
  const order = [...asks].sort((a, b) => a.rank - b.rank);
  // First every label with its main line, so that no element stays without a value because its neighbour shows three.
  for (const ask of order) {
    let by = k, best = search(ask, by, ask.always ? 0 : ask.variants.length - 1);
    for (const less of ask.always ? [0.85, 0.7, 0.55] : []) if (!best) { by = Math.max(1, less * k); best = search(ask, by); }
    if (!best && ask.named) best = search(ask, k, 0, [[ask.named]], true);
    if (!best && ask.always) {
      const text = ask.variants[0]!, { w, h } = sizeOf(text, ask.glyph, 1), at = { ...ask.places(w, h)[0]!, w, h };
      taken.add(at);
      placed.set(ask.id, { id: ask.id, ...at, lines: text, k: 1 });
      continue;
    }
    if (!best) { hidden.push(ask.id); continue; }
    const { x, y, w, h, lines: text } = best, label = { id: ask.id, x, y, w, h, lines: text, k: by };
    taken.add(label);
    placed.set(ask.id, label);
  }
  // Then the boxes grow by their other lines where there is room.
  for (const ask of order) {
    const old = placed.get(ask.id);
    if (ask.always || ask.variants.length < 2 || !old) continue;
    taken.drop(old);
    // The main line keeps its place when nothing longer is found, also where it carries the name.
    const { x, y, w, h, lines: text } = search(ask, k) ?? old, label = { id: ask.id, x, y, w, h, lines: text, k };
    taken.add(label);
    placed.set(ask.id, label);
    if (text.length < ask.variants[0]!.length) hidden.push(ask.id);
  }
  return { placed, hidden };
}

/** A name of several words may also stand on two lines. */
export function folded(name: string): string[][] {
  const words = name.split(" ");
  if (words.length < 2) return [[name]];
  const cut = words.map((_, n) => n).slice(1).sort((a, b) => Math.max(words.slice(0, a).join(" ").length, words.slice(a).join(" ").length) - Math.max(words.slice(0, b).join(" ").length, words.slice(b).join(" ").length))[0]!;
  return [[name], [words.slice(0, cut).join(" "), words.slice(cut).join(" ")]];
}
/** Beside a symbol: left, right, then a little higher or lower, then under and over it. */
export const besideSymbol = (s: Point) => (w: number, h: number): Point[] => [
  { x: s.x - 18 - w, y: s.y - h / 2 }, { x: s.x + 18, y: s.y - h / 2 },
  ...[0.5, -0.5].flatMap((d) => [{ x: s.x - 18 - w, y: s.y - h / 2 + d * h }, { x: s.x + 18, y: s.y - h / 2 + d * h }]),
  { x: s.x - w / 2, y: s.y + 26 }, { x: s.x - w / 2, y: s.y - 26 - h }, { x: s.x + 6, y: s.y + 26 }, { x: s.x - 6 - w, y: s.y + 26 },
];
/** Beside a relay or a fault mark, close to it on every side. */
export const besideMark = (s: Point) => (w: number, h: number): Point[] => [
  { x: s.x + 13, y: s.y - h / 2 }, { x: s.x - 13 - w, y: s.y - h / 2 },
  ...[0.4, -0.4].flatMap((d) => [{ x: s.x + 13, y: s.y - h / 2 + d * h }, { x: s.x - 13 - w, y: s.y - h / 2 + d * h }]),
  { x: s.x + 6, y: s.y + 13 }, { x: s.x + 6, y: s.y - 13 - h }, { x: s.x - 6 - w, y: s.y + 13 }, { x: s.x - 6 - w, y: s.y - 13 - h },
];
/** Beside a busbar: its ends first, then above and below it. */
export const besideBar = (s: Point, half: number, side: "left" | "right") => (w: number, h: number): Point[] => {
  const left = { x: s.x - half - 5 - w, y: s.y - h / 2 }, right = { x: s.x + half + 5, y: s.y - h / 2 };
  const along = [0, 0.25, 0.5, 0.75, 1].map((d) => s.x - half + d * Math.max(0, 2 * half - w)), row = side === "left" ? along : [...along].reverse();
  return [...(side === "left" ? [left, right] : [right, left]), ...row.flatMap((x) => [{ x, y: s.y - 5 - h }, { x, y: s.y + 5 }])];
};
/** Beside the wire that leaves a symbol at `port`: close to the symbol first, then further along the wire. */
export const besideWire = (port: Point, up: boolean, length: number) => (w: number, h: number): Point[] => {
  const free = Math.max(0, length - h - 6), out: Point[] = [];
  for (const d of [0, 0.35, 0.7, 1]) { const y = up ? port.y - h + 2 - d * free : port.y - 2 + d * free; out.push({ x: port.x + 6, y }, { x: port.x - 6 - w, y }); }
  return out;
};
