import { describe, expect, it } from "vitest";
import { besideBar, besideSymbol, besideWire, factorOf, folded, legible, place, touch, type Ask, type Rect } from "../../src/power/diagram/labels";

const symbol = (x: number, y: number): Rect => ({ x: x - 14, y: y - 22, w: 28, h: 44 });
const value = (id: string, x: number, y: number, rank = 3): Ask => ({ id, rank, variants: [["P 10.00 MW", "Q 3.00 Mvar"], ["P 10.00 MW"]], places: besideWire({ x, y: y + 22 }, false, 60), glyph: 6.1 });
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
  const solid = spots.map((s) => symbol(s.x, s.y));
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
    const ask = name("T1", 0, 0), free = place([ask], [], [], 1).placed.get("T1")!, moved = place([ask], [], [[{ x: -25, y: -100 }, { x: -25, y: 100 }]], 1).placed.get("T1")!;
    expect(free.x).toBeLessThan(0);
    expect(moved.x).toBeGreaterThan(0);
  });
  it("never put the value of a branch on the wire of another one", () => {
    const wires = [-104, 104].map((x) => [{ x, y: -50 }, { x, y: 150 }]), ask: Ask = { ...value("v", 0, 0), offWires: true };
    expect(place([ask], [], wires, 1).placed.get("v")!.lines).toHaveLength(2);
    const { placed, hidden } = place([ask], [], wires, 2.6); // too wide for the room between the two
    expect([placed.has("v"), hidden]).toEqual([false, ["v"]]);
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
    place(many.flatMap((s, n) => [name(`n${n}`, s.x, s.y), value(`v${n}`, s.x, s.y)]), many.map((s) => symbol(s.x, s.y)), many.map((s) => [{ x: s.x, y: s.y }, { x: s.x, y: s.y + 100 }]), 2);
    const took = performance.now() - start;
    console.info(`3000 elements: ${took.toFixed(0)} ms`);
    expect(took).toBeLessThan(2000);
  });
  it("fold a long name into two lines of about the same length", () => {
    expect(folded("Generator transformer 1")).toEqual([["Generator transformer 1"], ["Generator", "transformer 1"]]);
    expect(folded("T1")).toEqual([["T1"]]);
  });
});
