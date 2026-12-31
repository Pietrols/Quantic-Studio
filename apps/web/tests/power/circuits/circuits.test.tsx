import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../../src/power/api";
import { EMPTY_AUTOMATION } from "../../../src/power/automation/model";
import { Circuits } from "../../../src/power/circuits/Circuits";
import { Library } from "../../../src/power/circuits/Library";
import { arrange, boxOf, fork, polynomial, route, shapeOf, spotsOf, tidy, turned, wiresOf, type Spot } from "../../../src/power/circuits/geometry";
import { EMPTY_CIRCUITS, addElement, clip, connect, copyCircuit, fromFile, inputKey, limitFault, lostWires, newCircuit, parseValue, paste, place, removeParts, replaceElement, search, sheetOf, systemOf, valueText, type Circuit, type CircuitsDoc, type Field, type Kind, type Model, type Port } from "../../../src/power/circuits/model";
import { circ, placeOf } from "../../../src/power/circuits/store";
import { EMPTY_SOLAR } from "../../../src/power/solar/model";
import { bench } from "../../../src/power/store";

const servo = (): Model => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/circuit/servo-position-loop.json"), "utf-8"));
const field = (name: string, more: Partial<Field> = {}): Field => ({ name, unit: "1", kind: "real", required: false, help: "", default: 1, ...more });
const io: Port[] = [{ id: "in", kind: "input" }, { id: "out", kind: "output" }];
const kind = (type: string, title: string, ports: Port[], fields: Field[] = [], more: Partial<Kind> = {}): Kind => ({ type, title, group: "Signals in continuous time", signal: true, ports, shaped: false, fields, equation: "", fidelity: "", ...more });
const sum = (n: number): Port[] => [...Array.from({ length: n }, (_, k): Port => ({ id: `in${k + 1}`, kind: "input" })), { id: "out", kind: "output" }];
const KINDS: Kind[] = [
  kind("step", "Step", [{ id: "out", kind: "output" }], [field("time", { unit: "s", default: 0 }), field("after")], { group: "Signal sources" }),
  kind("sum", "Sum", sum(2), [field("signs", { kind: "text", default: "++" })], { shaped: true }), kind("gain", "Gain", io, [field("gain", { kind: "any", help: "The factor" })], { equation: "y = K u" }),
  kind("transfer_function", "Transfer function", io, [field("numerator", { kind: "vector", default: [1] }), field("denominator", { kind: "vector", default: [1, 1] })]), kind("integrator", "Integrator", io),
  kind("scope", "Scope", [{ id: "in", kind: "input" }], [field("label", { kind: "text", default: "" })], { group: "Subsystems and scopes" }), kind("relay", "Relay", io, [field("on_point", { required: true, low: 0 }), field("start", { kind: "logical", default: false })]),
];
const out = (element: string, port = "out") => ({ element, port, kind: "output" as const }), into = (element: string, port = "in") => ({ element, port, kind: "input" as const });
const lines = (c: Circuit) => systemOf(c).lines!.map((l) => `${l.id} ${l.from.element}>${l.to.map((e) => `${e.element}.${e.port}`).join(",")}`);
/** source, gain and scope in a row */
function row(): Circuit {
  let c = newCircuit(EMPTY_CIRCUITS, "Row");
  for (const [k, t] of ["step", "gain", "scope"].entries()) c = addElement(c, "main", t, k * 100, 0).circuit;
  c = connect(c, "main", out("step"), into("gain")) as Circuit;
  return connect(c, "main", into("scope"), out("gain")) as Circuit;
}
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; };
  if (!globalThis.CSS?.escape) Object.assign(globalThis, { CSS: { escape: (s: string) => s } });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the model", () => {
  it("gives circuits and elements IDs that can be folders and are free", () => {
    const a = newCircuit(EMPTY_CIRCUITS, "Servo, 2. Entwurf (ä)"), doc: CircuitsDoc = { ...EMPTY_CIRCUITS, circuits: [a] };
    expect(a.model.model_id).toMatch(/^[a-z0-9][a-z0-9_.-]*$/); expect(newCircuit(EMPTY_CIRCUITS, "//").model.model_id).toBe("circuit");
    expect(newCircuit(doc, a.model.name).model.model_id).not.toBe(a.model.model_id); expect(copyCircuit(doc, a).diagram.model_id).toBe(copyCircuit(doc, a).model.model_id);
    let c = a; const ids: string[] = [];
    for (let k = 0; k < 3; k += 1) { const r = addElement(c, "main", "gain", 0, 0); c = r.circuit; ids.push(r.id); }
    expect(ids).toEqual(["gain", "gain2", "gain3"]);
  });
  it("joins an output with several inputs on one line, from either end, and says why something cannot be joined", () => {
    let c = row();
    expect(lines(c)).toEqual(["l0 step>gain.in", "l1 gain>scope.in"]);
    c = connect(addElement(c, "main", "scope", 0, 0).circuit, "main", into("scope2"), out("gain")) as Circuit;
    expect(lines(c)[1]).toBe("l1 gain>scope.in,scope2.in");
    expect(connect(c, "main", out("step"), out("gain"))).toContain("Two outputs"); expect(connect(c, "main", into("scope"), into("gain"))).toContain("Two inputs");
    expect(connect(c, "main", out("step"), into("scope"))).toContain("already has a line from gain"); expect(connect(c, "main", out("step"), { element: "r", port: "p", kind: "electrical" })).toContain("sensor");
    expect(connect(c, "main", out("step"), out("step"))).toContain("itself");
  });
  it("deletes elements with their lines, and one branch without the others", () => {
    let c = connect(addElement(row(), "main", "scope", 0, 0).circuit, "main", out("gain"), into("scope2")) as Circuit;
    c = { ...c, model: { ...c.model, record: [{ element: "gain", port: "out" }, { element: "step", port: "out" }] } };
    expect(lines(removeParts(c, "main", new Set(), new Set(["scope/in"])))).toEqual(["l0 step>gain.in", "l1 gain>scope2.in"]);
    const less = removeParts(c, "main", new Set(["gain"]));
    expect(lines(less)).toEqual([]); expect(sheetOf(less).symbols.map((s) => s.element)).toEqual(["step", "scope", "scope2"]); expect(less.model.record).toEqual([{ element: "step", port: "out" }]);
  });
  it("renames an element everywhere, and drops lines only to ports that are gone", () => {
    let c = addElement(row(), "main", "sum", 0, 0).circuit;
    c = connect(connect(c, "main", out("gain"), into("sum", "in1")) as Circuit, "main", out("step"), into("sum", "in2")) as Circuit;
    expect(lostWires(c, "main", "sum", sum(1))).toEqual([{ element: "sum", port: "in2" }]);
    const next = replaceElement(c, "main", "sum", { id: "error", type: "sum", parameters: { signs: "+" } }, sum(1));
    expect(lines(next)).toEqual(["l0 step>gain.in", "l1 gain>scope.in,error.in1"]); expect(sheetOf(next).symbols.map((s) => s.element)).toContain("error");
  });
  it("copies blocks with the lines between them", () => {
    const c = row(), held = clip(c, "main", new Set(["gain", "scope"]), sheetOf(c).symbols), { circuit, ids } = paste(c, "main", held, 40, 60);
    expect(ids).toEqual(["gain2", "scope2"]); expect(lines(circuit)).toEqual(["l0 step>gain.in", "l1 gain>scope.in", "l2 gain2>scope2.in"]);
    expect(sheetOf(circuit).symbols.find((s) => s.element === "scope2")).toMatchObject({ x: 240, y: 60 });
  });
  it("knows which changes make a result old", () => {
    const m = servo(), s = m.systems[0]!, key = inputKey(m);
    expect(inputKey({ ...m, name: "Other", description: "x", systems: [{ ...s, elements: [...s.elements].reverse(), lines: [...s.lines!].reverse() }] })).toBe(key);
    expect(inputKey({ ...m, parameters: [{ ...m.parameters![0]!, name: "J2" }, ...m.parameters!.slice(1)] })).not.toBe(key); expect(inputKey({ ...m, solver: { ...m.solver, stop_s: 5 } })).not.toBe(key);
  });
  it("reads a model from a file, with or without its drawing", () => {
    expect(fromFile(EMPTY_CIRCUITS, servo()).diagram.sheets).toEqual([]); const c = row(); expect(fromFile({ ...EMPTY_CIRCUITS, circuits: [c] }, c).model.model_id).toBe("row2");
    for (const bad of [null, 5, [], { model_id: "x" }]) expect(() => fromFile(EMPTY_CIRCUITS, bad)).toThrow("simulation model");
  });
  it("reads values as numbers, numbers with a unit, or expressions, and writes them back", () => {
    const any = { kind: "any" as const }, cases: [string, unknown][] = [["9", 9], ["-1.5e-3", -0.0015], [".5", 0.5], ["5 ms", { value: 5, unit: "ms" }], ["2*K", "2*K"], ["[1 2]", "[1 2]"], ["J + B", "J + B"], ["1/3", "1/3"], ["0x10", "0x10"], ["", undefined], ["1e999", "1e999"]];
    for (const [text, value] of cases) expect(parseValue(any, text), text).toEqual(value);
    for (const v of [9, "2*K", { value: 5, unit: "ms" }]) expect(parseValue(any, valueText(v))).toEqual(v);
    expect(valueText([[1, 0], [0, 1]])).toBe("[1 0; 0 1]"); expect(parseValue({ kind: "text" }, "5")).toBe("5"); expect(parseValue({ kind: "logical" }, "false")).toBe(false);
    expect(limitFault(field("n", { above: 0 }), 0)).toBe("Greater than 0"); expect(limitFault(field("n", { kind: "integer" }), 1.5)).toBe("A whole number"); expect(limitFault(field("n", { above: 0 }), "K")).toBeNull(); expect(limitFault(field("n", { required: true }), undefined)).toBe("A value is needed");
  });
  it("finds blocks, those with the word at the beginning of their name first", () => {
    expect(search(KINDS, "scope").map((k) => k.type)).toEqual(["scope"]); expect(search(KINDS, "k u").map((k) => k.type)).toEqual(["gain"]); expect(search(KINDS, "s")[0]!.title[0]).toBe("S"); expect(search(KINDS, "")).toEqual(KINDS);
  });
});

describe("the drawing", () => {
  const spot = (x: number, y: number, dx: number, dy: number, k: Port["kind"] = "input"): Spot => ({ id: "p", kind: k, x, y, dx, dy });
  it("turns and mirrors a point: the mirror first", () => {
    expect(turned({ x: 10, y: 0 }, { rotation: 90 })).toEqual({ x: 0, y: 10 }); expect(turned({ x: 10, y: 0 }, { mirrored: true, rotation: 90 })).toEqual({ x: 0, y: -10 }); expect(turned({ x: 3, y: 4 }, { rotation: 180 })).toEqual({ x: -3, y: -4 }); expect(turned({ x: 3, y: 4 }, { rotation: 270 })).toEqual({ x: 4, y: -3 });
  });
  it("puts every port of every block on the grid", () => {
    for (const n of [1, 2, 3, 4, 7]) for (const rotation of [0, 90, 180, 270] as const) for (const type of ["sum", "gain", "mux", "transfer_function"]) for (const s of spotsOf({ id: "a", type }, sum(n), { element: "a", x: 0, y: 0, rotation }, "A title")) expect([s.x % 10, s.y % 10].map(Math.abs), `${type} ${n}`).toEqual([0, 0]);
  });
  it("draws lines with right angles that leave and enter a block in the direction of its ports, and go round blocks", () => {
    const wall = { x: 80, y: -50, w: 40, h: 100 }, a = spot(0, 0, 1, 0, "output");
    for (const [b, blocks] of [[spot(200, 60, -1, 0), []], [spot(-200, 0, -1, 0), []], [spot(200, 0, -1, 0), [wall]], [spot(-100, 40, 0, 1), []], [spot(100, 0, 0, -1), []]] as const) {
      const path = route(a, b, [...blocks]);
      expect(path[0]).toEqual({ x: 0, y: 0 }); expect(path[path.length - 1]).toEqual({ x: b.x, y: b.y });
      for (const [k, p] of path.slice(1).entries()) { const q = path[k]!; expect(p.x === q.x || p.y === q.y).toBe(true); for (const w of blocks) expect(Math.max(p.x, q.x) > w.x && Math.min(p.x, q.x) < w.x + w.w && Math.max(p.y, q.y) > w.y && Math.min(p.y, q.y) < w.y + w.h).toBe(false); }
      expect(path[1]!.x).toBeGreaterThan(0); const last = path[path.length - 2]!; expect((last.x - b.x) * b.dx + (last.y - b.y) * b.dy).toBeGreaterThan(0);
    }
  });
  it("does not lay a line on the track of another signal", () => {
    const other: [{ x: number; y: number }, { x: number; y: number }][] = [[{ x: 20, y: 200 }, { x: 20, y: -80 }]], path = route(spot(0, 0, 1, 0, "output"), spot(-300, -60, 0, -1), [], [], other);
    for (const [k, p] of path.slice(1).entries()) expect(p.x === 20 && path[k]!.x === 20 && p.y !== path[k]!.y).toBe(false);
  });
  it("draws 300 blocks fast enough to follow the mouse", () => {
    let c = newCircuit(EMPTY_CIRCUITS, "Big");
    for (let k = 0; k < 300; k += 1) c = addElement(c, "main", "gain", (k % 20) * 120, Math.floor(k / 20) * 90).circuit;
    const s = systemOf(c), ids = s.elements.map((e) => e.id), system = { ...s, lines: ids.slice(1).map((id, k) => ({ id: `l${k}`, from: { element: ids[k]!, port: "out" }, to: [{ element: id, port: "in" }] as [{ element: string; port: string }] })) };
    const at = new Map(sheetOf(c).symbols.map((x) => [x.element, x])), boxes = new Map(s.elements.map((e) => [e.id, boxOf(e, io, at.get(e.id)!, "Gain")])), spots = new Map(s.elements.map((e) => [e.id, spotsOf(e, io, at.get(e.id)!, "Gain")]));
    const start = performance.now(); expect(wiresOf(system, spots, boxes)).toHaveLength(299); expect(performance.now() - start).toBeLessThan(1000);
  });
  it("marks where a line branches", () => {
    const first: [{ x: number; y: number }, { x: number; y: number }][] = [[{ x: 0, y: 0 }, { x: 100, y: 0 }]];
    expect(fork([{ x: 0, y: 0 }, { x: 40, y: 0 }, { x: 40, y: 50 }], first)).toEqual({ x: 40, y: 0 }); expect(tidy([{ x: 0, y: 0 }, { x: 5, y: 0 }, { x: 5, y: 0 }, { x: 9, y: 0 }])).toEqual([{ x: 0, y: 0 }, { x: 9, y: 0 }]);
  });
  it("writes coefficients as a polynomial", () => {
    expect([polynomial("[J B]", "s", "D(s)"), polynomial([1, 0, -4], "s", "D(s)"), polynomial("[1]", "s", "1"), polynomial("[-1 1]", "z", "1"), polynomial(undefined, "s", "1"), polynomial("[a+b 1]", "s", "D(s)"), polynomial("[0 0]", "s", "1"), polynomial("conv(a, b)", "s", "1")]).toEqual(["J s + B", "s^2 - 4", "1", "-z + 1", "1", "D(s)", "0", "N(s)"]);
  });
  it("finds places for a model without a drawing, without covering anything, and a loop does not trouble it", () => {
    const s = servo().systems[0]!, size = (e: { id: string; type: string }) => shapeOf(e, sum(1), e.type), at = arrange(s, [], size), x = (id: string) => at.find((p) => p.element === id)!.x;
    expect(at).toHaveLength(s.elements.length); expect(x("reference")).toBeLessThan(x("error")); expect(x("error")).toBeLessThan(x("controller")); expect(x("motor_and_load")).toBeLessThan(x("angle"));
    for (const [k, p] of at.entries()) for (const q of at.slice(k + 1)) expect(Math.abs(p.x - q.x) >= 60 || Math.abs(p.y - q.y) >= 40).toBe(true);
    const held = [{ element: "angle", x: 7, y: 9 }]; expect(arrange(s, held, size)[0]).toBe(held[0]);
  });
});

describe("the screens", () => {
  const start = (doc: CircuitsDoc) => {
    vi.spyOn(api.circuits, "elements").mockResolvedValue({ elements: KINDS });
    vi.spyOn(api.circuits, "ports").mockImplementation(async (_m, [e]) => ({ ports: [sum(String(e!.parameters!.signs).length)] }));
    const all = { network: { terminals: [], scenarios: [] }, diagrams: { diagrams: [] }, studies: { cases: [], commands: [] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION, circuits: doc } as never;
    act(() => { circ.enter(`${Math.random()}`); circ.set({ kinds: KINDS }); bench.set({ project: "p", doc: all, saved: all, past: [], future: [], view: "circuits", messages: [] }); });
    return render(<><Circuits /><Library /></>);
  };
  const now = () => bench.state.doc!.circuits.circuits[0]!, block = (name: RegExp) => screen.getByRole("button", { name });
  beforeEach(() => { vi.spyOn(api.circuits, "check").mockResolvedValue({ circuits: [], diagnostics: [] }); });

  it("makes a circuit, finds a block by name and places it with Enter", async () => {
    start(EMPTY_CIRCUITS);
    fireEvent.click(screen.getAllByRole("button", { name: "New circuit" })[0]!);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "My loop" } }); fireEvent.click(screen.getByRole("button", { name: "Create" }));
    const box = screen.getByLabelText("Find a block");
    fireEvent.change(box, { target: { value: "gain" } }); fireEvent.keyDown(box, { key: "Enter" });
    expect(systemOf(now()).elements).toEqual([{ id: "gain", type: "gain", parameters: {} }]);
    await waitFor(() => expect(document.activeElement).toBe(block(/^Gain gain/)));
  });
  it("moves, turns and mirrors with keys; the model stays the same object", () => {
    start({ ...EMPTY_CIRCUITS, circuits: [row()] }); const model = now().model, gain = block(/^Gain gain/);
    fireEvent.keyDown(gain, { key: "ArrowRight" }); fireEvent.keyDown(gain, { key: "ArrowDown", shiftKey: true }); fireEvent.keyDown(gain, { key: "r" }); fireEvent.keyDown(gain, { key: "m" });
    expect(sheetOf(now()).symbols[1]).toEqual({ element: "gain", x: 110, y: 50, rotation: 90, mirrored: true }); expect(now().model).toBe(model);
    // The steps with the arrows are one step of undo.
    act(() => { bench.undo(); bench.undo(); bench.undo(); }); expect(sheetOf(now()).symbols[1]).toEqual({ element: "gain", x: 100, y: 0 });
  });
  it("deletes a line and a block with keys, and undo brings model and drawing back", () => {
    start({ ...EMPTY_CIRCUITS, circuits: [row()] }); const before = now();
    fireEvent.keyDown(block(/^Line from gain/), { key: "Delete" }); expect(lines(now())).toEqual(["l0 step>gain.in"]);
    fireEvent.keyDown(block(/^Gain gain/), { key: "Delete" }); expect(lines(now())).toEqual([]);
    act(() => { bench.undo(); bench.undo(); }); expect(now()).toBe(before);
  });
  it("draws a line from a dialog, and only free inputs are offered", () => {
    const c = addElement(row(), "main", "scope", 300, 0).circuit; start({ ...EMPTY_CIRCUITS, circuits: [c] });
    fireEvent.keyDown(block(/^Step step/), { key: "c" });
    expect(within(screen.getByLabelText("To input")).getAllByRole("option").map((o) => o.textContent)).toEqual(["scope2: in"]);
    fireEvent.keyDown(screen.getByLabelText("To input"), { key: "Enter" }); expect(lines(now())[0]).toBe("l0 step>gain.in,scope2.in");
  });
  it("shows fields with units and limits, keeps an expression as it was typed, and refuses a taken name", async () => {
    start({ ...EMPTY_CIRCUITS, circuits: [row()] });
    fireEvent.keyDown(block(/^Gain gain/), { key: "Enter" });
    const dialog = screen.getByRole("dialog"); expect(dialog.textContent).toContain("y = K u"); expect(dialog.textContent).toContain("The factor");
    fireEvent.change(screen.getByLabelText("Gain"), { target: { value: "2*K" } }); fireEvent.change(screen.getByLabelText("Name"), { target: { value: "scope" } });
    expect(dialog.textContent).toContain("This name is taken"); fireEvent.click(screen.getByRole("button", { name: "OK" })); expect(screen.queryByRole("dialog")).not.toBeNull();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "controller" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(systemOf(now()).elements[1]).toEqual({ id: "controller", type: "gain", parameters: { gain: "2*K" } }); expect(lines(now())).toEqual(["l0 step>controller.in", "l1 controller>scope.in"]);
  });
  it("names the lines that go away when a sum gets fewer inputs, and asks", async () => {
    let c = addElement(row(), "main", "sum", 0, 100).circuit; c = connect(c, "main", out("step"), into("sum", "in2")) as Circuit;
    start({ ...EMPTY_CIRCUITS, circuits: [c] });
    fireEvent.keyDown(block(/^Sum sum/), { key: "F2" }); fireEvent.change(screen.getByLabelText("Signs"), { target: { value: "+" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("line to in2 of sum")); expect(now()).toBe(c);
    fireEvent.click(screen.getByRole("button", { name: "Delete these lines" })); await waitFor(() => expect(lines(now())).toEqual(["l0 step>gain.in", "l1 gain>scope.in"]));
    // Another number of inputs goes through without a question.
    fireEvent.keyDown(block(/^Sum sum/), { key: "F2" }); fireEvent.change(screen.getByLabelText("Signs"), { target: { value: "+++" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(document.querySelectorAll('[data-port^="sum/in"]')).toHaveLength(3));
  });
  it("edits an element as JSON and explains what is wrong with it", () => {
    start({ ...EMPTY_CIRCUITS, circuits: [row()] }); fireEvent.keyDown(block(/^Gain gain/), { key: "Enter" }); fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const area = screen.getByLabelText("The same element as stored"), say = (text: string) => { fireEvent.change(area, { target: { value: text } }); fireEvent.click(screen.getByRole("tab", { name: "Form" })); return screen.queryByRole("alert")?.textContent ?? ""; };
    expect(say("{")).not.toBe(""); expect(say('{"id":"gain","type":"sum"}')).toContain("The type must stay gain"); expect(say('{"id":"gain","type":"gain","parameters":{"k":1}}')).toContain("no field k"); expect(say('{"id":"gain","type":"gain","parameters":5}')).toContain("object"); expect(say('{"id":"a/b","type":"gain"}')).toContain("id:");
    expect(say('{"id":"gain","type":"gain","parameters":{"gain":7}}')).toBe(""); expect((screen.getByLabelText("Gain") as HTMLInputElement).value).toBe("7");
  });
  it("writes a problem at its block, in the list and in its field", async () => {
    const c = addElement(row(), "main", "relay", 0, 100).circuit, d = (id: string, f: string, message: string) => ({ code: "X", severity: "error", message, element_ref: { element_type: "elements", element_id: id, field: f } });
    vi.mocked(api.circuits.check).mockResolvedValue({ circuits: [{ id: "row", ports: {}, diagnostics: [d("main/relay", "on_point", "No value"), d("main/relay", "in", "Input has no line")] }], diagnostics: [] });
    start({ ...EMPTY_CIRCUITS, circuits: [c] });
    await waitFor(() => expect(screen.getByRole("region", { name: "Problems of the circuit" }).textContent).toContain("2 problems"));
    expect(block(/^Relay relay, 2 problems: No value; Input has no line/).querySelector(".flag")!.textContent).toContain("!");
    fireEvent.click(within(screen.getByRole("region", { name: "Problems of the circuit" })).getByRole("button", { name: /No value/ })); expect(screen.getByRole("dialog").textContent).toContain("Error: A value is needed"); expect(document.activeElement?.getAttribute("autofocus") ?? screen.getByLabelText("On point *").getAttribute("autofocus")).toBe("");
    act(() => { circ.tellProblems(); }); expect(bench.state.messages.map((m) => m.text).join()).toContain("No value");
  });
  it("finds the block of a message inside a subsystem, on a line and about the solver", () => {
    const c = row(), at = (element_type: string, element_id: string, f = "x") => placeOf(c, { code: "", message: "", severity: "error", element_ref: { element_type, element_id, field: f } });
    expect(at("elements", "main/gain/inner")).toEqual({ element: "gain", field: "" }); expect(at("elements", "gain", "parameters.gain")).toEqual({ element: "gain", field: "gain" }); expect(at("lines", "l1").element).toBe("gain"); expect(at("solver", "solver", "step_s")).toEqual({ element: null, field: "step_s" });
  });
  it("keeps parameters and settings of the run in dialogs with units", () => {
    start({ ...EMPTY_CIRCUITS, circuits: [row()] }); fireEvent.click(screen.getByRole("button", { name: "Parameters" })); fireEvent.click(screen.getByRole("button", { name: "Add a parameter" }));
    const put = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    put("Name of parameter 1", "2K"); fireEvent.click(screen.getByRole("button", { name: "OK" })); expect(screen.getByRole("dialog").textContent).toContain("Error: A letter");
    put("Name of parameter 2K", "K"); put("Value of parameter K", "4.7 kohm"); put("Unit of parameter K", "ohm"); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(now().model.parameters).toEqual([{ name: "K", value: { value: 4.7, unit: "kohm" }, unit: "ohm" }]);
    fireEvent.click(screen.getByRole("button", { name: "Settings of the run" })); fireEvent.change(screen.getByLabelText("Method"), { target: { value: "rk4" } }); expect(screen.queryByLabelText("Relative tolerance")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "OK" })); expect(screen.getByRole("dialog").textContent).toContain("A value is needed");
    put("Step *", "1e-3"); fireEvent.click(screen.getByRole("button", { name: "OK" })); expect(now().model.solver).toEqual({ method: "rk4", stop_s: 10, step_s: 0.001 });
  });
  it("adds a model from a file with a drawing of its own, and refuses a damaged one", async () => {
    start(EMPTY_CIRCUITS); const check = vi.spyOn(api, "validate").mockResolvedValue({ diagnostics: [] });
    await act(() => circ.import(JSON.stringify(servo()))); expect(document.querySelectorAll("[data-block]")).toHaveLength(8); expect(document.querySelectorAll("[data-wire]").length).toBeGreaterThan(5);
    check.mockResolvedValue({ diagnostics: [{ code: "SCHEMA_INVALID", message: "bad", severity: "error", element_ref: null }] });
    await expect(circ.import(JSON.stringify(servo()))).rejects.toThrow(ApiError); await expect(circ.import("{")).rejects.toThrow();
    // The places that were found are kept with the first change.
    act(() => circ.turn("rotate", ["angle"])); expect(sheetOf(now()).symbols).toHaveLength(8); expect(place(now(), "main", []).diagram.sheets).toHaveLength(1);
  });
});
