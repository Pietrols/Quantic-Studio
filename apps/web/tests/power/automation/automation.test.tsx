import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../../src/power/api";
import { Automation } from "../../../src/power/automation/Automation";
import { makeTags } from "../../../src/power/automation/Controllers";
import { newStudy } from "../../../src/power/automation/Dialogs";
import { walker } from "../../../src/power/automation/debugger";
import { readAt, scanAt, spanOf, steps, type Signal } from "../../../src/power/automation/Result";
import { EMPTY_AUTOMATION, duration, followLinks, inputKey, instanceOf, keptRows, merge, moveInstance, parseType, parseValue, places, removeTag, removeVariable, runAs, runText, targetsOf, typeText, valueAt, type AutomationDoc, type Kept, type Model, type Study, type Unit } from "../../../src/power/automation/model";
import { Programs } from "../../../src/power/automation/Programs";
import { outcome, placeOf, plc } from "../../../src/power/automation/store";
import { bench } from "../../../src/power/store";

const example = (): AutomationDoc => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/automation/plc_basics/automation.json"), "utf-8"));
const message = (v: unknown) => (v instanceof Error ? v.message : v);
const problem = (element_type: string, element_id: string, field: string, message = "wrong") => ({ code: "X", severity: "error", message, element_ref: { element_type, element_id, field } });
beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("types and values as text", () => {
  it("writes and reads types", () => {
    for (const text of ["BOOL", "Limits", "STRING[20]", "ARRAY[1..10, -2..2] OF REAL", "ARRAY[0..3] OF STRING[8]"]) expect(typeText(parseType(text) as never)).toBe(text);
    expect(parseType("array [1 .. 3] of int")).toEqual({ array: [{ low: 1, high: 3 }], of: "int" });
    for (const text of ["", "1INT", "ARRAY[1] OF INT", "ARRAY[1..2] OF ARRAY[1..2] OF INT", "STRING[x]"]) expect(parseType(text)).toBeInstanceOf(Error);
  });
  it("reads values by their type and refuses other kinds", () => {
    const m = example().model, value = (text: string, type: string) => message(parseValue(text, parseType(text === "" ? "BOOL" : type) as never, m));
    expect(value("true", "BOOL")).toBe(true); expect(value("0", "BOOL")).toBe(false); expect(value("2", "BOOL")).toBe("TRUE or FALSE");
    expect(value("16#FF", "WORD")).toBe(255); expect(value("1.5", "INT")).toBe("A whole number");
    for (const text of ["16#_", "16#", "16#F_", "16#G1", "--5"]) expect(value(text, "INT")).toBe("A whole number");
    expect(value("16#FF_FF", "WORD")).toBe(65535); for (const text of ["0x10", "1e", "Infinity", "."]) expect(value(text, "REAL")).toBe("A number"); expect(value("-.5e1", "REAL")).toBe(-5);
    // A whole number that JavaScript would round stays text.
    expect(value("9007199254740993", "LINT")).toBe("9007199254740993"); expect(value("-5", "LINT")).toBe(-5);
    expect(value("1,5", "REAL")).toBe(1.5); expect(value("auto", "Mode")).toBe("Auto"); expect(value("Fast", "Mode")).toContain("One of Off, Manual, Auto");
    expect(value('{"Low": 5}', "Limits")).toEqual({ Low: 5 }); expect(value("[1, 2]", "ARRAY[1..2] OF INT")).toEqual([1, 2]); expect(value("TRUE", "TON")).toBe("TON takes no value");
  });
  it("reads times in whole milliseconds", () => {
    expect(["250", "T#1s500ms", "t#1.5s", "TIME#2m", "1h_30m"].map(duration)).toEqual([250, 1500, 1500, 120000, 5400000]);
    for (const text of ["", "T#", "T#_", "9".repeat(400), "5 apples", "T#0.5ms", "-5"]) expect(duration(text)).toBeInstanceOf(Error);
  });
});

describe("the model", () => {
  it("makes a tag for every input and output without one", () => {
    const m = example().model, place = places(m)[1]!, model: Model = { ...m, controllers: m.controllers.map((c) => (c.id === "tank-plc" ? { ...c, resources: [{ ...place.resource, tags: [{ id: "x", name: "PUMP", type: "BOOL" }], program_instances: [{ ...place.resource.program_instances[0]!, connections: [] }] }] } : c)) };
    const bare = { ...example(), model, studies: [{ ...example().studies[1]!, events: [{ time_ms: 0, target_id: "tank-raw", value: 5 }, { time_ms: 0, target_id: "x", value: true }] }, { ...example().studies[0]!, events: [{ time_ms: 0, target_id: "tank-raw", value: 5 }] }] };
    const { doc, made } = makeTags(bare, places(model)[1]!, places(model)[1]!.resource.program_instances[0]!), now = instanceOf(doc.model, "tank-run")!;
    // An event of the open input goes on with the new tag, in the studies of this program only.
    expect(doc.studies.map((s) => s.events.map((e) => e.target_id))).toEqual([[now.instance.connections[0]!.tag_id, "x"], ["tank-raw"]]);
    expect(made).toBe(7); expect(now.instance.connections).toHaveLength(7);
    // The name PUMP is taken, whatever its capitals.
    expect(now.resource.tags.map((t) => t.name)).toEqual(["PUMP", "LevelRaw", "Mode_", "Hand", "Pump_1", "Level", "LowAlarm", "Starts"]);
    expect(now.resource.tags.find((t) => t.name === "Mode_")).toMatchObject({ type: "Mode", initial: "Auto" });
  });
  it("keeps the events of a study with their inputs when connections change", () => {
    const doc = example(), { instance } = instanceOf(doc.model, "tank-run")!, study = { ...doc.studies[1]!, events: [{ time_ms: 0, target_id: "tag-tank-raw", value: 5 }, { time_ms: 0, target_id: "tag-tank-raw", port: "overload_event", value: true }] };
    const link = (change: (c: typeof instance.connections) => typeof instance.connections) => followLinks([study], doc.model, instance, { ...instance, connections: change(instance.connections) })[0]!.events.map((e) => e.target_id);
    expect(link((c) => c.filter((x) => x.variable_id !== "tank-raw"))).toEqual(["tank-raw", "tag-tank-raw"]);
    expect(link((c) => c.map((x) => (x.variable_id === "tank-raw" ? { ...x, tag_id: "other" } : x)))).toEqual(["other", "tag-tank-raw"]);
    expect(link((c) => c)).toEqual(["tag-tank-raw", "tag-tank-raw"]);
    // Another input still reads the tag, so the event stays with it.
    expect(link((c) => c.map((x) => (x.variable_id === "tank-raw" ? { ...x, tag_id: "other" } : x.variable_id === "tank-hand" ? { ...x, tag_id: "tag-tank-raw" } : x)))).toEqual(["tag-tank-raw", "tag-tank-raw"]);
  });
  it("lists what a study can change", () => {
    const m = example().model;
    // The starter writes feedback and overload itself, so a study cannot.
    expect(targetsOf(m, { kind: "scan", instance_id: "instance:MotorStarter" }).map((t) => t.label)).toEqual(["Start", "Stop", "Permissive", "process:motor-1: overload trips", "process:motor-1: overload reset pressed"]);
    expect(targetsOf(m, { kind: "scan", instance_id: "gone" })).toEqual([]);
  });
  it("lists what a study of a task can change", () => {
    const m = example().model, whole = { kind: "controller", task_id: "tank-task" } as const, labels = (x: Model) => targetsOf(x, whole).map((t) => t.label);
    // The tank program writes LevelLow before the horn reads it, so an event on it would change nothing.
    expect(labels(m)).toEqual(["LevelCounts", "OperatingMode", "HandSwitch", "HornAck"]);
    const turned = { ...m, controllers: m.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => (r.id === "tank-cpu" ? moveInstance(r, "horn-run", -1) : r)) })) };
    expect(labels(turned)).toEqual(["LevelLow", "HornAck", "LevelCounts", "OperatingMode", "HandSwitch"]);
    const open = { ...m, controllers: m.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => ({ ...r, program_instances: r.program_instances.map((i) => (i.id === "horn-run" ? { ...i, connections: [] } : i)) })) })) };
    expect(targetsOf(open, whole).at(-1)).toEqual({ key: "horn-run.horn-ack", id: "horn-run", port: "horn-ack", label: "AlarmHorn_1.Ack (no tag)", type: "BOOL" });
    // An imported project may hold a tag whose ID looks like a program with its variable.
    const odd = JSON.parse(JSON.stringify(open).replaceAll('"tag-tank-hand"', '"horn-run|horn-ack"')) as Model, keys = targetsOf(odd, whole).map((t) => t.key);
    expect(new Set(keys).size).toBe(keys.length); expect(keys).toEqual(expect.arrayContaining(["horn-run|horn-ack", "horn-run.horn-ack"]));
    expect(targetsOf(m, { kind: "controller", task_id: "gone" })).toEqual([]); expect(runText(m, example().studies[2]!)).toBe("Main, 2 programs");
  });
  it("moves a program only among those of its task", () => {
    const r = places(example().model)[1]!.resource, other = { ...r, program_instances: [r.program_instances[0]!, { ...r.program_instances[1]!, id: "x", task_id: "other" }, r.program_instances[1]!] };
    expect(moveInstance(other, "horn-run", -1).program_instances.map((i) => i.id)).toEqual(["horn-run", "x", "tank-run"]);
    expect(moveInstance(other, "x", -1)).toBe(other); expect(moveInstance(r, "tank-run", -1)).toBe(r); expect(moveInstance(r, "gone", 1)).toBe(r);
  });
  it("turns a study of one program into one of its task and back", () => {
    const m = example().model, study = { ...example().studies[1]!, events: [{ time_ms: 5, target_id: "tank-hand", value: true }, { time_ms: 6, target_id: "tag-tank-raw", value: 1 }] };
    const whole = runAs(study, m, "t|tank-task");
    expect(whole).toMatchObject({ kind: "controller", task_id: "tank-task", events: [{ time_ms: 5, target_id: "tank-run", port: "tank-hand", value: true }, { time_ms: 6, target_id: "tag-tank-raw", value: 1 }] }); expect("instance_id" in whole).toBe(false);
    expect(runAs(whole, m, "i|tank-run")).toEqual(study);
  });
  it("keeps the events of a task study with their inputs", () => {
    const doc = example(), { instance } = instanceOf(doc.model, "horn-run")!, study = { ...doc.studies[2]!, events: [{ time_ms: 0, target_id: "tag-horn-ack", value: true }, { time_ms: 0, target_id: "m", port: "overload_event", value: true }] };
    const cut = { ...instance, connections: instance.connections.filter((c) => c.variable_id !== "horn-ack") }, [now] = followLinks([study], doc.model, instance, cut);
    expect(now!.events).toEqual([{ time_ms: 0, target_id: "horn-run", port: "horn-ack", value: true }, study.events[1]]);
    expect(followLinks([now!], doc.model, cut, instance)[0]).toEqual(study);
    // The tank program reads the same tag, so the event stays with it.
    const both = { ...doc.model, controllers: doc.model.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => ({ ...r, program_instances: r.program_instances.map((i) => (i.id === "tank-run" ? { ...i, connections: [...i.connections.filter((x) => x.variable_id !== "tank-hand"), { variable_id: "tank-hand", tag_id: "tag-horn-ack" }] } : i)) })) })) };
    expect(followLinks([study], both, instance, cut)[0]!.events[0]).toEqual(study.events[0]);
  });
  it("deletes a tag or a variable with everything that points to it", () => {
    const doc = example();
    expect(message(removeTag(doc, "tag:Coil"))).toContain("motor starter");
    const next = removeTag(doc, "tag-tank-raw") as AutomationDoc;
    expect(JSON.stringify(next)).not.toContain("tag-tank-raw");
    expect(JSON.stringify(removeVariable(doc, "tank", "tank-hand"))).not.toContain('"tank-hand"');
    // A variable with the ID of a port of a motor starter: only the event of the running program goes.
    const trips = doc.studies[0]!.events.filter((e) => e.port === "overload_event"), own = { time_ms: 0, target_id: "horn-run", port: "overload_event", value: true };
    const odd = JSON.parse(JSON.stringify({ ...doc, studies: [doc.studies[0], { ...doc.studies[2], events: [own] }] }).replaceAll('"horn-ack"', '"overload_event"')) as AutomationDoc, left = removeVariable(odd, "horn", "overload_event");
    expect(trips.length).toBeGreaterThan(0); expect(left.studies[0]!.events).toEqual(doc.studies[0]!.events); expect(left.studies[1]!.events).toEqual([]);
    expect(doc).toEqual(example());
  });
  it("keeps a ladder program and the quality tag of a channel (CC-25)", () => {
    const doc = example(), controller = doc.model.controllers[0]!, tags = controller.resources[0]!.tags;
    tags.push({ id: "level-ok", name: "LevelOk", type: "BOOL" }, { id: "level", name: "Level", type: "REAL" });
    controller.io_modules.push({ id: "card", name: "Card", channels: [{ id: "card-0", name: "AI0", direction: "input", signal: "analog", tag_id: "level", quality_tag_id: "level-ok" }] });
    const last = (d: AutomationDoc | Error) => (d as AutomationDoc).model.controllers[0]!.io_modules.at(-1)!.channels[0];
    expect(last(removeTag(doc, "level-ok"))).toEqual({ id: "card-0", name: "AI0", direction: "input", signal: "analog", tag_id: "level" });
    expect(last(removeTag(doc, "level"))).toEqual({ id: "card-0", name: "AI0", direction: "input", signal: "analog", tag_id: null, quality_tag_id: "level-ok" });
    const rungs = [{ id: "r1", condition: { series: [] }, outputs: [{ id: "r1-a", coil: "normal", operand: "B" }] }], ladder: Unit = { id: "ladder", name: "Ladder", kind: "program", variables: [], body: { language: "ld", rungs } };
    doc.model.program_units.push(ladder);
    const all = { ...bench.state.doc, automation: doc };
    bench.set({ project: "ladder", doc: all, saved: all, past: [], future: [], messages: [] }); plc.set({ unitId: "ladder", problems: [], debug: null });
    render(<Programs />);
    expect(screen.getByLabelText("Rungs of Ladder")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /Statements/ })).toBeNull();
    expect(plc.doc.model.program_units.at(-1)).toEqual(ladder);
  });
  it("knows which changes make a result old", () => {
    const doc = example(), key = inputKey(doc, "tank-level"), change = (f: (d: AutomationDoc) => void) => { const d = example(); f(d); return inputKey(d, "tank-level"); };
    expect(change((d) => { d.studies[1]!.name = "x"; d.model.name = "x"; d.model.controllers[1]!.name = "x"; places(d.model)[1]!.resource.tags[0]!.name = "x"; })).toBe(key);
    expect(change((d) => { d.model.program_units[2]!.body.text += " "; })).not.toBe(key);
    expect(change((d) => { d.studies[1]!.events[0]!.value = 1; })).not.toBe(key);
    expect(inputKey(doc, "gone")).toBeNull();
  });
  it("adds an imported model only when nothing has the same ID or name", () => {
    const doc = example();
    expect((merge(EMPTY_AUTOMATION, doc.model, doc.studies) as AutomationDoc).studies).toHaveLength(3);
    expect(message(merge(doc, doc.model, []))).toContain("already has an element");
    const other = { ...EMPTY_AUTOMATION.model, program_units: [{ ...doc.model.program_units[0]!, id: "other", variables: [] }] };
    expect(message(merge(doc, other, []))).toContain("already has a program or type with the name MotorStarter");
    expect((merge(doc, EMPTY_AUTOMATION.model, [doc.studies[0]!]) as AutomationDoc).studies.map((s) => s.id)).toEqual(["starter-scan", "tank-level", "tank-horn", "starter-scan-2"]);
  });
  it("finds the place of a message", () => {
    const doc = example();
    expect(placeOf(doc, problem("program_units", "tank", "body:3:7"))).toEqual({ tab: "programs", unit: "tank", line: 3, column: 7 });
    expect(placeOf(doc, problem("variables", "tank-raw", "type"))?.dialog).toEqual({ kind: "variable", id: "tank-raw", parent: "tank" });
    expect(placeOf(doc, problem("tags", "tag-tank-raw", "name"))?.dialog).toEqual({ kind: "tag", id: "tag-tank-raw", parent: "tank-cpu" });
    expect(placeOf(doc, problem("tags", "gone", "name"))).toBeNull();
  });
});

describe("the chart", () => {
  it("reads values at a time and draws steps", () => {
    const changes: [number, unknown][] = [[0, false], [100, true], [300, false]], y = (v: unknown) => (v ? 0 : 10);
    expect([0, 99, 100, 299, 300, 900].map((t) => valueAt(changes, t))).toEqual([false, false, true, true, false, false]);
    expect(steps(changes, 0, 400, 400, y)).toBe("M0 10H100V0H300V10H400");
    expect(steps(changes, 200, 400, 200, y)).toBe("M0 0H100V10H200");
  });
  it("does not go on with a value whose later changes were not kept", () => {
    const s: Signal = { name: "Out", role: "output", type: "BOOL", first: false, last: false, count: 900, kept_to_ms: 300, changes: [[0, false], [100, true]] }, y = (v: unknown) => (v ? 0 : 10);
    expect([0, 299, 300, 999, 1000].map((t) => readAt(s, t, 1000))).toEqual(["FALSE", "TRUE", "not kept", "not kept", "FALSE"]);
    expect(steps(s.changes, 0, 1000, 1000, y, 300)).toBe("M0 10H100V0H300"); expect(steps(s.changes, 400, 1000, 600, y, 300)).toBe(""); expect(steps(s.changes, 0, 200, 200, y, 300)).toBe("M0 10H100V0H200");
  });
  it("draws many changes on one point as one line that still shows both ends", () => {
    const many = Array.from({ length: 100001 }, (_, k): [number, unknown] => [k, k % 2 === 1]), path = steps(many, 0, 100000, 100, (v) => (v ? 0 : 10));
    expect(path.length).toBeLessThan(6000); expect(path).toContain("V0V10");
  });
});

describe("the screens", () => {
  const start = (doc = example()) => {
    vi.spyOn(api.automation, "profiles").mockResolvedValue({ profiles: [] });
    vi.spyOn(api.automation, "check").mockResolvedValue({ diagnostics: [] });
    vi.spyOn(api.automation, "runs").mockResolvedValue({ runs: [] });
    const all = { network: { grids: [], scenarios: [], terminals: [] }, diagrams: { schema_version: "1.0.0", diagrams: [] }, studies: { schema_version: "1.0.0", cases: [], commands: [] }, solar: {}, automation: doc } as never;
    plc.set({ of: null, dialog: null, shown: null, problems: [], checked: null, running: null });
    bench.set({ project: `p${Math.random()}`, doc: all, saved: all, past: [], future: [], messages: [] });
    render(<Automation />);
  };
  it("takes a whole text as one step of undo, and a pause starts the next", async () => {
    start(); act(() => plc.set({ tab: "programs", unitId: "tank" }));
    const area = screen.getByLabelText("Statements of TankPump") as HTMLTextAreaElement, before = area.value;
    for (const text of ["a", "ab", "abc"]) fireEvent.change(area, { target: { value: text } });
    expect(bench.state.past).toHaveLength(1);
    fireEvent.blur(area); fireEvent.change(area, { target: { value: "abcd" } });
    expect(bench.state.past).toHaveLength(2);
    act(() => bench.undo()); expect(area.value).toBe("abc");
    fireEvent.change(area, { target: { value: "x" } });
    act(() => bench.undo()); expect(area.value).toBe("abc");
    act(() => bench.undo()); expect(area.value).toBe(before);
  });
  it("keeps a wrong type beside the box and out of the model", () => {
    start(); act(() => plc.set({ tab: "programs", unitId: "tank" }));
    const box = screen.getByLabelText("Type of Hand"); fireEvent.change(box, { target: { value: "ARRAY[1] OF" } }); fireEvent.blur(box);
    expect(screen.getByRole("alert").textContent).toContain("Write a type"); expect(bench.state.past).toHaveLength(0);
    fireEvent.change(box, { target: { value: "int" } }); fireEvent.blur(box);
    expect(plc.unit!.variables.find((v) => v.id === "tank-hand")!.type).toBe("int");
  });
  it("shows new errors of a dialog and lets older errors elsewhere pass", async () => {
    start(); act(() => plc.set({ tab: "controllers", dialog: { kind: "task", id: "tank-task", parent: "tank-cpu" } }));
    const old = problem("tags", "tag-tank-raw", "name", "older"), validate = vi.spyOn(api, "validate").mockImplementation(async (_p, _k, d) => ({ diagnostics: [old, ...(JSON.stringify(d).includes('"period_ms":7,') ? [problem("tasks", "tank-task", "period_ms", "too fast")] : [])] }) as never);
    const period = screen.getByLabelText("Period");
    fireEvent.change(period, { target: { value: "x" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(validate).not.toHaveBeenCalled();
    fireEvent.change(period, { target: { value: "7" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(screen.getAllByText(/too fast/).length).toBeGreaterThan(0));
    expect(screen.queryByText(/older/)).toBeNull(); expect(bench.state.past).toHaveLength(0);
    fireEvent.change(period, { target: { value: "50" } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(places(plc.doc.model)[1]!.resource.tasks[0]!.period_ms).toBe(50);
  });
  it("changes nothing when a dialog was cancelled while the service was asked", async () => {
    start(); act(() => plc.set({ tab: "controllers", dialog: { kind: "task", id: "tank-task", parent: "tank-cpu" } }));
    let answer: (v: { diagnostics: [] }) => void = () => {};
    vi.spyOn(api, "validate").mockImplementation(() => new Promise((r) => { answer = r; }));
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "50" } }); fireEvent.click(screen.getByRole("button", { name: "OK" })); fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await act(async () => { answer({ diagnostics: [] }); answer({ diagnostics: [] }); await new Promise((r) => setTimeout(r)); });
    expect(bench.state.past).toHaveLength(0);
  });
  it("changes nothing when an import was cancelled, and refuses one into a project that changed", async () => {
    const file = () => ({ name: "automation.json", text: async () => JSON.stringify(example()) }); // jsdom has no File.text
    const begin = async () => { act(() => plc.open({ kind: "import" })); fireEvent.change(screen.getByLabelText("Files"), { target: { files: [file()] } }); fireEvent.click(screen.getAllByRole("button", { name: "Import" }).at(-1)!); await waitFor(() => expect(answers).toHaveLength(1)); };
    const answers: ((v: { diagnostics: [] }) => void)[] = [], finish = () => act(async () => { answers.pop()!({ diagnostics: [] }); await new Promise((r) => setTimeout(r)); });
    start(JSON.parse(JSON.stringify(EMPTY_AUTOMATION)));
    vi.spyOn(api, "validate").mockImplementation(() => new Promise((r) => { answers.push(r); }));
    await begin(); fireEvent.click(screen.getByRole("button", { name: "Cancel" })); await finish();
    expect(bench.state.past).toHaveLength(0);
    await begin(); act(() => plc.editModel({ name: "Newer" })); await finish();
    expect(screen.getByRole("alert").textContent).toContain("The project changed"); expect(plc.doc.model).toMatchObject({ name: "Newer", program_units: [] });
  });
  it("keeps a damaged element in the JSON tab instead of breaking the form", async () => {
    start(); act(() => plc.set({ tab: "controllers", dialog: { kind: "controller", id: "tank-plc" } }));
    vi.spyOn(api, "validate").mockImplementation(async (_p, _k, d) => ({ diagnostics: (d as unknown as AutomationDoc).model.controllers.flatMap((c) => (c.profile ? [] : [{ ...problem("controllers", c.id, "profile", "'profile' is a required property"), code: "SCHEMA_INVALID" }])) }) as never);
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const box = screen.getByLabelText("The same element as stored") as HTMLTextAreaElement, { profile, ...rest } = JSON.parse(box.value);
    fireEvent.change(box, { target: { value: JSON.stringify(rest) } });
    fireEvent.click(screen.getByRole("tab", { name: "Form" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("'profile' is a required property"));
    expect(screen.queryByLabelText("Language")).toBeNull();
    fireEvent.change(box, { target: { value: JSON.stringify({ ...rest, profile, name: "Again" }) } });
    fireEvent.click(screen.getByRole("tab", { name: "Form" }));
    await waitFor(() => expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Again"));
  });
  it("refuses the ID of another element for a new one", async () => {
    start(); act(() => plc.set({ tab: "controllers", dialog: { kind: "controller" } }));
    const validate = vi.spyOn(api, "validate").mockResolvedValue({ diagnostics: [] });
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const box = screen.getByLabelText("The same element as stored") as HTMLTextAreaElement, row = JSON.parse(box.value);
    fireEvent.change(box, { target: { value: JSON.stringify({ ...row, id: "tank-plc" }) } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(screen.getByRole("alert").textContent).toContain("tank-plc is already in use"); expect(validate).not.toHaveBeenCalled(); expect(plc.doc).toEqual(example());
    act(() => plc.set({ dialog: { kind: "study" } }));
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const study = screen.getByLabelText("The same element as stored") as HTMLTextAreaElement;
    fireEvent.change(study, { target: { value: JSON.stringify({ ...JSON.parse(study.value), id: "tank-level" }) } }); fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(screen.getByRole("alert").textContent).toContain("tank-level is already in use"); expect(plc.doc).toEqual(example());
  });
  it("never shows the statements of one scan under the number of another", async () => {
    start();
    const scan = (k: number) => ({ scan: k, time_ms: k * 100, inputs: {}, outputs: { Out: k * 11 }, processes: {}, steps: [] }), answers: [number, (v: never) => void, (e: Error) => void][] = [];
    vi.spyOn(api.automation, "scans").mockImplementation((_p, _s, _r, first) => new Promise((yes, no) => { answers.push([first, yes as never, no]); }));
    const envelope = { run_id: "r1", lifecycle: "completed", valid_result: true, diagnostics: [], limit_assessment: "not_evaluated" }, signals = [{ name: "Out", role: "output", type: "INT", first: 0, last: 33, count: 0, kept_to_ms: null, changes: [[0, 0]] }];
    const result = { scans: 4, scans_asked: 4, reached_ms: 400, period_ms: 100, units: {}, signals, detail: { from_scan: 0, scans: 4 }, last_scan: scan(3), stopped: null, program_unit_id: "tank" };
    act(() => plc.set({ tab: "studies", shown: { study: "tank-level", run: { envelope, result, freshness: "current" } as never } }));
    await waitFor(() => expect(answers).toHaveLength(1));
    await act(async () => answers[0]![1]({ scans: [scan(0)] } as never));
    expect(screen.getByRole("region", { name: "Scan 0" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next scan" }));
    expect(screen.queryByRole("region", { name: "Scan 0" })).toBeNull(); expect(screen.getByText("Reading scan 1")).toBeTruthy();
    await waitFor(() => expect(answers).toHaveLength(2));
    await act(async () => answers[1]![2](new ApiError(0, [])));
    expect(screen.getByText(/Scan 1 could not be read/)).toBeTruthy(); expect(screen.queryByRole("region", { name: /Scan/ })).toBeNull();
  });
  it("offers the program whose button was pressed", () => {
    const doc = example(), tank = doc.model.program_units[2]!;
    doc.model.program_units.push({ ...tank, id: "second", name: "Second", variables: [] }, { ...tank, id: "third", name: "Third", variables: [] });
    start(doc); act(() => plc.set({ tab: "programs", unitId: "third" }));
    fireEvent.click(screen.getByRole("button", { name: "Run it in a controller" }));
    expect((screen.getByLabelText("Program") as HTMLSelectElement).value).toBe("third"); expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Third_1");
  });
  it("does not open a project whose PLC file is damaged, and leaves the open one alone", async () => {
    start(); const before = bench.state.project;
    vi.spyOn(api, "open").mockResolvedValue({ documents: { automation: { etag: "x", data: { schema_version: "1.0.0", model: {}, studies: [] } } } } as never);
    vi.spyOn(api, "validate").mockResolvedValue({ diagnostics: [{ ...problem("project", "input", "controllers", "'controllers' is a required property"), code: "SCHEMA_INVALID" }] });
    await act(async () => bench.load("damaged"));
    expect(bench.state.project).toBe(before);
    expect(bench.state.messages.map((m) => m.text).join()).toMatch(/damaged was not opened: automation\.json.*'controllers' is a required property/);
  });
  it("does not save an older draft when the dialog changed during the check", async () => {
    start(); act(() => plc.set({ tab: "controllers", dialog: { kind: "task", id: "tank-task", parent: "tank-cpu" } }));
    const answers: ((v: { diagnostics: [] }) => void)[] = [];
    vi.spyOn(api, "validate").mockImplementation(() => new Promise((r) => { answers.push(r); }));
    const period = screen.getByLabelText("Period"), finish = () => act(async () => { answers.splice(0).forEach((a) => a({ diagnostics: [] })); await new Promise((r) => setTimeout(r)); });
    fireEvent.change(period, { target: { value: "50" } }); fireEvent.click(screen.getByRole("button", { name: "OK" })); fireEvent.change(period, { target: { value: "25" } });
    await finish();
    expect(screen.getByRole("alert").textContent).toContain("Press OK again"); expect(bench.state.past).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "OK" })); await finish();
    expect(places(plc.doc.model)[1]!.resource.tasks[0]!.period_ms).toBe(25);
  });
  it("keeps the newest list of runs when an older answer comes late", async () => {
    start(); await act(async () => {});
    const answers: ((v: { runs: never[] }) => void)[] = [];
    vi.spyOn(api.automation, "runs").mockImplementation(() => new Promise((r) => { answers.push(r); }));
    const row = { envelope: { run_id: "new", lifecycle: "completed", valid_result: true, diagnostics: [] }, freshness: "current" } as never;
    await act(async () => { const all = [plc.refreshRuns("tank-level"), plc.refreshRuns("tank-level")]; answers[1]!({ runs: [row] }); answers[0]!({ runs: [] }); await Promise.all(all); });
    expect(plc.state.runs["tank-level"]).toHaveLength(1);
  });
  it("starts a run with the version on the screen and shows a refusal with its place", async () => {
    start();
    const run = vi.spyOn(api.automation, "run").mockRejectedValue(new ApiError(422, [problem("program_units", "tank", "body:2:1", "no such name")]));
    bench.set({ etags: { ...bench.state.etags, automation: "abc" } });
    await act(async () => plc.run("tank-level"));
    expect(run).toHaveBeenCalledWith(bench.state.project, "tank-level", "abc");
    act(() => bench.state.messages.find((m) => m.text.includes("no such name"))!.go!());
    expect(plc.state).toMatchObject({ tab: "programs", unitId: "tank", mark: { line: 2, column: 1 } }); expect(bench.state.view).toBe("automation");
  });
  it("starts one run for two quick clicks", async () => {
    start();
    const run = vi.spyOn(api.automation, "run").mockRejectedValue(new ApiError(422, []));
    await act(async () => { await Promise.all([plc.run("tank-level"), plc.run("tank-level")]); });
    expect(run).toHaveBeenCalledTimes(1);
    await act(async () => plc.run("tank-level")); expect(run).toHaveBeenCalledTimes(2);
  });
  it("marks a result as old as soon as an input changes, saved or not", () => {
    start();
    const envelope = { run_id: "r1", lifecycle: "completed", valid_result: true, diagnostics: [], limit_assessment: "not_evaluated" } as never;
    act(() => plc.set({ runs: { "tank-level": [{ envelope, freshness: "current" }] }, keys: { r1: inputKey(plc.doc, "tank-level") } }));
    expect(screen.queryByText(/inputs changed/)).toBeNull();
    act(() => plc.edit({ studies: plc.doc.studies.map((s) => ({ ...s, duration_ms: 5000 })) }));
    expect(screen.getByText(/inputs changed/)).toBeTruthy();
  });
});

describe("all tasks of a CPU", () => {
  const cpu = (): AutomationDoc => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/automation/plc_tasks/automation.json"), "utf-8"));
  it("lists what a study of a CPU can change", () => {
    const doc = cpu(), m = doc.model, study = doc.studies[0]!;
    // PulseCount and CordLatched come from programs of other tasks, and an event changes them until that task runs again.
    expect(targetsOf(m, study).map((t) => t.label)).toEqual(["PullCord (starts Cord)", "ScalePulse", "PulseCount", "StartButton", "CordLatched"]);
    expect(targetsOf(m, { kind: "scan", instance_id: "run-belt" }).map((t) => t.id)).toEqual(["t-start", "t-pulled"]);
    expect(runText(m, study)).toBe("all tasks of Belt scale PLC: Fast, Main, Slow, Cord"); expect(runText(m, { ...study, resource_id: "gone" })).toBeNull();
    // In one task the writer runs first, so an event on its output would change nothing.
    const one: Model = { ...m, controllers: m.controllers.map((c) => ({ ...c, resources: c.resources.map((r) => ({ ...r, program_instances: r.program_instances.map((i) => (i.id === "run-flow" ? { ...i, task_id: "task-fast" } : i)) })) })) };
    expect(targetsOf(one, study).map((t) => t.id)).not.toContain("t-count");
  });
  it("turns into a study of a task or a program and back, and forgets the times of another CPU", () => {
    const doc = cpu(), open = { ...doc.studies[0]!, events: [{ time_ms: 5, target_id: "run-belt", port: "b-start", value: true }] };
    const alone = runAs(open, doc.model, "i|run-belt"); expect(alone).toMatchObject({ kind: "scan", instance_id: "run-belt", events: [{ time_ms: 5, target_id: "b-start", value: true }] }); expect(alone).not.toHaveProperty("costs"); expect(alone).not.toHaveProperty("resource_id");
    expect(runAs(alone, doc.model, "r|scale-cpu")).toEqual({ ...open, costs: [], limits: [], restarts: [] });
    expect(runAs(open, doc.model, "r|scale-cpu")).toEqual(open); expect(runAs(open, doc.model, "r|other")).toMatchObject({ resource_id: "other", costs: [], limits: [], restarts: [] });
    expect(runAs(open, doc.model, "t|task-main")).toMatchObject({ kind: "controller", task_id: "task-main", events: open.events });
  });
  it("keeps the events with their inputs, also when a tag still starts a task", () => {
    const doc = cpu(), before = instanceOf(doc.model, "run-belt")!.instance, off = { ...before, connections: before.connections.filter((c) => c.variable_id !== "b-start") };
    expect(followLinks(doc.studies, doc.model, before, off)[0]!.events[0]).toEqual({ time_ms: 0, target_id: "run-belt", port: "b-start", value: true });
    const cord = { ...before, connections: [{ variable_id: "b-start", tag_id: "t-cord" }] }, study = { ...doc.studies[0]!, events: [{ time_ms: 1, target_id: "t-cord", value: true }] };
    expect(followLinks([study], doc.model, cord, off)[0]).toEqual(study);
  });
  it("keeps the limits of a study with its CPU and names them in words", () => {
    const doc = cpu(), watched = { ...doc.studies[0]!, limits: [{ task_id: "task-cord", queue: 2 }] };
    expect(runAs(watched, doc.model, "r|scale-cpu")).toEqual(watched); expect(runAs(watched, doc.model, "i|run-belt")).not.toHaveProperty("limits"); expect(runAs(watched, doc.model, "t|task-main")).not.toHaveProperty("limits");
    // A study that never had limits stays without them, so its results keep their meaning.
    expect(runAs(doc.studies[0]!, doc.model, "r|scale-cpu")).not.toHaveProperty("limits");
    expect(inputKey({ ...doc, studies: [watched] }, "with-times")).not.toBe(inputKey(doc, "with-times"));
    const e = { lifecycle: "completed", valid_result: true, limit_assessment: "violated" } as Parameters<typeof outcome>[0];
    expect(outcome(e)).toBe("the whole time simulated, limits violated"); expect(outcome({ ...e, valid_result: false })).toBe("stopped before the end, limits violated"); expect(outcome({ ...e, limit_assessment: "not_evaluated" })).toBe("the whole time simulated");
  });
  it("keeps restarts and kept values with their CPU and shows them by name", () => {
    const doc = cpu(), memory: Kept = { memory_version: "1.0.0", source: "S, until 5 ms", tags: [{ id: "t", name: "Total", type: "REAL", value: 1.5 }], programs: [{ instance_id: "run-belt", values: [{ path: "Pump", type: "PumpBlock" }, { path: "Hours", type: "INT", value: 3 }, { path: "Delay", type: "TON", state: { block: { ET: 20, Q: false } } }] }] };
    const study: Study = { ...doc.studies[0]!, restarts: [{ time_ms: 5, mode: "warm", off_ms: 0 }], memory };
    expect(runAs(study, doc.model, "r|scale-cpu")).toEqual(study); for (const other of ["i|run-belt", "t|task-main"]) for (const key of ["restarts", "memory"]) expect(runAs(study, doc.model, other)).not.toHaveProperty(key);
    // Another CPU has other programs, so it does not take these values.
    expect(runAs(study, doc.model, "r|other")).toMatchObject({ restarts: [] }); expect(runAs(study, doc.model, "r|other")).not.toHaveProperty("memory");
    expect(keptRows(memory, (id) => id.toUpperCase())).toEqual([{ name: "Total", type: "REAL", value: 1.5 }, { name: "RUN-BELT.Hours", type: "INT", value: 3 }, { name: "RUN-BELT.Delay", type: "TON", value: { ET: 20, Q: false } }]);
  });
  it("finds the run under a time and the time of a run", () => {
    const r = { kind: "resource", scans: 3, schedule: { rows: [[0, 0, 0, 1, 1, [[0, 1]]], [0, 10, 10, 11, 1, [[10, 11]]], [1, 0, 1, 16, 4, [[1, 10], [11, 16]]], [0, 20, 20, null, 0, [[20, 20.5]]]] } };
    expect([0, 0.5, 1, 10.5, 12, 18, 30].map((t) => scanAt(r, t))).toEqual([0, 0, 2, 1, 2, 2, 2]); expect([0, 2, 3].map((k) => spanOf(r, k))).toEqual([[0, 1], [1, 16], null]);
    expect(scanAt({ ...r, schedule: { rows: [[0, 5, 5, 6, 1, [[5, 6]]]] }, scans: 1 }, 2)).toBeNull();
    expect(scanAt({ kind: "controller", period_ms: 100 }, 250)).toBe(2); expect(spanOf({ kind: "scan", period_ms: 100 }, 2)).toEqual([200, 300]);
  });
  it("offers the study of a CPU for a run but not for a walk", async () => {
    const doc = cpu(); vi.spyOn(plc, "doc", "get").mockReturnValue(doc);
    expect(walker.studies).toEqual([]); expect(walker.studyFor(doc.model.program_units[0])).toBeUndefined();
    expect(newStudy(doc)).toMatchObject({ kind: "resource", resource_id: "scale-cpu", costs: [], limits: [], restarts: [] }); expect(newStudy(example())).toMatchObject({ kind: "scan" });
  });
});

describe("the ladder editor", () => {
  const SYMBOLS = { words: [], functions: {}, conversions: [], blocks: { TON: { inputs: { IN: "BOOL", PT: "TIME" }, outputs: { Q: "BOOL", ET: "TIME" } }, CTUD: { inputs: { CU: "BOOL", CD: "BOOL", PV: "INT" }, outputs: { QU: "BOOL", QD: "BOOL", CV: "INT" } }, MEAN: { inputs: { X: "REAL" }, outputs: { Y: "REAL" } } } };
  const contact = (id: string, operand: string) => ({ id, contact: "open" as const, operand });
  const start = (problems: ReturnType<typeof problem>[] = []) => {
    const doc = example(), unit: Unit = { id: "ladder", name: "Ladder", kind: "program", variables: [{ id: "va", name: "A", section: "input", type: "BOOL" }, { id: "vy", name: "Y", section: "output", type: "BOOL" }],
      body: { language: "ld", rungs: [{ id: "r1", condition: { series: [contact("a", "A"), contact("b", "B"), contact("c", "?")] }, outputs: [{ id: "y", coil: "normal", operand: "Y" }] }] } };
    doc.model.program_units.push(unit);
    bench.set({ project: `l${Math.random()}`, doc: { automation: doc } as never, saved: { automation: doc } as never, past: [], future: [], messages: [] });
    plc.set({ unitId: "ladder", problems: problems as never, debug: null, mark: null, profiles: [{ profile_id: "quantic-st-1.0", version: "1.0.0", types: [], library: { blocks: [] }, symbols: SYMBOLS }] });
    render(<Programs />);
  };
  const body = () => plc.unit!.body as { rungs: { id: string; condition: { series: any[] }; outputs: any[] }[] }, texts = () => JSON.stringify(body().rungs[0]!.condition).replace(/"(id|contact|operand|series|parallel)":/g, "").replace(/"/g, "");
  const box = (n: number, what = "operand") => screen.getByLabelText(`Rung 1, element ${n}, ${what}`) as HTMLInputElement;

  it("takes a text that is still open before it adds a part, in one step each", () => {
    start(); act(() => box(1).focus()); fireEvent.change(box(1), { target: { value: " New " } });
    fireEvent.keyDown(box(1), { code: "KeyN", key: "n", altKey: true });
    expect(body().rungs[0]!.condition.series.map((x) => x.operand)).toEqual(["New", "?", "B", "?"]); expect(body().rungs[0]!.condition.series[1].contact).toBe("closed");
    expect(document.activeElement).toBe(box(2)); expect(plc.doc.model.schema_version).toBe("1.1.0");
    act(() => bench.undo()); expect(body().rungs[0]!.condition.series.map((x) => x.operand)).toEqual(["New", "B", "?"]); act(() => bench.undo()); expect(body().rungs[0]!.condition.series[0].operand).toBe("A");
  });
  it("selects several parts with Shift, puts a branch around them and deletes them", () => {
    start(); act(() => box(1).focus()); box(1).setSelectionRange(1, 1); fireEvent.keyDown(box(1), { key: "ArrowRight", shiftKey: true });
    fireEvent.click(screen.getByRole("button", { name: "Branch" })); expect(texts()).toBe("{[{[{[{a,open,A},{b,open,B}]},{[{e-1,open,?}]}]},{c,open,?}]}");
    act(() => box(1).focus()); fireEvent.mouseDown(screen.getByRole("group", { name: "Rung 1, element 3: open contact" }), { shiftKey: true });
    fireEvent.keyDown(box(1), { code: "Delete", key: "Delete", altKey: true }); expect(texts()).toBe("{[{c,open,?}]}");
  });
  it("declares a new block, connects its ports and offers a choice where several can carry the power", () => {
    start(); act(() => box(2).focus()); const pick = screen.getByLabelText("Add a function block") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.text)).not.toContain("MEAN"); // nothing in it can carry power
    fireEvent.change(pick, { target: { value: "n|TON" } });
    expect(body().rungs[0]!.condition.series[2]).toEqual({ id: "e-1", block: "TON1", power_in: "IN", power_out: "Q", arguments: {} }); expect(plc.unit!.variables.at(-1)).toMatchObject({ name: "TON1", type: "TON", section: "internal" });
    const pt = box(3, "input PT"); fireEvent.change(pt, { target: { value: "T#1s" } }); fireEvent.blur(pt); expect(body().rungs[0]!.condition.series[2].arguments).toEqual({ PT: "T#1s" });
    fireEvent.change(box(3, "input PT"), { target: { value: "" } }); fireEvent.blur(box(3, "input PT")); expect(body().rungs[0]!.condition.series[2].arguments).toEqual({});
    fireEvent.change(screen.getByLabelText("Add a function block"), { target: { value: "n|CTUD" } }); const way = screen.getByLabelText("Rung 1, element 4, input for the power") as HTMLSelectElement;
    expect([...way.options].map((o) => o.value)).toEqual(["CU", "CD"]); fireEvent.change(way, { target: { value: "CD" } }); expect(body().rungs[0]!.condition.series[3].power_in).toBe("CD");
  });
  it("marks the element of a message and leads to it", () => {
    start([{ ...problem("elements", "b", "$", "rung 1, element 2: B is not declared"), code: "UNKNOWN_NAME" }]);
    expect(screen.getByRole("group", { name: "Rung 1, element 2: open contact" }).className).toContain("wrong"); expect(screen.getByRole("group", { name: "Rung 1, element 2: open contact" }).title).toBe("B is not declared");
    expect(box(3).getAttribute("aria-invalid")).toBe("true"); expect(box(1).getAttribute("aria-invalid")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: /B is not declared/ })); expect(document.activeElement).toBe(box(2));
  });
  it("moves, copies and deletes rungs, and begins again from none", () => {
    start(); fireEvent.click(screen.getByRole("button", { name: "Copy rung 1" })); expect(body().rungs.length).toBe(2); expect(body().rungs[1]!.id).not.toBe("r1");
    fireEvent.click(screen.getByRole("button", { name: "Move rung 1 down" })); expect(body().rungs[1]!.id).toBe("r1");
    act(() => walker.toggle(plc.unit!, 2)); fireEvent.click(screen.getByRole("button", { name: "Move rung 2 up" })); fireEvent.click(screen.getByRole("button", { name: "New rung below rung 1" })); expect(body().rungs.length).toBe(3);
    for (let k = 3; k > 0; k -= 1) fireEvent.click(screen.getByRole("button", { name: "Delete rung 1" }));
    expect(body().rungs).toEqual([]); fireEvent.click(screen.getByRole("button", { name: "Coil" })); expect(body().rungs[0]!.outputs[0]).toMatchObject({ coil: "normal", operand: "?" });
  });
});
