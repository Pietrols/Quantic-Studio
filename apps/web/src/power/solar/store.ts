/** What the solar screens hold beside the document: files, the preview of the plan, runs and results. The document itself lives in the workbench. */
import { useSyncExternalStore } from "react";
import { api, ApiError, watch, type Diagnostic, type Envelope } from "../api";
import { bench, describe } from "../store";
import { EMPTY_SOLAR, fresh, inputKey, newZone, type Design, type Drawing, type Item, type SolarDoc, type SolarFile } from "./model";

export type Tab = "plan" | "place" | "equipment" | "conditions" | "operation" | "studies";
export type Tool = "select" | "area" | "obstacle" | "module" | "meter" | "inverter" | "measure" | "scale" | "height";
export type SolarRun = { envelope: Envelope; result: Record<string, any> | null; freshness: "current" | "stale" };
export type Listed = { envelope: Envelope; freshness: string; totals?: Record<string, number> };
type State = {
  tab: Tab; designId: string; tool: Tool; selected: string | null; colour: "none" | "string" | "inverter" | "light"; files: SolarFile[]; filesOf: string | null;
  drawing: Drawing | null; notes: Diagnostic[]; drawingOf: SolarDoc | null; drawingFor: string; busy: boolean;
  running: { id: string; study: string; done: number; text: string } | null; runs: Record<string, Listed[]>; keys: Record<string, string | null>; shown: { study: string; run: SolarRun } | null;
};
const START: State = { tab: "plan", designId: "", tool: "select", selected: null, colour: "string", files: [], filesOf: null, drawing: null, notes: [], drawingOf: null, drawingFor: "", busy: false, running: null, runs: {}, keys: {}, shown: null };

class Solar {
  state = START;
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private asked = 0;
  private opened = 0;
  subscribe = (l: () => void) => { this.listeners.add(l); return () => { this.listeners.delete(l); }; };
  set(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach((l) => l()); }
  get doc(): SolarDoc { return bench.state.doc?.solar ?? EMPTY_SOLAR; }
  get project() { return bench.state.project!; }
  get design(): Design | undefined { return this.doc.designs.find((d) => d.id === this.state.designId) ?? this.doc.designs[0]; }
  /** Asked before a wait, answers after it: is the same project still open? Work that waited must not edit another one. */
  stay() { const project = bench.state.project; return () => project === bench.state.project; }
  complain(error: unknown) {
    if (!(error instanceof ApiError)) throw error;
    for (const d of error.diagnostics) bench.say("error", describe(d), d.element_ref?.element_id ?? null);
  }

  /** Another project: forget everything that belonged to the last one. */
  async enter(project: string) {
    if (this.state.filesOf === project) return;
    this.set({ ...START, tab: this.state.tab, filesOf: project });
    await this.refreshFiles();
    for (const s of this.doc.studies) await this.refreshRuns(s.id);
  }
  async refreshFiles() {
    const project = this.project;
    try { const { files } = await api.solar.files(project); if (project === this.project) this.set({ files }); } catch (e) { this.complain(e); }
  }
  /** Takes a promise that adds or removes a file. Gives back the message of a refusal, for the form that asked. */
  async file(work: Promise<unknown>, said: string): Promise<string> {
    try { await work; await this.refreshFiles(); bench.say("info", said); return ""; }
    catch (e) { if (e instanceof ApiError) return e.diagnostics.map((d) => d.message).join(". "); throw e; }
  }

  // Editing: every change is one step of undo in the workbench -----------------
  edit(change: Partial<SolarDoc>) { bench.commit({ solar: { ...this.doc, ...change } }); }
  editDesign(change: Partial<Design>) {
    const id = this.design!.id;
    this.edit({ designs: this.doc.designs.map((d) => (d.id === id ? { ...d, ...change } : d)) });
  }

  /** Adds a module or an inverter to the document as it is now, which can be newer than the screen that asked. Gives back its id. */
  addEquipment(kind: "modules" | "inverters", value: Item): string {
    const doc = this.doc, rows = doc[kind], id = rows.some((r) => r.id === value.id) ? fresh(rows, value.id) : value.id;
    // Areas that were drawn before there was any inverter get their zone now.
    const designs = kind === "modules" || rows.length ? doc.designs : doc.designs.map((d) => ({ ...d, zones: [...d.zones, ...d.segments.filter((s) => !d.zones.some((z) => z.segment_ids.includes(s.id))).map((s, k) => newZone(`zone-${d.zones.length + k + 1}`, [s.id], id))] }));
    this.edit({ [kind]: [...rows, { ...value, id }], designs });
    return id;
  }

  // The plan, drawn by the engine a moment after the last change ----------------
  preview(delay = 300) {
    clearTimeout(this.timer);
    const doc = this.doc, design = this.design, project = this.project;
    // Undo can bring back the inputs that are drawn already. An answer that is still on its way then belongs to other inputs.
    this.asked += 1;
    if (!design || (this.state.drawingOf === doc && this.state.drawingFor === design.id)) { if (this.state.busy) this.set({ busy: false }); return; }
    this.timer = setTimeout(async () => {
      const turn = (this.asked += 1);
      this.set({ busy: true });
      try {
        const { drawing, diagnostics } = await api.solar.preview(project, doc, design.id);
        if (turn === this.asked && doc === this.doc && project === this.project) this.set({ drawing, notes: diagnostics, drawingOf: doc, drawingFor: design.id, busy: false });
      } catch (e) { if (turn === this.asked) this.set({ busy: false }); this.complain(e); }
    }, delay);
  }

  // Runs -------------------------------------------------------------------------
  async run(study: string) {
    if (this.state.running) return;
    if (bench.dirty && !(await bench.save())) return;
    const project = this.project;
    try {
      const { run_id } = await api.solar.run(project, study);
      if (project !== bench.state.project) return; // another project is open now; the job goes on and its result is stored
      this.set({ running: { id: run_id, study, done: 0, text: "waiting" } });
      const end = async () => {
        if (project !== bench.state.project) return;
        this.set({ running: null });
        await this.refreshRuns(study);
        await this.show(study, run_id, true);
      };
      watch(project, run_id, (event) => {
        if (event.type === "progress" && this.state.running?.id === run_id) this.set({ running: { ...this.state.running, done: event.done, text: event.text } });
        if (event.type === "finished") void end();
      }, () => setTimeout(() => void end(), 1500));
    } catch (e) { this.complain(e); }
  }
  /** Many studies in one job. The answer goes to the screen that asked and is stored on the server beside the studies. */
  async series(study: string, parameter: string, values: number[], done: (answer: { envelope: Envelope; result: Record<string, any> | null; key: string | null }) => void) {
    if (this.state.running || (bench.dirty && !(await bench.save()))) return;
    const project = this.project, key = inputKey(this.doc, study);
    try {
      const { run_id } = await api.solar.startSeries(project, { study_id: study, parameter, values });
      if (project !== bench.state.project) return;
      this.set({ running: { id: run_id, study, done: 0, text: "waiting" } });
      const end = async () => {
        if (project !== bench.state.project) return;
        this.set({ running: null });
        try { const found = await api.solar.series(project, study, run_id); if (project === bench.state.project) done({ ...found, key }); } catch (e) { this.complain(e); }
      };
      watch(project, run_id, (event) => {
        if (event.type === "progress" && this.state.running?.id === run_id) this.set({ running: { ...this.state.running, done: event.done, text: event.text } });
        if (event.type === "finished") void end();
      }, () => setTimeout(() => void end(), 1500));
    } catch (e) { this.complain(e); }
  }
  /** Calculates the run of an archive again. Gives back the answer, or null when another project was opened meanwhile. */
  async replay(data: string): Promise<{ envelope: Envelope; result: Record<string, any> | null } | null> {
    const project = this.project, still = this.stay(), { run_id } = await api.solar.startReplay(project, data);
    if (!still()) return null;
    this.set({ running: { id: run_id, study: "", done: 0, text: "waiting" } });
    return new Promise((resolve, reject) => {
      const end = () => { if (!still()) { resolve(null); return; } this.set({ running: null }); api.solar.replay(project, run_id).then((r) => resolve(still() ? r : null), reject); };
      watch(project, run_id, (event) => {
        if (event.type === "progress" && still() && this.state.running?.id === run_id) this.set({ running: { ...this.state.running, done: event.done, text: event.text } });
        if (event.type === "finished") end();
      }, () => setTimeout(end, 1500));
    });
  }
  async show(study: string, run: string, speak = false) {
    const project = this.project, turn = (this.opened += 1);
    try {
      const found = await api.solar.result(project, study, run);
      if (project !== bench.state.project) return;
      if (turn === this.opened) this.set({ shown: { study, run: found } }); // the result that was asked for last stays on the screen
      if (!speak) return;
      for (const d of found.envelope.diagnostics) bench.say(d.severity === "error" ? "error" : d.severity === "warning" ? "warning" : "info", describe(d), d.element_ref?.element_id ?? null);
      const done = found.envelope.lifecycle === "completed";
      bench.say(done ? "info" : "error", `Solar study ${study}: ${found.envelope.lifecycle}`);
    } catch (e) { this.complain(e); }
  }
  /** Whether a run still belongs to the inputs on the screen. */
  fresh(study: string, run: string) { const key = this.state.keys[run]; return !!key && key === inputKey(this.doc, study); }
  async refreshRuns(study: string) {
    const project = this.project;
    try {
      const saved = bench.state.saved!.solar, { runs } = await api.solar.runs(project, study);
      if (project !== bench.state.project) return;
      // The service compares with the saved document. Remembering what that was lets every later edit show at once, saved or not.
      const key = inputKey(saved, study), keys = Object.fromEntries(runs.map((r) => [r.envelope.run_id, r.freshness === "current" ? key : null]));
      this.set({ runs: { ...this.state.runs, [study]: runs }, keys: { ...this.state.keys, ...keys } });
    }
    // A study that is not saved yet has no runs on the server.
    catch (e) { if (!(e instanceof ApiError && e.status === 404)) this.complain(e); }
  }
}
export const solar = new Solar();
export function useSolar() {
  useSyncExternalStore(solar.subscribe, () => solar.state);
  useSyncExternalStore(bench.subscribe, () => bench.state);
  return solar;
}
