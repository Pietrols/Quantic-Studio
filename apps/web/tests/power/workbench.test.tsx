import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { parseBlock, pasteBlock } from "../../src/power/datamanager/DataManager";
import { autoLayout, barsOf, boundsOf, reach, routesOf } from "../../src/power/diagram/layout";
import { ElementDialog } from "../../src/power/dialogs/ElementDialog";
import { ALL_CLASSES, CLASSES, fieldsOf, parseField, putRow, removeElements, rowsOf, setOverride, whereUsed, type Network, type Row } from "../../src/power/model";
import { bench, inputKey, outcome } from "../../src/power/store";
import { OPTIONS } from "../../src/power/studycase/StudyDialogs";

const root = resolve(import.meta.dirname, "../../../..");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json");
const documents = () => ({ network, studies, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(network)] } });

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [] }), { headers: { "content-type": "application/json" } })));
  const doc = documents();
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("theme", () => {
  it("has no colour with a blue hue", () => {
    const colours = readFileSync(resolve(root, "apps/web/src/power/theme/tokens.css"), "utf8").match(/#[0-9a-f]{6}/gi)!;
    expect(colours.length).toBeGreaterThan(10);
    for (const c of colours) {
      const [r, g, b] = [1, 3, 5].map((k) => parseInt(c.slice(k, k + 2), 16)) as [number, number, number];
      expect(b, c).toBeLessThanOrEqual(Math.max(r, g));
    }
  });
});

describe("outcome of a run", () => {
  const envelope = (convergence: string, limit_assessment: string) => outcome({ lifecycle: "completed", convergence, limit_assessment } as any);
  it("never calls a network with a dead part converged", () => {
    expect(envelope("converged", "passed")).toBe("converged, limits met");
    expect(envelope("converged", "not_evaluated")).toBe("solved, limits not assessed");
    expect(envelope("partial", "violated")).toBe("solved in part, some terminals have no supply, limits exceeded");
    for (const limits of ["passed", "violated", "not_evaluated"]) expect(envelope("partial", limits)).toMatch(/no supply/);
    expect(envelope("not_converged", "not_evaluated")).toBe("not converged");
  });
});

describe("dialogs", () => {
  it.each(ALL_CLASSES.map((c) => [c.key, c] as const))("%s opens with every field of the contract", (key, info) => {
    render(<ElementDialog kind={key} initial={{ id: "x1", name: "x1" }} isNew />);
    expect(screen.getByRole("dialog", { name: `New ${info.short}: x1` })).toBeTruthy();
    const names = () => screen.queryAllByRole("tab").map((t) => t.textContent!);
    expect(names()[0]).toContain("Basic Data");
    expect(fieldsOf(info.def).length).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value)).toEqual({ id: "x1", name: "x1" });
  });
  it.each([["shunts", "This bank has a voltage controller", "shunt_controller", { enabled: true, controlled_terminal: "mill", lower_pu: 0.98, upper_pu: 1.02 }],
    ["transformers_3w", "This transformer has a voltage controller", "tap_controller", { enabled: true, v_setpoint_pu: 1, mode: "stepped" }]] as const)("%s can get an automatic controller", (key, text, field, value) => {
    render(<ElementDialog kind={key} initial={{ id: "x1", name: "x1", bus: { terminal: "mill" } }} isNew />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.click(screen.getByLabelText(text));
    if (key === "shunts") expect(screen.getByLabelText(/^Reactive power Q per step/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /JSON/ }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value)[field]).toEqual(value);
  });
  it("keeps edits when the user switches between form and JSON", () => {
    const load = rowsOf(network, "loads")[0]!;
    render(<ElementDialog kind="loads" initial={load} isNew={false} />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.change(screen.getByLabelText(/^Active power P/), { target: { value: "7.5" } });
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    const text = screen.getByLabelText("The same element as stored") as HTMLTextAreaElement;
    expect(JSON.parse(text.value).p_mw).toBe(7.5);
    fireEvent.change(text, { target: { value: JSON.stringify({ ...load, p_mw: 6 }) } });
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    expect((screen.getByLabelText(/^Active power P/) as HTMLInputElement).value).toBe("6");
  });
  it("calls a new element by its ID until it gets a name of its own", () => {
    render(<ElementDialog kind="terminals" initial={{ id: "terminal-1", name: "terminal-1" }} isNew />);
    const id = screen.getByLabelText(/^ID/) as HTMLInputElement, name = screen.getByLabelText(/^Name/) as HTMLInputElement;
    for (const text of ["", "B", "B7"]) fireEvent.change(id, { target: { value: text } });
    expect(name.value).toBe("B7");
    fireEvent.change(name, { target: { value: "Mill board" } });
    fireEvent.change(id, { target: { value: "B8" } });
    expect(name.value).toBe("Mill board");
  });
  it("converts a typed unit to the contract unit", () => {
    render(<ElementDialog kind="loads" initial={rowsOf(network, "loads")[0]!} isNew={false} />);
    fireEvent.click(screen.getByRole("tab", { name: /Load Flow/ }));
    fireEvent.change(screen.getByLabelText("Unit of Active power P"), { target: { value: "kW" } });
    fireEvent.change(screen.getByLabelText(/^Active power P/), { target: { value: "1500" } });
    fireEvent.click(screen.getByRole("tab", { name: "JSON" }));
    expect(JSON.parse((screen.getByLabelText("The same element as stored") as HTMLTextAreaElement).value).p_mw).toBe(1.5);
  });
});

describe("diagram", () => {
  it("never draws two horizontal runs on one line", () => {
    const { symbols } = autoLayout(network), routes = [...routesOf(symbols, network, barsOf(autoLayout(network))).values()].flat();
    const runs = routes.filter((w) => w.points.length === 4).map((w) => ({ y: w.points[1]!.y, low: Math.min(w.points[1]!.x, w.points[2]!.x), high: Math.max(w.points[1]!.x, w.points[2]!.x) }));
    expect(runs.length).toBeGreaterThan(3);
    runs.forEach((a, i) => runs.slice(i + 1).forEach((b) => expect(a.y === b.y && a.low < b.high && b.low < a.high).toBe(false)));
  });
  it("fills a sheet with a large meshed network instead of one line", () => {
    const n = 150, ids = Array.from({ length: n }, (_, k) => `b${k}`), line = (a: number, b: number) => ({ id: `l${a}-${b}`, name: "line", from: { terminal: ids[a] }, to: { terminal: ids[b] } });
    const big = { ...network, ...Object.fromEntries(CLASSES.map((c) => [c.key, []])), terminals: ids.map((id) => ({ id, name: id, nominal_kv: 110 })),
      lines: ids.flatMap((_, k) => [...(k ? [line(Math.floor((k - 1) / 6), k)] : []), ...(k > 20 ? [line(k - 20, k)] : [])]),
      synchronous_machines: ids.filter((_, k) => k % 3 === 0).map((id, k) => ({ id: `g${k}`, name: "g", bus: { terminal: id }, control: k ? "voltage" : "slack" })) };
    const drawing = autoLayout(big as any), bars = drawing.symbols.filter((s) => s.symbol === "terminals"), box = boundsOf(drawing);
    expect(bars).toHaveLength(n);
    expect(box.w / box.h).toBeLessThan(5);
    bars.forEach((a, i) => bars.slice(i + 1).forEach((b) => expect(a.y === b.y && Math.abs(a.x - b.x) < reach(a) + reach(b)).toBe(false)));
  });
  it("moves a symbol without touching the study input", () => {
    const before = inputKey(bench.state.doc!, "normal", "load-flow");
    bench.move(new Set(["sym-T1"]), 100, 40);
    expect(bench.dirty).toBe(true);
    expect(inputKey(bench.state.doc!, "normal", "load-flow")).toBe(before);
  });
  it("undoes and redoes ten operations", () => {
    const states = [bench.state.doc];
    for (let k = 0; k < 10; k += 1) { bench.commit({ network: putRow(bench.state.doc!.network, "loads", { ...rowsOf(network, "loads")[0]!, p_mw: k + 20 }) }); states.push(bench.state.doc); }
    for (let k = 9; k >= 0; k -= 1) { bench.undo(); expect(bench.state.doc).toBe(states[k]); }
    for (let k = 1; k <= 10; k += 1) { bench.redo(); expect(bench.state.doc).toBe(states[k]); }
  });
  it("removes one symbol and keeps the element and its other symbols", () => {
    const first = bench.diagram!;
    bench.setDiagram({ ...first, symbols: [...first.symbols, { ...first.symbols.find((s) => s.id === "sym-T1")!, id: "again" }] });
    bench.deleteSymbols(["sym-T1"]);
    expect(bench.diagram!.symbols.filter((s) => s.element_id === "T1").map((s) => s.id)).toEqual(["again"]);
    expect(rowsOf(bench.state.doc!.network, "transformers_2w").some((t) => t.id === "T1")).toBe(true);
  });
  it("copies with new ids", () => {
    bench.select(["mill", "concentrator"]);
    bench.copy();
    bench.paste();
    const copy = rowsOf(bench.state.doc!.network, "loads").find((l) => l.id.startsWith("concentrator-"))!;
    expect(copy.bus.terminal).toMatch(/^mill-/);
    expect(rowsOf(bench.state.doc!.network, "terminals").some((t) => t.id === copy.bus.terminal)).toBe(true);
  });
});

describe("data", () => {
  const loads: Row[] = Array.from({ length: 20 }, (_, k) => ({ id: `L${k + 1}`, name: `L${k + 1}`, bus: { terminal: "mill" }, model: "constant_power", p_mw: 1, q_mvar: 0 }));
  const fields = fieldsOf("load"), order = loads.map((l) => l.id), at = fields.findIndex((f) => f.key === "p_mw");
  it("pastes twenty rows from CSV text", () => {
    const answer = pasteBlock(loads, order, fields, 0, at, parseBlock(loads.map((_, k) => `${k + 2}.5,"${k}"`).join("\r\n")));
    if (typeof answer === "string") throw new Error(answer);
    expect(answer.rows.map((r) => [r.p_mw, r.q_mvar])).toEqual(loads.map((_, k) => [k + 2.5, k]));
  });
  it("follows the shown order, so a sorted table changes the intended rows", () => {
    const answer = pasteBlock(loads, [...order].reverse(), fields, 0, at, [["9"], ["8"]]);
    expect(typeof answer !== "string" && answer.rows.filter((r) => r.p_mw !== 1).map((r) => [r.id, r.p_mw])).toEqual([["L19", 8], ["L20", 9]]);
  });
  it("changes nothing when one cell is wrong", () => {
    expect(pasteBlock(loads, order, fields, 0, at, [["2"], ["abc"]])).toMatch(/L2, Active power P/);
    expect(pasteBlock(loads, order, fields, 19, at, [["2"], ["3"]])).toMatch(/only 1 rows are left/);
  });
  it("keeps commas inside quotes and empty cells", () => { expect(parseBlock('a,"b, ""c""",,d\n')).toEqual([["a", 'b, "c"', "", "d"]]); });
  it("rejects text in a number field instead of storing it", () => {
    expect(parseField({ kind: "number", options: [] }, "12 MW")).toBeInstanceOf(Error);
    expect(parseField({ kind: "number", options: [] }, "")).toBeUndefined();
  });
  it("lists exactly the elements that use a type", () => {
    expect(whereUsed(network, "types.transformer_2w", rowsOf(network, "transformers_2w")[0]!.type_id).map((u) => u.row.id)).toEqual(["T1", "T2"]);
  });
  it("deletes what hangs on a terminal, with its scenario entries", () => {
    const { network: rest, removed } = removeElements(setOverride(network, "T1-out", "F1", "out_of_service", true), new Set(["mill"]));
    expect([...removed].sort()).toEqual(["F1", "F2", "concentrator", "mill", "pfc"]);
    expect(JSON.stringify(rest.scenarios)).not.toContain('"F1"');
  });
  it("stores operating changes in the active scenario and leaves the base data alone", () => {
    bench.setScenario("T1-out");
    bench.operate("F1", "out_of_service", true);
    expect(rowsOf(bench.state.doc!.network, "lines").find((l) => l.id === "F1")!.out_of_service).not.toBe(true);
    expect(bench.effective("F1", "out_of_service")).toMatchObject({ value: true, from: "scenario" });
  });
});

it("offers every option of the load flow command contract", () => {
  const schema = read("contracts/studies/load-flow-command.schema.json");
  const offered = ["schema_version", "id", "method", ...Object.values(OPTIONS).flat().map((o) => o.key)];
  expect(offered.sort()).toEqual(Object.keys(schema.properties).sort());
});

describe("a run and the answers of the service", () => {
  type Answer = { status?: number; body: unknown };
  const envelope = (run_id: string, command_id = "load-flow") => ({ run_id, command_id, study_case_id: "normal", lifecycle: "completed", convergence: "converged", limit_assessment: "passed", valid_result: true, diagnostics: [] });
  const stored = (run_id: string) => ({ envelope: envelope(run_id), result: null, trace: [], freshness: "current" });
  /** The service as a function of method and path; it may wait before it answers. */
  const service = (answer: (method: string, path: string) => Answer | Promise<Answer>) => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET", path = String(url).replace(/^.*\/api\/v1/, "");
      calls.push(`${method} ${path}`);
      const { status = 200, body } = await answer(method, path);
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }));
    return calls;
  };
  /** Each connection plays its own part: the events it gives before it is lost, or before the run finishes. */
  const connections = (...parts: string[][]) => {
    let opened = 0;
    vi.stubGlobal("EventSource", class {
      onmessage!: (m: { data: string }) => void; onerror!: () => void; close() { /* nothing is open */ }
      constructor() { const part = parts[Math.min(opened++, parts.length - 1)]!; setTimeout(() => { for (const type of part) this.onmessage({ data: JSON.stringify({ type }) }); if (!part.includes("finished")) this.onerror(); }, 0); }
    });
    return () => opened;
  };
  const later = <T,>() => { let done!: (value: T) => void; const promise = new Promise<T>((r) => { done = r; }); return { promise, done }; };
  const command = studies.commands.find((c: any) => !("study" in c) && !("fault_type" in c) && !("load_flow" in c)).id as string;
  const place = studies.cases.find((c: any) => c.command_ids.includes(command)).id as string;
  beforeEach(() => bench.set({ running: null, runs: [], messages: [], caseId: place, etags: { network: "1", diagrams: "1", studies: "1", solar: "1" } as any }));

  it("keeps the project that was chosen while the first one was still being found", async () => {
    const slow = later<Answer>(), opening = later<Answer>(), documentsOf = () => Object.fromEntries(Object.entries(documents()).map(([kind, data]) => [kind, { data, etag: "1" }]));
    let lists = 0, opened = 0;
    service((_, path) => {
      if (path === "/projects") return ++lists === 2 ? slow.promise : { body: { projects: ["first", "chosen"] } };
      if (path === "/capabilities") return { body: { load_flow_methods: [] } };
      if (path.endsWith("/runs")) return { body: { runs: [] } };
      if (path.startsWith("/projects/") && ++opened <= 2) return opening.promise; // the first project and the chosen one are both still on their way
      return { body: path.endsWith("validate") ? { diagnostics: [] } : { documents: documentsOf() } };
    });
    bench.set({ project: null, projects: [] } as any);
    const one = bench.start(), two = bench.start(); // React starts a page twice in development
    await vi.waitFor(() => expect(opened).toBe(1));
    const choice = bench.load("chosen");
    slow.done({ body: { projects: ["first", "chosen"] } });
    await new Promise((r) => setTimeout(r, 20));
    opening.done({ body: { documents: documentsOf() } });
    await Promise.all([one, two, choice]);
    expect(bench.state.project).toBe("chosen");
  });

  it.each([["newproject", true], ["import", true], ["shortcuts", true], ["cases", false], ["loadflow", false]])("dialog %s opened while a project loads: stays open %s", async (kind, stays) => {
    const slow = later<Answer>();
    service((_, path) => path === "/projects/other" ? slow.promise : { body: path.endsWith("/runs") ? { runs: [] } : { diagnostics: [] } });
    const loading = bench.load("other");
    bench.set({ dialog: { kind } as any });
    slow.done({ body: { documents: Object.fromEntries(Object.entries(documents()).map(([k, data]) => [k, { data, etag: "1" }])) } });
    await loading;
    expect(bench.state.project).toBe("other");
    expect(bench.state.dialog?.kind ?? null).toBe(stays ? kind : null); // a dialog about the old project must not act on the new one
  });

  const answers = () => Object.fromEntries(Object.entries(documents()).map(([k, data]) => [k, { data, etag: "1" }]));
  const change = () => { const row = rowsOf(bench.state.doc!.network, "loads")[0]!; bench.commit({ network: putRow(bench.state.doc!.network, "loads", { ...row, p_mw: 7.25 }) }); };
  it("does not load the open project again when it is chosen again", async () => {
    const calls = service(() => ({ body: { diagnostics: [] } }));
    bench.open("plant");
    change();
    await new Promise((r) => setTimeout(r, 20));
    expect(calls).toEqual([]);
    expect(bench.dirty).toBe(true);
  });
  it("asks before another project replaces an edit made while it was on its way", async () => {
    const slow = later<Answer>();
    service((_, path) => path === "/projects/other" ? slow.promise : { body: path.endsWith("/runs") ? { runs: [] } : { diagnostics: [] } });
    const loading = bench.load("other");
    change();
    slow.done({ body: { documents: answers() } });
    await loading;
    expect(bench.state.project).toBe("plant");
    expect(rowsOf(bench.state.doc!.network, "loads")[0]!.p_mw).toBe(7.25);
    expect(bench.state.dialog?.kind).toBe("unsaved");
    (bench.state.dialog as any).next(); // Discard changes
    await vi.waitFor(() => expect(bench.state.project).toBe("other"));
    expect(bench.dirty).toBe(false);
  });

  it.each([["cancel", "before"], ["cancel", "after"], ["save", "before"], ["save", "after"], ["discard", "before"], ["discard", "after"]])(
    "keeps the newest choice of project: %s, with the older project arriving %s the answer", async (reply, order) => {
      const slow = later<Answer>();
      service((_, path) => path === "/projects/other" ? slow.promise : { body: path.endsWith("/runs") ? { runs: [] } : path === "/projects/third" ? { documents: answers() } : { diagnostics: [], etag: "2" } });
      const loading = bench.load("other");
      change();
      bench.open("third");
      const asked = bench.state.dialog as any, arrive = async () => { slow.done({ body: { documents: answers() } }); await loading; };
      expect(asked.kind).toBe("unsaved");
      if (order === "before") { await arrive(); expect(bench.state.dialog).toBe(asked); }
      bench.set({ dialog: null });
      if (reply === "save") expect(await bench.save()).toBe(true);
      if (reply !== "cancel") asked.next();
      if (order === "after") await arrive();
      await vi.waitFor(() => expect(bench.state.project).toBe(reply === "cancel" ? "plant" : "third"));
      expect(bench.dirty).toBe(reply === "cancel");
      expect(bench.state.dialog).toBeNull();
    });
  it("finishes a save although another project was asked for and did not open", async () => {
    const slow = later<Answer>();
    service((method, path) => path === "/projects/other" ? { status: 404, body: { detail: "gone" } } : method === "PUT" ? slow.promise : { body: { diagnostics: [], runs: [] } });
    change();
    const saving = bench.save();
    await bench.load("other");
    slow.done({ body: { etag: "2", diagnostics: [] } });
    expect(await saving).toBe(true);
    expect([bench.state.saving, bench.dirty]).toEqual([false, false]);
  });

  it("follows a run again after the connection was lost, until its result is stored", async () => {
    let asked = 0;
    const opened = connections([], ["finished"]);
    service((method, path) => method === "POST" ? { status: 202, body: { run_id: "r1" } } : path.endsWith("/runs") ? { body: { runs: [] } } : ++asked === 1 ? { status: 404, body: { diagnostics: [] } } : { body: { ...stored("r1"), envelope: { ...envelope("r1"), study_case_id: place } } });
    await bench.run("load_flow");
    expect(opened()).toBe(2);
    expect(bench.state.running).toBeNull();
    expect(bench.state.shown?.envelope.run_id).toBe("r1");
    expect(bench.state.messages.filter((m) => m.text.includes("was lost")).length).toBe(1);
  }, 10_000);

  it("starts one run when the key is pressed twice", async () => {
    connections(["finished"]);
    const calls = service((method, path) => method === "POST" ? { status: 202, body: { run_id: "r1" } } : path.endsWith("/runs") ? { body: { runs: [] } } : { body: stored("r1") });
    await Promise.all([bench.run("load_flow"), bench.run("load_flow")]);
    expect(calls.filter((c) => c.startsWith("POST")).length).toBe(1);
  });

  it("calls a result stale when the network was edited while it was being saved", async () => {
    connections(["finished"]);
    const edit = (p_mw: number) => { const row = rowsOf(bench.state.doc!.network, "loads")[0]!; bench.commit({ network: putRow(bench.state.doc!.network, "loads", { ...row, p_mw }) }); };
    edit(1.25); // unsaved, so the run saves first
    service((method, path) => {
      if (method === "PUT") { if (path.endsWith("network")) edit(9.75); return { body: { etag: "2" } }; }
      return method === "POST" ? path.endsWith("validate") ? { body: { diagnostics: [] } } : { status: 202, body: { run_id: "r1" } } : path.endsWith("/runs") ? { body: { runs: [] } } : { body: { ...stored("r1"), envelope: { ...envelope("r1", command), study_case_id: place } } };
    });
    await bench.run("load_flow");
    expect(bench.state.shown?.envelope.run_id).toBe("r1");
    expect(bench.stale).toBe(true); // the service calculated with 1.25 MW, the screen shows 9.75 MW
  });

  it("shows the run that was chosen last, whichever answer comes first", async () => {
    const slow = later<Answer>();
    service((_, path) => path.endsWith("/old") ? slow.promise : { body: stored("new") });
    const first = bench.show({ ...envelope("old"), study_case_id: place } as any), second = bench.show({ ...envelope("new"), study_case_id: place } as any);
    await second;
    slow.done({ body: stored("old") });
    await first;
    expect(bench.state.shown?.envelope.run_id).toBe("new");
  });

  it("does not offer solved positions for a network that was edited meanwhile", async () => {
    const slow = later<Answer>();
    service((_, path) => path.endsWith("update-model") ? slow.promise : { body: { diagnostics: [] } });
    bench.set({ caseId: "maintenance", shown: { ...stored("r1"), key: null } as any });
    const asked = bench.previewUpdate(), row = rowsOf(bench.state.doc!.network, "loads")[0]!;
    bench.commit({ network: putRow(bench.state.doc!.network, "loads", { ...row, p_mw: 3.5 }) });
    slow.done({ body: { network, diff: [], not_stored: [] } });
    await asked;
    expect(bench.state.dialog).toBeNull();
    expect(bench.state.messages.at(-1)!.text).toContain("changed while");
  });

  it("never offers the solved positions of one study case for the scenario of another", async () => {
    const slow = later<Answer>();
    const two = { ...network, scenarios: [...network.scenarios, { id: "other", name: "Other", overrides: [] }] } as Network;
    const cases = [...studies.cases, { ...studies.cases.find((c: any) => c.id === "maintenance"), id: "second", scenario_id: "other" }];
    bench.commit({ network: two, studies: { ...studies, cases } });
    bench.set({ caseId: "maintenance", shown: { ...stored("r1"), key: null } as any });
    service((_, path) => path.endsWith("update-model") ? slow.promise : { body: path.endsWith("/runs") ? { runs: [] } : { diagnostics: [] } });
    const asked = bench.previewUpdate();
    bench.activateCase("second");
    slow.done({ body: { network: two, diff: [{ element_id: "T2", field: "tap_position", before: 0, after: -3 }], not_stored: [] } });
    await asked;
    expect(bench.state.dialog).toBeNull();
    expect(bench.state.messages.at(-1)!.text).toContain("changed while");
  });

  it("writes solved positions into the network on the screen, so unsaved edits of other scenarios stay", async () => {
    const edited = { ...network, scenarios: [...network.scenarios, { id: "new", name: "New", overrides: [] }] } as Network;
    bench.commit({ network: edited });
    bench.set({ caseId: "maintenance", shown: { ...stored("r1"), key: null } as any });
    service((_, path) => ({ body: path.endsWith("update-model") ? { network, diff: [{ element_id: "T2", field: "tap_position", before: 0, after: -3 }], not_stored: [] } : { diagnostics: [] } }));
    await bench.previewUpdate();
    const { scenarios } = (bench.state.dialog as any).network;
    expect(scenarios.map((s: any) => s.id)).toEqual([...network.scenarios.map((s: any) => s.id), "new"]);
    expect(scenarios[0].overrides).toContainEqual({ element_id: "T2", fields: { tap_position: -3 } });
  });

  it("does not add an element whose dialog was cancelled during the check", async () => {
    const slow = later<Answer>();
    service(() => slow.promise);
    const before = bench.state.doc;
    const { unmount } = render(<ElementDialog kind="loads" initial={{ id: "late", name: "late", bus: { terminal: "mill" }, model: "constant_power", p_mw: 1, q_mvar: 0 }} isNew />);
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    unmount();
    slow.done({ body: { diagnostics: [] } });
    await new Promise((r) => setTimeout(r, 20));
    expect(bench.state.doc).toBe(before);
  });
});
