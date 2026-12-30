import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, follow } from "../../../src/power/api";
import { Equipment } from "../../../src/power/solar/Equipment";
import { NumberBox } from "../../../src/power/solar/Form";
import { Solar } from "../../../src/power/solar/Solar";
import { CadImport, ROOM } from "../../../src/power/solar/Terrain";
import { solar } from "../../../src/power/solar/store";
import { bench } from "../../../src/power/store";
import { aligned, area, bounds, compass, fresh, heights, identifier, inputKey, inside, moduleAt, newSegment, number, onPlan, outline, put, withOwnCurve, withRacking, type Drawing, type SolarDoc, type XY } from "../../../src/power/solar/model";

afterEach(cleanup);
const field: XY[] = [[0, 0], [10, 0], [10, 4], [0, 4]];

describe("the plan", () => {
  it("measures and hits shapes", () => {
    expect(area(field)).toBe(40);
    expect(inside([5, 2], field)).toBe(true);
    expect(inside([5, 5], field)).toBe(false);
    expect(aligned([0, 0], [10, 1])).toEqual([Math.hypot(10, 1), 0]);
    const [x, y] = aligned([10, 0], [10.5, 8], [0, 0]);
    expect(x).toBeCloseTo(10); expect(y).toBeCloseTo(Math.hypot(0.5, 8));
  });
  it("measures drawings with more corners than a function takes arguments", () => {
    const many = Array.from({ length: 300000 }, (_, k): XY => [k % 700, (k % 300) - 100]);
    expect(bounds(many)).toEqual([0, -100, 699, 199]);
    expect(onPlan([many], false)[0]![0]).toEqual([0, 0]);
  });
  it("draws a module where the engine put it, north up", () => {
    const row = ["A/0/0-0", 1, 2, 3, 0, 0, 4, 0, 1] as Drawing["modules"][number];
    expect(outline([row])).toBe("M1 -2l3 0l0 -4l-3 0z");
    expect(moduleAt({ modules: [row] } as Drawing, [2, 5])).toBe(0);
    expect(moduleAt({ modules: [row] } as Drawing, [2, 7])).toBe(-1);
  });
  it("starts with modules that look to the equator", () => {
    expect(newSegment("a", field, "m", -12.8)).toMatchObject({ azimuth_deg: 0, tilt_deg: 13 });
    expect(newSegment("a", field, "m", 48)).toMatchObject({ azimuth_deg: 180, tilt_deg: 35 });
    expect(withRacking(newSegment("a", field, "m", 5), "tracker").tracker).toEqual({ largest_angle_deg: 55, backtrack: true });
    expect(compass(-10)).toBe("N"); expect(compass(225)).toBe("SW");
  });
});
describe("drawings and heights from outside", () => {
  it("brings survey coordinates to the start of the plan and keeps them together", () => {
    const far: XY[][] = [[[600000, 8590000], [600010, 8590000], [600010, 8590004]], [[600020, 8590001], [600021, 8590001], [600021, 8590002]]];
    expect(onPlan(far, true)).toEqual([[[0, 0], [10, 0], [10, 4]], [[20, 1], [21, 1], [21, 2]]]);
    expect(onPlan([field], true)).toEqual([field]);
    expect(onPlan([[[5, 5], [9, 5], [9, 7]]], false)).toEqual([[[0, 0], [4, 0], [4, 2]]]);
  });
  it("reads heights with and without a heading and names the bad line", () => {
    expect(heights("east,north,height\n0,0,1.5\n10;20;3\n")).toEqual([[0, 0, 1.5], [10, 20, 3]]);
    expect(heights("1 2 3\n4\t5\t-6")).toEqual([[1, 2, 3], [4, 5, -6]]);
    expect(heights("x,y,z\n1,2,3\n4,5")).toContain("Line 3"); expect(heights("")).toContain("no points"); expect(heights("600000,8590000,1")).toContain("Line 1");
  });
});
describe("small helpers", () => {
  it("changes one place and leaves the rest alone", () => {
    const a = { x: { y: [1, 2], z: 3 }, w: {} }, b = put(a, "x.y.1", 9);
    expect(b).toEqual({ x: { y: [1, 9], z: 3 }, w: {} });
    expect(a.x.y[1]).toBe(2); expect(b.w).toBe(a.w);
  });
  it("drops an imported curve when its numbers change, and only then", () => {
    const module = { id: "m", name: "M", p_mpp_w: 500, length_m: 2, cells: { in_series: 66, across: 6 }, diode: { i_dark_a: 1e-10 } };
    expect(withOwnCurve(module, { ...module, name: "N", length_m: 2.1 }).diode).toBe(module.diode);
    for (const changed of [put(module, "p_mpp_w", 510), put(module, "gamma_pmpp_percent_per_k", -0.3), put(module, "cells.in_series", 72)]) expect("diode" in withOwnCurve(module, changed)).toBe(false);
  });
  it("names things", () => {
    expect(fresh([{ id: "area-1" }, { id: "area-3" }], "area")).toBe("area-2");
    expect(identifier("  Meter of the mill (2025) ")).toBe("Meter-of-the-mill-2025");
    expect(number(-0.0001, 1)).toBe("0.0"); expect(number(null)).toBe("-");
  });
});
describe("a number field", () => {
  it("takes a number over once, with a comma too, and refuses the rest in words", () => {
    const change = vi.fn();
    render(<NumberBox label="Tilt" value={15} min={0} max={90} onChange={change} />);
    const box = screen.getByLabelText("Tilt");
    fireEvent.change(box, { target: { value: "12,5" } }); expect(change).not.toHaveBeenCalled();
    fireEvent.blur(box); expect(change.mock.calls).toEqual([[12.5]]);
    fireEvent.change(box, { target: { value: "95" } }); fireEvent.blur(box); expect(screen.getByRole("alert").textContent).toBe("At most 90");
    fireEvent.change(box, { target: { value: "" } }); fireEvent.blur(box); expect(screen.getByRole("alert").textContent).toBe("A number is needed");
    expect(change).toHaveBeenCalledTimes(1);
  });
});
describe("colours of the plan", () => {
  it("have no blue hue", () => {
    const text = ["Plan.tsx", "solar.css"].map((f) => readFileSync(resolve(import.meta.dirname, "../../../src/power/solar", f), "utf8")).join(""), colours = text.match(/#[0-9a-f]{6}/gi)!;
    expect(colours.length).toBeGreaterThan(12);
    for (const c of colours) { const [r, g, b] = [1, 3, 5].map((k) => parseInt(c.slice(k, k + 2), 16)) as [number, number, number]; expect(b, c).toBeLessThanOrEqual(Math.max(r, g)); }
  });
});
describe("answers that come late", () => {
  const doc = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/solar_mine/solar.json"), "utf8")) as SolarDoc;
  const drawn = (name: string) => ({ drawing: { modules: [], strings: [], inverters: [], combiners: [], zones: [], name } as unknown as Drawing, diagnostics: [] });
  it("a layout of inputs that were undone does not replace the layout on the screen", async () => {
    vi.useFakeTimers();
    const waiting: ((v: ReturnType<typeof drawn>) => void)[] = [], ask = vi.spyOn(api.solar, "preview").mockImplementation(() => new Promise((r) => { waiting.push(r); }));
    const load = (solarDoc: SolarDoc) => { bench.state = { ...bench.state, project: "p", doc: { ...(bench.state.doc ?? {}), solar: solarDoc } as never }; solar.preview(0); vi.runAllTimers(); };
    const settle = async (k: number, name: string) => { waiting[k]!(drawn(name)); await Promise.resolve(); await Promise.resolve(); };
    const changed = put(doc, "designs.0.segments.0.tilt_deg", 30);
    load(doc); await settle(0, "15 deg");
    load(changed); load(doc);
    expect(solar.state.busy).toBe(false);
    await settle(1, "30 deg");
    expect((solar.state.drawing as unknown as { name: string }).name).toBe("15 deg");
    // The other way round the late answer is the right one, and it is taken.
    load(changed); await settle(2, "30 deg");
    expect((solar.state.drawing as unknown as { name: string }).name).toBe("30 deg"); expect(ask).toHaveBeenCalledTimes(3);
    ask.mockRestore(); vi.useRealTimers();
  });
});
describe("equipment that arrives late", () => {
  const module = { id: "new", name: "New" }, reply = { value: module, notes: [] }, doc = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/solar_mine/solar.json"), "utf8")) as SolarDoc;
  const pending = async () => {
    let answer!: (v: typeof reply) => void;
    vi.spyOn(api.solar, "equipmentFile").mockImplementation(() => new Promise((r) => { answer = r as typeof answer; }));
    const commit = vi.spyOn(bench, "commit").mockImplementation((change) => { bench.state = { ...bench.state, doc: { ...bench.state.doc!, ...change } }; });
    bench.state = { ...bench.state, project: "first", doc: { solar: doc } as never };
    render(<Equipment />);
    fireEvent.change(screen.getByLabelText("PAN file"), { target: { files: [Object.assign(new Blob(["x"]), { text: async () => "x" })] } });
    await act(async () => { await Promise.resolve(); });
    return { commit, arrive: () => act(async () => { answer(reply); await Promise.resolve(); await Promise.resolve(); }) };
  };
  afterEach(() => vi.restoreAllMocks());
  it("does not touch another project", async () => {
    const { commit, arrive } = await pending();
    act(() => bench.set({ project: "second", doc: { solar: { ...doc, designs: [] } } as never }));
    await arrive();
    expect(commit).not.toHaveBeenCalled();
  });
  it("joins what was edited in the meantime", async () => {
    const { arrive } = await pending();
    act(() => bench.set({ doc: { solar: put(doc, "designs.0.name", "Edited while waiting") } as never }));
    await arrive();
    expect(solar.doc.designs[0]!.name).toBe("Edited while waiting"); expect(solar.doc.modules.map((m) => m.id)).toEqual([...doc.modules.map((m) => m.id), "new"]);
  });
});
describe("a job of the project that was open before", () => {
  it("does not lock the project that is open now", async () => {
    for (const kind of ["run", "series"] as const) {
      let answer!: (v: { run_id: string }) => void;
      const post = vi.spyOn(api.solar, kind === "run" ? "run" : "startSeries").mockImplementation(() => new Promise((r) => { answer = r; }));
      bench.state = { ...bench.state, project: "first" }; vi.spyOn(bench, "dirty", "get").mockReturnValue(false);
      const started = kind === "run" ? solar.run("s") : solar.series("s", "tilt_deg", [5, 10], () => undefined);
      expect(post).toHaveBeenCalledTimes(1);
      bench.state = { ...bench.state, project: "second" }; answer({ run_id: "r" }); await started;
      expect(solar.state.running, kind).toBeNull();
      vi.restoreAllMocks();
    }
  });
});
describe("screens of the project that was open before", () => {
  const doc = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/solar_mine/solar.json"), "utf8")) as SolarDoc, listed = { files: [] };
  afterEach(() => vi.restoreAllMocks());
  it("keep nothing for the next one", async () => {
    vi.spyOn(api.solar, "files").mockResolvedValue(listed); vi.spyOn(api.solar, "runs").mockResolvedValue({ runs: [] });
    bench.state = { ...bench.state, project: "first", doc: { solar: doc } as never, saved: { solar: doc } as never };
    solar.set({ tab: "equipment" });
    await act(async () => { render(<Solar />); });
    fireEvent.change(screen.getByLabelText("Search modules"), { target: { value: "canadian" } });
    await act(async () => { bench.set({ project: "second" }); });
    expect((screen.getByLabelText("Search modules") as HTMLInputElement).value).toBe("");
  });
  it("get no answer of a series that was fetched for the last one", async () => {
    let event!: (e: never) => void, arrive!: (v: never) => void;
    vi.stubGlobal("EventSource", class { onmessage!: (m: { data: string }) => void; onerror = null; close() { /* nothing is open */ } constructor() { event = (e) => this.onmessage({ data: JSON.stringify(e) }); } });
    vi.spyOn(api.solar, "startSeries").mockResolvedValue({ run_id: "r" }); vi.spyOn(bench, "dirty", "get").mockReturnValue(false);
    vi.spyOn(api.solar, "series").mockImplementation(() => new Promise((r) => { arrive = r as typeof arrive; }));
    bench.state = { ...bench.state, project: "first", doc: { solar: doc } as never };
    const done = vi.fn();
    const asked = solar.series("ground", "tilt_deg", [5, 10], done);
    await vi.waitFor(() => expect(event).toBeDefined());
    event({ type: "finished" } as never); await vi.waitFor(() => expect(arrive).toBeDefined());
    bench.state = { ...bench.state, project: "second" };
    arrive({ envelope: {}, result: { rows: [] } } as never); await asked;
    expect(done).not.toHaveBeenCalled(); vi.unstubAllGlobals();
  });
});
describe("the unit of a drawing", () => {
  it("is the one that the outlines on the screen were read with, also for a second file", async () => {
    const read = vi.spyOn(api.solar, "sketch").mockImplementation(({ unit_m }) => Promise.resolve({ unit_m: unit_m ?? 1, unit_known: false, skipped: {}, shapes: [{ layer: "ROOF", closed: true, points: [[0, 0], [30, 0], [30, 12]] }] }));
    render(<CadImport design={{ id: "d", segments: [], keepouts: [], zones: [] } as never} />);
    const choose = (name: string) => fireEvent.change(screen.getByLabelText("DXF file"), { target: { files: [Object.assign(new File(["0"], name), { text: () => Promise.resolve("0") })] } });
    choose("first.dxf");
    const unit = await screen.findByLabelText<HTMLSelectElement>("Unit of the drawing"); expect(unit.value).toBe("1");
    fireEvent.change(unit, { target: { value: "0.001" } });
    expect((await screen.findByLabelText<HTMLSelectElement>("Unit of the drawing")).value).toBe("0.001");
    choose("second.dxf"); await screen.findByText(/second.dxf/);
    expect(read.mock.lastCall![0].unit_m).toBeNull(); expect(screen.getByLabelText<HTMLSelectElement>("Unit of the drawing").value).toBe("1");
    read.mockRestore();
  });
});
describe("a drawing with many outlines", () => {
  it("adds no more than a design can hold, and says so", async () => {
    const limits = (JSON.parse(readFileSync(resolve(__dirname, "../../../../../contracts/pv/solar.schema.json"), "utf-8"))).properties.designs.items.properties;
    expect(ROOM).toEqual({ segments: limits.segments.maxItems, zones: limits.zones.maxItems, keepouts: limits.keepouts.maxItems });
    const square = { closed: true, points: [[0, 0], [30, 0], [30, 12], [0, 12]] as XY[] };
    const read = vi.spyOn(api.solar, "sketch").mockResolvedValue({ unit_m: 1, unit_known: true, skipped: {}, shapes: [...Array.from({ length: 199 }, () => ({ layer: "ROOF", ...square })), { layer: "SHED", ...square }, { layer: "SHED", ...square }] });
    render(<CadImport design={{ id: "d", segments: [{ id: "one", module_id: "m" }], keepouts: [], zones: [] } as never} />);
    fireEvent.change(screen.getByLabelText("DXF file"), { target: { files: [Object.assign(new File(["0"], "many.dxf"), { text: () => Promise.resolve("0") })] } });
    const use = async (layer: string, as: string) => fireEvent.change(await screen.findByLabelText(`Use of layer ${layer}`), { target: { value: as } });
    await use("ROOF", "area");
    expect(screen.getByRole("button", { name: "Add 199 outlines" })).toHaveProperty("disabled", false);
    await use("SHED", "area");
    expect(screen.getByRole("alert").textContent).toContain("201 areas are chosen and this design has room for 199"); expect(screen.getByRole("button", { name: "Add 201 outlines" })).toHaveProperty("disabled", true);
    await use("SHED", "obstacle"); // the choice is still there, and obstacles have room of their own
    expect(screen.getByRole("button", { name: "Add 201 outlines" })).toHaveProperty("disabled", false);
    read.mockRestore();
  });
});
describe("following a job", () => {
  // Each connection plays its own part: a list of events, then the loss of the connection.
  const connections = (...parts: string[][]) => {
    const opened: number[] = [];
    vi.stubGlobal("EventSource", class {
      onmessage!: (m: { data: string }) => void; onerror!: () => void; close() { /* nothing is open */ }
      constructor() { const part = parts[Math.min(opened.length, parts.length - 1)]!; opened.push(1); setTimeout(() => { for (const type of part) this.onmessage({ data: JSON.stringify({ type }) }); if (!part.includes("finished")) this.onerror(); }, 0); }
    });
    return opened;
  };
  const missing = () => new ApiError(404, []);
  afterEach(() => vi.unstubAllGlobals());
  it("connects again after a loss until the result is stored", async () => {
    const opened = connections(["progress"], ["progress"], ["progress", "finished"]);
    const ask = vi.fn().mockRejectedValueOnce(missing()).mockRejectedValueOnce(new ApiError(0, [])).mockResolvedValue("result");
    expect(await follow("p", "r", () => undefined, ask, () => true, 1)).toBe("result");
    expect(opened.length).toBe(3); expect(ask).toHaveBeenCalledTimes(3);
  });
  it("takes a result that was stored during the loss", async () => {
    const opened = connections(["progress"]);
    expect(await follow("p", "r", () => undefined, () => Promise.resolve("result"), () => true, 1)).toBe("result"); expect(opened.length).toBe(1);
  });
  it("gives up when the service knows neither the job nor its result, or when nobody waits", async () => {
    connections([]);
    const ask = vi.fn().mockRejectedValue(missing());
    await expect(follow("p", "r", () => undefined, ask, () => true, 1)).rejects.toThrow(ApiError); expect(ask).toHaveBeenCalledTimes(4);
    expect(await follow("p", "r", () => undefined, ask, () => false, 1)).toBeNull(); expect(ask).toHaveBeenCalledTimes(4);
    connections(["finished"]);
    await expect(follow("p", "r", () => undefined, () => Promise.reject(missing()), () => true, 1)).rejects.toThrow(ApiError);
  });
});
describe("whether a result is still current", () => {
  const doc = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/solar_mine/solar.json"), "utf8")) as SolarDoc, key = inputKey(doc, "ground");
  it("depends on what the study uses and on nothing else", () => {
    expect(inputKey({ ...doc, studies: put(doc.studies, "0.name", "x"), designs: put(put(doc.designs, "0.name", "y"), "1.segments.0.tilt_deg", 3) }, "ground")).toBe(key);
    for (const changed of [put(doc, "designs.0.segments.0.tilt_deg", 16), put(doc, "conditions.0.year", 2), put(doc, "operations.0.battery", null), put(doc, "studies.0.weather_id", "x"), put(doc, "site.latitude_deg", -13), put(doc, "modules.0.v_oc_v", 50)]) expect(inputKey(changed, "ground")).not.toBe(key);
    expect(inputKey(put(doc, "studies.0.design_id", "none"), "ground")).toBeNull();
  });
});
