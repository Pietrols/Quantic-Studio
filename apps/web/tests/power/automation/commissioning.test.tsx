import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api } from "../../../src/power/api";
import { Automation } from "../../../src/power/automation/Automation";
import type { Force } from "../../../src/power/automation/debugger";
import { places, removeTag, runAs, type AutomationDoc, type Study } from "../../../src/power/automation/model";
import { asStudy, heldRows, holdable, recorded, signalList, taskStates, type Record as Held } from "../../../src/power/automation/signals";
import { plc } from "../../../src/power/automation/store";
import { bench } from "../../../src/power/store";

const load = (name: string): AutomationDoc => JSON.parse(readFileSync(resolve(import.meta.dirname, `../../../../../examples/automation/${name}/automation.json`), "utf-8"));
const force = (id: string, value: unknown, port?: string): Force => ({ target_id: id, name: id, value, ...(port ? { port } : {}) });
beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
afterEach(() => { cleanup(); plc.set({ dialog: null }); vi.restoreAllMocks(); });
const start = (automation: AutomationDoc, tab: "controllers" | "studies") => {
  vi.spyOn(api, "validate").mockResolvedValue({ diagnostics: [] } as never); vi.spyOn(api.automation, "profiles").mockResolvedValue({ profiles: [] }); vi.spyOn(api.automation, "check").mockResolvedValue({ diagnostics: [] }); vi.spyOn(api.automation, "runs").mockResolvedValue({ runs: [] });
  const all = { network: { grids: [], scenarios: [], terminals: [] }, diagrams: { schema_version: "1.0.0", diagrams: [] }, studies: { schema_version: "1.0.0", cases: [], commands: [] }, solar: {}, automation } as never;
  plc.set({ of: null, dialog: null, shown: null, problems: [], checked: null, running: null }); bench.set({ project: `p${Math.random()}`, doc: all, saved: all, past: [], future: [], messages: [] });
  render(<Automation />); act(() => plc.set({ tab }));
};

describe("where signals come from and go to", () => {
  it("names channels, programs, starters, tasks and devices, and what needs a look", () => {
    const m = load("plc_level").model, c = m.controllers[0]!, rows = signalList(m, c, c.resources[0]!), of = (name: string) => rows.find((r) => r.tag.name === name)!;
    expect(of("LT101_Level")).toMatchObject({ from: ["Inputs, LT101"], to: ["SumpPump_1.Level"], remark: "" }); expect(of("LT101_Good").from).toEqual(["Inputs, LT101: quality"]);
    expect(of("PanelMeter")).toMatchObject({ from: ["SumpPump_1.Meter"], to: ["Outputs, LI101"], remark: "" });
    expect(of("ResetButton").remark).toBe("no source: only a study gives it a value"); expect(of("PumpRun").remark).toBe("nothing uses it");
  });
  it("finds several sources, motor starters and triggers", () => {
    const base = load("plc_basics").model, place = places(base).find((p) => base.processes.some((x) => p.resource.tags.some((t) => t.id === x.wiring.coil)))!, starter = base.processes.find((x) => place.resource.tags.some((t) => t.id === x.wiring.coil))!;
    const extra = { ...place.controller, io_modules: [{ id: "x", name: "Card", channels: [{ id: "y", name: "DI", direction: "input", signal: "digital", tag_id: starter.wiring.contactor_feedback }] }] }, resource = { ...place.resource, tasks: [...place.resource.tasks, { id: "e", name: "Fast", kind: "event" as const, priority: 0, trigger_tag_id: starter.wiring.coil }] };
    const rows = signalList({ ...base, devices: [{ id: "d", label: "K1", tag_ids: [starter.wiring.coil] }] }, extra, resource), feedback = rows.find((r) => r.tag.id === starter.wiring.contactor_feedback)!, coil = rows.find((r) => r.tag.id === starter.wiring.coil)!;
    expect(feedback.from).toEqual(["Card, DI", `${starter.id}: contactor closed`]); expect(feedback.remark).toContain("several sources"); expect(coil.to).toEqual(expect.arrayContaining(["starts task Fast", `${starter.id}: coil`])); expect(coil.devices).toEqual(["K1"]);
  });
});

describe("overrides of a session and of a study", () => {
  it("keeps from which scan on something was held, released or changed", () => {
    let r: Held = []; const t = force("t", true), u = force("u", 3);
    for (const [scan, forces] of [[0, []], [2, [t]], [3, [t]], [5, [t, u]], [6, [u]], [8, [force("u", 4)]], [9, []]] as [number, Force[]][]) r = recorded(r, scan, forces);
    expect(heldRows(r).map((x) => [x.name, x.value, x.from, x.until])).toEqual([["t", true, 2, 6], ["u", 3, 5, 8], ["u", 4, 8, 9]]);
    expect(heldRows(recorded(r, 12, [t])).at(-1)).toMatchObject({ from: 12, until: null });
    expect(recorded(recorded([], 4, [t]), 4, [u])).toEqual([{ scan: 4, forces: [u] }]); // nothing ran between the two
  });
  it("turns the record into times of a study, and the session comes before what the study held", () => {
    const study = { ...load("plc_level").studies[0]!, overrides: [{ target_id: "a", value: 1, from_ms: 100, until_ms: 900 }, { target_id: "b", value: 1, from_ms: 0 }] } as Study;
    const found = asStudy(study, [{ scan: 3, forces: [force("a", 2), force("m1", true, "overload_event")] }, { scan: 5, forces: [force("b", 7)] }], 100, new Set(["m1"]));
    expect(found.left).toEqual(["m1"]);
    expect(found.overrides).toEqual([{ target_id: "a", value: 1, from_ms: 100, until_ms: 300 }, { target_id: "a", value: 1, from_ms: 500, until_ms: 900 }, { target_id: "b", value: 1, from_ms: 0, until_ms: 500 }, { target_id: "a", value: 2, from_ms: 300, until_ms: 500 }, { target_id: "b", value: 7, from_ms: 500 }]);
  });
  it("offers tags and open places, and a program alone offers none", () => {
    const doc = load("plc_level"), s = doc.studies[0]!; expect(holdable(doc.model, s).map((t) => t.label)).toEqual(["LT101_Level", "LT101_Good", "ResetButton", "PumpRun", "SensorFault", "PanelMeter", "SumpPump_1.StartAt (no tag)", "SumpPump_1.StopAt (no tag)"]);
    expect(holdable(doc.model, { kind: "scan", instance_id: "run-sump" })).toEqual([]);
  });
  it("follows the document: a deleted tag takes its overrides along, a study of one program has none", () => {
    const doc = load("plc_level"), s: Study = { ...doc.studies[0]!, overrides: [{ target_id: "tag-pump", value: true, from_ms: 0 }, { target_id: "tag-reset", value: true, from_ms: 0 }] }, next = removeTag({ ...doc, studies: [s] }, "tag-reset") as AutomationDoc;
    expect(next.studies[0]!.overrides).toHaveLength(1); expect(runAs(s, doc.model, "r|cpu-1").overrides).toHaveLength(2); expect("overrides" in runAs(s, doc.model, "i|run-sump")).toBe(false);
  });
});

/** A CPU with priorities, one millisecond after the other. Written for this test, without the rules of taskStates. */
function simulate(tasks: { work: number; releases: number[] }[], end: number) {
  const jobs: { task: number; release: number; left: number; start: number | null; end: number | null; on: number[] }[] = [], seen: string[][] = [];
  for (let t = 0; t < end; t += 1) {
    for (const j of jobs) if (j.end === null && j.left === 0) j.end = t;
    tasks.forEach((x, k) => { if (x.releases.includes(t)) jobs.push({ task: k, release: t, left: x.work, start: null, end: null, on: [] }); });
    // The list is ordered by urgency. Of one task the oldest run goes first and the others wait behind it.
    const open = jobs.filter((j) => j.end === null), best = [...open].sort((a, b) => a.task - b.task || a.release - b.release)[0];
    if (best) { best.start ??= t; best.on.push(t); best.left -= 1; }
    seen.push(tasks.map((_, k) => { const mine = open.filter((j) => j.task === k); return !mine.length ? "idle 0" : mine.includes(best!) ? `runs ${mine.length - 1}` : mine.some((j) => j.start !== null) ? `interrupted ${mine.length - 1}` : `waits ${mine.length - 1}`; }));
  }
  const rows = jobs.map((j) => { const parts: [number, number][] = []; for (const t of j.on) if (parts.at(-1)?.[1] === t) parts.at(-1)![1] = t + 1; else parts.push([t, t + 1]); return [j.task, j.release, j.start, j.end, 0, parts]; });
  return { seen, result: { schedule: { rows }, tasks: tasks.map((_, k) => ({ name: `T${k}`, listed_to_ms: null })), reached_ms: end, load_percent: 0 } };
}
describe("the task monitor", () => {
  it("says the same as a walk through every millisecond", () => {
    let seed = 7; const random = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
    for (let round = 0; round < 20; round += 1) {
      const tasks = [1, 2, 3].map((k) => ({ work: 1 + random(3 * k), releases: Array.from({ length: 60 }, (_, t) => t).filter(() => random(12 * k) === 0) })), { seen, result } = simulate(tasks, 60);
      seen.forEach((states, t) => expect(taskStates(result, t).map((s) => `${s.state} ${s.queued}`)).toEqual(states));
      // In the middle of a millisecond nothing changes.
      seen.forEach((states, t) => expect(taskStates(result, t + 0.5).map((s) => s.state)).toEqual(states.map((s) => s.split(" ")[0])));
    }
  });
  it("gives times by hand", () => {
    // Slow is released at 0, runs 0 to 4, is interrupted by Fast from 4 to 6 and ends at 9. Fast comes again at 20.
    const r = { tasks: [{ name: "Fast", listed_to_ms: null }, { name: "Slow", listed_to_ms: 30 }], schedule: { rows: [[1, 0, 0, 9, 0, [[0, 4], [6, 9]]], [0, 4, 4, 6, 0, [[4, 6]]], [0, 20, 20, 22, 0, [[20, 22]]]] }, restarts: [{ time_ms: 40, on_ms: 45 }], stops: [] }, at = (t: number) => taskStates(r, t);
    expect(at(5)).toEqual([{ name: "Fast", state: "runs", since: 4, queued: 0, last: null, next: 20 }, { name: "Slow", state: "interrupted", since: 4, queued: 0, last: null, next: null }]);
    expect(at(6)[1]).toMatchObject({ state: "runs", since: 6 }); expect(at(9)[1]).toMatchObject({ state: "idle", since: 9, last: 9 }); expect(at(31).map((s) => s.state)).toEqual(["idle", "not kept"]); expect(at(40).map((s) => [s.state, s.since])).toEqual([["controller off", 40], ["controller off", 40]]); expect(at(45)[0]!.state).toBe("idle");
  });
});

describe("the pages", () => {
  const box = (name: string) => screen.getByLabelText(name, { exact: true }) as HTMLInputElement, press = async (name = "OK") => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); };
  it("makes a field device and shows it in the signal list", async () => {
    start(load("plc_level"), "controllers"); fireEvent.click(screen.getByRole("button", { name: "New field device" })); fireEvent.change(box("Name"), { target: { value: "S3, reset button" } }); fireEvent.click(box("ResetButton")); expect(screen.queryByLabelText("PanelMeter", { exact: true })).toBeNull();
    await press(); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); expect(plc.doc.model.devices).toEqual([{ id: "device-1", label: "S3, reset button", tag_ids: ["tag-reset"] }]);
    const row = within(screen.getByRole("table", { name: "Signal list of PLC 1", hidden: true })).getAllByRole("row", { hidden: true }).find((r) => r.textContent!.startsWith("ResetButton"))!; expect(row.textContent).toContain("S3, reset button");
  });
  it("adds an override to a study and takes it away without a trace in the document", async () => {
    start(load("plc_level"), "studies"); const before = JSON.stringify(plc.doc); act(() => plc.open({ kind: "study", id: "wire-break" }));
    fireEvent.click(screen.getByRole("button", { name: "Add override" })); fireEvent.change(box("Target of override 1"), { target: { value: "tag-pump" } }); expect(box("Value of override 1").value).toBe("true"); fireEvent.change(box("End of override 1"), { target: { value: "T#2s" } }); fireEvent.blur(box("End of override 1"));
    await press(); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); expect(plc.doc.studies[0]!.overrides).toEqual([{ target_id: "tag-pump", value: true, from_ms: 0, until_ms: 2000 }]);
    act(() => plc.open({ kind: "study", id: "wire-break" })); fireEvent.click(screen.getByRole("button", { name: "Delete override 1" })); await press(); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); expect(JSON.stringify(plc.doc)).toBe(before);
  });
});
