import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type BodeCurve, type CircuitRun, type Envelope, type Meter } from "../../../src/power/api";
import { EMPTY_AUTOMATION } from "../../../src/power/automation/model";
import { Circuits } from "../../../src/power/circuits/Circuits";
import { decades, readAt, roundSpan } from "../../../src/power/circuits/bode";
import { EMPTY_CIRCUITS, addElement, newCircuit, systemOf, valueLine, type Kind, type Port } from "../../../src/power/circuits/model";
import { circ } from "../../../src/power/circuits/store";
import { EMPTY_SOLAR } from "../../../src/power/solar/model";
import { bench } from "../../../src/power/store";

beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; if (!globalThis.CSS?.escape) Object.assign(globalThis, { CSS: { escape: (s: string) => s } }); SVGElement.prototype.setPointerCapture ??= () => undefined; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the Bode picture", () => {
  it("marks decades, with 2 and 5 between them where there is room", () => {
    expect(decades(10, 1000, 200).map((d) => d.value)).toEqual([10, 100, 1000]); expect(decades(10, 1000, 400).map((d) => d.value)).toEqual([10, 20, 50, 100, 200, 500, 1000]);
    expect(decades(15, 150, 400).map((d) => d.value)).toEqual([20, 50, 100]); expect(decades(1, 1e12, 120).length).toBeLessThan(5);
  });
  it("chooses round spans, also for a flat curve", () => {
    expect(roundSpan([0, -57], [1, 2, 5, 10, 20, 40])).toEqual({ low: -60, high: 0, step: 10 }); expect(roundSpan([-3, -90], [5, 15, 45, 90])).toMatchObject({ low: -90, step: 15 });
    const flat = roundSpan([0, 0], [1, 2]); expect(flat.high).toBeGreaterThan(flat.low);
  });
  it("reads between two points over the logarithm of the frequency", () => {
    const c: BodeCurve = { frequency_hz: [10, 1000], decibel: [0, -40], phase_deg: [0, -90] };
    expect(readAt(c, 100)!.decibel).toBeCloseTo(-20, 12); expect(readAt(c, 100)!.phase).toBeCloseTo(-45, 12); expect(readAt(c, 10)).toEqual({ decibel: 0, phase: 0 }); expect(readAt(c, 1000)!.decibel).toBeCloseTo(-40, 12);
    expect(readAt(c, 9)).toBeNull(); expect(readAt(c, NaN)).toBeNull(); expect(readAt({ frequency_hz: [], decibel: [], phase_deg: [] }, 10)).toBeNull();
  });
});

const two: Port[] = [{ id: "p", kind: "electrical" }, { id: "n", kind: "electrical" }];
const kind = (type: string, title: string, ports: Port[], more: Partial<Kind> = {}): Kind => ({ type, title, group: "Instruments", signal: false, ports, shaped: false, fields: [{ name: "resistance", unit: "ohm", kind: "real", required: false, help: "", default: null, default_text: "no limit" }], equation: "", fidelity: "", ...more });
const KINDS = [kind("voltmeter", "Voltmeter", two, { typical: { resistance: 1e7, capacitance: 1e-10 } }), kind("resistor", "Resistor", two, { group: "Circuit parts" }), kind("bode_plotter", "Bode plotter", ["in", "out", "com"].map((id) => ({ id, kind: "electrical" as const })))];
const envelope = (run_id: string, command_id: string, more: Partial<Envelope> = {}): Envelope => ({ run_id, study_case_id: "circuit.x", command_id, input_hash: "a", engine: "qe_circuit", engine_version: "1", lifecycle: "completed", convergence: "converged", limit_assessment: "not_evaluated", diagnostics: [], trace_ref: null, valid_result: true, ...more }) as Envelope;
const volts = (text: string): Meter => ({ element: "main/VM1", type: "voltmeter", title: "Voltmeter", state: "rest", window_s: null, face: [text], note: "", rows: [{ name: "Voltage", of: "", value: 4, unit: "V", text }] });
const bode: Meter = { element: "main/BP1", type: "bode_plotter", title: "Bode plotter", state: "frequency", window_s: null, face: ["100 Hz at -3 dB"], note: "", rows: [{ name: "Greatest size", of: "", value: 0, unit: "dB", text: "0 dB" }], curve: { frequency_hz: [10, 100, 1000], decibel: [0, -3.01, -20], phase_deg: [-6, -45, -84] }, corners: [{ side: "upper", frequency_hz: 100, phase_deg: -45 }] };

describe("instruments on the screen", () => {
  const RESULTS: Record<string, [string, Meter[]]> = { "run-1": ["ac", [bode]], "run-2": ["operating_point", [volts("4 V")]] };
  const start = async (listed = ["run-2", "run-1"]) => {
    let c = newCircuit(EMPTY_CIRCUITS, "x"); c = addElement(c, "main", "voltmeter", 0, 0, { id: "VM1", parameters: { resistance: 1e7 } }).circuit; c = addElement(c, "main", "bode_plotter", 200, 0, { id: "BP1" }).circuit;
    const all = { network: { terminals: [], scenarios: [] }, diagrams: { diagrams: [] }, studies: { cases: [], commands: [] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION, circuits: { ...EMPTY_CIRCUITS, circuits: [c] } } as never, project = `p${Math.random()}`;
    vi.spyOn(api.circuits, "elements").mockResolvedValue({ elements: KINDS }); vi.spyOn(api.circuits, "check").mockResolvedValue({ circuits: [], diagnostics: [] });
    vi.spyOn(api.circuits, "runs").mockResolvedValue({ runs: listed.map((r) => ({ envelope: envelope(r, RESULTS[r]![0]), freshness: "current" })) });
    vi.spyOn(api.circuits, "result").mockImplementation(async (_p, _c, r) => ({ envelope: envelope(r, RESULTS[r]![0]), result: { values: { instruments: RESULTS[r]![1] } }, waveforms: null, freshness: "current" }) as unknown as CircuitRun);
    act(() => { circ.enter(project); circ.set({ kinds: KINDS }); bench.set({ project, doc: all, saved: all, past: [], future: [], view: "circuits", messages: [] }); }); render(<Circuits />);
    if (listed.length) await waitFor(() => expect(circ.state.meters?.run.envelope.run_id).toBe(listed[0]));
  };
  const part = (name: RegExp) => screen.getByRole("button", { name });
  beforeEach(() => { circ.set({ page: "sheet" }); });
  it("shows the newest reading of each instrument beside it, from different studies", async () => {
    await start();
    expect(part(/^Voltmeter VM1, reads 4 V$/).textContent).toContain("4 V"); expect(part(/^Bode plotter BP1, reads 100 Hz at -3 dB$/)).toBeTruthy();
  });
  it("marks readings as old when the circuit changes, in words, and takes the mark away with undo", async () => {
    await start(); act(() => { circ.add("resistor", { x: 400, y: 0 }); });
    expect(part(/^Voltmeter VM1, read before the circuit changed: 4 V$/).textContent).toContain("before the change"); act(() => bench.undo()); expect(part(/^Voltmeter VM1, reads 4 V$/).textContent).not.toContain("before");
    act(() => { circ.move(new Set(["VM1"]), 50, 0); }); expect(part(/^Voltmeter VM1, reads 4 V$/)).toBeTruthy();          // the place on the sheet decides nothing
  });
  it("places a real meter, and says what a real one has", () => {
    void start([]); act(() => { circ.add("voltmeter", { x: 400, y: 0 }); }); const e = systemOf(bench.state.doc!.circuits.circuits[0]!).elements.find((x) => x.id === "VM2")!;
    expect(e.parameters).toEqual({ resistance: 1e7, capacitance: 1e-10 }); expect(valueLine(e, KINDS[0]!.fields)).toBe(""); expect(valueLine({ id: "G", type: "signal_generator", parameters: { shape: "sine", amplitude: 5, frequency: 1000, resistance: 50 } }, [{ name: "amplitude", unit: "volt", kind: "real", required: false, help: "" }])).toContain("sine 5 V");
    fireEvent.keyDown(part(/^Voltmeter VM2/), { key: "Enter" }); expect(screen.getByRole("dialog").textContent).toContain("A real instrument: 10 M\u03a9");
  });
  it("has a page with a card for each instrument and a cursor on the curve", async () => {
    await start(); fireEvent.click(screen.getByRole("tab", { name: "Instruments" })); expect(screen.getByRole("region", { name: "Voltmeter VM1" }).textContent).toContain("Read at rest");
    fireEvent.change(screen.getByLabelText("Readings of"), { target: { value: "run-1" } }); const card = await screen.findByRole("region", { name: "Bode plotter BP1" }), plot = within(card).getByRole("application");
    expect(plot.getAttribute("aria-label")).toContain("No cursor"); fireEvent.keyDown(plot, { key: "c" }); expect(plot.getAttribute("aria-label")).toContain("At 100 Hz: -3.01 dB, -45.0 degrees"); fireEvent.keyDown(plot, { key: "Escape" }); expect(plot.getAttribute("aria-label")).toContain("No cursor");
    const box = within(card).getByLabelText("Frequency of the cursor of BP1"); fireEvent.change(box, { target: { value: "2k" } }); expect(box.getAttribute("aria-invalid")).toBe("true"); fireEvent.change(box, { target: { value: "1k" } }); fireEvent.blur(box); expect(plot.getAttribute("aria-label")).toContain("At 1 kHz: -20.00 dB");
    // The sheet keeps the newest reading, whatever run the page shows.
    fireEvent.click(screen.getByRole("tab", { name: "Drawing" })); expect(part(/^Voltmeter VM1, reads 4 V$/)).toBeTruthy();
  });
  it("asks for the study of the button, and stays where the user is", async () => {
    await start(["run-1"]); const run = vi.spyOn(api.circuits, "run").mockRejectedValue(Object.assign(new (await import("../../../src/power/api")).ApiError(409, [{ code: "STALE_REVISION", message: "changed", severity: "error", element_ref: null }])));
    fireEvent.click(screen.getByRole("tab", { name: "Instruments" })); fireEvent.click(screen.getByRole("button", { name: "Measure over a run" })); await waitFor(() => expect(run.mock.calls[0]![3]).toBe("transient")); await waitFor(() => expect(bench.state.messages.length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: "Measure over the frequency" })); await waitFor(() => expect(run.mock.calls[1]![3]).toBe("ac")); expect(circ.state.page).toBe("instruments");
  });
});
