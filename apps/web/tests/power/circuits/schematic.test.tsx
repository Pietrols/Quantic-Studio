import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../../src/power/api";
import { EMPTY_AUTOMATION } from "../../../src/power/automation/model";
import { Circuits } from "../../../src/power/circuits/Circuits";
import { boxOf, spotsOf, wiresOf } from "../../../src/power/circuits/geometry";
import { EMPTY_CIRCUITS, addElement, addSheet, clip, codeValue, connect, endKey, engineering, groups, joinBus, labelled, nameNet, newCircuit, nodeAt, numbered, parseValue, paste, removeParts, renameAll, renumbered, sheetOf, showNet, systemOf, valueLine, type Circuit, type Field, type Kind, type Port, type PortKind } from "../../../src/power/circuits/model";
import { LOOKS, boxSides, referenceOf } from "../../../src/power/circuits/parts";
import { circ, placeOf, systemAt } from "../../../src/power/circuits/store";
import { EMPTY_SOLAR } from "../../../src/power/solar/model";
import { bench } from "../../../src/power/store";

const two: Port[] = [{ id: "p", kind: "electrical" }, { id: "n", kind: "electrical" }], logic = (n: number, out: number): Port[] => [...Array.from({ length: n }, (_, k): Port => ({ id: `d${k}`, kind: "digital" })), ...Array.from({ length: out }, (_, k): Port => ({ id: `q${k}`, kind: "digital", way: "out" }))];
const t = (element: string, port = "p", kind: PortKind = "electrical") => ({ element, port, kind });
const nets = (c: Circuit, system = "main") => (systemOf(c, system).nodes ?? []).map((n) => `${n.id}: ${n.terminals.map(endKey).join(" ")}`);
const good = (c: Circuit | string): Circuit => { if (typeof c === "string") throw new Error(c); return c; };
function parts(n: number): Circuit { let c = newCircuit(EMPTY_CIRCUITS, "x"); for (let k = 0; k < n; k += 1) c = addElement(c, "main", "resistor", k * 100, 0, { id: "R1" }).circuit; return c; }
beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; if (!globalThis.CSS?.escape) Object.assign(globalThis, { CSS: { escape: (s: string) => s } }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("nets", () => {
  it("joins terminals, adds to a net and makes one of two; the lower number stays", () => {
    let c = parts(4);
    c = good(connect(c, "main", t("R1"), t("R2"))); c = good(connect(c, "main", t("R3"), t("R4"))); expect(nets(c)).toEqual(["n1: R1/p R2/p", "n2: R3/p R4/p"]);
    c = good(connect(c, "main", t("R4"), t("R1"))); expect(nets(c)).toEqual(["n1: R1/p R2/p R3/p R4/p"]);
    expect(connect(c, "main", t("R4"), t("R1"))).toContain("on net n1 already"); expect(connect(c, "main", t("R1"), t("R1"))).toContain("itself"); expect(connect(c, "main", t("R1", "n"), t("R2", "n", "digital"))).toContain("pin between logic and circuit"); expect(connect(c, "main", t("R1", "n"), { element: "R2", port: "n", kind: "output" })).toContain("sensor");
  });
  it("keeps the name that somebody gave, and refuses to choose between two", () => {
    let c = parts(4);
    c = good(connect(c, "main", t("R1"), t("R2"))); c = good(connect(c, "main", t("R3"), t("R4"))); c = good(nameNet(c, "main", t("R4"), "out")); expect(good(connect(c, "main", t("R1"), t("R3")))).toMatchObject({});
    expect(nets(good(connect(c, "main", t("R1"), t("R3"))))).toEqual(["out: R3/p R4/p R1/p R2/p"]);
    c = good(nameNet(c, "main", t("R1"), "in")); expect(connect(c, "main", t("R1"), t("R3"))).toContain("both have a name");
  });
  it("a name that exists joins, as a label does; without a name the net gets a number again", () => {
    let c = parts(3);
    c = good(nameNet(c, "main", t("R1"), "supply")); expect(nets(c)).toEqual(["supply: R1/p"]); c = good(nameNet(c, "main", t("R2"), " supply ")); expect(nets(c)).toEqual(["supply: R1/p R2/p"]);
    expect(nets(good(nameNet(c, "main", t("R2"), "")))).toEqual(["n1: R1/p R2/p"]); expect(nameNet(c, "main", t("R3"), "a/b")).toContain("Letters"); expect(nets(good(nameNet(parts(1), "main", t("R1"), "")))).toEqual([]);
    expect(nameNet(c, "main", t("R3", "p", "digital"), "supply")).toContain("joins an electrical terminal");
  });
  it("a net goes with its last pair, a named one with its last terminal", () => {
    let c = good(connect(good(connect(parts(3), "main", t("R1"), t("R2"))), "main", t("R3"), t("R1")));
    c = removeParts(c, "main", new Set(), new Set(["R2/p"])); expect(nets(c)).toEqual(["n1: R1/p R3/p"]); expect(nets(removeParts(c, "main", new Set(["R1"])))).toEqual([]);
    c = good(nameNet(c, "main", t("R1"), "out")); c = removeParts(c, "main", new Set(["R1"])); expect(nets(c)).toEqual(["out: R3/p"]); expect(nets(removeParts(c, "main", new Set(["R3"])))).toEqual([]);
  });
  it("remembers labels in the drawing, through a new name and a join", () => {
    let c = showNet(good(connect(parts(3), "main", t("R1"), t("R2"))), "main", "n1", true); const { model } = c;
    expect(labelled(sheetOf(c), "n1")).toBe(true); expect(showNet(c, "main", "n1", false).model).toBe(model); c = good(nameNet(c, "main", t("R1"), "out")); expect(sheetOf(c).routes).toEqual([{ connection: "out", points: [] }]);
    expect(labelled(sheetOf(good(connect(c, "main", t("R3"), t("R1")))), "out")).toBe(true); expect(sheetOf(removeParts(c, "main", new Set(["R1", "R2"]))).routes).toEqual([]);
  });
  it("copies nets: numbers anew, names join", () => {
    let c = good(connect(parts(2), "main", t("R1"), t("R2"))); c = good(nameNet(c, "main", t("R1", "n"), "gnd"));
    const { circuit, ids } = paste(c, "main", clip(c, "main", new Set(["R1", "R2"]), sheetOf(c).symbols), 0, 50); expect(ids).toEqual(["R3", "R4"]); expect(nets(circuit)).toEqual(["n1: R1/p R2/p", "gnd: R1/n R3/n", "n2: R3/p R4/p"]);
  });
  it("joins groups of pins as a bus", () => {
    let c = newCircuit(EMPTY_CIRCUITS, "x"); for (const id of ["U1", "U2"]) c = addElement(c, "main", "register", 0, 0, { id }).circuit;
    const [q, d] = [groups(logic(3, 3)).find((g) => g.stem === "q")!, groups(logic(3, 3)).find((g) => g.stem === "d")!], ends = (element: string, g: typeof q) => g.pins.map((p) => ({ element, port: p.port.id }));
    c = good(joinBus(c, "main", ends("U1", q), ends("U2", d), "digital", "D")); expect(nets(c)).toEqual(["D0: U1/q0 U2/d0", "D1: U1/q1 U2/d1", "D2: U1/q2 U2/d2"]); expect(sheetOf(c).routes).toHaveLength(3); expect(groups(two)).toEqual([]);
  });
  it("stays consistent through 300 random sequences of edits", () => {
    let seed = 7; const random = (n: number) => { seed = (seed * 48271) % 2147483647; return seed % n; };
    for (let run = 0; run < 300; run += 1) {
      let c = parts(6);
      for (let step = 0; step < 25; step += 1) {
        const ids = systemOf(c).elements.map((e) => e.id); if (ids.length < 2) break;
        const end = () => t(ids[random(ids.length)]!, random(2) ? "p" : "n"), what = random(10);
        const next = what < 5 ? connect(c, "main", end(), end()) : what < 7 ? nameNet(c, "main", end(), ["", "a", "b", "n1"][random(4)]!) : what === 7 ? removeParts(c, "main", new Set(), new Set([endKey(end())])) : what === 8 ? paste(c, "main", clip(c, "main", new Set([ids[0]!, ids[1]!]), sheetOf(c).symbols), 10, 10).circuit : removeParts(c, "main", new Set([ids[random(ids.length)]!]));
        if (typeof next === "string") continue;
        c = next;
        const s = systemOf(c), all = (s.nodes ?? []).flatMap((n) => n.terminals.map(endKey)), known = new Set(s.elements.map((e) => e.id));
        expect(new Set(all).size).toBe(all.length); expect(new Set(s.nodes?.map((n) => n.id)).size).toBe(s.nodes?.length ?? 0); expect(s.nodes?.every((n) => n.terminals.length >= (numbered(n.id) ? 2 : 1) && n.terminals.every((e) => known.has(e.element))) ?? true).toBe(true);
        expect(sheetOf(c).symbols.map((x) => x.element).sort()).toEqual([...known].sort());
      }
    }
  });
});

describe("values and names", () => {
  it("reads what is printed on parts", () => {
    const ohm: [string, number][] = [["4k7", 4700], ["4K7", 4700], ["0R1", 0.1], ["100R", 100], ["1M", 1e6], ["2M2", 2.2e6], ["10m", 0.01], ["47k", 47000], ["4.7k", 4700], ["4.7k\u03a9", 4700], ["100\u03a9", 100], ["100ohm", 100], ["-3k3", -3300]];
    for (const [text, value] of ohm) expect(codeValue(text, "ohm"), text).toBe(value);
    for (const [text, value] of [["100n", 1e-7], ["2u2", 2.2e-6], ["4\u00b57", 4.7e-6], ["22p", 2.2e-11], ["100nF", 1e-7], ["1F", 1], ["0F1", 0.1]] as const) expect(codeValue(text, "farad"), text).toBe(value);
    expect(codeValue("3V3", "volt")).toBe(3.3); expect(codeValue("5V", "volt")).toBe(5); expect(codeValue("1kHz", "hertz")).toBe(1000);
    // Numbers, expressions and names of parameters are no codes.
    for (const text of ["4700", "1e3", "K", "2*K", "K1", "R1", "4x7", "1k2k", "", "k", "5 m"]) expect(codeValue(text, "ohm"), text).toBeNull();
    expect(parseValue({ kind: "real", unit: "ohm" }, "4k7")).toBe(4700); expect(parseValue({ kind: "real", unit: "ohm" }, "4.7 kohm")).toEqual({ value: 4.7, unit: "kohm" }); expect(parseValue({ kind: "real", unit: "ohm" }, "2*K")).toBe("2*K");
  });
  it("writes values with prefix and unit, and each of them reads back as the same number", () => {
    expect([4700, 1e-7, 0.1, 999.99999, 0, -0.0033, 1e-20].map((v) => engineering(v, "ohm"))).toEqual(["4.7 k\u03a9", "100 n\u03a9", "100 m\u03a9", "1 k\u03a9", "0 \u03a9", "-3.3 m\u03a9", "1e-20 \u03a9"]);
    for (const m of [1, 1.2, 1.5, 2.2, 3.3, 4.7, 6.8, 8.25]) for (let e = -12; e < 9; e += 1) { const v = Number(`${m}e${e}`), text = engineering(v, "farad"); expect(codeValue(text.replace(" ", ""), "farad"), text).toBeCloseTo(v, 14 - e); }
  });
  it("puts the value that matters under a part", () => {
    const f = (name: string, unit: string): Field => ({ name, unit, kind: "real", required: false, help: "" }), e = (type: string, parameters: Record<string, unknown>, name?: string) => ({ id: "x", type, parameters, ...(name ? { name } : {}) }) as never;
    expect(valueLine(e("resistor", { resistance: 4700 }), [f("resistance", "ohm")])).toBe("4.7 k\u03a9"); expect(valueLine(e("resistor", { resistance: "2*R" }), [f("resistance", "ohm")])).toBe("2*R"); expect(valueLine(e("bjt", { forward_beta: 200 }, "BC547"), [])).toBe("BC547"); expect(valueLine(e("bjt", {}), [])).toBe("");
    expect(valueLine(e("voltage_source", { shape: "sine", amplitude: 0.005, frequency: 1000 }), [f("amplitude", "volt"), f("frequency", "hertz")])).toBe("sine 5 mV 1 kHz"); expect(valueLine(e("voltage_source", { dc: 12 }), [f("dc", "volt")])).toBe("12 V");
  });
  it("numbers parts from left to right and from top to bottom, also where names change places", () => {
    let c = newCircuit(EMPTY_CIRCUITS, "x"); for (const [id, x, y] of [["R1", 200, 0], ["R2", 0, 100], ["R3", 0, 0], ["C1", 50, 0], ["filter", 0, 0]] as const) c = addElement(c, "main", id === "filter" ? "gain" : id[0] === "C" ? "capacitor" : "resistor", x, y, { id }).circuit;
    c = good(connect(c, "main", t("R1"), t("R2"))); c = { ...c, model: { ...c.model, record: [{ element: "R3", port: "v" }] } };
    const names = renumbered(sheetOf(c).symbols, (id) => (id[0] === "R" ? "R" : id[0] === "C" ? "C" : null)); expect([...names]).toEqual([["R3", "R1"], ["R1", "R3"]]);
    const next = renameAll(c, "main", names, "main"); expect(nets(next)).toEqual(["n1: R3/p R2/p"]); expect(next.model.record).toEqual([{ element: "R1", port: "v" }]); expect(sheetOf(next).symbols.find((s) => s.element === "R3")).toMatchObject({ x: 200 });
    expect(referenceOf("resistor", "")).toBe("R"); expect(referenceOf("and_gate", "Logic")).toBe("U"); expect(referenceOf("gain", "Signals in continuous time")).toBeNull();
  });
});

describe("symbols and sheets", () => {
  it("has every terminal of a symbol on the grid, in every turn", () => {
    for (const [type, look] of Object.entries(LOOKS)) for (const rotation of [0, 90, 180, 270] as const) for (const mirrored of [false, true]) for (const s of spotsOf({ id: "a", type }, Object.keys(look.pins).map((id) => ({ id, kind: "electrical" })), { element: "a", x: 0, y: 0, rotation, mirrored }, "")) { expect([s.x % 10, s.y % 10].map(Math.abs), type).toEqual([0, 0]); expect(Math.abs(s.dx) + Math.abs(s.dy)).toBe(1); }
  });
  it("puts what a box drives on the right, and shares out pins without a direction", () => {
    expect(boxSides(logic(3, 2)).map((s) => s.length)).toEqual([3, 2]); expect(boxSides(logic(9, 0)).map((s) => s.length)).toEqual([5, 4]); expect(boxSides(two).map((s) => s.length)).toEqual([2, 0]);
  });
  it("joins facing terminals with a straight wire and marks a junction where three meet", () => {
    let c = parts(3); c = good(connect(c, "main", t("R1", "n"), t("R2", "p"))); c = good(connect(c, "main", t("R3", "p"), t("R2", "p")));
    const at = new Map(sheetOf(c).symbols.map((x) => [x.element, x])), els = systemOf(c).elements, boxes = new Map(els.map((e) => [e.id, boxOf(e, two, at.get(e.id)!, "")])), spots = new Map(els.map((e) => [e.id, spotsOf(e, two, at.get(e.id)!, "")])), wires = wiresOf(systemOf(c), spots, boxes, sheetOf(c));
    expect(wires).toHaveLength(2); expect(wires[0]!.path).toEqual([{ x: 30, y: 0 }, { x: 70, y: 0 }]); expect(wires.flatMap((w) => w.forks)).toHaveLength(1); expect(wiresOf(systemOf(c), spots, boxes, sheetOf(showNet(c, "main", "n1", true)))).toEqual([]);
  });
  it("adds a sheet with its block, finds the way to it, and takes it away with the block", () => {
    const { circuit, id } = addSheet(parts(1), "main", "filter", 0, 0); expect(systemAt(circuit, [id])).toBe("filter"); expect(systemAt(circuit, ["R1"])).toBeNull(); expect(circuit.diagram.sheets).toHaveLength(2);
    const inner = addElement(circuit, "filter", "resistor", 0, 0, { id: "R1" }).circuit, d = (element_id: string) => ({ code: "", message: "", severity: "error", element_ref: { element_type: "elements", element_id, field: "resistance" } });
    expect(placeOf(inner, d("main/filter/R1"), ["filter"])).toEqual({ element: "R1", field: "resistance" }); expect(placeOf(inner, d("main/filter/R1"))).toEqual({ element: "filter", field: "" }); expect(placeOf(inner, d("main/R1"), ["filter"])).toEqual({ element: null, field: "resistance" });
    const less = removeParts(inner, "main", new Set(["filter"])); expect(less.model.systems.map((s) => s.id)).toEqual(["main"]); expect(less.diagram.sheets.map((s) => s.system)).toEqual(["main"]);
  });
});

describe("the schematic on the screen", () => {
  const kind = (type: string, title: string, ports: Port[], fields: Field[] = [], group = "Circuit parts"): Kind => ({ type, title, group, signal: false, ports, shaped: false, fields, equation: "", fidelity: "" });
  const KINDS = [kind("resistor", "Resistor", two, [{ name: "resistance", unit: "ohm", kind: "real", required: true, help: "" }]), kind("ground", "Ground, 0 V", [{ id: "t", kind: "electrical" }]), kind("register", "Register", logic(3, 3), [], "Logic"), kind("connector", "Terminal of a subsystem", [{ id: "t", kind: "electrical" }], [], "Subsystems and scopes")];
  const start = (c: Circuit) => {
    vi.spyOn(api.circuits, "elements").mockResolvedValue({ elements: KINDS });
    const all = { network: { terminals: [], scenarios: [] }, diagrams: { diagrams: [] }, studies: { cases: [], commands: [] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION, circuits: { ...EMPTY_CIRCUITS, circuits: [c] } } as never, project = `p${Math.random()}`;
    act(() => { circ.enter(project); circ.set({ kinds: KINDS }); bench.set({ project, doc: all, saved: all, past: [], future: [], view: "circuits", messages: [] }); }); render(<Circuits />);
  };
  const now = () => bench.state.doc!.circuits.circuits[0]!, part = (name: RegExp) => screen.getByRole("button", { name });
  beforeEach(() => { vi.spyOn(api.circuits, "check").mockResolvedValue({ circuits: [], diagnostics: [] }); });
  it("places a part with its reference, takes 4k7 and shows 4.7 kΩ, and brings a method for circuits", async () => {
    start(newCircuit(EMPTY_CIRCUITS, "x")); act(() => { circ.add("resistor", { x: 0, y: 0 }); circ.add("resistor", { x: 100, y: 0 }); });
    expect(systemOf(now()).elements.map((e) => e.id)).toEqual(["R1", "R2"]); expect(now().model.solver.method).toBe("trapezoidal");
    fireEvent.keyDown(part(/^Resistor R1/), { key: "Enter" }); fireEvent.change(screen.getByLabelText("Resistance *"), { target: { value: "4k7" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(part(/^Resistor R1, 4.7 k\u03a9/)).toBeTruthy());
  });
  it("joins terminals from the dialog, names a net and shows it as labels", () => {
    start(parts(3)); fireEvent.keyDown(part(/^Resistor R1/), { key: "c" }); expect(within(screen.getByLabelText("To terminal")).getAllByRole("option")[0]!.textContent).toBe("R2: p"); fireEvent.click(screen.getByRole("button", { name: "Join" })); expect(nets(now())).toEqual(["n1: R1/p R2/p"]);
    fireEvent.keyDown(part(/^Net n1/), { key: "n" }); expect(screen.getByRole("dialog").textContent).toContain("Joined here: R1 p, R2 p"); fireEvent.change(screen.getByLabelText("Name"), { target: { value: "out" } }); fireEvent.click(screen.getByLabelText(/Show as labels/)); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(document.querySelectorAll('[data-label="out"]')).toHaveLength(2); expect(document.querySelectorAll("[data-wire]")).toHaveLength(0);
    fireEvent.keyDown(screen.getByRole("button", { name: /^Label out at p of R2/ }), { key: "Delete" }); expect(nets(now())).toEqual(["out: R1/p"]);
  });
  it("joins two parts as a bus", () => {
    let c = newCircuit(EMPTY_CIRCUITS, "x"); for (const id of ["U1", "U2"]) c = addElement(c, "main", "register", id === "U1" ? 0 : 200, 0, { id }).circuit;
    start(c); fireEvent.click(screen.getByRole("button", { name: "Bus" })); fireEvent.change(screen.getByLabelText("Pins of"), { target: { value: "U1/q" } }); fireEvent.change(screen.getByLabelText("With pins of"), { target: { value: "U2/d" } }); fireEvent.click(screen.getByRole("button", { name: "Join 3 nets" })); expect(nets(now())).toHaveLength(3); expect(nodeAt(systemOf(now()), { element: "U2", port: "d1" })!.id).toBe("D1");
  });
  it("opens a sheet and leaves it, and undo of the sheet shows the one above", () => {
    start(parts(1)); fireEvent.click(screen.getByRole("button", { name: "New sheet" })); fireEvent.change(screen.getByLabelText("Name"), { target: { value: "filter" } }); fireEvent.click(screen.getByRole("button", { name: "Create" }));
    fireEvent.keyDown(document.querySelector('[data-block="filter"]')!, { key: "o" }); expect(screen.getByRole("group", { name: "Sheet of x, filter" })).toBeTruthy(); act(() => circ.add("connector", { x: 0, y: 0 })); expect(systemOf(now(), "filter").elements.map((e) => e.id)).toEqual(["X1"]); expect(systemOf(now()).elements.map((e) => e.id)).toEqual(["R1", "filter"]);
    fireEvent.keyDown(screen.getByRole("group", { name: "Sheet of x, filter" }), { key: "u" }); expect(screen.getByRole("group", { name: "Sheet of x" })).toBeTruthy();
    act(() => circ.open(["filter"])); act(() => { bench.undo(); bench.undo(); }); expect(screen.getByRole("group", { name: "Sheet of x" })).toBeTruthy(); act(() => circ.add("resistor", { x: 50, y: 90 })); expect(systemOf(now()).elements.map((e) => e.id)).toEqual(["R1", "R2"]);
  });
  it("tells a warning from a problem by word and shape", async () => {
    vi.mocked(api.circuits.check).mockResolvedValue({ circuits: [{ id: "x", ports: {}, diagnostics: [{ code: "OPEN_TERMINAL", severity: "warning", message: "Terminal n is joined to nothing", element_ref: { element_type: "elements", element_id: "main/R1", field: "n" } }] }], diagnostics: [] });
    start(parts(2)); await waitFor(() => expect(part(/^Resistor R1, 1 warning: Terminal n/)).toBeTruthy()); expect(screen.getByRole("region", { name: "Problems of the circuit" }).textContent).toContain("Complete: this circuit can run, with 1 warning"); expect(part(/^Resistor R1/).querySelector(".flag path")).not.toBeNull(); expect(part(/^Resistor R1/).querySelector(".flag circle")).toBeNull();
  });
});
