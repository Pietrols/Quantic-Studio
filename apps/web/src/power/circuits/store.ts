/** What the circuit screens hold beside the document: selection, the catalogue, ports and the messages of the check. The document itself lives in the workbench. */
import { useSyncExternalStore } from "react";
import { api, ApiError, follow, type CircuitRun, type Diagnostic, type Envelope, type Meter, type Same } from "../api";
import { bench, describe } from "../store";
import { arrange, boxOf, freePlace, shapeOf, snap, type Point } from "./geometry";
import { referenceOf, type Style } from "./parts";
import { EMPTY_CIRCUITS, METERS, addElement, addSheet, inputKey, joinBus, nameNet, nodeAt, renameAll, renumbered, showNet, clip, connect, copyCircuit, endKey, freshId, fromFile, lostWires, newCircuit, paste, place, put, removeParts, replaceElement, sheetOf, systemOf, type Circuit, type CircuitsDoc, type Clip, type Element, type End, type Kind, type Port, type PortKind, type Sym, type System } from "./model";

export type CircuitDialog = { kind: "element"; id: string; field?: string } | { kind: "connect"; from: End | null } | { kind: "new" } | { kind: "rename" } | { kind: "remove" } | { kind: "parameters" } | { kind: "solver"; field?: string } | { kind: "import" } | { kind: "net"; ends: End[] } | { kind: "bus" } | { kind: "sheet" } | { kind: "bill" };
export type Problem = Diagnostic & { element: string | null; field: string };
export type Listed = { envelope: Envelope; freshness: string };
export type Shown = { circuit: string; run: CircuitRun };
export type Study = "transient" | "operating_point" | "ac";
export const STUDY: Record<Study, string> = { transient: "over time", operating_point: "at rest", ac: "over the frequency" };
type State = {
  circuitId: string; selected: string[]; wires: string[]; dialog: CircuitDialog | null; path: string[]; style: Style; kinds: Kind[]; ports: Record<string, Port[]>; placing: string | null;
  problems: Record<string, Diagnostic[]>; form: Diagnostic[]; checked: CircuitsDoc | null; checking: boolean; focus: { id: string; tick: number } | null; said: string;
  page: "sheet" | "results" | "instruments"; meters: Shown | null; latest: Record<string, { run: string; meter: Meter }>; running: { id: string; circuit: string; state: string; done: number; cancelling: boolean } | null; runs: Record<string, Listed[]>; keys: Record<string, string | null>; shown: Shown | null; beside: Shown | null; axes: Record<string, Record<string, number>>;
};
/** The style of the symbols belongs to the reader and not to the project. */
function savedStyle(): Style { try { return localStorage.getItem("quantic.circuit.style") === "ansi" ? "ansi" : "iec"; } catch { return "iec"; } }
const START: State = { circuitId: "", selected: [], wires: [], dialog: null, path: [], style: savedStyle(), kinds: [], ports: {}, placing: null, problems: {}, form: [], checked: null, checking: false, focus: null, said: "", page: "sheet", meters: null, latest: {}, running: null, runs: {}, keys: {}, shown: null, beside: null, axes: {} };
const UNKNOWN: Kind = { type: "", title: "Unknown element", group: "", signal: false, ports: [], shaped: false, fields: [], equation: "", fidelity: "" };

/** The block of this sheet that a message speaks of, and its field. Messages about a block inside a subsystem belong to the subsystem here. */
export function placeOf(c: Circuit, d: Diagnostic, path: string[] = []): { element: string | null; field: string } {
  const ref = d.element_ref, s = systemOf(c, systemAt(c, path) ?? undefined);
  if (!ref) return { element: null, field: "" };
  const field = ref.field?.replace(/^parameters\./, "") ?? "", parts = ref.element_id.split("/"), here = [c.model.root_system, ...path], full = parts[0] === c.model.root_system && parts.length > 1;
  if (ref.element_type === "lines") { const line = s.lines?.find((l) => l.id === ref.element_id); return { element: line?.from.element ?? null, field: "" }; }
  if (ref.element_type === "nodes") { const node = s.nodes?.find((n) => n.id === parts[parts.length - 1]); return { element: node?.terminals[0]?.element ?? null, field: "" }; }
  if (!full) return { element: s.elements.some((e) => e.id === ref.element_id) ? ref.element_id : null, field };
  // A path from the first sheet. What lies outside this sheet has no place here.
  const id = here.every((name, k) => parts[k] === name) ? parts[here.length] : undefined, inside = parts.length > here.length + 1;
  return { element: id !== undefined && s.elements.some((e) => e.id === id) ? id : null, field: inside ? "" : field };
}
/** The system at the end of a path of blocks, or null when the path is no longer there. */
export function systemAt(c: Circuit, path: string[]): string | null {
  let at: string | null = c.model.root_system;
  for (const id of path) at = systemOf(c, at!)?.elements.find((e) => e.id === id)?.system ?? null;
  return at !== null && c.model.systems.some((s) => s.id === at) ? at : null;
}

class Circuits {
  state = START;
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private of: string | null = null;
  private held: Clip | null = null;
  private loading = false;
  private starting = false;
  private opened = 0;
  private metered = 0;
  private asked = new Map<string, number>();
  subscribe = (l: () => void) => { this.listeners.add(l); return () => { this.listeners.delete(l); }; };
  set(next: Partial<State>) { this.state = { ...this.state, ...next }; this.listeners.forEach((l) => l()); }
  get doc(): CircuitsDoc { return bench.state.doc?.circuits ?? EMPTY_CIRCUITS; }
  get circuit(): Circuit | undefined { return this.doc.circuits.find((c) => c.model.model_id === this.state.circuitId) ?? this.doc.circuits[0]; }
  get id() { return this.circuit?.model.model_id ?? ""; }
  /** Blocks that lead to the sheet on the screen. Undo can take a sheet away: then the last one that is left is shown. */
  get path(): string[] { const c = this.circuit; let p = this.state.path; while (c && p.length && systemAt(c, p) === null) p = p.slice(0, -1); return p; }
  get system() { return systemAt(this.circuit!, this.path)!; }
  get sheet(): System { return systemOf(this.circuit!, this.system); }
  /** Read aloud by a screen reader: what a key press did. */
  say(said: string) { this.set({ said }); }
  complain(error: unknown) {
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 0) bench.set({ online: false });
    for (const d of error.diagnostics) bench.say("error", describe(d));
  }

  /** Another project: forget all that belonged to the last one. */
  enter(project: string) {
    if (this.of === project) return;
    this.of = project;
    this.set({ ...START, kinds: this.state.kinds, ports: this.state.ports, style: this.state.style });
  }
  async loadKinds() {
    if (this.state.kinds.length || this.loading) return;
    this.loading = true;
    try { this.set({ kinds: (await api.circuits.elements()).elements }); } catch (e) { this.complain(e); } finally { this.loading = false; }
  }
  kind(type: string): Kind { return this.state.kinds.find((k) => k.type === type) ?? UNKNOWN; }
  titleOf(e: Element) { return this.kind(e.type).title; }
  /** Ports of an element. When they follow from its fields the service was asked for them; until it answers, those of the catalogue are shown. */
  ports(e: Element): Port[] { const k = this.kind(e.type); return (k.shaped || e.type === "subsystem" ? this.state.ports[shapeKey(e)] : undefined) ?? k.ports; }
  /** Asks for ports that are not known yet. */
  async learn(e: Element): Promise<Port[]> {
    const key = shapeKey(e), k = this.kind(e.type);
    if (!k.shaped || this.state.ports[key]) return this.ports(e);
    const { ports } = await api.circuits.ports(this.circuit!.model, [e]);
    this.set({ ports: { ...this.state.ports, [key]: ports[0]! } });
    return ports[0]!;
  }

  // The drawing ------------------------------------------------------------------------------
  /** Symbols of the sheet. Elements without a place in the file get one here, and keep it from the next change on. */
  symbols(c = this.circuit!): Sym[] {
    const s = systemOf(c, this.system), have = sheetOf(c, this.system).symbols;
    return have.length === s.elements.length ? have : arrange(s, have, (e) => shapeOf(e, this.ports(e), this.titleOf(e)));
  }
  /** Every change is one step of undo in the workbench. */
  edit(next: Circuit, more: Partial<State> = {}, key?: string) {
    const c = this.circuit!, here = this.system;
    const full = !next.model.systems.some((s) => s.id === here) || sheetOf(next, here).symbols.length === systemOf(next, here).elements.length ? next : place(next, here, this.symbols(next));
    this.set({ ...more });
    bench.commit({ circuits: put(this.doc, c.model.model_id, full) }, {}, key);
  }
  /** The circuit with a place for every element, as the base of a change. */
  private base(): Circuit { const c = this.circuit!; return sheetOf(c, this.system).symbols.length === this.sheet.elements.length ? c : place(c, this.system, this.symbols(c)); }
  boxes() { const by = new Map(this.sheet.elements.map((e) => [e.id, e])); return this.symbols().flatMap((x) => { const e = by.get(x.element); return e ? [boxOf(e, this.ports(e), x, this.titleOf(e))] : []; }); }
  add(type: string, at: Point, exact = false) {
    const c = this.base(), k = this.kind(type), size = shapeOf({ id: type, type }, k.ports, k.title), p = exact ? { x: snap(at.x), y: snap(at.y) } : freePlace(at, this.boxes(), size);
    const letter = referenceOf(type, k.group), added = addElement(c, this.system, type, p.x, p.y, { ...(letter ? { id: `${letter}1` } : {}), ...(k.typical ? { parameters: { ...k.typical } } : {}) }), id = added.id;
    let circuit = added.circuit;
    // The methods for signals do not solve circuits, so the first part brings one that does.
    if (k.ports.some((x) => x.kind === "electrical" || x.kind === "rotational") && !["trapezoidal", "gear2"].includes(circuit.model.solver.method)) {
      const { step_s, relative_tolerance, absolute_tolerance, refine, ...solver } = circuit.model.solver;
      circuit = { ...circuit, model: { ...circuit.model, solver: { ...solver, method: "trapezoidal" } } };
      bench.say("info", `${c.model.name}: the method of the run is now trapezoidal, which solves circuits. Settings of the run changes it`);
    }
    this.edit(circuit, { selected: [id], wires: [], placing: null, focus: { id, tick: (this.state.focus?.tick ?? 0) + 1 } });
    this.say(`${k.title} ${id} placed`);
  }
  /** Where the keyboard puts the next block: to the right of the chosen one, or of everything. */
  nextPlace(): Point {
    const chosen = this.symbols().find((x) => x.element === this.state.selected[0]), boxes = this.boxes(), e = this.sheet.elements.find((x) => x.id === chosen?.element);
    if (chosen && e) { const b = boxOf(e, this.ports(e), chosen, this.titleOf(e)); return { x: b.x + b.w + 90, y: chosen.y }; }
    return boxes.length ? { x: Math.max(...boxes.map((b) => b.x + b.w)) + 80, y: 0 } : { x: 0, y: 0 };
  }
  join(a: End & { kind: PortKind }, b: End & { kind: PortKind }): string | null {
    const next = connect(this.base(), this.system, a, b);
    if (typeof next === "string") { bench.say("warning", next); this.say(next); return next; }
    const [from, to] = a.kind === "input" ? [b, a] : [a, b];
    this.edit(next, { wires: [endKey(to)], selected: [] });
    this.say(`${from.element} joined to ${to.port} of ${to.element}`);
    return null;
  }
  /** Names the net at a terminal, and says whether it is drawn as labels. Gives the reason when that is not possible. */
  net(end: End & { kind: PortKind }, name: string, labels: boolean): string | null {
    const next = nameNet(this.base(), this.system, end, name);
    if (typeof next === "string") return next;
    const id = nodeAt(systemOf(next, this.system), end)?.id;
    this.edit(id ? showNet(next, this.system, id, labels) : next, { dialog: null });
    this.say(id ? `Net ${id} at ${end.element}` : `No net at ${end.element}`);
    return null;
  }
  bus(a: End[], b: End[], kind: PortKind, name: string): string | null {
    const next = joinBus(this.base(), this.system, a, b, kind, name);
    if (typeof next === "string") return next;
    this.edit(next, { dialog: null });
    this.say(`${Math.min(a.length, b.length)} nets from ${a[0]!.element} to ${b[0]!.element}`);
    return null;
  }
  /** New reference numbers for this sheet. */
  renumber() {
    const c = this.base(), types = new Map(this.sheet.elements.map((e) => [e.id, e.type])), names = renumbered(sheetOf(c, this.system).symbols, (id) => { const type = types.get(id)!; return referenceOf(type, this.kind(type).group); });
    if (names.size) this.edit(renameAll(c, this.system, names, [c.model.root_system, ...this.path].join("/")), { selected: this.state.selected.map((s) => names.get(s) ?? s), wires: [] });
    bench.say("info", names.size ? `Numbered anew: ${[...names].slice(0, 12).map(([a, b]) => `${a} is now ${b}`).join(", ")}${names.size > 12 ? ` and ${names.size - 12} more` : ""}` : "The numbers are in order already");
  }
  style(style: Style) { this.set({ style }); try { localStorage.setItem("quantic.circuit.style", style); } catch { /* a private window keeps it for this visit */ } }
  /** Another sheet of the same circuit. */
  open(path: string[]) { this.set({ path, selected: [], wires: [], placing: null }); }
  enterSheet(id: string) { if (this.sheet.elements.find((e) => e.id === id)?.system) { this.open([...this.path, id]); this.say(`Sheet ${id}`); } }
  addSheet(name: string) {
    const c = this.base(), at = this.nextPlace(), { circuit, id } = addSheet(c, this.system, name, snap(at.x), snap(at.y));
    this.edit(circuit, { selected: [id], wires: [], dialog: null, focus: { id, tick: (this.state.focus?.tick ?? 0) + 1 } });
  }
  move(ids: Set<string>, dx: number, dy: number, key?: string) {
    if (!dx && !dy) return;
    const c = this.base();
    this.edit(place(c, this.system, sheetOf(c, this.system).symbols.filter((x) => ids.has(x.element)).map((x) => ({ ...x, x: snap(x.x + dx), y: snap(x.y + dy) }))), {}, key);
  }
  turn(what: "rotate" | "mirror", ids = this.state.selected) {
    if (!ids.length) return;
    const c = this.base(), set = new Set(ids);
    this.edit(place(c, this.system, sheetOf(c, this.system).symbols.filter((x) => set.has(x.element)).map((x) => what === "mirror" ? { ...x, mirrored: !x.mirrored } : { ...x, rotation: (((x.rotation ?? 0) + 90) % 360) as 0 })));
    this.say(`${ids.join(", ")} ${what === "mirror" ? "mirrored" : "turned"}`);
  }
  remove() {
    const { selected, wires } = this.state;
    if (!selected.length && !wires.length) return;
    this.edit(removeParts(this.base(), this.system, new Set(selected), new Set(wires)), { selected: [], wires: [] });
    this.say(`Deleted ${[...selected, ...wires.map((w) => `line to ${w}`)].join(", ")}. Undo brings it back`);
  }
  copy() {
    if (!this.circuit || !this.state.selected.length) return;
    this.held = clip(this.circuit, this.system, new Set(this.state.selected), this.symbols());
    this.say(`Copied ${this.held.elements.length} block${this.held.elements.length === 1 ? "" : "s"}`);
  }
  paste() {
    if (!this.circuit || !this.held?.elements.length) return;
    const { circuit, ids } = paste(this.base(), this.system, this.held, 40, 60);
    // Pasting again goes on from the last copy.
    this.held = { ...this.held, symbols: this.held.symbols.map((s) => ({ ...s, x: s.x + 40, y: s.y + 60 })) };
    this.edit(circuit, { selected: ids, wires: [], focus: { id: ids[0]!, tick: (this.state.focus?.tick ?? 0) + 1 } });
    this.say(`Pasted ${ids.join(", ")}`);
  }
  /** New fields or a new name for an element. Gives back the lines that would be lost; nothing is changed then, until `sure`. */
  replace(id: string, next: Element, ports: Port[], sure = false): End[] {
    const c = this.base(), lost = lostWires(c, this.system, id, ports);
    if (lost.length && !sure) return lost;
    this.edit(replaceElement(c, this.system, id, next, ports), { selected: this.state.selected.map((s) => (s === id ? next.id : s)), dialog: null, focus: { id: next.id, tick: (this.state.focus?.tick ?? 0) + 1 } });
    return [];
  }

  // Circuits of the project --------------------------------------------------------------------
  choose(id: string) { this.set({ circuitId: id, selected: [], wires: [], placing: null, dialog: null, path: [], shown: null, beside: null, meters: null, latest: {} }); bench.set({ view: "circuits" }); }
  private insert(c: Circuit) { bench.commit({ circuits: { ...this.doc, circuits: [...this.doc.circuits, c] } }, { view: "circuits" }); this.choose(c.model.model_id); }
  create(name: string) { this.insert(newCircuit(this.doc, name)); }
  duplicate() { if (this.circuit) this.insert(copyCircuit(this.doc, this.circuit)); }
  /** Reads a model from a file. The service looks at it before it joins the project. */
  async import(text: string) {
    const c = fromFile(this.doc, JSON.parse(text)), next = { ...this.doc, circuits: [...this.doc.circuits, c] }, before = bench.state.doc;
    const { diagnostics } = await api.validate(bench.state.project!, "circuits", next);
    if (diagnostics.length) throw new ApiError(422, diagnostics.slice(0, 12));
    if (bench.state.doc !== before) throw new Error("The project changed while the file was read. Try again");
    this.insert(c);
  }
  rename(name: string) { const c = this.circuit!; this.edit({ ...c, model: { ...c.model, name } }, { dialog: null }); }
  removeCircuit() {
    const c = this.circuit!;
    bench.commit({ circuits: put(this.doc, c.model.model_id, null) });
    this.set({ dialog: null, selected: [], wires: [], circuitId: "" });
    bench.say("info", `Circuit ${c.model.name} deleted. Undo brings it back`);
  }
  editModel(change: Partial<Circuit["model"]>) { const c = this.circuit!; this.edit({ ...c, model: { ...c.model, ...change } }, { dialog: null }); }

  // The check -----------------------------------------------------------------------------------
  /** Form and every circuit of the document on the screen, a moment after the last change. */
  check(delay = 400) {
    clearTimeout(this.timer);
    const doc = this.doc, project = bench.state.project;
    if (!project || this.state.checked === doc) { if (this.state.checking) this.set({ checking: false }); return; }
    this.set({ checking: true });
    this.timer = setTimeout(async () => {
      try {
        const { circuits, diagnostics } = await api.circuits.check(project, doc);
        if (doc !== this.doc || project !== bench.state.project) return;
        const ports = { ...this.state.ports };
        for (const c of circuits) for (const system of doc.circuits.find((x) => x.model.model_id === c.id)?.model.systems ?? []) for (const e of system.elements) { const p = c.ports[system.id]?.[e.id]; if (p?.length) ports[shapeKey(e)] = p; }
        this.set({ ports, problems: Object.fromEntries(circuits.map((c) => [c.id, c.diagnostics])), form: diagnostics, checked: doc, checking: false });
      } catch (e) {
        if (doc === this.doc) this.set({ checking: false });
        if (e instanceof ApiError && e.status === 0) bench.set({ online: false }); else this.complain(e);
      }
    }, delay);
  }
  get problems(): Problem[] { const c = this.circuit; return c ? [...this.state.form, ...(this.state.problems[c.model.model_id] ?? [])].map((d) => ({ ...d, ...placeOf(c, d, this.path) })) : []; }
  get faults() { return this.problems.filter((p) => p.severity === "error").length; }
  get verdict() {
    const all = this.problems.length, bad = this.faults, text = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
    return bad ? `${text(bad, "problem")}${all > bad ? ` and ${text(all - bad, "warning")}` : ""}` : `Complete: this circuit can run${all ? `, with ${text(all, "warning")}` : ""}`;
  }
  /** Leads to the field that a message speaks of. */
  goTo(p: Problem) {
    const parts = p.element_ref?.element_id.split("/") ?? [], c = this.circuit!;
    if (!p.element && parts[0] === c.model.root_system && parts.length > 1) {
      // On another sheet: open it first.
      const path = parts.slice(1, -1), place = systemAt(c, path) ? placeOf(c, p, path) : null;
      if (place?.element) { this.open(path); this.goTo({ ...p, ...place }); return; }
    }
    if (p.element) {
      const known = this.kind(this.sheet.elements.find((e) => e.id === p.element)!.type).fields.some((f) => f.name === p.field);
      this.set({ selected: [p.element], wires: [], focus: { id: p.element, tick: (this.state.focus?.tick ?? 0) + 1 }, dialog: known ? { kind: "element", id: p.element, field: p.field } : null });
    }
    else if (p.element_ref?.element_type === "solver") this.set({ dialog: { kind: "solver", field: p.field } });
    else if (p.element_ref?.element_type === "parameters") this.set({ dialog: { kind: "parameters" } });
    bench.set({ view: "circuits" });
  }
  // Runs ------------------------------------------------------------------------------------------
  /** Follows a job to its stored end. Null when another project was opened meanwhile. */
  private async finished<T>(run_id: string, ask: () => Promise<T>): Promise<T | null> {
    const project = bench.state.project!, still = () => project === bench.state.project, mine = () => still() && this.state.running?.id === run_id;
    try {
      return await follow(project, run_id, (event) => {
        if (!mine()) return;
        if (event.type === "state") this.set({ running: { ...this.state.running!, state: event.state } });
        if (event.type === "progress" && event.done !== this.state.running!.done) this.set({ running: { ...this.state.running!, done: event.done } });
      }, ask, still);
    } finally { if (mine()) this.set({ running: null }); }
  }
  isMeter(type: string) { return METERS.has(type); }
  /** `stay`: the page stays as it is, because the readings are what was asked for. */
  async run(study: Study = "transient", stay = study !== "transient") {
    if (this.state.running || this.starting || !this.circuit) return;      // a second key press while the first one saves or starts
    this.starting = true;
    try { await this.begin(this.id, study, stay); } catch (e) { this.complain(e); } finally { this.starting = false; }
  }
  private async begin(circuit: string, study: Study, stay: boolean) {
    if (bench.dirty && !(await bench.save())) return;
    const project = bench.state.project!, name = this.circuit!.model.name;
    if (this.id !== circuit) return;
    const { run_id } = await api.circuits.run(project, circuit, bench.state.etags.circuits, study);
    if (project !== bench.state.project) return;
    this.set({ running: { id: run_id, circuit, state: "queued", done: 0, cancelling: false } });
    this.starting = false;
    const found = await this.finished(run_id, () => api.circuits.result(project, circuit, run_id));
    if (!found) return;
    await this.refreshRuns(circuit);
    if (project !== bench.state.project) return;
    this.opened += 1;
    const e = found.envelope, before = this.state.shown;
    // The run before stays beside the new one when the user compares.
    if (this.id === circuit && found.result && e.lifecycle === "completed") this.metered += 1;          // readings that are still on their way are older
    if (this.id === circuit && found.result && e.lifecycle === "completed") this.set({ meters: { circuit, run: found }, latest: this.newer(found) });
    if (this.id === circuit && found.waveforms) this.set({ ...(stay ? {} : { page: "results" as const }), shown: { circuit, run: found }, ...(this.state.beside && before?.circuit === circuit ? { beside: before } : {}) });
    for (const d of e.diagnostics) bench.say(d.severity === "error" ? "error" : d.severity === "warning" ? "warning" : "info", describe(d), null, () => { this.choose(circuit); this.goTo({ ...d, ...placeOf(this.circuit!, d) }); });
    bench.say(e.valid_result ? "info" : e.lifecycle === "cancelled" ? "warning" : "error", `${name}: ${outcome(e)}`);
    this.say(outcome(e));
  }
  async cancel() {
    const { running } = this.state;
    if (!running) return;
    this.set({ running: { ...running, cancelling: true } });
    try { await api.cancel(bench.state.project!, running.id); } catch (e) { this.complain(e); }
  }
  /** Calculates a stored run again from its own copy of the model and compares every number. */
  async replay(circuit: string, run: string): Promise<Same | null> {
    if (this.state.running || this.starting) return null;
    this.starting = true;
    let found: Awaited<ReturnType<typeof api.circuits.replay>> | null;
    try {
      const project = bench.state.project!, { run_id } = await api.circuits.startReplay(project, circuit, run);
      if (project !== bench.state.project) return null;
      this.set({ running: { id: run_id, circuit, state: "queued", done: 0, cancelling: false } });
      found = await this.finished(run_id, () => api.circuits.replay(project, run_id));
    } finally { this.starting = false; }
    if (found && !found.result) throw new ApiError(409, found.envelope.diagnostics.length ? found.envelope.diagnostics : [{ code: "CANCELLED", message: "The run was cancelled", severity: "error", element_ref: null }]);
    return found?.result ?? null;
  }
  /** The readings of a stored run, for the page of the instruments. */
  async readMeters(run: string) {
    const project = bench.state.project!, circuit = this.id, turn = (this.metered += 1);
    try {
      const found = await api.circuits.result(project, circuit, run);
      if (project === bench.state.project && circuit === this.id && turn === this.metered) this.set({ meters: { circuit, run: found } });
    } catch (e) { this.complain(e); }
  }
  /** The sheet shows the newest reading of every instrument: a Bode plotter keeps its curve when the voltmeter is read at rest. */
  private newer(found: CircuitRun) { return { ...this.state.latest, ...Object.fromEntries(((found.result?.values?.instruments ?? []) as Meter[]).map((meter) => [meter.element, { run: found.envelope.run_id, meter }])) }; }
  /** After opening a circuit: the newest run of each study, the older ones first. */
  async loadMeters(runs: Listed[]) {
    const project = bench.state.project!, circuit = this.id, turn = (this.metered += 1), good = runs.filter((r) => r.envelope.lifecycle === "completed" && r.envelope.valid_result);
    const ids = (Object.keys(STUDY) as Study[]).flatMap((s) => good.find((r) => r.envelope.command_id === s)?.envelope.run_id ?? []).sort();
    try {
      for (const run of ids) {
        const found = await api.circuits.result(project, circuit, run);
        if (project !== bench.state.project || circuit !== this.id || turn !== this.metered) return;
        this.set({ latest: this.newer(found), ...(run === ids[ids.length - 1] ? { meters: { circuit, run: found } } : {}) });
      }
    } catch (e) { this.complain(e); }
  }
  /** What the instrument with this name on the sheet shows, and whether the circuit is still the one that was measured. */
  meter(id: string): { meter: Meter; fresh: boolean } | null {
    const found = this.circuit && this.state.latest[[this.circuit.model.root_system, ...this.path, id].join("/")];
    return found ? { meter: found.meter, fresh: this.fresh(this.id, found.run) } : null;
  }
  async show(run: string, where: "shown" | "beside" = "shown") {
    const project = bench.state.project!, circuit = this.id, turn = (this.opened += 1);
    try {
      const found = await api.circuits.result(project, circuit, run);
      if (project === bench.state.project && circuit === this.id && turn === this.opened) this.set({ page: "results", [where]: { circuit, run: found } });
    } catch (e) { this.complain(e); }
  }
  /** Whether a run still belongs to the circuit on the screen, saved or not. */
  fresh(circuit: string, run: string) { const key = this.state.keys[run], c = this.doc.circuits.find((x) => x.model.model_id === circuit); return !!key && !!c && key === inputKey(c.model); }
  async refreshRuns(circuit = this.id) {
    const project = bench.state.project, place = `${project}/${circuit}`, turn = (this.asked.get(place) ?? 0) + 1, saved = bench.state.saved?.circuits.circuits.find((c) => c.model.model_id === circuit);
    if (!project || !saved) return;
    this.asked.set(place, turn);
    try {
      const { runs } = await api.circuits.runs(project, circuit);
      if (project !== bench.state.project || this.asked.get(place) !== turn) return;    // only the last question counts
      const key = inputKey(saved.model);
      this.set({ runs: { ...this.state.runs, [circuit]: runs }, keys: { ...this.state.keys, ...Object.fromEntries(runs.map((r) => [r.envelope.run_id, r.freshness === "current" ? key : null])) } });
    } catch (e) { if (!(e instanceof ApiError && e.status === 404)) this.complain(e); }
  }
  /** All problems of the circuit as lines of the output window. */
  tellProblems() {
    const c = this.circuit;
    if (!c) return;
    for (const p of this.problems) bench.say(p.severity === "error" ? "error" : "warning", describe(p), null, () => this.goTo(p));
    bench.say("info", this.state.checking || this.state.checked !== this.doc ? "The check is still running" : `${c.model.name}: ${this.verdict}`);
  }
}
export const when = (id: string) => { const m = /(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z/.exec(id); return m ? new Date(Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!, +m[6]!)).toLocaleString("en-GB") : id; };
export function outcome(e: Envelope) {
  if (e.lifecycle !== "completed") return e.lifecycle;
  if (e.command_id === "transient") return e.valid_result ? "run completed" : "stopped before the end";
  return e.valid_result ? "measured" : "no reading";
}
/** Ports depend on the type and the fields only, so an answer stays right through undo and redo. */
export const shapeKey = (e: Element) => `${e.type}|${e.system ?? ""}|${JSON.stringify(e.parameters ?? {})}`;
export const freshElementId = (c: Circuit, wish: string) => freshId(new Set(systemOf(c, circ.system).elements.map((e) => e.id)), wish);
export const circ = new Circuits();
export function useCircuits() {
  useSyncExternalStore(circ.subscribe, () => circ.state);
  useSyncExternalStore(bench.subscribe, () => bench.state);
  return circ;
}
