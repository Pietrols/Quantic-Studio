/** Workbench state. Documents are immutable values, so undo restores model, diagram and result state together. */
import type { Part } from "./plant/PartDialog";
import { useSyncExternalStore } from "react";
import { api, ApiError, follow, type Diagnostic, type Documents, type Envelope, type Kind, type Method, type RunEvent, type StoredRun } from "./api";
import { autoLayout, makeSymbol, placeFor, snap, withConnections, type Diagram, type Sym } from "./diagram/layout";
import { CLASSES, CONTROLLERS, allIds, classOf, find, freshId, putRow, removeElements, rowsOf, scenarioValue, setOverride, terminalsOf, type Network, type Row } from "./model";
import { EMPTY_AUTOMATION, SHAPE } from "./automation/model";
import { EMPTY_CIRCUITS } from "./circuits/model";
import { EMPTY_SOLAR } from "./solar/model";

export type Message = { id: number; time: string; severity: "info" | "warning" | "error"; text: string; element: string | null; go?: (() => void) | undefined };
export type Shown = StoredRun & { key: string | null };
export type DialogState =
  | { kind: "element"; key: string; row: Row; isNew: boolean; at?: { x: number; y: number } }
  | { kind: "delete"; ids: string[]; symbols: string[] }
  | { kind: "cases" | "scenarios" | "loadflow" | "contingency" | "shortcircuit" | "boxes" | "shortcuts" | "newproject" | "import" }
  | { kind: "unsaved"; next: () => void }
  | { kind: "imported"; project: string; report: Diagnostic[] }
  | { kind: "conflict"; which: Kind }
  | { kind: "library"; group?: string }
  | { kind: "plant"; study: PlantStudy; /** one relay or fault, opened from the drawing */ part?: Part }
  | { kind: "update"; network: Network; diff: { element_id: string; field: string; before: unknown; after: unknown }[]; not_stored: string[] };
export type Running = { id: string; command: string; state: string; done: number; total: number; text: string; cancelling: boolean };
export type View = "diagram" | "data" | "results" | "solar" | "automation" | "circuits";

type State = {
  projects: string[]; methods: Method[]; online: boolean; project: string | null;
  doc: Documents | null; saved: Documents | null; etags: Record<Kind, string>;
  past: Documents[]; future: Documents[]; selection: string[]; caseId: string; diagramId: string;
  view: View; dataClass: string; tool: string | null; picked: string[]; dialog: DialogState | null;
  running: Running | null; shown: Shown | null; runs: { envelope: Envelope; freshness: string }[];
  messages: Message[]; problems: Diagnostic[]; saving: boolean; focus: { id: string; tick: number } | null;
  /** the fault whose order of tripping the drawing shows */ faultId: string | null;
};
const KINDS: Kind[] = ["network", "diagrams", "studies", "solar", "automation", "circuits"];
const EMPTY: State = {
  projects: [], methods: [], online: true, project: null, doc: null, saved: null, etags: { network: "", diagrams: "", studies: "", solar: "", automation: "", circuits: "" }, past: [], future: [], selection: [],
  caseId: "", diagramId: "", view: "diagram", dataClass: "terminals", tool: null, picked: [], dialog: null, running: null, shown: null, runs: [], messages: [], problems: [],
  saving: false, focus: null, faultId: null,
};
/** Dialogs that say nothing about the open project. One that the user opened while a project was still loading stays open. */
const FREE = new Set<string>(["newproject", "import", "shortcuts", "boxes"]);
export type PlantStudy = "motor_starting" | "harmonic" | "protection" | "arc_flash" | "ansi_duty" | "voltage_stability" | "unbalanced_load_flow" | "transient_stability" | "optimal_power_flow" | "capacitor_placement" | "battery_sizing";
export type Study = "load_flow" | "contingency" | "short_circuit" | PlantStudy;
/** Each command contract has one field that no other has, as on the server. */
export const studyOf = (command: Record<string, any>): Study => ("study" in command ? command.study : "load_flow" in command ? "contingency" : "fault_type" in command ? "short_circuit" : "load_flow");
export const optionsOf = (study: Study): DialogState =>
  study === "load_flow" ? { kind: "loadflow" } : study === "contingency" ? { kind: "contingency" } : study === "short_circuit" ? { kind: "shortcircuit" } : { kind: "plant", study };

const texts = new WeakMap<Network, string>();
/** Everything that decides a result, as in the server's input hash: network without unused scenarios, grids, scenario and command. */
export function inputKey(doc: Documents, caseId: string, commandId: string): string | null {
  const study = doc.studies.cases.find((c) => c.id === caseId), command = doc.studies.commands.find((c) => c.id === commandId);
  if (!study || !command) return null;
  if (!texts.has(doc.network)) texts.set(doc.network, JSON.stringify({ ...doc.network, scenarios: undefined }));
  const scenario = doc.network.scenarios.find((s) => s.id === study.scenario_id)?.overrides ?? null;
  return JSON.stringify([texts.get(doc.network), study.grid_ids, study.scenario_id, scenario, command]);
}

export class Workbench {
  state: State = EMPTY;
  private listeners = new Set<() => void>();
  private session = 0; // the project that is open: what was asked for an earlier one is dropped
  private choice = 0; // the project that was asked for last: an earlier wish never comes after it
  private counter = 0;
  private painted = 0;
  private asked = 0; // counts the requests for a stored result or a list of runs, so that a late answer never replaces a newer one
  private listed = 0;
  private starting = false;
  private opening = false; // a project is on its way
  private typing: string | null = null;
  private checking: ReturnType<typeof setTimeout> | undefined;
  private clipboard: { rows: { key: string; row: Row }[]; symbols: Sym[] } | null = null;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  set(change: Partial<State>) {
    this.state = { ...this.state, ...change };
    this.listeners.forEach((l) => l());
  }
  say(severity: Message["severity"], text: string, element: string | null = null, go?: () => void) {
    this.counter += 1;
    const message = { id: this.counter, time: new Date().toLocaleTimeString("en-GB"), severity, text, element, go };
    this.set({ messages: [...this.state.messages.slice(-499), message] });
  }
  private report(error: unknown) {
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 0) this.set({ online: false });
    for (const d of error.diagnostics) this.say("error", describe(d), d.element_ref?.element_id ?? null);
  }

  // Projects -----------------------------------------------------------------
  async start() {
    const choice = this.choice;
    try {
      const [{ projects }, { load_flow_methods }] = await Promise.all([api.projects(), api.capabilities()]);
      this.set({ projects, methods: load_flow_methods, online: true });
      const wanted = new URLSearchParams(location.search).get("project");
      const first = wanted && projects.includes(wanted) ? wanted : projects[0];
      // Only when no project was chosen while this waited: the choice of the user is the newer one.
      if (first && !this.state.project && choice === this.choice) await this.load(first);
    } catch (error) { this.report(error); }
  }
  get dirty() {
    const { doc, saved } = this.state;
    return !!doc && !!saved && KINDS.some((k) => doc[k] !== saved[k]);
  }
  /** Run next at once, or ask first when edits would be lost. */
  guard(next: () => void) {
    if (!this.dirty) return next();
    // The question is about the newest wish. A project still on its way would take its place when it arrives, so it is not waited for any more.
    this.choice += 1;
    this.opening = false;
    this.set({ dialog: { kind: "unsaved", next } });
  }
  open(name: string) {
    if (name === this.state.project && !this.opening) return; // it is open; a second load would only put back what is on disk
    this.guard(() => void this.load(name));
  }
  async load(name: string) {
    const choice = (this.choice += 1), before = this.state.doc;
    this.starting = false;
    this.opening = true;
    try {
      const { documents } = await api.open(name);
      if (choice !== this.choice) return; // A later choice of project wins over this late answer.
      if (documents.automation?.etag) {
        // Somebody may have edited the file by hand. A damaged one is refused like a file that is no JSON, so that nothing overwrites it.
        const damage = (await api.validate(name, "automation", documents.automation.data)).diagnostics.filter((d) => SHAPE.has(d.code));
        if (choice !== this.choice) return;
        if (damage.length) { this.say("error", `${name} was not opened: automation.json does not have the form of a PLC document. Correct the file or put it aside`); throw new ApiError(422, damage.slice(0, 20)); }
      }
      if (documents.circuits?.etag) {
        const damage = (await api.validate(name, "circuits", documents.circuits.data)).diagnostics;
        if (choice !== this.choice) return;
        if (damage.length) { this.say("error", `${name} was not opened: circuits.json does not have the form of a circuits document. Correct the file or put it aside`); throw new ApiError(422, damage.slice(0, 20)); }
      }
      // The old project stays usable until the new one is here. What was edited meanwhile is not thrown away without a question.
      if (this.state.doc !== before && this.dirty) { this.guard(() => void this.load(name)); return; }
      const network = documents.network.data;
      let diagrams = documents.diagrams.data;
      if (!diagrams.diagrams.length) diagrams = { ...diagrams, diagrams: [autoLayout(network)] };
      const doc = { network, diagrams, studies: documents.studies.data, solar: documents.solar?.data ?? EMPTY_SOLAR, automation: documents.automation?.data ?? EMPTY_AUTOMATION, circuits: documents.circuits?.data ?? EMPTY_CIRCUITS };
      this.session += 1;
      this.set({
        ...EMPTY, projects: this.state.projects, methods: this.state.methods, messages: this.state.messages, project: name, doc, saved: doc, dialog: FREE.has(this.state.dialog?.kind ?? "") ? this.state.dialog : null,
        etags: { network: documents.network.etag, diagrams: documents.diagrams.etag, studies: documents.studies.etag, solar: documents.solar?.etag ?? "", automation: documents.automation?.etag ?? "", circuits: documents.circuits?.etag ?? "" },
        caseId: doc.studies.cases[0]?.id ?? "", diagramId: diagrams.diagrams[0]!.id, view: this.state.view,
      });
      history.replaceState(null, "", `?project=${encodeURIComponent(name)}`);
      this.say("info", `Opened ${name}: ${network.terminals.length} terminals`);
      this.opening = false;
      await this.refreshRuns();
    } catch (error) { if (choice === this.choice) this.report(error); } finally { if (choice === this.choice) this.opening = false; }
  }
  async create(name: string, frequency: number) {
    await api.create(name, frequency);
    this.set({ projects: [...this.state.projects, name].sort(), dialog: null });
    await this.load(name);
  }

  /** A new project from a file of another program, then the list of what changed on the way. */
  async importFile(name: string, filename: string, text: string, frequency: number) {
    const { report } = await api.importFile(name, filename, text, frequency);
    this.set({ projects: [...this.state.projects, name].sort(), dialog: null });
    await this.load(name);
    if (this.state.project === name) this.set({ dialog: { kind: "imported", project: name, report } });
    for (const d of report) this.say(d.severity === "info" ? "info" : "warning", d.message);
  }

  // Editing ------------------------------------------------------------------
  /** Changes with the same key one after another, such as the letters of a program text, are one step of undo. */
  commit(change: Partial<Documents>, more: Partial<State> = {}, key: string | null = null) {
    const { doc, past } = this.state;
    if (!doc) return;
    const goesOn = key !== null && key === this.typing && past.length > 0;
    this.typing = key;
    const next = { ...doc, ...change };
    if (change.network && !change.diagrams) next.diagrams = this.rewire(next.diagrams, next.network);
    this.set({ doc: next, past: goesOn ? past : [...past.slice(-199), doc], future: [], ...more });
    if (change.network) this.check();
  }
  private rewire(diagrams: Documents["diagrams"], network: Network) {
    return { ...diagrams, diagrams: diagrams.diagrams.map((d) => withConnections(d, network)) };
  }
  /** The next change starts a new step of undo. */
  pause() { this.typing = null; }
  undo() {
    this.pause();
    const { doc, past, future } = this.state;
    if (doc && past.length) this.set({ doc: past[past.length - 1]!, past: past.slice(0, -1), future: [doc, ...future] });
    this.check();
  }
  redo() {
    this.pause();
    const { doc, past, future } = this.state;
    if (doc && future.length) this.set({ doc: future[0]!, past: [...past, doc], future: future.slice(1) });
    this.check();
  }
  /** The API's own validation of the unsaved network, shortly after the last edit. */
  check(delay = 400) {
    clearTimeout(this.checking);
    const { project, doc } = this.state;
    if (!project || !doc) return;
    this.checking = setTimeout(async () => {
      try {
        const { diagnostics } = await api.validate(project, "network", doc.network);
        if (this.state.doc?.network === doc.network) this.set({ problems: diagnostics, online: true });
      } catch (error) {
        if (error instanceof ApiError && error.status === 0) this.set({ online: false });
      }
    }, delay);
  }
  get diagram(): Diagram | undefined { return this.state.doc?.diagrams.diagrams.find((d) => d.id === this.state.diagramId); }
  setDiagram(diagram: Diagram, network = this.state.doc!.network, more: Partial<State> = {}) {
    const diagrams = this.state.doc!.diagrams;
    this.commit({ ...(network !== this.state.doc!.network ? { network } : {}), diagrams: { ...diagrams, diagrams: diagrams.diagrams.map((d) => (d.id === diagram.id ? withConnections(diagram, network) : withConnections(d, network))) } }, more);
  }
  select(ids: string[], reveal = false) {
    this.set({ selection: ids, ...(reveal && ids[0] ? { focus: { id: ids[0], tick: (this.state.focus?.tick ?? 0) + 1 } } : {}) });
  }
  edit(id: string) {
    const found = this.state.doc && find(this.state.doc.network, id);
    if (found) this.set({ selection: [id], dialog: { kind: "element", key: found.key, row: found.row, isNew: false } });
  }
  /** Open the dialog for a new element. It joins the model only when its data are complete. */
  begin(key: string, terminals: string[], at?: { x: number; y: number }) {
    const { network } = this.state.doc!;
    const info = classOf(key), id = freshId(allIds(network), info.short.toLowerCase().replaceAll(" ", "-"));
    const row: Row = { id, name: id };
    info.sides.forEach((side, k) => { row[side] = { terminal: terminals[k] }; });
    if (key === "terminals") Object.assign(row, { grid_id: network.grids[0]?.id, phase_technology: "ABC", usage: "busbar" });
    if (key === "switches") Object.assign(row, { kind: "circuit_breaker", closed: true });
    if (key === "lines") row.parallel = 1;
    this.set({ tool: null, picked: [], dialog: { kind: "element", key, row, isNew: true, ...(at ? { at } : {}) } });
  }
  apply(key: string, row: Row, isNew: boolean, at?: { x: number; y: number }) {
    const network = putRow(this.state.doc!.network, key, row);
    if (!isNew || key.startsWith("types.") || !this.diagram) this.commit({ network }, { dialog: null });
    else {
      const place = at ?? placeFor(key, terminalsOf(key, row).map((t) => t.terminal), this.diagram);
      const symbol = makeSymbol(new Set(this.diagram.symbols.map((s) => s.id)), row.id, key, place.x, place.y, key === "terminals" ? 100 : undefined);
      this.setDiagram({ ...this.diagram, symbols: [...this.diagram.symbols, symbol] }, network, { dialog: null, selection: [row.id] });
    }
  }
  askDelete() {
    const { selection, doc } = this.state;
    if (!doc || !selection.length) return;
    const symbols = this.diagram?.symbols.filter((s) => selection.includes(s.element_id)).map((s) => s.id) ?? [];
    this.set({ dialog: { kind: "delete", ids: selection, symbols } });
  }
  deleteSymbols(symbols: string[]) {
    this.setDiagram({ ...this.diagram!, symbols: this.diagram!.symbols.filter((s) => !symbols.includes(s.id)) }, undefined, { dialog: null });
  }
  deleteElements(ids: string[]) {
    const { network, removed } = removeElements(this.state.doc!.network, new Set(ids));
    const diagrams = this.state.doc!.diagrams;
    const kept = diagrams.diagrams.map((d) => withConnections({ ...d, symbols: d.symbols.filter((s) => !removed.has(s.element_id)) }, network));
    this.commit({ network, diagrams: { ...diagrams, diagrams: kept } }, { dialog: null, selection: [] });
    this.say("info", `Deleted ${[...removed].join(", ")}`);
  }
  /** Elements that no symbol of this diagram shows yet, for example after pasting data. */
  get missing() {
    const { doc } = this.state, drawn = new Set(this.diagram?.symbols.map((s) => s.element_id));
    return doc ? CLASSES.flatMap(({ key }) => rowsOf(doc.network, key).filter((r) => !drawn.has(r.id)).map((row) => ({ key, row }))) : [];
  }
  drawMissing() {
    let diagram = this.diagram!;
    const { network } = this.state.doc!, taken = new Set(diagram.symbols.map((s) => s.id));
    const low = Math.max(0, ...diagram.symbols.map((s) => s.y)) + 160;
    this.missing.forEach(({ key, row }, k) => {
      const at = key === "terminals" ? { x: k * 260, y: low } : placeFor(key, terminalsOf(key, row).map((t) => t.terminal), diagram);
      diagram = { ...diagram, symbols: [...diagram.symbols, makeSymbol(taken, row.id, key, at.x, at.y, key === "terminals" ? 100 : undefined)] };
    });
    this.setDiagram(diagram, network);
  }
  copy() {
    const { doc, selection } = this.state;
    if (!doc || !selection.length) return;
    const rows = selection.flatMap((id) => { const f = find(doc.network, id); return f && !f.key.startsWith("types.") ? [f] : []; });
    this.clipboard = { rows, symbols: this.diagram?.symbols.filter((s) => selection.includes(s.element_id)) ?? [] };
    this.say("info", `Copied ${rows.length} element${rows.length === 1 ? "" : "s"}`);
  }
  paste() {
    if (!this.clipboard?.rows.length || !this.diagram) return;
    let { network } = this.state.doc!;
    const names = new Map<string, string>(), ids = allIds(network);
    for (const { row } of this.clipboard.rows) {
      const id = freshId(ids, `${row.id}-copy`);
      ids.add(id);
      names.set(row.id, id);
    }
    const rename = (id: string) => names.get(id) ?? id;
    for (const { key, row } of this.clipboard.rows) {
      const next = structuredClone(row);
      next.id = rename(row.id);
      next.name = `${row.name} copy`;
      for (const { side, terminal } of terminalsOf(key, row)) next[side] = { terminal: rename(terminal) };
      if (next.controlled_terminal) next.controlled_terminal = rename(next.controlled_terminal);
      for (const control of Object.keys(CONTROLLERS)) if (next[control]) next[control].controlled_terminal = rename(next[control].controlled_terminal);
      network = putRow(network, key, next);
    }
    const taken = new Set(this.diagram.symbols.map((s) => s.id));
    const symbols = this.clipboard.symbols.map((s) => ({ ...makeSymbol(taken, rename(s.element_id), s.symbol, s.x + 60, s.y + 60), side_anchors: s.side_anchors }));
    this.setDiagram({ ...this.diagram, symbols: [...this.diagram.symbols, ...symbols] }, network, { selection: [...names.values()] });
  }
  move(symbols: Set<string>, dx: number, dy: number) {
    if ((!dx && !dy) || !this.diagram) return;
    this.setDiagram({ ...this.diagram, symbols: this.diagram.symbols.map((s) => (symbols.has(s.id) ? { ...s, x: snap(s.x + dx), y: snap(s.y + dy) } : s)) });
  }
  addDiagram() {
    const { diagrams } = this.state.doc!;
    const id = freshId(new Set(diagrams.diagrams.map((d) => d.id)), "diagram");
    this.commit({ diagrams: { ...diagrams, diagrams: [...diagrams.diagrams, { id, name: `Diagram ${diagrams.diagrams.length + 1}`, symbols: [], connections: [] }] } }, { diagramId: id, view: "diagram" });
  }

  // Scenarios ----------------------------------------------------------------
  get activeCase() { return this.state.doc?.studies.cases.find((c) => c.id === this.state.caseId); }
  get scenarioId(): string | null { return this.activeCase?.scenario_id ?? null; }
  effective(id: string, field: string) { return scenarioValue(this.state.doc!.network, this.scenarioId, id, field); }
  /** Operating changes go to the active scenario, or to the base data when none is active. */
  operate(id: string, field: string, value: unknown) {
    const { network } = this.state.doc!, found = find(network, id);
    if (!found) return;
    this.commit({ network: this.scenarioId ? setOverride(network, this.scenarioId, id, field, value) : putRow(network, found.key, { ...found.row, [field]: value }) });
    this.say("info", `${id}: ${field} set to ${String(value)} in ${this.scenarioId ? `scenario ${this.scenarioId}` : "base data"}`, id);
  }
  setStudies(studies: Documents["studies"], more: Partial<State> = {}) { this.commit({ studies }, more); }
  activateCase(caseId: string) {
    this.set({ caseId, shown: null });
    void this.refreshRuns();
  }
  setScenario(scenario_id: string | null) {
    const { studies } = this.state.doc!;
    this.setStudies({ ...studies, cases: studies.cases.map((c) => (c.id === this.state.caseId ? { ...c, scenario_id } : c)) });
  }
  command(study: Study) {
    const { doc } = this.state;
    return (this.activeCase?.command_ids as string[] | undefined)?.map((id) => doc!.studies.commands.find((c) => c.id === id)).find((c) => c && studyOf(c) === study);
  }

  // Saving -------------------------------------------------------------------
  async save(): Promise<boolean> {
    const { project, doc, saving } = this.state;
    if (!project || !doc || saving) return false;
    const session = this.session;
    this.set({ saving: true });
    try {
      for (const kind of KINDS) {
        if (doc[kind] === this.state.saved![kind]) continue;
        try {
          const { etag } = await api.save(project, kind, this.state.etags[kind], doc[kind]);
          if (session !== this.session) return false;
          this.set({ etags: { ...this.state.etags, [kind]: etag }, saved: { ...this.state.saved!, [kind]: doc[kind] }, online: true });
        } catch (error) {
          if (session === this.session && error instanceof ApiError && error.status === 409) this.set({ dialog: { kind: "conflict", which: kind } });
          this.report(error);
          this.say("error", `Not saved: ${kind}. Your edits are kept in the workbench.`);
          return false;
        }
      }
      this.pause();
      this.say("info", "Saved");
      return true;
    } finally { if (session === this.session) this.set({ saving: false }); }
  }
  /** After a conflict the user chose to replace the file on disk with the edits made here. */
  async overwrite(kind: Kind) {
    const session = this.session;
    try {
      const { documents } = await api.open(this.state.project!);
      if (session !== this.session) return;
      this.set({ etags: { ...this.state.etags, [kind]: documents[kind].etag }, dialog: null });
    } catch (error) { if (session === this.session) this.report(error); return; }
    await this.save();
  }

  // Runs ---------------------------------------------------------------------
  async run(study: Study) {
    const { project, running } = this.state, command = this.command(study);
    if (!project || running || this.starting) return;
    if (!command) { this.set({ dialog: optionsOf(study) }); return; }
    const session = this.session, { caseId } = this.state, mine = () => session === this.session;
    let away = false;
    this.starting = true; // until the service has answered, a second key press must not start a second run
    try {
      if (this.dirty && !(await this.save())) return;
      if (!mine()) return;
      const key = inputKey(this.state.saved!, caseId, command.id); // the service reads what was saved, not what is on the screen
      const { run_id } = await api.run(project, caseId, command.id);
      if (!mine()) return;
      this.starting = false;
      this.set({ running: { id: run_id, command: command.id, state: "queued", done: 0, total: 0, text: "", cancelling: false }, online: true });
      this.say("info", `Started ${command.id} for study case ${caseId}`);
      const found = await follow(project, run_id, (event) => { away = false; this.seen(event); }, () => api.result(project, caseId, run_id), mine, 1500, () => {
        if (!away) this.say("warning", "Connection to the running study was lost. The study goes on; connecting again");
        away = true;
      });
      if (found) await this.finish(found, caseId, key);
    } catch (error) {
      if (!mine()) return;
      this.set({ running: null });
      this.report(error);
    } finally { if (mine()) this.starting = false; }
  }
  private seen(event: RunEvent) {
    const running = this.state.running;
    if (event.type === "state" && running) this.set({ running: { ...running, state: event.state } });
    // A large study reports hundreds of steps a second; four updates a second are enough to read.
    const now = performance.now();
    if (event.type === "progress" && running && (now - this.painted > 250 || event.done === event.total)) this.painted = now;
    else if (event.type === "progress") return;
    if (event.type === "progress" && running) this.set({ running: { ...running, done: event.done, total: event.total, text: event.text } });
  }
  private async finish(run: StoredRun, caseId: string, key: string | null) {
    this.asked += 1;
    this.set({ running: null, online: true });
    for (const entry of run.trace) {
      const actions = entry.control_actions ? `; ${entry.control_actions.join("; ")}` : "";
      if (typeof entry.max_mismatch_pu === "number" && run.trace.length <= 60)
        this.say("info", `Iteration ${entry.outer ? `${entry.outer}.` : ""}${entry.iteration}: largest mismatch ${entry.max_mismatch_pu.toExponential(2)} pu${entry.worst_node ? ` at ${entry.worst_node}` : ""}${actions}`, entry.worst_node ?? null);
    }
    for (const d of run.envelope.diagnostics) this.say(d.severity === "error" ? "error" : d.severity === "warning" ? "warning" : "info", describe(d), d.element_ref?.element_id ?? null);
    this.say(run.envelope.valid_result ? "info" : run.envelope.lifecycle === "cancelled" ? "warning" : "error", `${run.envelope.command_id}: ${outcome(run.envelope)}`);
    if (this.state.caseId === caseId) this.set({ shown: { ...run, key }, ...(run.result && ("contingencies" in run.result || "study" in run.result) && !(run.result.relay_operations?.length && this.state.view === "diagram") ? { view: "results" as const } : {}) });
    await this.refreshRuns();
  }
  async cancel() {
    const { project, running } = this.state;
    if (!project || !running) return;
    this.set({ running: { ...running, cancelling: true } });
    try { await api.cancel(project, running.id); } catch (error) { this.report(error); }
  }
  async refreshRuns() {
    const { project, caseId } = this.state, session = this.session;
    if (!project || !caseId) return;
    const ticket = (this.listed += 1), wanted = () => session === this.session && caseId === this.state.caseId && ticket === this.listed;
    try {
      const { runs } = await api.runs(project, caseId);
      if (wanted()) this.set({ runs });
    } catch (error) {
      // A study case that is not saved yet has no runs on the server.
      if (!wanted()) return;
      this.set({ runs: [] });
      if (!(error instanceof ApiError && error.status === 404)) this.report(error);
    }
  }
  async show(run: Envelope) {
    const session = this.session, doc = this.state.saved!, ticket = (this.asked += 1);
    const wanted = () => session === this.session && ticket === this.asked && run.study_case_id === this.state.caseId;
    try {
      const stored = await api.result(this.state.project!, run.study_case_id, run.run_id);
      if (wanted()) this.set({ shown: { ...stored, key: stored.freshness === "current" ? inputKey(doc, run.study_case_id, run.command_id) : null } });
    } catch (error) { if (wanted()) this.report(error); }
  }
  /** Stale as soon as the inputs on screen differ from the inputs of the run, saved or not. */
  get stale() {
    const { shown, doc } = this.state;
    return !!shown && !!doc && (shown.key === null || inputKey(doc, shown.envelope.study_case_id, shown.envelope.command_id) !== shown.key);
  }
  async previewUpdate() {
    const { shown, project, doc, caseId } = this.state, session = this.session, scenario = this.scenarioId;
    if (!shown || !project || !scenario) return;
    try {
      const { diff, not_stored } = await api.updateModel(project, shown.envelope.study_case_id, shown.envelope.run_id);
      if (session !== this.session) return;
      if (this.state.doc !== doc || this.state.caseId !== caseId || this.state.shown !== shown) {
        this.say("warning", "The project, study case or result on the screen changed while the solved positions were read. Choose Update model again");
        return;
      }
      // The network in the answer is the saved one. Writing the values into the network on the screen keeps edits that are not saved yet.
      const network = diff.reduce((n, d) => setOverride(n, scenario, d.element_id, d.field, d.after), doc!.network);
      this.set({ dialog: { kind: "update", network, diff, not_stored } });
    } catch (error) { if (session === this.session) this.report(error); }
  }
}
export function describe(d: Diagnostic) {
  const ref = d.element_ref;
  return `${ref && ref.element_id !== "input" ? `${ref.element_id}${ref.field && ref.field !== "$" && d.code !== "SOLVER_MESSAGE" ? ` (${ref.field})` : ""}: ` : ""}${d.message}`;
}
export function outcome(e: Envelope) {
  if (e.lifecycle !== "completed") return e.lifecycle;
  if (e.convergence !== "converged" && e.convergence !== "partial") return "not converged";
  const limits = { not_evaluated: "not assessed", passed: "met", violated: "exceeded" }[e.limit_assessment];
  // A dead part of the network must never read as a clean result.
  if (e.convergence === "partial") return `solved in part, some terminals have no supply, limits ${limits}`;
  return `${e.limit_assessment === "not_evaluated" ? "solved" : "converged"}, limits ${limits}`;
}

export const bench = new Workbench();
export function useBench() {
  useSyncExternalStore(bench.subscribe, () => bench.state);
  return bench;
}
