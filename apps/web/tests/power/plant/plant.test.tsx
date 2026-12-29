import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { autoLayout } from "../../../src/power/diagram/layout";
import type { Network } from "../../../src/power/model";
import { Chart } from "../../../src/power/plant/Chart";
import { applies, conflicts, parseSpectrum, PLANT, problem, SCHEMAS, spectrumText } from "../../../src/power/plant/commands";
import { PlantDialog } from "../../../src/power/plant/PlantDialog";
import { StudyResults } from "../../../src/power/plant/StudyResults";
import { bench, type PlantStudy } from "../../../src/power/store";

const root = resolve(import.meta.dirname, "../../../../..");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json");
const EXAMPLES: Record<PlantStudy, string> = { motor_starting: "motor-starting", harmonic: "harmonics", protection: "protection", arc_flash: "arc-flash" };

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
const start = (extra: any[] = []) => {
  const all = { ...studies, commands: [...studies.commands, ...extra], cases: studies.cases.map((c: any) => (c.id === "normal" ? { ...c, command_ids: [...c.command_ids, ...extra.map((e) => e.id)] } : c)) };
  const doc = { network, studies: all, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(network)] } };
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null });
};
beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [] }), { headers: { "content-type": "application/json" } }))); start(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it.each(PLANT)("%s keeps a stored command exactly as it was", (study) => {
  const command = read(`examples/power_v1/${EXAMPLES[study]}.json`);
  start([command]);
  render(<PlantDialog study={study} />);
  const ok = screen.getByRole("button", { name: "OK" }) as HTMLButtonElement;
  expect(ok.disabled).toBe(false);
  fireEvent.click(ok);
  expect(bench.command(study)).toEqual(command);
});
it.each(PLANT)("%s starts without invented data and cannot run until it is complete", (study) => {
  render(<PlantDialog study={study} />);
  expect((screen.getByRole("button", { name: "Execute" }) as HTMLButtonElement).disabled).toBe(true);
});
it("asks only for what the chosen starter needs", () => {
  render(<PlantDialog study="motor_starting" />);
  expect(screen.queryByLabelText(/^Changeover speed/)).toBeNull();
  fireEvent.change(screen.getByLabelText(/^Starter/), { target: { value: "autotransformer" } });
  expect(screen.getByLabelText(/^Autotransformer tap/)).toBeTruthy();
  expect(screen.getByLabelText(/^Changeover speed/)).toBeTruthy();
  expect(screen.queryByLabelText(/^Starting reactor/)).toBeNull();
  // The same rule as the contract: a field that does not apply is refused there.
  for (const starter of SCHEMAS.motor_starting.properties.starter.enum) expect(applies("reactor_ohm", { starter } as any)).toBe(starter === "series_reactor");
});
it("offers only the sides that an element has, and builds a complete device", () => {
  render(<PlantDialog study="protection" />);
  fireEvent.click(within(screen.getByRole("group", { name: "Overcurrent devices" })).getByRole("button", { name: "Add" }));
  const set = (name: string, value: string) => fireEvent.change(screen.getByLabelText(`${name}, Overcurrent devices 1`), { target: { value } });
  set("Measures the current of", "T1");
  expect([...(screen.getByLabelText("Side, Overcurrent devices 1") as HTMLSelectElement).options].map((o) => o.value)).toEqual(["", "hv", "lv"]);
  set("Side", "lv"); set("Curve", "iec_very_inverse"); set("Setting (A)", "1200"); set("Time setting", "0.2"); set("Breaker (s)", "0.06");
  fireEvent.change(screen.getByLabelText(/^Needed margin/), { target: { value: "0.3" } });
  fireEvent.click(screen.getByRole("button", { name: "OK" }));
  expect(bench.command("protection")).toMatchObject({ devices: [{ id: "device-1", element_id: "T1", side: "lv", pickup_a: 1200, instantaneous_a: null }], margin_s: 0.3 });
});
it("reads a spectrum as text and names what is wrong", () => {
  expect(parseSpectrum("5, 20, 180; 7, 14")).toEqual([{ order: 5, percent: 20, angle_degree: 180 }, { order: 7, percent: 14, angle_degree: 0 }]);
  expect(spectrumText(parseSpectrum("5, 20, 180")!)).toBe("5, 20, 180");
  for (const bad of ["", "5", "5.5, 2", "a, 2", "5,, 2"]) expect(parseSpectrum(bad), bad).toBeNull();
  expect(problem("spectrum", {}, parseSpectrum("9, 5"))).toContain("zero sequence");
});
it("explains rules between fields", () => {
  expect(conflicts({ study: "arc_flash", devices: [], locations: [{ terminal_id: "mill", device_id: null, clearing_s: null }] } as any)).toEqual(["mill: choose either a device or a fixed time"]);
});
it("draws every series with its own dash and name, and gives the numbers as a table", () => {
  const { container } = render(<Chart data={{ title: "Curves", x: { label: "Current", unit: "A", log: true }, y: { label: "Time", unit: "s", log: true }, series: [{ name: "one", x: [100, 1000], y: [5, 0.5] }, { name: "two", x: [100, 1000], y: [9, 0.9] }] }} />);
  const lines = [...container.querySelectorAll("polyline")];
  expect(new Set(lines.map((l) => l.getAttribute("stroke-dasharray"))).size).toBe(2);
  expect(new Set(lines.map((l) => l.getAttribute("stroke"))).size).toBe(2);
  for (const l of lines) expect(l.getAttribute("points")).not.toContain("NaN");
  expect(screen.getByRole("img", { name: /Curves. Time \(s\) over Current \(A\) for one, two/ })).toBeTruthy();
  expect(screen.getByRole("table", { name: "two" })).toBeTruthy();
});
it("shows a value that does not exist as a dash", () => {
  const result = { study: "arc_flash", scenario_id: null, summary: [], limits_checked: true, violations: [{ element_id: "mill", kind: "arc not cleared by R", value: null, limit: 40, unit: "J/cm2" }], charts: [], working: [], assumptions: [], messages: ["Replaced in 2018"],
    tables: [{ title: "Incident energy", note: "", columns: [{ label: "Terminal", unit: "", digits: 0 }, { label: "Energy", unit: "J/cm2", digits: 1 }], rows: [{ element_id: "mill", cells: ["mill", null] }] }] };
  render(<StudyResults result={result as any} />);
  expect(screen.getByRole("table", { name: "Incident energy" }).textContent).toContain("mill-");
  expect(screen.getByRole("table", { name: "Limits exceeded" }).textContent).toContain("-40.000 J/cm2");
  expect(screen.getByText("Replaced in 2018.")).toBeTruthy();
});
