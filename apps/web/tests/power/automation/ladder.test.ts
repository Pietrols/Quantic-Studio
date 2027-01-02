/** Editing rungs as data (WP-5.16). */
import { describe, expect, it } from "vitest";
import { addOutput, branch, copyRung, elementsOf, findElement, flow, insert, moveRung, moveRungs, newRung, numbering, parts, removeElement, setElement, tidy, valueOf, versioned, type Node, type Part, type Rung } from "../../../src/power/automation/ladder";
import { EMPTY_AUTOMATION, type Model } from "../../../src/power/automation/model";

const c = (id: string): Part => ({ id, contact: "open", operand: id.toUpperCase() });
/** "a(b|cd)e" is a, then b or c and d, then e. "0" is a wire. */
function read(text: string): Node {
  let k = 0;
  const series = (): Node => { const found: Node[] = []; while (k < text.length && text[k] !== "|" && text[k] !== ")") { const x = text[k++]!; if (x === "(") { const ways = [series()]; while (text[k] === "|") { k += 1; ways.push(series()); } k += 1; found.push({ parallel: ways }); } else if (x !== "0") found.push(c(x)); } return { series: found }; };
  return series();
}
const write = (n: Node): string => ("series" in n ? n.series.map(write).join("") : "parallel" in n ? `(${n.parallel.map((w) => write(w) || "0").join("|")})` : n.id);
const rung = (text: string): Rung => ({ id: "r", condition: read(text), outputs: [{ id: "y", coil: "normal", operand: "Y" }, { id: "z", calculate: "N", value: "N + 1" }] });
const show = (rungs: Rung[]) => write(rungs[0]!.condition);

describe("rungs as data", () => {
  it("reads the elements in the order in which they run", () => {
    expect(elementsOf(rung("a(b|cd)e")).map((e) => e.id).join("")).toBe("abcdeyz");
    expect(findElement([rung("a"), { ...rung("b"), id: "s", outputs: [{ id: "x", coil: "set", operand: "Q" }] }], "x")).toEqual({ rung: 2, element: 2 });
    expect(findElement([rung("a")], "r")).toEqual({ rung: 1, element: 0 }); expect(findElement([rung("a")], "nobody")).toBeNull();
  });
  it("tidies without changing what a rung does", () => {
    expect(write(tidy({ series: [{ series: [c("a"), { series: [c("b")] }] }, { parallel: [c("c")] }, { parallel: [{ parallel: [c("d"), c("e")] }, { series: [] }] }] }))).toBe("abc(d|e|0)");
    expect(write(tidy(c("a")))).toBe("a");
  });
  it("inserts behind the selected element, at the start and before the outputs", () => {
    for (const [text, at, expected] of [["ab", "a", "axb"], ["ab", "b", "abx"], ["ab", "r", "xab"], ["ab", "y", "abx"], ["a(b|cd)e", "c", "a(b|cxd)e"], ["a(b|cd)e", "b", "a(bx|cd)e"], ["0", "r", "x"]] as const) expect(show(insert([rung(text)], at, c("x")))).toBe(expected);
    expect(insert([rung("a")], "nobody", c("x"))).toEqual([rung("a")]);
  });
  it("puts a branch around the selection", () => {
    for (const [text, from, to, expected] of [["ab", "a", "a", "(a|x)b"], ["abc", "a", "b", "(ab|x)c"], ["abc", "c", "b", "a(bc|x)"], ["(a|b)c", "a", "a", "(a|x|b)c"], ["(a|b)c", "b", "b", "(a|b|x)c"], ["(a|b)c", "a", "b", "(a|b|x)c"],
      ["(ab|c)d", "a", "a", "((a|x)b|c)d"], ["(ab|c)d", "a", "b", "(ab|x|c)d"], ["(ab|c)d", "b", "d", "((ab|c)d|x)"], ["a((b|c)d|e)", "b", "b", "a((b|x|c)d|e)"], ["a((b|c)d|e)", "b", "d", "a((b|c)d|x|e)"]] as const)
      expect([text, from, to, show(branch([rung(text)], from, to, c("x")))]).toEqual([text, from, to, expected]);
    expect(branch([rung("a")], "y", "y", c("x"))).toEqual([rung("a")]); // an output has no branch of contacts
  });
  it("takes elements away with the branches that they leave empty", () => {
    for (const [text, id, expected] of [["ab", "a", "b"], ["a", "a", ""], ["(a|b)c", "a", "bc"], ["(a|b|d)c", "b", "(a|d)c"], ["(ab|c)", "b", "(a|c)"], ["(a|0)c", "c", "(a|0)"], ["(a|0)c", "a", "c"], ["((a|b)d|e)", "b", "(ad|e)"]] as const) expect([text, id, show(removeElement([rung(text)], id))]).toEqual([text, id, expected]);
    const one = removeElement([rung("a")], "y"), none = removeElement(one, "z");
    expect(one[0]!.outputs.map((o) => o.id)).toEqual(["z"]); expect(none[0]!.outputs).toEqual([{ id: "z", coil: "normal", operand: "?" }]);
  });
  it("keeps every element exactly once through thousands of random changes", () => {
    let seed = 7;
    const dice = (n: number) => { seed = (seed * 48271) % 2147483647; return seed % n; };
    let rungs = [rung("a")], next = 0, known = new Set(["a", "y", "z"]);
    for (let k = 0; k < 4000; k += 1) {
      const all = elementsOf(rungs[0]!), pick = () => all[dice(all.length)]!.id, id = `n${next}`;
      if (all.length > 40 || (dice(3) === 0 && all.length > 3)) { const gone = pick(); rungs = removeElement(rungs, gone); if (gone !== "y" && gone !== "z") known.delete(gone); else if (rungs[0]!.outputs.length === 1 && !rungs[0]!.outputs.some((o) => o.id === gone)) known.delete(gone); }
      else { const a = pick(), before = rungs; rungs = dice(2) ? insert(rungs, a, c(id)) : branch(rungs, a, pick(), c(id)); if (rungs !== before) { known.add(id); next += 1; } }
      const now = elementsOf(rungs[0]!).map((e) => e.id);
      expect(now.length).toBe(known.size); expect(new Set(now)).toEqual(known);
      expect(tidy(rungs[0]!.condition)).toEqual(rungs[0]!.condition);
    }
  });
  it("changes, moves and copies", () => {
    const two = [rung("a(b|c)"), { ...rung("d"), id: "s" }];
    expect(elementsOf(setElement(two, { ...c("b"), operand: "New" } as Part)[0]!).find((e) => e.id === "b")).toMatchObject({ operand: "New" });
    expect(setElement(two, { id: "y", coil: "set", operand: "Y" })[0]!.outputs[0]).toEqual({ id: "y", coil: "set", operand: "Y" });
    expect(moveRung(two, "s", -1).map((r) => r.id)).toEqual(["s", "r"]); expect(moveRung(two, "s", 1)).toBe(two); expect(moveRung(two, "r", -1)).toBe(two);
    const model = { ...EMPTY_AUTOMATION.model, program_units: [{ id: "u", name: "U", kind: "program", variables: [], body: { language: "ld", rungs: [{ ...newRung(numbering(EMPTY_AUTOMATION.model, "e")) }] } }] } as Model;
    const copied = copyRung((model.program_units[0]!.body as { rungs: Rung[] }).rungs, "e-1", numbering(model, "e"));
    expect(copied.flatMap((r) => [r.id, ...elementsOf(r).map((e) => e.id)])).toEqual(["e-1", "e-2", "e-3", "e-4", "e-5", "e-6"]);
    expect(versioned(model).schema_version).toBe("1.1.0"); expect(versioned(EMPTY_AUTOMATION.model)).toBe(EMPTY_AUTOMATION.model);
  });
});
describe("power", () => {
  const lit = (text: string, on: string) => { const r = rung(text), all = elementsOf(r), f = flow(r, 3, all.flatMap((e, k) => (on.includes(e.id) ? [[3, k + 1] as [number, number]] : []))); return { on: all.filter((e) => f.on.has(e)).map((e) => e.id).join(""), arrives: all.filter((e) => f.arrives.has(e)).map((e) => e.id).join("") }; };
  it("follows the elements that let it pass", () => {
    expect(lit("a(b|cd)e", "acd")).toEqual({ on: "acd", arrives: "abcde" });
    expect(lit("a(b|cd)e", "abe")).toEqual({ on: "abeyz", arrives: "abceyz" });
    expect(lit("0", "")).toEqual({ on: "yz", arrives: "yz" });
    expect(lit("a", "")).toEqual({ on: "", arrives: "a" });
    expect(flow(rung("a"), 1, [[2, 1]]).on.size).toBe(0);
  });
  it("finds the value of a plain operand", () => {
    const rows = [{ name: "Start", value: true }, { name: "T1", value: { Q: false, ET: 20 } }];
    expect([valueOf("start", rows), valueOf(" T1 . et ", rows), valueOf("T1", rows), valueOf("NOT Start", rows), valueOf("?", rows), valueOf("Nobody", rows)]).toEqual([true, 20, undefined, undefined, undefined, undefined]);
    expect(parts(read("a(b|c)")).length).toBe(3);
  });
});

describe("breakpoints on rungs", () => {
  // Codex finding on PR 134: a mark must follow its rung when rungs change places, not stay at its number.
  it("follows a rung that is moved, and is lost with a deleted rung", () => {
    expect(moveRungs("r1\nr2", "r2\nr1", [1])).toEqual([2]);
    expect(moveRungs("r1\nr2\nr3", "r3\nr1\nr2", [1, 3])).toEqual([1, 2]);
    expect(moveRungs("r1\nr2\nr3", "r1\nr3", [2, 3])).toEqual([2]);
    expect(moveRungs("r1\nr2", "r0\nr1\nr2", [2])).toEqual([3]);
    expect(moveRungs("r1", "r1", [1])).toEqual([1]);
  });
});
