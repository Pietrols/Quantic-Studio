import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { parseBlock, pasteBlock } from "../../src/power/datamanager/DataManager";
import { autoLayout, barsOf, boundsOf, reach, routesOf } from "../../src/power/diagram/layout";
import { ElementDialog } from "../../src/power/dialogs/ElementDialog";
import { ALL_CLASSES, CLASSES, fieldsOf, parseField, putRow, removeElements, rowsOf, setOverride, whereUsed, type Network, type Row } from "../../src/power/model";
import { bench, inputKey, outcome } from "../../src/power/store";
import { OPTIONS } from "../../src/power/studycase/StudyDialogs";

const root = resolve(import.meta.dirname, "../../../..");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json");
const documents = () => ({ network, studies, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(network)] } });

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [] }), { headers: { "content-type": "application/json" } })));
  const doc = documents();
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("theme", () => {
  it("has no colour with a blue hue", () => {
    const colours = readFileSync(resolve(root, "apps/web/src/power/theme/tokens.css"), "utf8").match(/#[0-9a-f]{6}/gi)!;
    expect(colours.length).toBeGreaterThan(10);
    for (const c of colours) {
      const [r, g, b] = [1, 3, 5].map((k) => parseInt(c.slice(k, k + 2), 16)) as [number, number, number];
      expect(b, c).toBeLessThanOrEqual(Math.max(r, g));
    }
  });
});

describe("outcome of a run", () => {
  const envelope = (convergence: string, limit_assessment: string) => outcome({ lifecycle: "completed", convergence, limit_assessment } as any);
  it("never calls a network with a dead part converged", () => {
    expect(envelope("converged", "passed")).toBe("converged, limits met");
    expect(envelope("converged", "not_evaluated")).toBe("solved, limits not assessed");
    expect(envelope("partial", "violated")).toBe("solved in part, some terminals have no supply, limits exceeded");
    for (const limits of ["passed", "violated", "not_evaluated"]) expect(envelope("partial", limits)).toMatch(/no supply/);
    expect(envelope("not_converged", "not_evaluated")).toBe("not converged");
  });
});

describe("dialogs", () => {
  it.each(ALL_CLASSES.map((c) => [c.key, c] as const))("%s opens with every field of the contract", (key, info) => {
    render(<ElementDialog kind={key} initial={{ id: "x1", name: "x1" }} isNew />);
    expect(screen.getByRole("dialog", { name: `New ${info.short}: x1` })).toBeTruthy();
    const names = () => screen.queryAllByRole("tab").map((t) => t.textContent!);
    expect(names()[0]).toContain("Basic Data");
    expect(fieldsOf(info.def).length).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value)).toEqual({ id: "x1", name: "x1" });
  });
  it.each([["shunts", "This bank has a voltage controller", "shunt_controller", { enabled: true, controlled_terminal: "mill", lower_pu: 0.98, upper_pu: 1.02 }],
    ["transformers_3w", "This transformer has a voltage controller", "tap_controller", { enabled: true, v_setpoint_pu: 1, mode: "stepped" }]] as const)("%s can get an automatic controller", (key, text, field, value) => {
    render(<ElementDialog kind={key} initial={{ id: "x1", name: "x1", bus: { terminal: "mill" } }} isNew />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.click(screen.getByLabelText(text));
    if (key === "shunts") expect(screen.getByLabelText(/^Reactive power Q per step/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /JSON/ }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value)[field]).toEqual(value);
  });
  it("keeps edits when the user switches between form and JSON", () => {
    const load = rowsOf(network, "loads")[0]!;
    render(<ElementDialog kind="loads" initial={load} isNew={false} />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.change(screen.getByLabelText(/^Active power P/), { target: { value: "7.5" } });
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const text = screen.getByLabelText("The same element as stored") as HTMLTextAreaElement;
    expect(JSON.parse(text.value).p_mw).toBe(7.5);
    fireEvent.change(text, { target: { value: JSON.stringify({ ...load, p_mw: 6 }) } });
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    expect((screen.getByLabelText(/^Active power P/) as HTMLInputElement).value).toBe("6");
  });
  it("calls a new element by its ID until it gets a name of its own", () => {
    render(<ElementDialog kind="terminals" initial={{ id: "terminal-1", name: "terminal-1" }} isNew />);
    const id = screen.getByLabelText(/^ID/) as HTMLInputElement, name = screen.getByLabelText(/^Name/) as HTMLInputElement;
    for (const text of ["", "B", "B7"]) fireEvent.change(id, { target: { value: text } });
    expect(name.value).toBe("B7");
    fireEvent.change(name, { target: { value: "Mill board" } });
    fireEvent.change(id, { target: { value: "B8" } });
    expect(name.value).toBe("Mill board");
  });
  it("converts a typed unit to the contract unit", () => {
    render(<ElementDialog kind="loads" initial={rowsOf(network, "loads")[0]!} isNew={false} />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.change(screen.getByLabelText("Unit of Active power P"), { target: { value: "kW" } });
    fireEvent.change(screen.getByLabelText(/^Active power P/), { target: { value: "1500" } });
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value).p_mw).toBe(1.5);
  });
});

describe("diagram", () => {
  it("never draws two horizontal runs on one line", () => {
    const { symbols } = autoLayout(network), routes = [...routesOf(symbols, network, barsOf(autoLayout(network))).values()].flat();
    const runs = routes.filter((w) => w.points.length === 4).map((w) => ({ y: w.points[1]!.y, low: Math.min(w.points[1]!.x, w.points[2]!.x), high: Math.max(w.points[1]!.x, w.points[2]!.x) }));
    expect(runs.length).toBeGreaterThan(3);
    runs.forEach((a, i) => runs.slice(i + 1).forEach((b) => expect(a.y === b.y && a.low < b.high && b.low < a.high).toBe(false)));
  });
  it("fills a sheet with a large meshed network instead of one line", () => {
    const n = 150, ids = Array.from({ length: n }, (_, k) => `b${k}`), line = (a: number, b: number) => ({ id: `l${a}-${b}`, name: "line", from: { terminal: ids[a] }, to: { terminal: ids[b] } });
    const big = { ...network, ...Object.fromEntries(CLASSES.map((c) => [c.key, []])), terminals: ids.map((id) => ({ id, name: id, nominal_kv: 110 })),
      lines: ids.flatMap((_, k) => [...(k ? [line(Math.floor((k - 1) / 6), k)] : []), ...(k > 20 ? [line(k - 20, k)] : [])]),
      synchronous_machines: ids.filter((_, k) => k % 3 === 0).map((id, k) => ({ id: `g${k}`, name: "g", bus: { terminal: id }, control: k ? "voltage" : "slack" })) };
    const drawing = autoLayout(big as any), bars = drawing.symbols.filter((s) => s.symbol === "terminals"), box = boundsOf(drawing);
    expect(bars).toHaveLength(n);
    expect(box.w / box.h).toBeLessThan(5);
    bars.forEach((a, i) => bars.slice(i + 1).forEach((b) => expect(a.y === b.y && Math.abs(a.x - b.x) < reach(a) + reach(b)).toBe(false)));
  });
  it("moves a symbol without touching the study input", () => {
    const before = inputKey(bench.state.doc!, "normal", "load-flow");
    bench.move(new Set(["sym-T1"]), 100, 40);
    expect(bench.dirty).toBe(true);
    expect(inputKey(bench.state.doc!, "normal", "load-flow")).toBe(before);
  });
  it("undoes and redoes ten operations", () => {
    const states = [bench.state.doc];
    for (let k = 0; k < 10; k += 1) { bench.commit({ network: putRow(bench.state.doc!.network, "loads", { ...rowsOf(network, "loads")[0]!, p_mw: k + 20 }) }); states.push(bench.state.doc); }
    for (let k = 9; k >= 0; k -= 1) { bench.undo(); expect(bench.state.doc).toBe(states[k]); }
    for (let k = 1; k <= 10; k += 1) { bench.redo(); expect(bench.state.doc).toBe(states[k]); }
  });
  it("removes one symbol and keeps the element and its other symbols", () => {
    const first = bench.diagram!;
    bench.setDiagram({ ...first, symbols: [...first.symbols, { ...first.symbols.find((s) => s.id === "sym-T1")!, id: "again" }] });
    bench.deleteSymbols(["sym-T1"]);
    expect(bench.diagram!.symbols.filter((s) => s.element_id === "T1").map((s) => s.id)).toEqual(["again"]);
    expect(rowsOf(bench.state.doc!.network, "transformers_2w").some((t) => t.id === "T1")).toBe(true);
  });
  it("copies with new ids", () => {
    bench.select(["mill", "concentrator"]);
    bench.copy();
    bench.paste();
    const copy = rowsOf(bench.state.doc!.network, "loads").find((l) => l.id.startsWith("concentrator-"))!;
    expect(copy.bus.terminal).toMatch(/^mill-/);
    expect(rowsOf(bench.state.doc!.network, "terminals").some((t) => t.id === copy.bus.terminal)).toBe(true);
  });
});

describe("data", () => {
  const loads: Row[] = Array.from({ length: 20 }, (_, k) => ({ id: `L${k + 1}`, name: `L${k + 1}`, bus: { terminal: "mill" }, model: "constant_power", p_mw: 1, q_mvar: 0 }));
  const fields = fieldsOf("load"), order = loads.map((l) => l.id), at = fields.findIndex((f) => f.key === "p_mw");
  it("pastes twenty rows from CSV text", () => {
    const answer = pasteBlock(loads, order, fields, 0, at, parseBlock(loads.map((_, k) => `${k + 2}.5,"${k}"`).join("\r\n")));
    if (typeof answer === "string") throw new Error(answer);
    expect(answer.rows.map((r) => [r.p_mw, r.q_mvar])).toEqual(loads.map((_, k) => [k + 2.5, k]));
  });
  it("follows the shown order, so a sorted table changes the intended rows", () => {
    const answer = pasteBlock(loads, [...order].reverse(), fields, 0, at, [["9"], ["8"]]);
    expect(typeof answer !== "string" && answer.rows.filter((r) => r.p_mw !== 1).map((r) => [r.id, r.p_mw])).toEqual([["L19", 8], ["L20", 9]]);
  });
  it("changes nothing when one cell is wrong", () => {
    expect(pasteBlock(loads, order, fields, 0, at, [["2"], ["abc"]])).toMatch(/L2, Active power P/);
    expect(pasteBlock(loads, order, fields, 19, at, [["2"], ["3"]])).toMatch(/only 1 rows are left/);
  });
  it("keeps commas inside quotes and empty cells", () => { expect(parseBlock('a,"b, ""c""",,d\n')).toEqual([["a", 'b, "c"', "", "d"]]); });
  it("rejects text in a number field instead of storing it", () => {
    expect(parseField({ kind: "number", options: [] }, "12 MW")).toBeInstanceOf(Error);
    expect(parseField({ kind: "number", options: [] }, "")).toBeUndefined();
  });
  it("lists exactly the elements that use a type", () => {
    expect(whereUsed(network, "types.transformer_2w", rowsOf(network, "transformers_2w")[0]!.type_id).map((u) => u.row.id)).toEqual(["T1", "T2"]);
  });
  it("deletes what hangs on a terminal, with its scenario entries", () => {
    const { network: rest, removed } = removeElements(setOverride(network, "T1-out", "F1", "out_of_service", true), new Set(["mill"]));
    expect([...removed].sort()).toEqual(["F1", "F2", "concentrator", "mill", "pfc"]);
    expect(JSON.stringify(rest.scenarios)).not.toContain('"F1"');
  });
  it("stores operating changes in the active scenario and leaves the base data alone", () => {
    bench.setScenario("T1-out");
    bench.operate("F1", "out_of_service", true);
    expect(rowsOf(bench.state.doc!.network, "lines").find((l) => l.id === "F1")!.out_of_service).not.toBe(true);
    expect(bench.effective("F1", "out_of_service")).toMatchObject({ value: true, from: "scenario" });
  });
});

it("offers every option of the load flow command contract", () => {
  const schema = read("contracts/studies/load-flow-command.schema.json");
  const offered = ["schema_version", "id", "method", ...Object.values(OPTIONS).flat().map((o) => o.key)];
  expect(offered.sort()).toEqual(Object.keys(schema.properties).sort());
});
