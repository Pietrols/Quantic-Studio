import { describe, expect, it } from "vitest";
import { besideBar, besideSymbol, besideWire, factorOf, folded, legible, place, touch, type Ask, type Part, type Placed, type Rect, type Wire } from "../../src/power/diagram/labels";

const symbol = (x: number, y: number, owner?: string): Part => ({ x: x - 14, y: y - 22, w: 28, h: 44, owner });
const value = (id: string, x: number, y: number, rank = 3): Ask => ({ id, owner: id, rank, variants: [["P 10.00 MW", "Q 3.00 Mvar"], ["P 10.00 MW"]], places: besideWire({ x, y: y + 22 }, false, 60), glyph: 6.1 });
const name = (id: string, x: number, y: number, text = id): Ask => ({ id, rank: 1, variants: folded(text), places: besideSymbol({ x, y }), glyph: 6.3, always: true });

describe("the size of the text on the drawing", () => {
  it("stays the same on the screen when the drawing is zoomed out, and grows with the drawing when it is zoomed in", () => {
    for (const scale of [0.4, 0.5, 0.7, 1]) expect(factorOf(scale) * scale).toBeCloseTo(1, 1);
    expect(factorOf(3)).toBe(1);
  });
  it("stops growing when a large network would be nothing but text, and says that it cannot be read", () => {
    expect(factorOf(0.05)).toBe(factorOf(0.1));
    expect([legible(0.05), legible(0.4), legible(2)]).toEqual([false, true, true]);
  });
});

describe("the places of names and values", () => {
  const spots = Array.from({ length: 60 }, (_, n) => ({ x: (n % 10) * 104, y: Math.floor(n / 10) * 100 }));
  const solid = spots.map((s, n) => symbol(s.x, s.y, `v${n}`));
  const asks = spots.flatMap((s, n) => [name(`n${n}`, s.x, s.y, `Feeder ${n}`), value(`v${n}`, s.x, s.y)]);
  for (const k of [1, 1.5, 2, 2.6]) it(`never cover an element or each other at factor ${k}`, () => {
    const { placed, hidden } = place(asks, solid, [], k), all = [...placed.values()].filter((l) => l.k > 1 || k === 1);
    all.forEach((a, n) => {
      for (const s of solid) expect(touch(a, s), `${a.id} on an element`).toBe(false);
      for (const b of all.slice(n + 1)) expect(touch(a, b), `${a.id} on ${b.id}`).toBe(false);
    });
    expect(spots.every((_, n) => placed.has(`n${n}`))).toBe(true); // a name is never left out
    // Each value is complete on the drawing or it is counted as hidden.
    for (let n = 0; n < spots.length; n += 1) expect(placed.get(`v${n}`)?.lines.length === 2).toBe(!hidden.includes(`v${n}`));
  });
  it("go to the most important label first, whatever the order of the data", () => {
    const only = (id: string, rank: number): Ask => ({ id, rank, variants: [["u 1.000 pu"]], places: () => [{ x: 0, y: 0 }], glyph: 6.1 });
    for (const list of [[only("a", 4), only("b", 2)], [only("b", 2), only("a", 4)]]) {
      const { placed, hidden } = place(list, [], [], 1);
      expect([[...placed.keys()], hidden]).toEqual([["b"], ["a"]]);
    }
  });
  it("show the main value of every element before a second line of any", () => {
    // Room for three lines at one spot: two boxes of one line fit there, a box of three lines and another one do not.
    const spot = (id: string, rank: number): Ask => ({ id, rank, variants: [["P", "Q", "I"], ["P", "Q"], ["P"]], places: (_, h) => [0, 20].filter((y) => y + h <= 40).map((y) => ({ x: 0, y })), glyph: 6.1 });
    const { placed, hidden } = place([spot("a", 1), spot("b", 2)], [], [], 1);
    expect([placed.get("a")!.lines, placed.get("b")!.lines]).toEqual([["P"], ["P"]]);
    expect(hidden).toEqual(["a", "b"]);
    expect(place([spot("a", 1)], [], [], 1).placed.get("a")!.lines).toEqual(["P", "Q", "I"]);
  });
  it("prefer a place that crosses no wire", () => {
    const ask = name("T1", 0, 0), free = place([ask], [], [], 1).placed.get("T1")!, moved = place([ask], [], [{ points: [{ x: -25, y: -100 }, { x: -25, y: 100 }] }], 1).placed.get("T1")!;
    expect(free.x).toBeLessThan(0);
    expect(moved.x).toBeGreaterThan(0);
  });
  it("never put the value of a branch on the wire of another one", () => {
    const wires = [-104, 104].map((x) => ({ points: [{ x, y: -50 }, { x, y: 150 }] })), ask = value("v", 0, 0);
    expect(place([ask], [], wires, 1).placed.get("v")!.lines).toHaveLength(2);
    const { placed, hidden } = place([ask], [], wires, 2.6); // too wide for the room between the two
    expect([placed.has("v"), hidden]).toEqual([false, ["v"]]);
  });
  describe("on a crowded busbar", () => {
    // The case of the review of pull request 118: a busbar from -50 to 50 with a wire every 20 units, so nowhere is there room for 67 units of text.
    const bar: Part = { x: -50, y: -4, w: 100, h: 8, owner: "A" }, area = { x: -200, y: -150, w: 400, h: 300 };
    const wires: Wire[] = Array.from({ length: 17 }, (_, n) => ({ owner: `w${n}`, points: [{ x: 20 * n - 160, y: -100 }, { x: 20 * n - 160, y: 100 }] }));
    const ask: Ask = { id: "v:A:v", owner: "A", rank: 2, variants: [["u 1.000 pu"]], places: besideBar({ x: 0, y: 0 }, 50, "right"), glyph: 6.1 };
    it("a value without a clear place is left out", () => {
      const { placed, hidden } = place([ask], [bar], wires, 1, area);
      expect([placed.size, hidden]).toEqual([0, ["v:A:v"]]);
    });
    it("or it says whose value it is", () => {
      const { placed, hidden } = place([{ ...ask, named: "A: u 1.000 pu" }], [bar], wires, 1, area);
      expect([placed.get("v:A:v")!.lines, hidden]).toEqual([["A: u 1.000 pu"], []]);
    });
    it("and with room it stands there without the name", () => {
      expect(place([{ ...ask, named: "A: u 1.000 pu" }], [bar], wires.slice(0, 5), 1, area).placed.get("v:A:v")!.lines).toEqual(["u 1.000 pu"]);
    });
  });
  it("stand closest to their own element, or carry its name", () => {
    let seed = 7;
    const draw = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
    const gap = (a: Rect, b: Rect) => Math.max(b.x - a.x - a.w, a.x - b.x - b.w, b.y - a.y - a.h, a.y - b.y - b.h);
    const flat = (w: Wire): Rect[] => w.points.slice(1).map((p, n) => { const q = w.points[n]!; return { x: Math.min(p.x, q.x), y: Math.min(p.y, q.y), w: Math.abs(p.x - q.x), h: Math.abs(p.y - q.y) }; });
    let bare = 0, named = 0, gone = 0;
    for (let drawing = 0; drawing < 60; drawing += 1) {
      const half = 80 + draw(200), k = 1 + draw(16) / 10, bar: Part = { x: -half, y: -4, w: 2 * half, h: 8, owner: "bar" }, wires: Wire[] = [], solid = [bar], asks: Ask[] = [];
      asks.push({ id: "bar", owner: "bar", rank: 2, variants: [["u 0.998 pu", "110.00 kV"], ["u 0.998 pu"]], places: besideBar({ x: 0, y: 0 }, half, "right"), glyph: 6.1, named: "Main busbar: u 0.998 pu" });
      for (let n = 0; n < 7; n += 1) {
        const id = `f${n}`, x = -half + 10 + draw(2 * half - 20), y = n % 2 ? 90 + draw(40) : -90 - draw(40), up = y > 0;
        const other = x - 60 + draw(120), port = { x, y: y + (up ? -22 : 22) };
        solid.push(symbol(x, y, id));
        wires.push({ owner: id, points: [port, { x, y: port.y / 2 }, { x: other, y: port.y / 2 }, { x: other, y: 0 }] });
        asks.push({ id, owner: id, rank: 4, variants: [["P 10.00 MW", "Q 3.00 Mvar"], ["P 10.00 MW"]], places: besideWire(port, up, Math.abs(port.y / 2)), glyph: 6.1 });
      }
      // Every other drawing has no room beyond the ends of its busbar.
      const { placed, hidden } = place(asks, solid, wires, k, drawing % 2 ? { x: -half - 30, y: -260, w: 2 * half + 60, h: 520 } : undefined);
      for (const ask of asks) {
        const at = placed.get(ask.id) as Placed | undefined;
        if (!at) { gone += 1; expect(hidden).toContain(ask.id); continue; }
        if (at.lines[0] === ask.named) { named += 1; continue; }
        bare += 1;
        const parts = [...solid.map((r) => ({ r: r as Rect, owner: r.owner })), ...wires.flatMap((w) => flat(w).map((r) => ({ r, owner: w.owner })))];
        const own = Math.min(...parts.filter((p) => p.owner === ask.id).map((p) => gap(at, p.r))), others = Math.min(...parts.filter((p) => p.owner !== ask.id).map((p) => gap(at, p.r)));
        expect(own, `${ask.id} on its own wire`).toBeGreaterThanOrEqual(0);
        expect(others, `${ask.id} in drawing ${drawing}`).toBeGreaterThan(own);
      }
    }
    expect(Math.min(bare, named, gone), `${bare} alone, ${named} with a name, ${gone} left out`).toBeGreaterThan(10); // all three happen
  });
  it("stay inside the part that Fit shows", () => {
    const area = { x: -20, y: -50, w: 200, h: 100 }, at = place([name("Utility", 0, 0)], [], [], 1, area).placed.get("Utility")!;
    expect(at.x).toBeGreaterThanOrEqual(area.x);
    expect(at.y).toBeGreaterThanOrEqual(area.y);
  });
  it("use the free end of a busbar when the other one is taken", () => {
    const ask: Ask = { id: "v", rank: 1, variants: [["u 1.000 pu"]], places: besideBar({ x: 0, y: 0 }, 50, "right"), glyph: 6.1 };
    expect(place([ask], [], [], 1).placed.get("v")!.x).toBe(55);
    expect(place([ask], [{ x: 54, y: -30, w: 100, h: 60 }], [], 1).placed.get("v")!.x).toBeLessThan(-50);
  });
  it("are found quickly in a network with 3000 elements", () => {
    const many = Array.from({ length: 3000 }, (_, n) => ({ x: (n % 60) * 104, y: Math.floor(n / 60) * 100 })), start = performance.now();
    place(many.flatMap((s, n) => [name(`n${n}`, s.x, s.y), value(`v${n}`, s.x, s.y)]), many.map((s, n) => symbol(s.x, s.y, `v${n}`)), many.map((s, n) => ({ owner: `v${n}`, points: [{ x: s.x, y: s.y }, { x: s.x, y: s.y + 100 }] })), 2);
    const took = performance.now() - start;
    console.info(`3000 elements: ${took.toFixed(0)} ms`);
    expect(took).toBeLessThan(2000);
  });
  it("fold a long name into two lines of about the same length", () => {
    expect(folded("Generator transformer 1")).toEqual([["Generator transformer 1"], ["Generator", "transformer 1"]]);
    expect(folded("T1")).toEqual([["T1"]]);
  });
});
