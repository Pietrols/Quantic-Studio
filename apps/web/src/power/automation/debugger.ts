/** A debug session of the PLC screens. The position lives in the last answer of the service; between two commands nothing runs. */
import { api, ApiError, type Diagnostic } from "../api";
import { bench } from "../store";
import { inputKey, places, runsOf, textOf, type AutomationDoc, type Study, type Unit } from "./model";
import { moveRungs } from "./ladder";
import { recorded, type Record as HeldRecord } from "./signals";
import { moveLines } from "./st";
import { plc } from "./store";

export type Command = "start" | "stay" | "into" | "over" | "out" | "scan" | "continue";
export type Force = { target_id: string; port?: string; name: string; value: unknown };
/** Lines with a breakpoint, and the text to which they belong. */
export type Break = { text: string; lines: number[] };
export type Question = { data: AutomationDoc; study_id: string; command: Command; state: string | null; breakpoints: { unit_id: string; line: number }[]; forces: { target_id: string; port?: string; value: unknown }[]; watch: string[] };
type Span = [number, number, number, number];
export type Frame = { unit_id: string; unit_name: string; path: string; span: Span | null; variables: { name: string; section: string; type: string; value: unknown }[]; beside: { line: number; name: string | null; value: unknown }[]; /** Places [rung, element] of a ladder program that let power pass. */ power?: [number, number][] };
export type TagRow = { target_id: string; port?: string; name: string; role: "input" | "output" | "process" | "channel"; type: string; value: unknown; forced: boolean; /** what holds the tag at this position */ held?: unknown; /** the study holds it, not the session */ by?: "study" };
export type Echo = { target_id: string; port?: string; value: unknown; acting: boolean };
/** An override as it stands: it acts, waits for the next scan, acts with an older value, or is released and acts until the next scan. */
export type Hold = { name: string; state: "acts" | "waits" | "changes" | "ends"; wanted?: unknown; held?: unknown };
export type Answer = {
  status: "boundary" | "statement" | "working" | "finished" | "fault"; reason: "step" | "breakpoint" | "stay" | null; scan: number; scans: number; period_ms: number; time_ms: number; state: string | null;
  place: { unit_id: string; unit_name: string; span: Span } | null; fault: Diagnostic | null; program: { instance_id: string; instance_name: string; number: number } | null;
  frames: Frame[]; tags: TagRow[]; forces: Echo[]; watch: { name: string; type?: string; value?: unknown; error?: string; changes: [number, unknown][] }[]; breakpoints: { unit_id: string; line: number; at: number | null }[]; diagnostics: Diagnostic[];
};
type Trails = Record<string, [number, unknown][]>;
/** `held` is what was held in which scans so far. */
type Step = { now: Answer; trails: Trails; held: HeldRecord };
export type Session = Step & { study: string; key: string; doc: AutomationDoc; back: Step[]; frame: number; busy: Command | null; pausing: boolean; error: string; tick: number };
const MOST_BACK = 200, MOST_POINTS = 2000;

/** The timeline of a value with the points of a new answer. A second value at the same time replaces the first one. */
export function longer(old: [number, unknown][] | undefined, more: [number, unknown][]): [number, unknown][] {
  if (old && !more.length) return old; // the positions to go back to share what did not change
  const all = [...(old ?? [])];
  for (const point of more) {
    if (all.length && all.at(-1)![0] >= point[0]) { if (all.at(-1)![0] > point[0]) continue; all.pop(); }
    if (!all.length || JSON.stringify(all.at(-1)![1]) !== JSON.stringify(point[1])) all.push(point);
  }
  return all.slice(-MOST_POINTS);
}
const sameTarget = (a: { target_id: string; port?: string }, b: { target_id: string; port?: string }) => a.target_id === b.target_id && a.port === b.port;

/** What is asked for now, beside what acts at the position on the screen. They differ until the next scan, and after a step back. */
export function holds(now: Answer, forces: Force[]): Hold[] {
  const wanted = forces.map((f): Hold => {
    const tag = now.tags.find((t) => sameTarget(t, f) && t.forced && !t.by), acting = now.forces.some((e) => e.acting && sameTarget(e, f) && JSON.stringify(e.value) === JSON.stringify(f.value));
    return { name: f.name, state: acting ? "acts" : tag ? "changes" : "waits", wanted: f.value, ...(tag ? { held: tag.held } : {}) };
  });
  return [...wanted, ...now.tags.filter((t) => t.forced && !t.by && !forces.some((f) => sameTarget(t, f))).map((t): Hold => ({ name: t.name, state: "ends", held: t.held }))];
}

class Debugger {
  private turn = 0;
  private known: { doc: AutomationDoc; study: string; key: string | null } | null = null;
  get session() { return plc.state.debug; }
  /** Whether the inputs changed since the session began. Its values belong to the program as it was then. */
  get old() {
    const s = this.session, doc = plc.doc;
    if (!s) return false;
    if (this.known?.doc !== doc || this.known.study !== s.study) this.known = { doc, study: s.study, key: inputKey(doc, s.study) };
    return s.key !== this.known.key;
  }
  get canMove() { const s = this.session; return !!s && !s.busy && !this.old && !!s.now.state && s.now.status !== "finished"; }
  private put(change: Partial<Session>) { if (this.session) plc.set({ debug: { ...this.session, ...change } }); }

  // Breakpoints ---------------------------------------------------------------------------
  breaks(unit: Unit): number[] { const found = plc.state.breaks[unit.id]; return !found ? [] : (unit.body.language === "st" ? moveLines : moveRungs)(found.text, textOf(unit), found.lines); }
  toggle(unit: Unit, line: number) {
    const lines = this.breaks(unit), next = lines.includes(line) ? lines.filter((l) => l !== line) : [...lines, line].sort((a, b) => a - b);
    plc.set({ breaks: { ...plc.state.breaks, [unit.id]: { text: textOf(unit), lines: next } } });
  }
  clearBreaks() { plc.set({ breaks: {} }); }
  get allBreaks() { return plc.doc.model.program_units.flatMap((u) => this.breaks(u).map((line) => ({ unit_id: u.id, line }))); }

  // Session -------------------------------------------------------------------------------
  /** A session walks through one task, so it takes no study of a whole CPU. */
  get studies() { return plc.doc.studies.filter((s) => s.kind !== "resource"); }
  /** The study that fits best to a program: the open one, then one that runs it, then any. */
  studyFor(unit: Unit | undefined): Study | undefined {
    const { doc } = plc, all = this.studies, runs = (s: Study) => runsOf(doc.model, s)?.instances.some((i) => i.unit_id === unit?.id);
    return all.find((s) => s.id === this.session?.study) ?? all.find((s) => s.kind === "controller" && runs(s)) ?? all.find(runs) ?? all[0];
  }
  async start(study: string) {
    const doc = plc.doc, key = inputKey(doc, study);
    if (key === null) return;
    const mine = (this.turn += 1), project = plc.project;
    if (this.session?.study !== study) plc.set({ forces: [], overriding: false }); // they belong to the tags of another run
    if (this.session) this.put({ busy: "start", error: "" });
    try {
      const now = await api.automation.debug(project, this.question(doc, study, "start", null));
      if (mine !== this.turn || project !== bench.state.project) return;
      plc.set({ tab: "programs", debug: { study, key, doc, now, trails: this.trails({}, now), held: [], back: [], frame: 0, busy: null, pausing: false, error: "", tick: 1 } });
      this.look(0);
      for (const d of now.diagnostics) plc.tell(d);
    } catch (e) { this.failed(e, mine, project); }
  }
  stop() { this.turn += 1; plc.set({ debug: null, forces: [], overriding: false }); }
  pause() { this.put({ pausing: true }); }
  /** One command. A long way comes in parts; each part is shown, and a pause counts between two of them. */
  async go(command: Command) {
    if (command === "stay" ? !this.session || this.session.busy || this.old || !this.session.now.state : !this.canMove) return;
    const mine = (this.turn += 1), project = plc.project, first = this.session!;
    this.put({ busy: command, pausing: false, error: "", ...(command === "stay" ? {} : { back: [...first.back, { now: first.now, trails: first.trails, held: first.held }].slice(-MOST_BACK) }) });
    try {
      for (;;) {
        const s = this.session!, forces = plc.state.forces, now = await api.automation.debug(project, this.question(s.doc, s.study, command, s.now.state));
        if (mine !== this.turn || project !== bench.state.project || !this.session) return;
        // Between two scans a repeated question has no statements to show; those of the last answer still count.
        const kept = command === "stay" && now.status !== "statement" ? { ...now, frames: now.frames.map((f, k) => ({ ...f, beside: this.session!.now.frames[k]?.beside ?? [] })) } : now;
        // An override acts from the next scan that starts. Did one start with these?
        const first = s.now.scan + (s.now.status === "statement" ? 1 : 0), started = now.scan - (now.status === "statement" || now.status === "fault" ? 0 : 1);
        this.put({ now: kept, trails: this.trails(this.session.trails, now), held: command !== "stay" && started >= first ? recorded(this.session.held, first, forces) : this.session.held, tick: this.session.tick + 1 });
        if (now.status !== "working" || this.session.pausing || this.old) break;
      }
      this.put({ busy: null, pausing: false });
      if (command !== "stay") this.look(this.session!.now.place ? this.session!.now.frames.length - 1 : Math.max(0, this.session!.now.frames.findIndex((f) => f.unit_id === plc.unit?.id)));
    } catch (e) { this.failed(e, mine, project); }
  }
  /** To the position before the last command. It was calculated once and cannot have changed. */
  back() {
    const s = this.session, last = s?.back.at(-1);
    if (!s || !last || s.busy) return;
    this.put({ ...last, back: s.back.slice(0, -1), error: "", tick: s.tick + 1 });
    this.look(last.now.place ? last.now.frames.length - 1 : 0);
    // A name that is watched since then has no value in the old answer.
    if (plc.state.watched.some((name) => !last.now.watch.some((w) => w.name === name))) void this.go("stay");
  }
  /** Shows the program and the variables of one open call. */
  look(frame: number) {
    const found = this.session?.now.frames[frame];
    if (!found) return;
    this.put({ frame, tick: this.session!.tick + 1 });
    if (plc.doc.model.program_units.some((u) => u.id === found.unit_id)) plc.set({ unitId: found.unit_id });
  }
  private question(data: AutomationDoc, study_id: string, command: Command, state: string | null): Question {
    return { data, study_id, command, state, breakpoints: this.allBreaks, forces: plc.state.forces.map(({ name: _, ...f }) => f), watch: plc.state.watched };
  }
  private trails(old: Trails, now: Answer): Trails { return Object.fromEntries(now.watch.map((w) => [w.name, longer(old[w.name], w.changes)])); }
  private failed(e: unknown, mine: number, project: string) {
    if (mine !== this.turn || project !== bench.state.project) return;
    this.put({ busy: null, pausing: false, error: e instanceof ApiError ? e.diagnostics.map((d) => d.message).join(". ") : "The session could not go on" });
    plc.complain(e);
  }

  // Watch and overrides -------------------------------------------------------------------
  watch(name: string) {
    const clean = name.trim();
    if (!clean || plc.state.watched.some((w) => w.toUpperCase() === clean.toUpperCase())) return;
    plc.set({ watched: [...plc.state.watched, clean].slice(-50) });
    void this.go("stay");
  }
  unwatch(name: string) { plc.set({ watched: plc.state.watched.filter((w) => w !== name) }); }
  forceOf(row: { target_id: string; port?: string }) { return plc.state.forces.find((f) => sameTarget(f, row)); }
  /** Overrides have to be allowed first. Without that no value can be held, and taking it back releases all. */
  allow(on: boolean) { plc.set(on ? { overriding: true } : { overriding: false, forces: [] }); }
  force(row: TagRow, value: unknown) { if (plc.state.overriding) plc.set({ forces: [...plc.state.forces.filter((f) => !sameTarget(f, row)), { target_id: row.target_id, ...(row.port === undefined ? {} : { port: row.port }), name: row.name, value }].slice(-100) }); }
  release(row?: { target_id: string; port?: string }) { plc.set({ forces: row ? plc.state.forces.filter((f) => !sameTarget(f, row)) : [] }); }
  /** Names that can be watched: every tag of the run and every variable of its programs. */
  names(): string[] {
    const s = this.session;
    if (!s) return [];
    const model = s.doc.model, ids = new Set(runsOf(model, s.doc.studies.find((x) => x.id === s.study)!)?.instances.map((i) => i.id));
    return [...s.now.tags.filter((t) => t.role !== "process" && t.role !== "channel" && t.port === undefined).map((t) => t.name), ...places(model).flatMap((p) => p.resource.program_instances).filter((i) => ids.has(i.id)).flatMap((i) => model.program_units.find((u) => u.id === i.unit_id)?.variables.filter((v) => v.section !== "in_out").map((v) => `${i.name}.${v.name}`) ?? [])];
  }
}
export const walker = new Debugger();
