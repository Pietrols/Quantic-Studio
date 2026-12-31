import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api, type CircuitRun, type Envelope, type Reading } from "../../../src/power/api";
import { EMPTY_AUTOMATION } from "../../../src/power/automation/model";
import { Circuits } from "../../../src/power/circuits/Circuits";
import { EMPTY_CIRCUITS, addElement, newCircuit, type Circuit, type Model } from "../../../src/power/circuits/model";
import { markText, modelDifferences, reading, shifted, span, ticks, timeText, timeUnit, usualAxes, zoomed } from "../../../src/power/circuits/scope";
import { svgText } from "../../../src/power/circuits/Scope";
import { circ } from "../../../src/power/circuits/store";
import { EMPTY_SOLAR } from "../../../src/power/solar/model";
import { bench } from "../../../src/power/store";

beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; if (!globalThis.CSS?.escape) Object.assign(globalThis, { CSS: { escape: (s: string) => s } }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("scales", () => {
  it("marks round values with the digits that they need", () => {
    expect(ticks(-0.05, 1.32, 5)).toEqual([0, 0.5, 1]); expect(ticks(0, 4, 8)).toHaveLength(9); expect(ticks(2, 2, 4)).toEqual([2]); expect(ticks(0, Infinity, 4)).toEqual([0]);
    for (const [low, high] of [[0, 1e-9], [1.2345, 1.2346], [-3e6, 5e6], [1e-300, 2e-300]] as const) { const t = ticks(low, high, 6), step = t[1]! - t[0]!; expect(t.length).toBeGreaterThan(2); expect(t.length).toBeLessThan(14); expect(new Set(t.map((v) => markText(v, step))).size).toBe(t.length); }
    expect([markText(0.30000000000000004, 0.1), markText(-0, 1), markText(1500000, 500000), markText(1e-17, 0.5)]).toEqual(["0.3", "0", "1.5e6", "0"]);
  });
  it("writes readings with five digits and times in their unit", () => {
    expect([0, 1.29367, 123456.7, 1e-7, -2.5e8, null].map(reading)).toEqual(["0", "1.2937", "123460", "1e-7", "-2.5e8", "none"]);
    expect([0, 0.00123, 4.56e-6, 12, null].map(timeText)).toEqual(["0 s", "1.23 ms", "4.56 \u00b5s", "12 s", "none"]); expect(timeUnit([0, 1e-3])[0]).toBe("ms"); expect(timeUnit([5, 5 + 1e-15])[0]).toBe("ps");
  });
  it("fits the axis to what is on the screen, and finds something for a flat or empty signal", () => {
    const s = { label: "a", t: [0, 1, 2, 3], y: [100, 1, 2, -50] };
    const [low, high] = span([s], [0.5, 2.5]); expect(low).toBeLessThan(1); expect(low).toBeGreaterThan(0.8); expect(high).toBeLessThan(2.2);
    expect(span([{ label: "a", t: [0, 1], y: [5, 5] }], [0, 1])).toEqual([4.5, 5.5]); expect(span([{ label: "a", t: [0, 1], y: [0, 0] }], [0, 1])).toEqual([-1, 1]); expect(span([], [0, 1])).toEqual([-1, 1]);
    expect(span([{ label: "a", t: [0, 9], y: [1, 3] }], [4, 5])[1]).toBeGreaterThan(3); // the rows on either side, when none is inside
  });
  it("keeps zoom and shift inside the run", () => {
    expect(zoomed([0, 10], [0, 10], 0.5, 2)).toEqual([1, 6]); expect(zoomed([1, 6], [0, 10], 4)).toEqual([0, 10]); expect(shifted([2, 4], [0, 10], 100)).toEqual([8, 10]); expect(shifted([2, 4], [0, 10], -100)).toEqual([0, 2]);
    let r: [number, number] = [0, 10]; for (let k = 0; k < 200; k += 1) r = zoomed(r, [0, 10], 0.5); expect(r[1]).toBeGreaterThan(r[0]);
  });
  it("puts signals of one unit together", () => {
    const s = (label: string, unit: string) => ({ label, unit });
    expect(usualAxes([s("a", "V"), s("b", "A"), s("c", "V")])).toEqual({ a: 1, b: 2, c: 1 }); const many = usualAxes(Array.from({ length: 30 }, (_, k) => s(`s${k}`, "1"))); expect(many.s5).toBe(2); expect(many.s25).toBe(0);
  });
  it("names what differs between two models", () => {
    const m: Model = addElement(newCircuit(EMPTY_CIRCUITS, "x"), "main", "gain", 0, 0).circuit.model, s = m.systems[0]!;
    const other: Model = { ...m, name: "y", parameters: [{ name: "K", value: 2, unit: "ohm" }], solver: { ...m.solver, stop_s: 5 }, systems: [{ ...s, elements: [{ ...s.elements[0]!, parameters: { gain: "K" } }] }] };
    expect(modelDifferences(m, m)).toEqual([]); expect(modelDifferences(m, other)).toEqual([{ where: "run: stop_s", first: "10", second: "5" }, { where: "parameter K", first: "not there", second: "2 ohm" }, { where: "gain: gain", first: "not there", second: "K" }]);
  });
});

const envelope = (run_id: string, more: Partial<Envelope> = {}): Envelope => ({ run_id, study_case_id: "circuit.loop", command_id: "transient", input_hash: "h", engine: "qe_circuit", engine_version: "0.1.0", lifecycle: "completed", convergence: "converged", limit_assessment: "not_evaluated", diagnostics: [], valid_result: true, ...more });
const stored = (run_id: string, more: Partial<Envelope> = {}): CircuitRun => ({ envelope: envelope(run_id, more), result: null, freshness: "current", waveforms: { signals: [{ label: "y", source: "main/scope.in", unit: "V" }], rows: 3, status: "complete", start_s: 0, stop_s: 2 } });
const read = (label: string, more: Partial<Reading> = {}): Reading => ({ label, rows: 3, summary: { minimum: 0, maximum: 2, mean: 1, final: 1, effective: 1.5 }, step: { final: 1, overshoot_percent: 25, peak: 2, peak_time_s: 0.5, rise_time_s: 0.001, settling_time_s: null }, at: [], ...more });

describe("the runs", () => {
  const start = (runs: { envelope: Envelope; freshness: string }[]) => {
    const c: Circuit = newCircuit(EMPTY_CIRCUITS, "Loop"), doc = { ...EMPTY_CIRCUITS, circuits: [c] };
    vi.spyOn(api.circuits, "elements").mockResolvedValue({ elements: [] }); vi.spyOn(api.circuits, "check").mockResolvedValue({ circuits: [], diagnostics: [] });
    vi.spyOn(api.circuits, "runs").mockResolvedValue({ runs }); vi.spyOn(api.circuits, "result").mockImplementation(async (_p, _c, r) => ({ ...stored(r), envelope: runs.find((x) => x.envelope.run_id === r)!.envelope }));
    vi.spyOn(api.circuits, "view").mockImplementation(async (_p, _c, _r, signals) => ({ signals: signals.map((label) => ({ label, t: [0, 1, 2], y: [0, 2, 1] })) })); vi.spyOn(api.circuits, "model").mockResolvedValue({ model: c.model });
    vi.spyOn(api.circuits, "readings").mockImplementation(async (_p, _c, _r, signals, ask) => ({ signals: signals.map((s) => read(s, { at: ask.at.map((t) => ({ t, before: t, after: t === 1 ? 5 : t })) })) }));
    const all = { network: { terminals: [], scenarios: [] }, diagrams: { diagrams: [] }, studies: { cases: [], commands: [] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION, circuits: doc } as never;
    act(() => { bench.set({ project: `p${Math.random()}`, doc: all, saved: all, past: [], future: [], view: "circuits", messages: [] }); });
    render(<Circuits />);
    act(() => circ.set({ page: "results" }));
  };
  it("opens the newest finished run and says when its inputs have changed", async () => {
    start([{ envelope: envelope("run-3", { lifecycle: "cancelled", valid_result: false }), freshness: "current" }, { envelope: envelope("run-2"), freshness: "current" }, { envelope: envelope("run-1"), freshness: "stale" }]);
    const section = await screen.findByRole("region", { name: "Run of Loop" }); expect((screen.getByLabelText("Run") as HTMLSelectElement).value).toBe("run-2"); expect(section.textContent).not.toContain("Inputs changed");
    expect(screen.getByLabelText("Run").textContent).toContain("cancelled"); expect([...screen.getByLabelText("Beside it").querySelectorAll("option")].map((o) => o.value)).toEqual(["", "run-1"]);
    act(() => circ.editModel({ solver: { method: "rk45", stop_s: 3 } })); expect(section.textContent).toContain("Inputs changed since this run"); expect(document.querySelector("svg[role=application]")!.textContent).toContain("older inputs");
    fireEvent.click(screen.getByRole("button", { name: "Picture (SVG)" })); expect(screen.getByRole("alert").textContent).toContain("older inputs");
    act(() => bench.undo()); expect(section.textContent).not.toContain("Inputs changed");
  });
  it("reads cursors with the keyboard, on both sides of a jump, and asks the raw values again only for what matters", async () => {
    start([{ envelope: envelope("run-2"), freshness: "current" }]);
    const plot = await screen.findByRole("application"); await waitFor(() => expect(document.querySelector(".readings")!.textContent).toContain("not settled")); expect(document.querySelector(".readings")!.textContent).toContain("1 ms");
    const asked = vi.mocked(api.circuits.readings).mock.calls.length;
    fireEvent.keyDown(plot, { key: "+" }); fireEvent.keyDown(plot, { key: "PageDown" }); await new Promise((r) => setTimeout(r, 250)); expect(vi.mocked(api.circuits.readings).mock.calls.length).toBe(asked); // zooming changes no reading
    const box = screen.getByLabelText("Time of cursor A in seconds"); fireEvent.change(box, { target: { value: "1" } }); fireEvent.keyDown(box, { key: "Enter" }); await waitFor(() => expect(document.querySelector(".readings")!.textContent).toContain("1 to 5"));
    fireEvent.change(box, { target: { value: "9" } }); fireEvent.blur(box); expect(box.getAttribute("aria-invalid")).toBe("true");
    fireEvent.change(screen.getByLabelText("Value that y goes to"), { target: { value: "2" } }); fireEvent.blur(screen.getByLabelText("Value that y goes to")); await waitFor(() => expect(vi.mocked(api.circuits.readings).mock.calls.at(-1)![4].final).toBe(2));
    fireEvent.change(screen.getByLabelText("Axis of y"), { target: { value: "0" } }); expect(document.querySelector("[data-curve]")).toBeNull();
  });
  it("marks a run that broke off, in the picture as well, and exports colours instead of names", async () => {
    start([{ envelope: envelope("run-2", { valid_result: false, convergence: "not_converged", diagnostics: [{ code: "STEP_TOO_SMALL", message: "No step meets the tolerance", severity: "error", element_ref: null }] }), freshness: "current" }]);
    const plot = (await screen.findByRole("application")) as unknown as SVGSVGElement; expect(plot.textContent).toContain("run stopped before the end"); expect(screen.getByRole("region", { name: "Run of Loop" }).textContent).toContain("No step meets the tolerance"); expect(svgText(plot)).not.toContain("var(--");
  });
});
