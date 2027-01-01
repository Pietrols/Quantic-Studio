/** What the PLC screens hold beside the document: messages of the check, runs and results. The document itself lives in the workbench. */
import { useSyncExternalStore } from "react";
import { api, ApiError, follow, type Diagnostic, type Envelope } from "../api";
import { bench, describe } from "../store";
import type { Break, Force, Session } from "./debugger";
import { findElement } from "./ladder";
import { EMPTY_AUTOMATION, inputKey, places, type AutomationDoc, type Model, type Profile } from "./model";

export type Tab = "controllers" | "programs" | "types" | "studies";
export type PlcDialog = { kind: "controller" | "task" | "tag" | "instance" | "process" | "unit" | "variable" | "type" | "study" | "module" | "channel" | "model" | "import" | "library" | "device"; id?: string; parent?: string; unit?: string };
export type PlcResult = Record<string, any>;
export type PlcRun = { envelope: Envelope; result: PlcResult | null; freshness: "current" | "stale" };
export type Listed = { envelope: Envelope; freshness: string };
type State = {
  tab: Tab; unitId: string; controller: { id: string; tick: number } | null; dialog: PlcDialog | null; profiles: Profile[]; of: string | null;
  problems: Diagnostic[]; checked: AutomationDoc | null; checking: boolean; mark: { unit: string; line: number; column: number; tick: number } | null;
  running: { id: string; study: string; done: number } | null; runs: Record<string, Listed[]>; keys: Record<string, string | null>; shown: { study: string; run: PlcRun } | null;
  debug: Session | null; breaks: Record<string, Break>; watched: string[]; forces: Force[]; /** the user allowed overrides in this session */ overriding: boolean;
};
const START: State = { tab: "controllers", unitId: "", controller: null, dialog: null, profiles: [], of: null, problems: [], checked: null, checking: false, mark: null, running: null, runs: {}, keys: {}, shown: null, debug: null, breaks: {}, watched: [], forces: [], overriding: false };

/** The dialog or program that holds an element, by the words the service uses for its kind. */
export function placeOf(doc: AutomationDoc, d: Diagnostic): { tab: Tab; unit?: string; line?: number; column?: number; dialog?: PlcDialog } | null {
  const ref = d.element_ref, model = doc.model;
  if (!ref) return null;
  const { element_type: kind, element_id: id, field = "" } = ref;
  if (kind === "program_units") {
    const unit = model.program_units.find((u) => u.id === id), [part, line, column] = field.split(":");
    if (unit) return part === "body" && line ? { tab: "programs", unit: id, line: Number(line), column: Number(column) } : { tab: "programs", unit: id };
  }
  if (kind === "elements" || kind === "rungs") for (const unit of model.program_units) {
    const at = unit.body.language === "ld" ? findElement(unit.body.rungs, id) : null;
    if (at) return { tab: "programs", unit: unit.id, line: at.rung, column: at.element };
  }
  if (kind === "variables") { const unit = model.program_units.find((u) => u.variables.some((v) => v.id === id)); if (unit) return { tab: "programs", unit: unit.id, dialog: { kind: "variable", id, parent: unit.id } }; }
  if (kind === "automation_study" && doc.studies.some((s) => s.id === id)) return { tab: "studies", dialog: { kind: "study", id } };
  if (kind === "data_types" && model.data_types.some((t) => t.id === id)) return { tab: "types", dialog: { kind: "type", id } };
  if (kind === "controllers" && model.controllers.some((c) => c.id === id)) return { tab: "controllers", dialog: { kind: "controller", id } };
  if (kind === "devices" && model.devices.some((x) => x.id === id)) return { tab: "controllers", dialog: { kind: "device", id } };
  if (kind === "processes" && model.processes.some((p) => p.id === id)) return { tab: "controllers", dialog: { kind: "process", id } };
  for (const c of model.controllers) for (const m of c.io_modules) {
    if (kind === "io_modules" && m.id === id) return { tab: "controllers", dialog: { kind: "module", id, parent: c.id } };
    if (kind === "channels" && m.channels.some((x) => x.id === id)) return { tab: "controllers", dialog: { kind: "channel", id, parent: m.id } };
  }
  for (const { resource } of places(model)) for (const [list, word] of [["tasks", "task"], ["tags", "tag"], ["program_instances", "instance"]] as const)
    if (kind === list && resource[list].some((r) => r.id === id)) return { tab: "controllers", dialog: { kind: word, id, parent: resource.id } };
  return null;
}

class Automation {
  state = START;
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private opened = 0;
  private starting = false;
  private asked = new Map<string, number>();
  subscribe = (l: () => void) => { this.listeners.add(l); return () => { this.listeners.delete(l); }; };
  set(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach((l) => l()); }
  get doc(): AutomationDoc { return bench.state.doc?.automation ?? EMPTY_AUTOMATION; }
  get project() { return bench.state.project!; }
  get unit() { return this.doc.model.program_units.find((u) => u.id === this.state.unitId) ?? this.doc.model.program_units[0]; }
  complain(error: unknown) {
    if (!(error instanceof ApiError)) throw error;
    for (const d of error.diagnostics) this.tell(d);
  }
  /** A message in the output window that leads to the place it speaks of. */
  tell(d: Diagnostic) { bench.say(d.severity === "error" ? "error" : d.severity === "warning" ? "warning" : "info", describe(d), null, placeOf(this.doc, d) ? () => this.goTo(d) : undefined); }

  /** Another project: forget everything that belonged to the last one. The shell calls this as soon as a project is open, before anybody can choose a place in it. */
  enter(project: string) {
    if (this.state.of !== project) this.set({ ...START, of: project, profiles: this.state.profiles, tab: this.doc.studies.length ? "studies" : "controllers" });
  }
  async loadProfiles() {
    if (this.state.profiles.length) return;
    try { const { profiles } = await api.automation.profiles(); this.set({ profiles }); } catch (e) { this.complain(e); }
  }

  // Editing: every change is one step of undo in the workbench ---------------------------
  edit(change: Partial<AutomationDoc>, key?: string) { bench.commit({ automation: { ...this.doc, ...change } }, {}, key); }
  editModel(change: Partial<Model>, key?: string) { this.edit({ model: { ...this.doc.model, ...change } }, key); }
  open(dialog: PlcDialog) { this.set({ dialog }); }
  goTo(d: Diagnostic) {
    const place = placeOf(this.doc, d);
    if (!place) return;
    bench.set({ view: "automation" });
    this.set({ tab: place.tab, dialog: place.dialog ?? null, ...(place.unit ? { unitId: place.unit } : {}), ...(place.line ? { mark: { unit: place.unit!, line: place.line, column: place.column ?? 1, tick: (this.state.mark?.tick ?? 0) + 1 } } : {}) });
  }

  /** Form, programs and studies of the document on the screen, a moment after the last change. */
  check(delay = 400) {
    clearTimeout(this.timer);
    const doc = this.doc, project = this.project;
    if (this.state.checked === doc) { if (this.state.checking) this.set({ checking: false }); return; }
    this.set({ checking: true });
    this.timer = setTimeout(async () => {
      try {
        const { diagnostics } = await api.automation.check(project, doc);
        if (doc === this.doc && project === bench.state.project) this.set({ problems: diagnostics, checked: doc, checking: false });
      } catch (e) {
        if (doc === this.doc) this.set({ checking: false });
        if (e instanceof ApiError && e.status === 0) bench.set({ online: false }); else this.complain(e);
      }
    }, delay);
  }

  // Runs ----------------------------------------------------------------------------------
  /** Follows a job to its stored end. Null when another project was opened meanwhile. */
  private async finished<T>(run_id: string, ask: () => Promise<T>): Promise<T | null> {
    const project = this.project, still = () => project === bench.state.project, mine = () => still() && this.state.running?.id === run_id;
    try { return await follow(project, run_id, (event) => { if (event.type === "progress" && mine()) this.set({ running: { ...this.state.running!, done: event.done } }); }, ask, still); }
    finally { if (mine()) this.set({ running: null }); }
  }
  async run(study: string) {
    if (this.state.running || this.starting) return; // a second click while the first one saves or starts
    this.starting = true;
    try { await this.begin(study); } finally { this.starting = false; }
  }
  private async begin(study: string) {
    if (bench.dirty && !(await bench.save())) return;
    const project = this.project;
    try {
      const { run_id } = await api.automation.run(project, study, bench.state.etags.automation);
      if (project !== bench.state.project) return;
      this.set({ running: { id: run_id, study, done: 0 } });
      const found = await this.finished(run_id, () => api.automation.result(project, study, run_id));
      if (!found) return;
      await this.refreshRuns(study);
      if (project !== bench.state.project) return;
      this.set({ shown: { study, run: found } });
      this.opened += 1;
      for (const d of found.envelope.diagnostics) this.tell(d);
      const e = found.envelope;
      bench.say(e.valid_result ? "info" : e.lifecycle === "cancelled" ? "warning" : "error", `PLC study ${study}: ${outcome(e)}`);
    } catch (e) { if (project === bench.state.project) this.complain(e); }
  }
  /** Calculates a stored run again from its own copy of the inputs. */
  async replay(study: string, run: string): Promise<{ same: boolean; differences: { where: string; stored: unknown; now: unknown }[] } | null> {
    if (this.state.running || this.starting) return null;
    this.starting = true;
    let found: Awaited<ReturnType<typeof api.automation.replay>> | null;
    try {
      const project = this.project, { run_id } = await api.automation.startReplay(project, study, run);
      if (project !== bench.state.project) return null;
      this.set({ running: { id: run_id, study: "", done: 0 } });
      found = await this.finished(run_id, () => api.automation.replay(project, run_id));
    } finally { this.starting = false; }
    if (found && !found.result) throw new ApiError(409, found.envelope.diagnostics);
    return found?.result ?? null;
  }
  async show(study: string, run: string) {
    const project = this.project, turn = (this.opened += 1);
    try {
      const found = await api.automation.result(project, study, run);
      if (project === bench.state.project && turn === this.opened) this.set({ shown: { study, run: found } });
    } catch (e) { this.complain(e); }
  }
  /** Whether a run still belongs to the inputs on the screen, saved or not. */
  fresh(study: string, run: string) { const key = this.state.keys[run]; return !!key && key === inputKey(this.doc, study); }
  /** After a save the service knows better than the screen which results still belong to their inputs. */
  async refreshAll() { for (const s of bench.state.saved?.automation.studies ?? []) await this.refreshRuns(s.id); }
  async refreshRuns(study: string) {
    const project = this.project, place = `${project}/${study}`, turn = (this.asked.get(place) ?? 0) + 1;
    this.asked.set(place, turn);
    try {
      const saved = bench.state.saved!.automation, { runs } = await api.automation.runs(project, study);
      if (project !== bench.state.project || this.asked.get(place) !== turn) return; // only the last question counts
      const key = inputKey(saved, study), keys = Object.fromEntries(runs.map((r) => [r.envelope.run_id, r.freshness === "current" ? key : null]));
      this.set({ runs: { ...this.state.runs, [study]: runs }, keys: { ...this.state.keys, ...keys } });
    }
    // A study that is not saved yet has no runs on the server.
    catch (e) { if (!(e instanceof ApiError && e.status === 404)) this.complain(e); }
  }
}
export function outcome(e: Envelope) {
  if (e.lifecycle !== "completed") return e.lifecycle;
  const limits = { not_evaluated: "", passed: ", limits kept", violated: ", limits violated" }[e.limit_assessment] ?? "";
  return (e.valid_result ? "the whole time simulated" : "stopped before the end") + limits;
}
export const plc = new Automation();
export function usePlc() {
  useSyncExternalStore(plc.subscribe, () => plc.state);
  useSyncExternalStore(bench.subscribe, () => bench.state);
  return plc;
}
