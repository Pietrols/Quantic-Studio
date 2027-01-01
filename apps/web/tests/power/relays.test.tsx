import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_AUTOMATION } from "../../src/power/automation/model";
import { autoLayout, barsOf, routesOf } from "../../src/power/diagram/layout";
import { Diagram } from "../../src/power/diagram/Diagram";
import type { Network } from "../../src/power/model";
import { Chart, type ChartData } from "../../src/power/plant/Chart";
import { parsePoints, pointsText, relayConflicts, SCHEMAS } from "../../src/power/plant/commands";
import { fromLine, lineData } from "../../src/power/plant/Distance";
import { PlantDialog } from "../../src/power/plant/PlantDialog";
import { newFault, newRelay, newZone, PartDialog } from "../../src/power/plant/PartDialog";
import { steps, view } from "../../src/power/plant/Plane";
import { StudyResults } from "../../src/power/plant/StudyResults";
import { along, faultMarks, ordinal, relayMarks, sideAt, zoneEnds, type Differential, type Fault, type Operation, type Relay } from "../../src/power/plant/relays";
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
  it("two faults at one place stand side by side", () => {
    for (const place of [["F1", 50], ["mill", null]] as const) {
      const [a, b, c] = faultMarks([fault(...place), { ...fault(...place), id: "g", fault_type: "phase_to_earth" }, { ...fault(...place), id: "h" }], drawing.symbols, routes);
      expect([b!.at.x - a!.at.x, c!.at.x - b!.at.x, b!.at.y - a!.at.y]).toEqual([20, 20, 0]);
    }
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
  it("says when nothing assures that a fuse clears", () => {
    render(<Diagram />);
    const gap = operation("pumps", "not_cleared", true);
    gap.cleared_s = null; gap.trips[0]!.open_s = null;
    act(() => bench.set({ shown: { envelope: { study_case_id: "normal", command_id: "grading", valid_result: true } as any, result: { study: "protection", relay_operations: [gap] }, key: inputKey(bench.state.doc!, "normal", "grading") } as any }));
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3, trips 1st after 0.490 s, clearing not assured" })).toBeTruthy();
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

describe("the distance element", () => {
  const set = (name: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
  // Cable F3: 1.2 km of 0.08 + j0.1 ohm/km, zero sequence 0.5 + j0.3. By hand: k0 = (0.42 + j0.2) / (0.24 + j0.3) = (0.1608 - j0.078) / 0.1476.
  it("takes reach, angle and k0 from the line, and never a time", () => {
    const line = lineData(network, "F3")!, k0 = Math.hypot(0.1608, 0.078) / 0.1476;
    expect(line.ohm).toBeCloseTo(1.2 * Math.hypot(0.08, 0.1), 12);
    expect(line.degree).toBeCloseTo(51.3402, 4);
    expect(line.k0!.magnitude).toBeCloseTo(k0, 12);
    expect(line.k0!.degree).toBeCloseTo((-Math.atan(0.078 / 0.1608) * 180) / Math.PI, 9);
    const first = fromLine(line, null);
    expect(first.zones.map((z) => [z.direction, z.time_s])).toEqual([["forward", undefined], ["forward", undefined]]);
    expect(first.zones.map((z) => z.reach_ohm! / line.ohm).map((v) => Number(v.toFixed(4)))).toEqual([0.8, 1.2]);
    expect(fromLine(line, { zones: [{ time_s: 0 }, { time_s: 0.4 }, { direction: "reverse", reach_ohm: 1, time_s: 2 }] }).zones.map((z) => z.time_s)).toEqual([0, 0.4, 2]);
    expect(lineData(network, "T1")).toBeNull();
    const other = (change: object) => ({ ...network, lines: network.lines.map((l: any) => (l.id === "F3" ? { ...l, ...change } : l)) }) as Network;
    expect(lineData(other({ parallel: 2 }), "F3")!.ohm).toBeCloseTo(line.ohm / 2, 12);
    const base = 11 ** 2 / network.base_mva, imported = lineData(other({ type_id: undefined, length_km: 0, r_pu: 0.096 / base, x_pu: 0.12 / base, r0_pu: 0.6 / base, x0_pu: 0.36 / base }), "F3")!;
    expect([imported.ohm, imported.degree, imported.k0!.magnitude, imported.k0!.degree].map((v) => Number(v.toFixed(9)))).toEqual([line.ohm, line.degree, line.k0!.magnitude, line.k0!.degree].map((v) => Number(v.toFixed(9))));
    const own = { ...network, lines: network.lines.map((l: any) => (l.id === "F3" ? { ...l, overrides: { r0_ohm_per_km: null, x_ohm_per_km: 0.2 } } : l)) } as Network;
    expect(lineData(own, "F3")!.ohm).toBeCloseTo(1.2 * Math.hypot(0.08, 0.2), 12); // an empty override means the value of the type
  });
  it("is filled in the dialog, without an overcurrent element", () => {
    start([]);
    render(<PartDialog part={newRelay("F3", "from")} />);
    const ok = () => screen.getByRole("button", { name: "OK" }) as HTMLButtonElement;
    set(/^Breaker/, "0.06"); set(/^Needed margin/, "0.3");
    fireEvent.click(screen.getByRole("checkbox", { name: /^Phase element/ }));
    expect(screen.getByRole("status").textContent).toContain("The relay has no element");
    fireEvent.click(screen.getByRole("checkbox", { name: /^Distance element/ }));
    fireEvent.click(screen.getByRole("button", { name: "Fill from the line" }));
    expect((screen.getByLabelText("Reach (ohm, primary), zone 1") as HTMLInputElement).value).toBe("0.12294");
    expect(ok().disabled).toBe(true); // the times are still missing
    set("Time (s), zone 1", "0"); set("Time (s), zone 2", "0.4");
    fireEvent.click(ok());
    expect((bench.command("protection") as any).devices[0]).toMatchObject({ curve: null, pickup_a: null, time_setting: null, instantaneous_a: null, distance: { zones: [{ direction: "forward", time_s: 0 }, { direction: "forward", time_s: 0.4 }] } });
  });
  it("names what does not fit together", () => {
    const base = { id: "r", name: "r", curve: null, pickup_a: null, time_setting: null, instantaneous_a: null };
    expect(relayConflicts({ ...base, distance: {} })).toEqual([]);
    expect(relayConflicts(base)[0]).toContain("no element");
    expect(relayConflicts({ ...base, pickup_a: 100 })[0]).toContain("needs a curve");
  });
  it("says its zone on the drawing", () => {
    render(<Diagram />);
    const trips = [{ device_id: "f3", element_id: "F3", side: "from", order: 1, stage: "zone_2", relay_s: 0.4, open_s: 0.46, nearest: true }];
    act(() => bench.set({ shown: { envelope: { study_case_id: "normal", command_id: "grading", valid_result: true } as any, result: { study: "protection", relay_operations: [{ fault_id: "pumps", name: "p", element_id: "pumps", position_percent: null, fault_type: "three_phase", verdict: "selective", fault_ka: 9, cleared_s: 0.46, trips }] }, key: inputKey(bench.state.doc!, "normal", "grading") } as any }));
    expect(screen.getByRole("button", { name: "Relay Pump feeder F3, trips 1st after 0.400 s in zone 2, breaker open" })).toBeTruthy();
  });
});

describe("the R-X diagram", () => {
  const round = Array.from({ length: 73 }, (_, n) => (n * 2 * Math.PI) / 72), axis = (label: string) => ({ label, unit: "ohm", log: false });
  const data: ChartData = { title: "R-X", equal: true, x: axis("Resistance"), y: axis("Reactance"), series: [{ name: "Zone 1", x: round.map((a) => 1 + Math.cos(a)), y: round.map((a) => 2 + 2 * Math.sin(a)) },
    { name: "near", x: [1], y: [2], points: true }, { name: "beside", x: [1.01], y: [2.01], points: true }, { name: "far away", x: [90], y: [120], points: true }] };
  it("has the same scale on both axes, and lines decide what is in view", () => {
    const v = view(data);
    expect(v.x(1) - v.x(0)).toBeCloseTo(v.y(0) - v.y(1), 9);
    expect(v.y(0) - v.y(4)).toBeGreaterThan(350); // the point far away did not squeeze the circle
    expect(v.back(v.x(0.7), v.y(1.3)).map((n) => Number(n.toFixed(9)))).toEqual([0.7, 1.3]);
    expect(steps(-0.13, 0.52, 6)).toEqual([0, 0.2, 0.4]);
  });
  it("names every point, also the one outside", () => {
    const { container } = render(<Chart data={data} />), names = [...container.querySelectorAll(".spot text")];
    expect(names.map((t) => t.firstChild!.textContent)).toEqual(["beside", "near"]);
    expect(Math.abs(Number(names[0]!.getAttribute("y")) - Number(names[1]!.getAttribute("y")))).toBeGreaterThanOrEqual(14);
    expect(screen.getByText(/^Outside this view: far away/).textContent).toContain("together 150.000 ohm at 53.1 degree");
    expect(container.querySelectorAll("polyline")).toHaveLength(1);
  });
});

describe("direction, differential zones and winding faults", () => {
  const set = (name: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } }), press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
  const zone = (element_id: string, id = "z"): Differential => ({ id, name: id, element_id, pickup_a: 50, slope_1_percent: 30, corner_a: 400, slope_2_percent: 100, time_s: 0.03, breaker_s: 0.06 });
  const ends = (element: string) => zoneEnds([zone(element)], drawing.symbols, routes).map((e) => `${e.element_id} ${e.side}`).sort();
  it("a zone has an end at every breaker around what it protects", () => {
    expect(ends("T1")).toEqual(["T1 hv", "T1 lv"]);
    expect(ends("F1")).toEqual(["F1 from", "F1 to"]);
    expect(ends("main-A").filter((e) => !e.startsWith("bus-coupler"))).toEqual(["F1 from", "F3 from", "T1 lv"]);
  });
  it("a fault at a winding stands between the symbol and the busbar of that side", () => {
    const sym = of("T1"), y = (side: "hv" | "lv") => faultMarks([{ ...fault("T1", null), side }], drawing.symbols, routes)[0]!.at.y;
    expect(y("hv")).toBeLessThan(sym.y); expect(y("lv")).toBeGreaterThan(sym.y);
  });
  it("the zone dialog asks for every setting and guesses none", () => {
    start([]);
    render(<PartDialog part={newZone("T1")} />);
    set(/^Smallest difference/, "40"); set(/^First slope/, "30"); set(/^Second slope from bias/, "200"); set(/^Second slope \(%\)/, "100"); set(/^Time \(s\)/, "0.03"); set(/^Breaker/, "0.06");
    expect((screen.getByRole("button", { name: "OK" }) as HTMLButtonElement).disabled).toBe(true); // the margin of a new study
    set(/^Needed margin/, "0.3"); press("OK");
    expect(bench.command("protection")).toMatchObject({ devices: [], differentials: [{ id: "zone-1", element_id: "T1", pickup_a: 40, slope_2_percent: 100 }] });
    cleanup();
    render(<PartDialog part={newFault("T1", false, "lv")} />);
    expect((screen.getByLabelText(/^Side/) as HTMLSelectElement).value).toBe("lv");
    press("OK");
    expect((bench.command("protection") as any).faults[0]).toMatchObject({ element_id: "T1", side: "lv", position_percent: null });
  });
  it("direction is asked for in the phase and the earth element", () => {
    render(<PartDialog part={{ kind: "relay", isNew: false, row: command.devices[1] }} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Acts in one direction only, phase" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Acts in one direction only, earth" }));
    expect((screen.getByRole("button", { name: "OK" }) as HTMLButtonElement).disabled).toBe(true);
    set("Characteristic angle (degree), phase direction", "45"); set("Characteristic angle (degree), earth direction", "0"); set("Compared with, earth direction", "residual_voltage"); set("Looks, earth direction", "reverse");
    press("OK");
    expect((bench.command("protection") as any).devices[1]).toMatchObject({ direction: { looks: "forward", angle_degree: 45 }, earth: { direction: { looks: "reverse", angle_degree: 0, polarised_by: "residual_voltage" } } });
  });
  it("every end of a zone says that it opened, its name is written once", () => {
    start([{ ...command, differentials: [zone("T1", "T1 diff")] }]);
    render(<Diagram />);
    const trip = (side: "hv" | "lv") => ({ device_id: "T1 diff", element_id: "T1", side, order: 1, stage: "differential", relay_s: 0.03, open_s: 0.09, nearest: true });
    act(() => bench.set({ shown: { envelope: { study_case_id: "normal", command_id: "grading", valid_result: true } as any, result: { study: "protection", relay_operations: [{ fault_id: "x", name: "x", element_id: "T1", side: "lv", position_percent: null, fault_type: "three_phase", verdict: "selective", fault_ka: 9, cleared_s: 0.09, trips: [trip("hv"), trip("lv")] }] }, key: inputKey(bench.state.doc!, "normal", "grading") } as any }));
    for (const side of ["HV", "LV"]) expect(screen.getByRole("button", { name: `Zone T1 diff at T1 ${side}, trips 1st after 0.030 s, breaker open` })).toBeTruthy();
  });
  it("a thermal limit is a row of the study dialog", () => {
    render(<PlantDialog study="protection" />);
    fireEvent.click(within(screen.getByRole("group", { name: "Thermal limits" })).getByRole("button", { name: "Add" }));
    expect([...(screen.getByLabelText("Element, Thermal limits 1") as HTMLSelectElement).options].map((o) => o.value)).toContain("F1");
    set("Element, Thermal limits 1", "F1"); set("Side, Thermal limits 1", "from"); set("Carries (kA), Thermal limits 1", "20"); set("for (s), Thermal limits 1", "1");
    fireEvent.click(screen.getByLabelText("Also if a first device fails, Thermal limits 1"));
    press("OK");
    expect((bench.command("protection") as any).withstands).toEqual([{ element_id: "F1", side: "from", ka: 20, seconds: 1, with_backup: true }]);
  });
});

describe("curves from a data sheet", () => {
  const set = (name: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } }), ok = () => screen.getByRole("button", { name: "OK" }) as HTMLButtonElement;
  it("points are read with commas, tabs or line breaks, and nothing else is accepted", () => {
    const rows = [{ amperes: 400, seconds: 100 }, { amperes: 1000, seconds: 2 }];
    expect(parsePoints("400, 100; 1000, 2")).toEqual(rows);
    expect(parsePoints("400\t100\n1000\t2\n")).toEqual(rows); // pasted from a spreadsheet
    expect(pointsText(rows)).toBe("400, 100; 1000, 2");
    for (const wrong of ["400", "400, x", "400, 100, 3", "0, 1", "-5, 1"]) expect(parsePoints(wrong), wrong).toBeNull();
  });
  it("a fuse has points in place of settings, and going back asks for the settings again", () => {
    start([]);
    render(<PartDialog part={newRelay("F1", "from")} />);
    set(/^Breaker/, "0"); set(/^Needed margin/, "0.3"); set(/^Curve/, "points");
    expect(screen.queryByLabelText(/^Setting \(A\)/)).toBeNull();
    set(/^Points/, "400, 100; 300, 2");
    expect(screen.getByText(/The current must rise/)).toBeTruthy();
    set(/^Points/, "400, 100; 1000, 2; 4000, 0.02"); set(/^Slow edge/, "480, 130; 4000, 0.05");
    fireEvent.click(ok());
    expect((bench.command("protection") as any).devices[0]).toMatchObject({ curve: "points", pickup_a: null, time_setting: null, instantaneous_a: null, points: [{ amperes: 400, seconds: 100 }, { amperes: 1000 }, { seconds: 0.02 }], clearing_points: [{ amperes: 480 }, { seconds: 0.05 }] });
    cleanup();
    render(<PartDialog part={{ kind: "relay", isNew: false, row: (bench.command("protection") as any).devices[0] }} />);
    set(/^Curve/, "iec_very_inverse");
    expect(ok().disabled).toBe(true);
    set(/^Setting \(A\)/, "200"); set(/^Time setting/, "0.1");
    fireEvent.click(ok());
    const stored = (bench.command("protection") as any).devices[0];
    expect([stored.curve, "points" in stored, "clearing_points" in stored]).toEqual(["iec_very_inverse", false, false]);
  });
  it("an open check is never shown as kept, and a relay whose clearing is not assured says so", () => {
    const base = { study: "protection", scenario_id: null, summary: [], violations: [], charts: [], tables: [], working: [], assumptions: [] } as unknown as StudyResultV1;
    const { rerender } = render(<StudyResults result={{ ...base, limits_checked: false, messages: ["Not verified: R during start, no direction of flow is given"] }} />);
    expect(screen.getByText(/Some checks stay open/)).toBeTruthy();
    expect(screen.queryByText(/No limit was given/)).toBeNull(); expect(screen.queryByRole("table", { name: "Limits exceeded" })).toBeNull();
    rerender(<StudyResults result={{ ...base, limits_checked: false, messages: [] }} />);
    expect(screen.getByText(/No limit was given/)).toBeTruthy();
  });
  it("a current that must pass is a row of the study dialog and a cross in the chart", () => {
    render(<PlantDialog study="protection" />);
    fireEvent.click(within(screen.getByRole("group", { name: "Currents that must pass" })).getByRole("button", { name: "Add" }));
    set("Name, Currents that must pass 1", "Pump start"); set("Flows through, Currents that must pass 1", "T3"); set("Side, Currents that must pass 1", "lv"); set("This current for this long: A, s, Currents that must pass 1", "900, 5");
    fireEvent.click(ok());
    expect((bench.command("protection") as any).must_pass).toEqual([{ name: "Pump start", element_id: "T3", side: "lv", flows: null, residual_a: null, other_side: null, points: [{ amperes: 900, seconds: 5 }] }]);
    cleanup();
    render(<PlantDialog study="protection" />);
    set("Direction, Currents that must pass 1", "out"); set("Residual (A), Currents that must pass 1", "0"); set("At the far end, Currents that must pass 1", "same_power");
    fireEvent.click(ok());
    expect((bench.command("protection") as any).must_pass[0]).toMatchObject({ flows: "out", residual_a: 0, other_side: "same_power" });
    cleanup();
    const axis = (label: string, unit: string) => ({ label, unit, log: true });
    const { container } = render(<Chart data={{ title: "t", x: axis("Current", "A"), y: axis("Time", "s"), series: [{ name: "R", x: [100, 1000], y: [10, 1] }, { name: "Pump start", x: [150], y: [5], points: true }] }} />);
    expect(container.querySelectorAll("polyline")).toHaveLength(1);
    expect(container.querySelectorAll("path.single")).toHaveLength(2); // one in the chart, one beside its name
  });
});
