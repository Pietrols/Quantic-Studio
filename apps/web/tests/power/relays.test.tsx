import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_AUTOMATION } from "../../src/power/automation/model";
import { autoLayout, barsOf, routesOf } from "../../src/power/diagram/layout";
import { Diagram } from "../../src/power/diagram/Diagram";
import type { Network } from "../../src/power/model";
import { SCHEMAS } from "../../src/power/plant/commands";
import { newFault, newRelay, PartDialog } from "../../src/power/plant/PartDialog";
import { along, faultMarks, ordinal, relayMarks, sideAt, type Fault, type Operation, type Relay } from "../../src/power/plant/relays";
import { EMPTY_SOLAR } from "../../src/power/solar/model";
import { bench, inputKey } from "../../src/power/store";

const root = resolve(import.meta.dirname, "../../../.."), read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json"), command = read("examples/power_v1/protection.json");
const drawing = autoLayout(network), routes = routesOf(drawing.symbols, network, barsOf(drawing)), of = (id: string) => drawing.symbols.find((s) => s.element_id === id)!;
const relay = (id: string, element_id: string, side: Relay["side"]): Relay => ({ ...command.devices[0], id, name: id, element_id, side });
const fault = (element_id: string, position_percent: number | null): Fault => ({ id: "f", name: "f", element_id, position_percent, fault_type: "three_phase", fault_r_ohm: 0 });

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
const start = (stored: any[]) => {
  const all = { ...studies, commands: [...studies.commands, ...stored], cases: studies.cases.map((c: any) => (c.id === "normal" ? { ...c, command_ids: [...c.command_ids, ...stored.map((e) => e.id)] } : c)) };
  const doc = { network, studies: all, diagrams: { schema_version: "1.0.0" as const, diagrams: [drawing] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION };
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null, faultId: null, tool: null, running: null });
};
beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [] }), { headers: { "content-type": "application/json" } }))); start([command]); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("places on the drawing", () => {
  it("a relay stands on the wire of its side, close to that busbar", () => {
    for (const [element, side, bar] of [["F1", "from", "main-A"], ["F1", "to", "mill"], ["T1", "lv", "main-A"], ["utility", "bus", "grid-66"]] as const) {
      const [mark] = relayMarks([relay("r", element, side)], drawing.symbols, routes), wire = routes.get(of(element).id)!.find((w) => w.side === side)!;
      expect(Math.abs(mark!.at.y - of(bar).y), `${element} ${side}`).toBeLessThanOrEqual(20);
      expect(Math.min(...wire.points.map((p) => Math.abs(p.x - mark!.at.x)))).toBeLessThan(1e-9);
    }
  });
  it("two relays at one place do not cover each other", () => {
    const [a, b] = relayMarks([relay("a", "F1", "from"), relay("b", "F1", "from")], drawing.symbols, routes);
    expect(Math.hypot(a!.at.x - b!.at.x, a!.at.y - b!.at.y)).toBeGreaterThanOrEqual(18);
  });
  it("a fault moves along the line from its from end to its to end", () => {
    const y = [1, 25, 50, 75, 99].map((p) => faultMarks([fault("F1", p)], drawing.symbols, routes)[0]!.at.y);
    expect(y).toEqual([...y].sort((a, b) => a - b));
    expect(y[0]! - of("main-A").y).toBeLessThan(10);
    expect(of("mill").y - y[4]!).toBeLessThan(10);
    expect(y[2]).toBeCloseTo((of("main-A").y + of("mill").y) / 2, 0);
  });
  it("a fault at a busbar keeps away from the wires", () => {
    const { at } = faultMarks([fault("mill", null)], drawing.symbols, routes)[0]!, ends = [...routes.values()].flat().filter((w) => w.to.element_id === "mill").map((w) => w.points.at(-1)!.x);
    expect(at.y).toBe(of("mill").y);
    expect(Math.min(...ends.map((x) => Math.abs(x - at.x)))).toBeGreaterThan(10);
  });
  it("the clicked end decides the side", () => {
    const sym = of("F1"), wires = routes.get(sym.id)!;
    expect([sideAt({ x: sym.x, y: sym.y - 20 }, wires), sideAt({ x: sym.x, y: sym.y + 20 }, wires)]).toEqual(["from", "to"]);
    expect(along([{ x: 0, y: 0 }, { x: 0, y: 10 }, { x: 10, y: 10 }], 15)).toEqual({ x: 5, y: 10 });
    expect([1, 2, 3, 4].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th"]);
  });
});

describe("the order of tripping", () => {
  const operation = (fault_id: string, verdict: Operation["verdict"], nearest: boolean): Operation => ({ fault_id, name: fault_id, element_id: "pumps", position_percent: null, fault_type: "three_phase", verdict, fault_ka: 13, cleared_s: 0.55,
    trips: [{ device_id: "f3", element_id: "F3", side: "from", order: 1, stage: "phase", relay_s: 0.49, open_s: 0.55, nearest }, { device_id: "t1-lv", element_id: "T1", side: "lv", order: 2, stage: "phase", relay_s: 1.2, open_s: 1.26, nearest: false }] });
  const show = (key: string | null) => act(() => bench.set({ shown: { envelope: { study_case_id: "normal", command_id: "grading", valid_result: true } as any, result: { study: "protection", relay_operations: [operation("pumps", "not_selective", false), operation("mcc", "selective", true)] }, key } as any }));
  it("is said by every relay, for the fault that was chosen", () => {
    render(<Diagram />);
    show(inputKey(bench.state.doc!, "normal", "grading"));
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3, trips 1st after 0.490 s, breaker open, not the nearest" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Relay Incomer A, trips 2nd after 1.200 s" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Relay T3 feeder, does not trip" })).toBeTruthy();
    expect(document.querySelector(".legend")!.textContent).toContain("pumps: a relay farther away opens as well. Cleared after 0.550 s");
    fireEvent.pointerDown(screen.getByRole("button", { name: "Fault LV board" }));
    expect(document.querySelector(".legend")!.textContent).toContain("mcc: only the nearest relays open");
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3, trips 1st after 0.490 s, breaker open" })).toBeTruthy();
  });
  it("is not mixed with the relays of another protection study of the same case", () => {
    start([command, { ...command, id: "second" }]);
    render(<Diagram />);
    show(inputKey(bench.state.doc!, "normal", "grading"));
    act(() => bench.set({ shown: { ...bench.state.shown!, envelope: { ...bench.state.shown!.envelope, command_id: "second" } } as any }));
    act(() => bench.set({ shown: { ...bench.state.shown!, key: inputKey(bench.state.doc!, "normal", "second") } as any }));
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3" })).toBeTruthy();
    expect(document.querySelectorAll(".relay.trips")).toHaveLength(0);
    expect(document.querySelector(".legend")!.textContent).toContain("The result belongs to the protection study second, the relays drawn here to grading");
  });
  it("is gone as soon as it belongs to other inputs", () => {
    render(<Diagram />);
    show("something else");
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3" })).toBeTruthy();
    expect(document.querySelector(".legend")!.textContent).toContain("stale");
  });
});

describe("the dialog of one relay or fault", () => {
  const set = (name: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
  it("asks for the margin once and stores a complete command", () => {
    start([]);
    render(<PartDialog part={newRelay("T1", "lv")} />);
    const ok = () => screen.getByRole("button", { name: "OK" }) as HTMLButtonElement;
    expect(ok().disabled).toBe(true); // nothing is filled in by guessing: curve, settings, breaker and margin are missing
    set(/^Curve/, "iec_very_inverse"); set(/^Setting \(A\)/, "1200"); set(/^Time setting/, "0.2"); set(/^Breaker/, "0.06");
    expect(ok().disabled).toBe(true);
    set(/^Needed margin/, "0.3");
    fireEvent.click(ok());
    expect(bench.command("protection")).toMatchObject({ margin_s: 0.3, pairs: [], devices: [{ id: "device-1", name: "Relay T1 LV", element_id: "T1", side: "lv", pickup_a: 1200, instantaneous_a: null, earth: null }] });
    cleanup();
    render(<PartDialog part={newFault("F1", true)} />);
    expect(screen.queryByLabelText(/^Needed margin/)).toBeNull();
    fireEvent.click(ok());
    expect((bench.command("protection") as any).faults).toEqual([{ id: "fault-1", name: "Fault at F1", element_id: "F1", position_percent: 50, fault_type: "three_phase", fault_r_ohm: 0 }]);
    expect(bench.state.faultId).toBe("fault-1");
  });
  it("takes the pairs of a deleted relay with it, and keeps the last relay", () => {
    render(<PartDialog part={{ kind: "relay", isNew: false, row: command.devices[0] }} />);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    const left = bench.command("protection") as any;
    expect(left.devices).toHaveLength(command.devices.length - 1);
    expect(left.pairs.some((p: any) => [p.primary_id, p.backup_id].includes(command.devices[0].id))).toBe(false);
    cleanup();
    start([{ ...command, devices: command.devices.slice(0, 1), pairs: [] }]);
    render(<PartDialog part={{ kind: "relay", isNew: false, row: command.devices[0] }} />);
    expect((screen.getByRole("button", { name: "Delete" }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("a relay that moves to another element stays a relay: no field of a fault, and the command still fits its schema", () => {
    render(<PartDialog part={{ kind: "relay", isNew: false, row: command.devices[0] }} />);
    const place = screen.getByLabelText(/^Measures the current of/) as HTMLSelectElement;
    for (const element of ["T1", "F2"]) fireEvent.change(place, { target: { value: element } });
    fireEvent.change(screen.getByLabelText(/^Side/), { target: { value: "from" } });
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    const stored = (bench.command("protection") as any).devices[0];
    expect(stored).toMatchObject({ element_id: "F2", side: "from" });
    expect(Object.keys(stored).filter((key) => !(key in (SCHEMAS.protection as any).properties.devices.items.properties))).toEqual([]);
  });
  it("a fault that moves from line to line keeps the position that is shown", () => {
    render(<PartDialog part={{ kind: "fault", isNew: false, row: { ...command.faults[0], element_id: "F1", position_percent: 25 } }} />);
    const shown = () => (screen.getByLabelText(/^Position/) as HTMLInputElement).value;
    set(/^Place/, "F2");
    expect(shown()).toBe("25");
    set(/^Place/, "mill"); set(/^Place/, "F2");
    expect(shown()).toBe("50");
    set(/^Position/, "70"); set(/^Place/, "F1");
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect((bench.command("protection") as any).faults[0]).toMatchObject({ element_id: "F1", position_percent: 70 });
    expect(shown()).toBe("70");
  });
  it("changes the place of a fault between a line and a busbar", () => {
    render(<PartDialog part={{ kind: "fault", isNew: false, row: command.faults[0] }} />);
    set(/^Place/, "mill");
    expect(screen.queryByLabelText(/^Position/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect((bench.command("protection") as any).faults[0]).toMatchObject({ element_id: "mill", position_percent: null });
  });
});
