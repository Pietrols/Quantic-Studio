import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../../src/power/api";
import { besideOf } from "../../../src/power/automation/Code";
import { DebugBar, holdText, whereText } from "../../../src/power/automation/Debugger";
import { holds, longer, walker, type Answer, type Question } from "../../../src/power/automation/debugger";
import type { AutomationDoc, Model, Unit } from "../../../src/power/automation/model";
import { Programs } from "../../../src/power/automation/Programs";
import { byLine, complete, indentAfter, moveLines, tokens, type Symbols } from "../../../src/power/automation/st";
import { plc } from "../../../src/power/automation/store";
import { bench } from "../../../src/power/store";

const example = (): AutomationDoc => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/automation/plc_basics/automation.json"), "utf-8"));
const symbols: Symbols = { words: ["IF", "THEN", "END_IF", "FOR", "DO", "FALSE", "TRUE"], blocks: { TON: { inputs: { IN: "BOOL", PT: "TIME" }, outputs: { Q: "BOOL", ET: "TIME" } }, R_TRIG: { inputs: { CLK: "BOOL" }, outputs: { Q: "BOOL" } } }, functions: { LIMIT: ["MN", "IN", "MX"] }, conversions: ["INT_TO_REAL", "INT_TO_DINT"] };
const kinds = (text: string) => tokens(text, symbols).map((t) => `${t.kind}:${text.slice(t.start, t.end)}`);
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the text", () => {
  it("knows words, names, numbers, texts and comments", () => {
    expect(kinds("IF x1 THEN a := 16#FF + T#1s500ms; // end")).toEqual(["word:IF", "name:x1", "word:THEN", "name:a", "other::", "other:=", "number:16#FF", "other:+", "number:T#1s500ms", "other:;", "comment:// end"]);
    expect(kinds("'it$'s IF' (* a\nIF *) Ton limit(1.5e-3)")).toEqual(["text:'it$'s IF'", "comment:(* a\nIF *)", "type:Ton", "call:limit", "other:(", "number:1.5e-3", "other:)"]);
    // A range is two numbers, and what is not closed goes on to its end.
    expect(kinds("1..10")).toEqual(["number:1", "other:.", "other:.", "number:10"]); expect(kinds("'open\nx (* never")).toEqual(["text:'open", "name:x", "comment:(* never"]);
    expect(kinds("constructor __proto__ toString")).toEqual(["name:constructor", "name:__proto__", "name:toString"]);
  });
  it("cuts the pieces at the ends of the lines", () => {
    const text = "a (* b\n\nc *) d\n";
    expect(byLine(text, tokens(text, symbols)).map((l) => l.map((t) => `${t.kind}:${t.start}-${t.end}`))).toEqual([["name:0-1", "comment:2-6"], [], ["comment:0-4", "name:5-6"], []]);
  });
  it("goes on with the white space of the line", () => {
    expect(indentAfter("  a := 1;", 9)).toBe("  "); expect(indentAfter("IF x THEN // go", 15)).toBe("  "); expect(indentAfter("x\n", 2)).toBe(""); expect(indentAfter("    IF x THEN", 6)).toBe("    ");
  });
  it("moves breakpoints with their lines", () => {
    const old = "a\nb\nc\nd";
    expect(moveLines(old, "a\nnew\nb\nc\nd", [1, 2, 4])).toEqual([1, 3, 5]); expect(moveLines(old, "a\nd", [1, 2, 3, 4])).toEqual([1, 2]);
    expect(moveLines(old, "a\nB\nc\nd", [2])).toEqual([2]); expect(moveLines(old, "", [2, 3])).toEqual([]); expect(moveLines("a\na\na", "a\na", [1, 3])).toEqual([1]);
  });
});

describe("completion", () => {
  const m = example().model, unit = m.program_units.find((u) => u.id === "tank")!;
  const labels = (text: string, own: Unit = unit, model: Model = m, asked = false) => complete(text.replace("|", ""), text.indexOf("|"), own, model, symbols, asked)?.offers.map((o) => o.label) ?? null;
  it("offers variables, functions, values and words by their beginning", () => {
    expect(labels("Le|")).toEqual(["LevelRaw", "Level"]); expect(labels("Pump := Fa|")).toEqual(["FALSE"]); expect(labels("Level := Li|")).toEqual(["LIMIT(MN, IN, MX)"]);
    expect(labels("CASE Mode_ OF Au|")).toEqual(["Auto"]); expect(labels("Level := Sc|")).toEqual(["Scale(Raw, Full)"]); expect(labels("Level := INT_TO_R|")).toEqual(["INT_TO_REAL(IN)"]);
    expect(labels("zz|")).toBeNull(); expect(labels("|")).toBeNull(); expect(labels("|", unit, m, true)!.length).toBeGreaterThan(5);
  });
  it("leads into structures, blocks and arrays", () => {
    expect(labels("x := Set.|")).toEqual(["Low", "High"]); expect(labels("x := Set.h|")).toEqual(["High"]); expect(labels("IF Delay.|")).toEqual(["Q", "ET"]); expect(labels("x := Level.|")).toBeNull(); expect(labels("x := No.|")).toBeNull();
    const own = { ...unit, variables: [...unit.variables, { id: "g", name: "Grid", section: "internal" as const, type: { array: [{ low: 1, high: 3 }], of: "Limits" } }] };
    expect(labels("x := Grid[i + 1].|", own)).toEqual(["Low", "High"]); expect(labels("x := Grid.|", own)).toBeNull(); expect(labels("x := Set[1].|", own)).toBeNull();
  });
  it("writes a call with its inputs, and offers them inside the parentheses", () => {
    const found = complete("Del", 3, unit, m, symbols)!;
    expect(found.offers[0]).toMatchObject({ label: "Delay(IN := , PT := );", caret: 12 }); expect(labels("x := Del|")).toEqual(["Delay"]);
    expect(labels("Delay(|", unit, m, true)!.slice(0, 4)).toEqual(["IN := ", "PT := ", "Q => ", "ET => "]); expect(labels("Delay(IN := x, P|")).toEqual(["PT := ", "Pump"]); expect(labels("Delay(IN := P|")).toEqual(["Pump"]);
  });
  it("is silent in comments, texts and numbers", () => {
    expect(labels("// Le|")).toBeNull(); expect(labels("(* Le| *)")).toBeNull(); expect(labels("s := 'Le|")).toBeNull(); expect(labels("s := 'Le|'")).toBeNull(); expect(labels("x := 16#Le|")).toBeNull();
  });
});

const answer = (more: Partial<Answer> = {}): Answer => ({ status: "boundary", reason: null, scan: 0, scans: 72, period_ms: 100, time_ms: 0, state: "s0", place: null, fault: null, program: null, tags: [], forces: [], watch: [], breakpoints: [], diagnostics: [],
  frames: [{ unit_id: "tank", unit_name: "TankPump", path: "TankPump_1", span: null, variables: [], beside: [] }, { unit_id: "horn", unit_name: "AlarmHorn", path: "AlarmHorn_1", span: null, variables: [], beside: [{ line: 2, name: "NewAlarm", value: { Q: true } }, { line: 3, name: null, value: true }, { line: 3, name: "Horn", value: true }] }], ...more });
const open = async (first = answer()) => {
  const doc = example(), asked: Question[] = [], waiting: ((a: Answer | ApiError) => void)[] = [];
  bench.state = { ...bench.state, project: "p", doc: { ...bench.state.doc, automation: doc } as never };
  plc.enter(`other-${Math.random()}`); plc.set({ of: "p", tab: "programs" });
  vi.spyOn(api.automation, "debug").mockImplementation((_, q) => { asked.push(q); return new Promise((yes, no) => waiting.push((a) => (a instanceof ApiError ? no(a) : yes(a)))); });
  const reply = async (a: Answer | ApiError, k = 0) => { await act(async () => { waiting.splice(k, 1)[0]!(a); }); };
  void walker.start("tank-horn"); await reply(first);
  return { doc, asked, waiting, reply };
};

describe("a session", () => {
  it("asks with the last position, the breakpoints, the names and the overrides", async () => {
    const { doc, asked, reply } = await open();
    walker.toggle(doc.model.program_units.find((u) => u.id === "horn")!, 3); plc.set({ watched: ["LevelLow"] });
    walker.allow(true); walker.force({ target_id: "tag-horn-ack", name: "HornAck", role: "input", type: "BOOL", value: false, forced: false }, true);
    void walker.go("into"); await reply(answer({ state: "s1" }));
    expect(asked[0]).toMatchObject({ command: "start", state: null, study_id: "tank-horn" });
    expect(asked[1]).toMatchObject({ command: "into", state: "s0", breakpoints: [{ unit_id: "horn", line: 3 }], watch: ["LevelLow"], forces: [{ target_id: "tag-horn-ack", value: true }] });
    expect(walker.session!.now.state).toBe("s1"); walker.back(); expect(walker.session!.now.state).toBe("s0"); expect(walker.session!.back).toHaveLength(0);
  });
  it("goes on by itself until the end, and stops between two parts when asked", async () => {
    const { asked, reply } = await open();
    plc.set({ watched: ["A"] });
    void walker.go("continue"); await reply(answer({ status: "working", state: "a", time_ms: 300, watch: [{ name: "A", type: "INT", value: 1, changes: [[0, 0], [200, 1]] }] })); expect(asked).toHaveLength(3); expect(walker.session!.busy).toBe("continue");
    walker.pause(); await reply(answer({ status: "working", state: "b", time_ms: 600, watch: [{ name: "A", type: "INT", value: 2, changes: [[400, 1], [500, 2]] }] }));
    expect(asked).toHaveLength(3); expect(asked[2]!.state).toBe("a"); expect(walker.session!.busy).toBeNull(); expect(walker.session!.trails["A"]).toEqual([[0, 0], [200, 1], [500, 2]]); expect(walker.session!.back).toHaveLength(1);
  });
  it("takes no answer that comes after the session ended, began again or belongs to another project", async () => {
    const { reply } = await open();
    void walker.go("scan"); walker.stop(); await reply(answer({ state: "late" })); expect(walker.session).toBeNull();
    void walker.start("tank-horn"); void walker.start("tank-horn"); await reply(answer({ state: "second" }), 1); await reply(answer({ state: "first" })); expect(walker.session!.now.state).toBe("second");
    void walker.go("scan"); bench.state = { ...bench.state, project: "q" }; await reply(answer({ state: "late" })); expect(walker.session!.now.state).toBe("second");
  });
  it("takes one command at a time, none at the end and none when the inputs changed", async () => {
    const { doc, asked, reply } = await open();
    void walker.go("into"); void walker.go("into"); expect(asked).toHaveLength(2); await reply(answer({ status: "finished", state: "end" }));
    void walker.go("into"); expect(asked).toHaveLength(2); walker.back(); expect(walker.canMove).toBe(true);
    bench.state = { ...bench.state, doc: { ...bench.state.doc, automation: { ...doc, studies: doc.studies.map((s) => ({ ...s, name: `${s.name}!` })) } } as never }; expect(walker.old).toBe(false);
    bench.state = { ...bench.state, doc: { ...bench.state.doc, automation: { ...doc, studies: doc.studies.map((s) => ({ ...s, duration_ms: 100 })) } } as never }; expect(walker.old).toBe(true); void walker.go("into"); expect(asked).toHaveLength(2);
  });
  it("keeps the position when a question is refused, and says why", async () => {
    const { reply } = await open();
    void walker.go("into"); await reply(new ApiError(422, [{ code: "DEBUG_LIMIT", severity: "error", message: "One scan needs more than 20 s", element_ref: null }]));
    expect(walker.session).toMatchObject({ busy: null, error: "One scan needs more than 20 s" }); expect(walker.session!.now.state).toBe("s0"); expect(walker.canMove).toBe(true);
  });
  it("forgets the overrides with the session and with another study, not with the same one", async () => {
    const { reply } = await open(), row = { target_id: "t", name: "T", role: "input" as const, type: "BOOL", value: false, forced: false };
    walker.force(row, true); expect(plc.state.forces).toEqual([]); walker.allow(true); walker.force(row, true); walker.force(row, false); expect(plc.state.forces).toEqual([{ target_id: "t", name: "T", value: false }]);
    void walker.start("tank-horn"); await reply(answer()); expect(plc.state.forces).toHaveLength(1); void walker.start("tank-level"); await reply(answer()); expect(plc.state.forces).toHaveLength(0);
    walker.allow(true); walker.force(row, true); walker.force({ ...row, port: "x" }, true); walker.release(row); expect(plc.state.forces).toMatchObject([{ port: "x" }]); walker.stop(); expect(plc.state.forces).toHaveLength(0);
  });
  it("names every override that acts, waits, changes or is released, at each position", async () => {
    const { reply } = await open(), row = { target_id: "tag-horn-ack", name: "HornAck", role: "input" as const, type: "BOOL", value: false, forced: false };
    const banner = () => screen.queryByRole("status", { name: "Overrides" })?.textContent ?? null, place = { unit_id: "horn", unit_name: "AlarmHorn", span: [2, 1, 2, 9] as [number, number, number, number] };
    render(<DebugBar unit={undefined} />); expect(banner()).toBeNull();
    act(() => walker.allow(true)); act(() => walker.force(row, true)); expect(banner()).toContain("HornAck = TRUE acts from the next scan");
    void walker.go("into"); await reply(answer({ status: "statement", state: "s1", place, tags: [{ ...row, value: true, forced: true, held: true }], forces: [{ target_id: "tag-horn-ack", value: true, acting: true }] }));
    expect(banner()).toContain("1 override, only in this session: HornAck = TRUE acts. ");
    act(() => walker.force(row, false)); expect(banner()).toContain("HornAck = TRUE still acts, from the next scan FALSE");
    fireEvent.click(screen.getByRole("button", { name: "Release all" })); expect(banner()).toContain("HornAck = TRUE is released but still acts until the next scan"); expect(screen.queryByRole("button", { name: "Release all" })).toBeNull();
    void walker.go("scan"); await reply(answer({ state: "s2", tags: [row] })); expect(banner()).toBeNull();
    act(() => walker.back()); expect(banner()).toContain("HornAck = TRUE is released but still acts"); // the position before, as it was
    act(() => walker.back()); expect(banner()).toBeNull();
  });
  it("tells overrides apart by their target and by whether a scan follows", () => {
    const tag = { target_id: "i", port: "v", name: "A.X", role: "input" as const, type: "LINT", value: "1", forced: true, held: "9" };
    const now = answer({ tags: [tag, { ...tag, port: "w", name: "A.Y", forced: false, held: undefined }], forces: [{ target_id: "i", port: "v", value: "9", acting: true }] });
    expect(holds(now, [{ target_id: "i", port: "v", name: "A.X", value: "9" }, { target_id: "i", port: "w", name: "A.Y", value: 3 }]).map((h) => h.state)).toEqual(["acts", "waits"]);
    expect(holds(now, [{ target_id: "i", name: "I", value: "9" }]).map((h) => `${h.name} ${h.state}`)).toEqual(["I waits", "A.X ends"]);
    expect(holdText({ name: "A", state: "ends", held: 1 }, true)).toBe("A = 1 is released but still acts at this position"); expect(holdText({ name: "A", state: "waits", wanted: 1 }, true)).toBe("A = 1 would act after a new start");
  });
  it("shows the place, the values of the scan beside their lines and what a fault means", async () => {
    await open(); render(<Programs />);
    act(() => walker.look(1));
    expect(screen.getByText("NewAlarm: Q = TRUE")).toBeTruthy(); expect(screen.getByText("TRUE; Horn = TRUE")).toBeTruthy();
    expect(whereText(answer())).toBe("Before the first scan. Nothing has run yet"); expect(whereText(answer({ scan: 3, time_ms: 300 }))).toBe("Between two scans: 3 of 72 done, 300 ms");
    const place = { unit_id: "horn", unit_name: "AlarmHorn", span: [5, 2, 5, 9] as [number, number, number, number] }, program = { instance_id: "horn-run", instance_name: "AlarmHorn_1", number: 2 };
    expect(whereText(answer({ status: "statement", reason: "breakpoint", place, program, scan: 4, time_ms: 400 }))).toBe("Breakpoint before line 5 of AlarmHorn, in AlarmHorn_1, scan 4 at 400 ms");
    expect(whereText(answer({ status: "fault", place, program, scan: 4, time_ms: 400, state: null, fault: { code: "X", severity: "error", message: "line 5, column 2: Division by zero", element_ref: null } }))).toBe("Stopped by a fault in scan 4 at 400 ms, AlarmHorn_1, AlarmHorn line 5: Division by zero. Nothing of this scan counts outside");
    fireEvent.click(screen.getByRole("button", { name: "Breakpoint on line 4" })); expect(screen.getByRole("button", { name: "Breakpoint on line 4" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "End session" })); await waitFor(() => expect(screen.queryByText("NewAlarm: Q = TRUE")).toBeNull());
  });
  it("joins the values of a line and the points of a timeline", () => {
    expect([...besideOf(answer().frames[1])]).toEqual([[2, "NewAlarm: Q = TRUE"], [3, "TRUE;  Horn = TRUE"]]); expect(besideOf(undefined).size).toBe(0);
    expect(longer([[0, 1]], [[0, 2], [100, 2], [200, 3], [50, 9]])).toEqual([[0, 2], [200, 3]]); expect(longer(undefined, [[0, false]])).toEqual([[0, false]]);
    const points: [number, unknown][] = [[0, 1]]; expect(longer(points, [])).toBe(points); expect(longer(undefined, Array.from({ length: 3000 }, (_, k) => [k, k] as [number, unknown]))).toHaveLength(2000);
  });
});
