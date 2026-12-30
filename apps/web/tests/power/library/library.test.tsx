import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { autoLayout } from "../../../src/power/diagram/layout";
import { LibraryDialog } from "../../../src/power/library/LibraryDialog";
import { rowsOf, whereUsed, type Network } from "../../../src/power/model";
import { bench } from "../../../src/power/store";

const root = resolve(import.meta.dirname, "../../../../..");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const plant = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json"), mine = read("libraries/power/mine-cables.json");
/** The answer of the API in its own form; the conversion of the frequency is tested where it is done, in Python. */
const answer = [{ ...mine, types: mine.types.map((t: any) => ({ group: t.group, source: t.source, note: t.note, type: { id: t.id, name: t.name, description: "from the source", ...t.data } })) }];
const asked: string[] = [];

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
beforeEach(() => {
  asked.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => { asked.push(url); return new Response(JSON.stringify(answer), { headers: { "content-type": "application/json" } }); }));
  const doc = { network: plant, studies, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(plant)] } };
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("copies a shipped type into the project, with its source, and only once per click", async () => {
  render(<LibraryDialog group="cable" />);
  const copy = screen.getByRole("button", { name: "Copy into the project" }) as HTMLButtonElement;
  expect(copy.disabled).toBe(true);
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe(`${mine.types.length} types`));
  expect(asked).toEqual(["/api/v1/libraries?frequency_hz=50"]);
  fireEvent.change(screen.getByLabelText("Search"), { target: { value: "shd-gc 15 4/0" } });
  expect(screen.getByRole("status").textContent).toBe("1 types");
  fireEvent.click(screen.getByLabelText(/SHD-GC 15 kV, 4\/0 AWG/));
  expect(screen.getByText(/US Bureau of Mines, 1990/)).toBeTruthy();
  fireEvent.click(copy);
  const own = rowsOf(plant, "types.cable").length, types = () => rowsOf(bench.state.doc!.network, "types.cable").slice(own);
  expect(types().map((t) => t.id)).toEqual(["shd-gc-15-kv-4-0"]);
  expect(types()[0]).toMatchObject({ operating_temperature_celsius: 90, max_current_ka: 0.325, description: "from the source" });
  fireEvent.click(copy);
  expect(types().map((t) => t.id)).toEqual(["shd-gc-15-kv-4-0", "shd-gc-15-kv-4-0-1"]);
  expect(within(screen.getByRole("table", { name: "Cables" })).getByText("yes, used by 0")).toBeTruthy();
  bench.undo(); bench.undo();
  expect(types()).toEqual([]);
});
it("shows exactly the three lines that a changed type affects", () => {
  const type = { ...answer[0]!.types[0].type }, lines = rowsOf(plant, "lines").slice(0, 2);
  const third = { ...lines[0]!, id: "extra", name: "Extra" };
  const typed = [...lines, third].map((l) => ({ id: l.id, name: l.name, from: l.from, to: l.to, model: "type", type_kind: "cable", type_id: type.id, length_km: 1 }));
  const network = { ...plant, types: { ...plant.types, cable: [type, { ...type, id: "other" }] }, lines: typed } as unknown as Network;
  expect(whereUsed(network, "types.cable", type.id).map((u) => u.row.id)).toEqual(typed.map((l) => l.id));
  expect(whereUsed(network, "types.cable", "other")).toEqual([]);
});
it("says why when the library cannot be read", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [{ code: "X", message: "standard-types.json: wrong", severity: "error", element_ref: null }] }), { status: 500, headers: { "content-type": "application/json" } })));
  render(<LibraryDialog group={undefined} />);
  expect((await screen.findByRole("alert")).textContent).toContain("standard-types.json: wrong");
});
