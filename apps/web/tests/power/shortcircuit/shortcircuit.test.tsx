import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { autoLayout } from "../../../src/power/diagram/layout";
import { ElementDialog } from "../../../src/power/dialogs/ElementDialog";
import { ALL_CLASSES, fieldsOf, neutralsOf, pageOf, putRow, rowsOf, type Network } from "../../../src/power/model";
import { FaultResults } from "../../../src/power/shortcircuit/FaultResults";
import { ShortCircuitDialog } from "../../../src/power/shortcircuit/ShortCircuitDialog";
import { bench } from "../../../src/power/store";

const root = resolve(import.meta.dirname, "../../../../..");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json");

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [] }), { headers: { "content-type": "application/json" } })));
  const doc = { network, studies, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(network)] } };
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const tab = (name: RegExp) => fireEvent.click(screen.getByRole("tab", { name }));
const json = () => { tab(/JSON/); return JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value); };

it("puts every new field of the contract on the Short Circuit page", () => {
  for (const { def } of ALL_CLASSES) for (const f of fieldsOf(def)) if (/0_|x2|locked|fault|s_sc|pole/.test(f.key)) expect(pageOf(f.key), `${def}.${f.key}`).toBe("shortcircuit");
  expect(neutralsOf("transformer_3w")).toEqual(["neutral_hv", "neutral_lv", "neutral_tv"]);
});
it("stores a star point through an impedance and drops the numbers when it becomes solid", () => {
  render(<ElementDialog kind="transformers_2w" initial={rowsOf(network, "transformers_2w").find((t) => t.id === "T3")!} isNew={false} />);
  tab(/Short Circuit/);
  const choice = screen.getByLabelText("Star point LV earthing") as HTMLSelectElement;
  expect(choice.value).toBe("solid");
  fireEvent.change(choice, { target: { value: "impedance" } });
  fireEvent.change(screen.getByLabelText(/^Star point LV resistance/), { target: { value: "12.5" } });
  expect(json().neutral_lv).toEqual({ earthing: "impedance", r_ohm: 12.5, x_ohm: 0 });
  tab(/Short Circuit/);
  fireEvent.change(screen.getByLabelText("Star point LV earthing"), { target: { value: "isolated" } });
  expect(json().neutral_lv).toEqual({ earthing: "isolated" });
});
it("offers every field of the command contract and keeps the chosen places", () => {
  bench.set({ selection: ["mill"] });
  render(<ShortCircuitDialog />);
  fireEvent.change(screen.getByLabelText("Fault type"), { target: { value: "phase_to_phase" } });
  fireEvent.change(screen.getByLabelText("Fault resistance (ohm)"), { target: { value: "0.4" } });
  fireEvent.click(screen.getByLabelText(/Chosen terminals/));
  fireEvent.change(screen.getByLabelText("Voltage before the fault (pu)"), { target: { value: "0" } });
  expect((screen.getByRole("button", { name: "OK" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Voltage before the fault (pu)"), { target: { value: "1.1" } });
  fireEvent.click(screen.getByRole("button", { name: "OK" }));
  const stored = bench.command("short_circuit")!;
  expect(stored).toMatchObject({ id: "earth-fault", fault_type: "phase_to_phase", fault_r_ohm: 0.4, voltage_pu: 1.1, terminal_ids: ["mill"] });
  const classical = Object.keys(stored);
  cleanup();
  render(<ShortCircuitDialog />);
  fireEvent.change(screen.getByLabelText("Method"), { target: { value: "iec60909" } });
  fireEvent.change(screen.getByLabelText("Minimum time delay"), { target: { value: "0.05" } });
  fireEvent.click(screen.getByRole("button", { name: "OK" }));
  const iec = bench.command("short_circuit")!;
  expect(iec).toMatchObject({ method: "iec60909", t_min_s: 0.05, lv_tolerance_percent: 10, lv_correction_c_max: 1.05, duration_s: 1 });
  expect("voltage_pu" in iec).toBe(false);
  expect([...new Set([...classical, ...Object.keys(iec)])].sort()).toEqual(Object.keys(read("contracts/studies/short-circuit-command.schema.json").properties).sort());
});
it("writes edited networks in the version that knows the new fields", () => {
  expect(putRow({ ...network, schema_version: "1.0.0" }, "loads", rowsOf(network, "loads")[0]!).schema_version).toBe("1.1.0");
});
it("shows a missing current as a dash with its reason, never as zero", () => {
  const iec = { c: 1.1, rx_ratio: 0.07, kappa: 1.81, ip_ka: 25.6, near_generator: true, ib_ka: 7.7, ik_steady_ka: null, m: 0.05, n: 1, ith_ka: 10.2, unavailable: [{ field: "ik_steady_ka", reason: "Lambda curves are missing" }] };
  const zero = { magnitude: 0, degree: 0 }, currents = { i_a: zero, i_b: zero, i_c: zero, earth: zero }, z1 = { r_ohm: 0.05, x_ohm: 0.7 };
  const fault = { terminal_id: "main-A", status: "solved", nominal_kv: 11, ik_ka: 10, sk_mva: 190, z1, z2: null, z0: null, currents, sequence_currents: { i1: zero, i2: zero, i0: zero }, contributions: [], remaining_voltages: [], working: { equation: "", values: [] }, iec };
  const result = { method: "iec60909", fault_type: "three_phase", case: "max", scenario_id: null, voltage_pu: null, iec_settings: { lv_tolerance_percent: 10, t_min_s: 0.1, duration_s: 1 }, factors: [], faults: [fault], assumptions: [], diagnostics: [] };
  render(<FaultResults result={result as any} />);
  const row = screen.getByRole("table", { name: /Currents for equipment selection/ }).querySelector("tbody tr")!;
  expect(row.textContent).toContain("7.700-10.200");
  expect(screen.getByText(/main-A: Lambda curves are missing/)).toBeTruthy();
});
it("lets the corrections follow the tolerance instead of 1.05", () => {
  render(<ShortCircuitDialog />);
  fireEvent.change(screen.getByLabelText("Method"), { target: { value: "iec60909" } });
  fireEvent.change(screen.getByLabelText("c in the corrections up to 1 kV"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "OK" }));
  expect("lv_correction_c_max" in bench.command("short_circuit")!).toBe(false);
});
it("says in words when a switch is too small", () => {
  const check = { element_id: "CB1", terminal_id: "main-A", check: "making", duty_ka: 60, rating_ka: 50, used_percent: 120, sufficient: false, note: "peak current ip" };
  const result = { method: "iec60909", fault_type: "three_phase", case: "max", scenario_id: null, voltage_pu: null, iec_settings: { lv_tolerance_percent: 10, t_min_s: 0.1, duration_s: 1 }, factors: [], faults: [], equipment_checks: [check], assumptions: [], diagnostics: [] };
  render(<FaultResults result={result as any} />);
  expect(screen.getByRole("table", { name: /Switch ratings/ }).querySelector("tbody tr")!.textContent).toContain("120.0TOO SMALL");
});
