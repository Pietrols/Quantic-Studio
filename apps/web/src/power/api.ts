import type { SimulationResultV1 } from "@quantic/contracts";
import type { Network, Row } from "./model";
import type { Diagrams } from "./diagram/layout";
import type { Answer, Question } from "./automation/debugger";
import type { AutomationDoc, Model as PlcModel, Profile, Study as PlcStudy } from "./automation/model";
import type { CircuitsDoc, Element as CircuitElement, Kind as CircuitKind, Model as CircuitModel, Port as CircuitPort } from "./circuits/model";
import type { Drawing, Item, Sketch, SolarDoc, SolarFile } from "./solar/model";

export type LibraryType = { group: string; source: string; note: string; type: { id: string; name: string } & Record<string, unknown> };
export type Library = { library_id: string; name: string; source: string; license: string; notes: string[]; types: LibraryType[] };
export type Diagnostic = { code: string; message: string; severity: string; element_ref: { element_type: string; element_id: string; field?: string } | null };
export type Studies = { schema_version: string; cases: Row[]; commands: Record<string, any>[] };
export type Documents = { network: Network; diagrams: Diagrams; studies: Studies; solar: SolarDoc; automation: AutomationDoc; circuits: CircuitsDoc };
export type Kind = keyof Documents;
export type Envelope = {
  run_id: string; study_case_id: string; command_id: string; input_hash: string; engine: string; engine_version: string;
  lifecycle: "queued" | "running" | "completed" | "failed" | "cancelled"; convergence: "not_evaluated" | "converged" | "partial" | "not_converged";
  limit_assessment: "not_evaluated" | "passed" | "violated"; diagnostics: Diagnostic[]; valid_result: boolean;
};
export type StoredRun = { envelope: Envelope; result: Record<string, any> | null; trace: Record<string, any>[]; freshness: "current" | "stale" };
export type RunEvent = { type: "state"; state: string } | { type: "progress"; done: number; total: number; text: string } | { type: "finished"; envelope: Envelope };
export type Method = { method: string; engine: string | null; reason: string | null };

export class ApiError extends Error {
  constructor(public status: number, public diagnostics: Diagnostic[]) {
    super(diagnostics.map((d) => d.message).join("; "));
  }
}
const problem = (code: string, message: string): Diagnostic => ({ code, message, severity: "error", element_ref: null });

async function send(path: string, method = "GET", body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, body === undefined ? { method } : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, [problem("API_UNAVAILABLE", "The local Quantic service does not answer. Your edits are kept here; start the service and try again.")]);
  }
  if (response.ok) return response;
  const data = await response.json().catch(() => null);
  throw new ApiError(response.status, data?.diagnostics ?? [problem(response.status >= 500 ? "API_UNAVAILABLE" : "HTTP_ERROR", `The local service answered with HTTP ${response.status}. Your edits are kept here.`)]);
}
const call = async <T>(path: string, method?: string, body?: unknown) => (await send(path, method, body)).json() as Promise<T>;
const p = encodeURIComponent;

export const api = {
  get solar() { return solar; },
  get automation() { return automation; },
  get circuits() { return circuits; },
  report: async (project: string, run: Envelope, format: "markdown" | "pdf", stale: boolean) =>
    (await send(`/projects/${p(project)}/cases/${p(run.study_case_id)}/runs/${p(run.run_id)}/report?format=${format}${stale ? "&allow_stale=true" : ""}`)).blob(),
  projects: () => call<{ projects: string[] }>("/projects"),
  capabilities: () => call<{ load_flow_methods: Method[] }>("/capabilities"),
  create: (name: string, frequency_hz: number) => call("/projects", "POST", { name, frequency_hz }),
  libraries: (frequency_hz: number) => call<Library[]>(`/libraries?frequency_hz=${frequency_hz}`),
  importFile: (name: string, filename: string, text: string, frequency_hz: number) => call<{ project: string; report: Diagnostic[] }>("/imports", "POST", { name, filename, text, frequency_hz }),
  open: (name: string) => call<{ documents: { [K in Kind]: { etag: string; data: Documents[K] } } }>(`/projects/${p(name)}`),
  save: (name: string, kind: Kind, etag: string, data: unknown) => call<{ etag: string }>(`/projects/${p(name)}/documents/${kind}`, "PUT", { etag, data }),
  validate: (name: string, kind: Kind, data: unknown) => call<{ diagnostics: Diagnostic[] }>(`/projects/${p(name)}/validate/${kind}`, "POST", { data }),
  run: (name: string, case_id: string, command_id: string) => call<{ run_id: string }>(`/projects/${p(name)}/runs`, "POST", { case_id, command_id }),
  cancel: (name: string, run: string) => call(`/projects/${p(name)}/runs/${p(run)}/cancel`, "POST", {}),
  runs: (name: string, case_id: string) => call<{ runs: { envelope: Envelope; freshness: string }[] }>(`/projects/${p(name)}/cases/${p(case_id)}/runs`),
  result: (name: string, case_id: string, run: string) => call<StoredRun>(`/projects/${p(name)}/cases/${p(case_id)}/runs/${p(run)}`),
  updateModel: (name: string, case_id: string, run: string) =>
    call<{ network: Network; diff: { element_id: string; field: string; before: unknown; after: unknown }[]; not_stored: string[] }>(`/projects/${p(name)}/cases/${p(case_id)}/runs/${p(run)}/update-model`, "POST", {}),
};

export type Trace = { label: string; t: number[]; y: number[] };
export type Reading = {
  label: string; rows: number; summary: { minimum: number; maximum: number; mean: number; final: number; effective: number } | null;
  step: { final: number; overshoot_percent: number | null; peak: number | null; peak_time_s: number | null; rise_time_s: number | null; settling_time_s: number | null } | null;
  at: { t: number; before: number | null; after: number | null }[];
};
export type BodeCurve = { frequency_hz: number[]; decibel: number[]; phase_deg: number[] };
/** What one instrument shows, as the engine read it. `rows` have their value as text already, so terminal and screen say the same. */
export type Meter = {
  element: string; type: string; title: string; state: "repeats" | "steady" | "moving" | "rest" | "frequency"; window_s: [number, number] | null; face: string[]; note: string;
  rows: { name: string; of: string; value: number | null; unit: string; text: string }[]; curve?: BodeCurve; corners?: { side: "lower" | "upper"; frequency_hz: number; phase_deg: number }[];
};
export type BillRow = { quantity: number; names: string[]; title: string; type: string; value: string; name: string; tolerance: number; fields: string };
export type Same = { same: boolean; differences: { where: string; stored: unknown; now: unknown }[] };
export type CircuitRun = { envelope: Envelope; result: SimulationResultV1 | null; waveforms: { signals: { label: string; source: string; unit: string }[]; rows: number; status: string; start_s: number | null; stop_s: number | null } | null; freshness: "current" | "stale" };
type Found = { total: number; rows: { name: string; watt: number; note: string }[] };
export type ExportFormat = "pdf" | "markdown" | "csv" | "dxf" | "svg" | "archive";
const at = (project: string) => `/projects/${p(project)}/solar`;
const solar = {
  files: (name: string) => call<{ files: SolarFile[] }>(`${at(name)}/files`),
  file: (name: string, id: string) => call<Record<string, any>>(`${at(name)}/files/${p(id)}`),
  addFile: (name: string, body: Record<string, unknown>) => call<SolarFile>(`${at(name)}/files`, "POST", body),
  averageDays: (name: string, body: Record<string, unknown>) => call<SolarFile>(`${at(name)}/average-days`, "POST", body),
  pvgis: (name: string, body: Record<string, unknown>) => call<SolarFile>(`${at(name)}/pvgis`, "POST", body),
  removeFile: (name: string, id: string) => call(`${at(name)}/files/${p(id)}/remove`, "POST", {}),
  checkFile: (name: string, id: string, data: SolarDoc) => call<{ diagnostics: Diagnostic[] }>(`${at(name)}/files/${p(id)}/check`, "POST", { data }),
  search: (kind: "modules" | "inverters", words: string) => call<Found>(`/solar/equipment/${kind}?words=${p(words)}`),
  equipment: (kind: "modules" | "inverters", name: string) => call<{ value: Item; notes: string[] }>(`/solar/equipment/${kind}/${p(name)}`),
  equipmentFile: (kind: "pan" | "ond", text: string) => call<{ value: Item; notes: string[] }>("/solar/equipment-file", "POST", { kind, text }),
  sketch: (body: { text: string; unit_m: number | null }) => call<Sketch>("/solar/sketch", "POST", body),
  compare: (name: string, body: Record<string, unknown>) => call<Record<string, any>>(`${at(name)}/compare`, "POST", body),
  startReplay: (name: string, data: string) => call<{ run_id: string }>(`${at(name)}/replay`, "POST", { data }),
  replay: (name: string, run: string) => call<{ envelope: Envelope; result: Record<string, any> | null }>(`${at(name)}/replay/${p(run)}`),
  preview: (name: string, data: SolarDoc, design_id: string) => call<{ drawing: Drawing | null; diagnostics: Diagnostic[] }>(`${at(name)}/preview`, "POST", { data, design_id }),
  run: (name: string, study_id: string) => call<{ run_id: string }>(`${at(name)}/runs`, "POST", { study_id }),
  runs: (name: string, study: string) => call<{ runs: { envelope: Envelope; freshness: string; totals?: Record<string, number> }[] }>(`${at(name)}/studies/${p(study)}/runs`),
  result: (name: string, study: string, run: string) => call<{ envelope: Envelope; result: Record<string, any> | null; freshness: "current" | "stale" }>(`${at(name)}/studies/${p(study)}/runs/${p(run)}`),
  startSeries: (name: string, body: { study_id: string; parameter: string; values: number[] }) => call<{ run_id: string }>(`${at(name)}/series`, "POST", body),
  series: (name: string, study: string, run: string) => call<{ envelope: Envelope; result: Record<string, any> | null }>(`${at(name)}/studies/${p(study)}/series/${p(run)}`),
  export: async (name: string, study: string, run: string, format: ExportFormat, stale: boolean) => (await send(`${at(name)}/studies/${p(study)}/runs/${p(run)}/export?format=${format}${stale ? "&allow_stale=true" : ""}`)).blob(),
  toNetwork: (name: string, body: Record<string, unknown>) => call<{ network: Network; generator: Record<string, any>; interval: number; start_utc: string; step_minutes: number; demand_kw: number | null; sun_kw: number; grid_on: boolean }>(`${at(name)}/to-network`, "POST", body),
};
const plcAt = (project: string, study?: string, run?: string) => `/projects/${p(project)}/automation${study === undefined ? "" : `/studies/${p(study)}/runs`}${run === undefined ? "" : `/${p(run)}`}`;
export type PlcExport = "pdf" | "markdown" | "csv" | "json";
const automation = {
  profiles: () => call<{ profiles: Profile[] }>("/automation/profiles"),
  check: (name: string, data: unknown) => call<{ diagnostics: Diagnostic[] }>(`${plcAt(name)}/check`, "POST", { data }),
  debug: (name: string, question: Question) => call<Answer>(`${plcAt(name)}/debug`, "POST", question),
  import: (name: string, data: unknown, request?: unknown, events?: unknown) => call<{ model: PlcModel; studies: PlcStudy[]; diagnostics: Diagnostic[] }>(`${plcAt(name)}/import`, "POST", { data, request, events }),
  run: (name: string, study_id: string, etag: string) => call<{ run_id: string }>(`${plcAt(name)}/runs`, "POST", { study_id, etag }),
  runs: (name: string, study: string) => call<{ runs: { envelope: Envelope; freshness: string }[] }>(plcAt(name, study)),
  result: (name: string, study: string, run: string) => call<{ envelope: Envelope; result: Record<string, any> | null; freshness: "current" | "stale" }>(plcAt(name, study, run)),
  scans: (name: string, study: string, run: string, first: number, count: number) => call<{ kept_from: number | null; kept: number; scans: Record<string, any>[]; next: number | null }>(`${plcAt(name, study, run)}/scans?first=${first}&count=${count}`),
  export: async (name: string, study: string, run: string, format: PlcExport, stale: boolean) => (await send(`${plcAt(name, study, run)}/export?format=${format}${stale ? "&allow_stale=true" : ""}`)).blob(),
  startReplay: (name: string, study: string, run: string) => call<{ run_id: string }>(`${plcAt(name, study, run)}/replay`, "POST", {}),
  replay: (name: string, run: string) => call<{ envelope: Envelope; result: { same: boolean; differences: { where: string; stored: unknown; now: unknown }[] } | null }>(`${plcAt(name)}/replay/${p(run)}`),
};
const runAt = (project: string, circuit: string, run?: string) => `/projects/${p(project)}/circuits/${p(circuit)}/runs${run === undefined ? "" : `/${p(run)}`}`;
const query = (rows: [string, string | number | null | undefined][]) => rows.filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => `${k}=${p(String(v))}`).join("&");
const circuits = {
  elements: () => call<{ elements: CircuitKind[] }>("/circuits/elements"),
  ports: (model: CircuitModel, elements: CircuitElement[]) => call<{ ports: CircuitPort[][] }>("/circuits/ports", "POST", { model, elements }),
  bill: (model: CircuitModel) => call<{ parts: BillRow[] }>("/circuits/bill", "POST", { model }),
  billFile: async (model: CircuitModel) => (await send("/circuits/bill?format=csv", "POST", { model })).blob(),
  check: (name: string, data: CircuitsDoc) => call<{ circuits: { id: string; ports: Record<string, Record<string, CircuitPort[]>>; diagnostics: Diagnostic[] }[]; diagnostics: Diagnostic[] }>(`/projects/${p(name)}/circuits/check`, "POST", { data }),
  run: (name: string, circuit_id: string, etag: string, study = "transient") => call<{ run_id: string }>(`/projects/${p(name)}/circuits/runs`, "POST", { circuit_id, etag, study }),
  runs: (name: string, circuit: string) => call<{ runs: { envelope: Envelope; freshness: string }[] }>(runAt(name, circuit)),
  result: (name: string, circuit: string, run: string) => call<CircuitRun>(runAt(name, circuit, run)),
  model: (name: string, circuit: string, run: string) => call<{ model: CircuitModel }>(`${runAt(name, circuit, run)}/model`),
  view: (name: string, circuit: string, run: string, signals: string[], points: number, start_s: number | null, stop_s: number | null) =>
    call<{ signals: Trace[] }>(`${runAt(name, circuit, run)}/view?${query([...signals.map((s): [string, string] => ["signal", s]), ["points", points], ["start_s", start_s], ["stop_s", stop_s]])}`),
  readings: (name: string, circuit: string, run: string, signals: string[], ask: { start_s: number | null; stop_s: number | null; band: number; at: number[]; final?: number }) =>
    call<{ signals: Reading[] }>(`${runAt(name, circuit, run)}/readings?${query([...signals.map((s): [string, string] => ["signal", s]), ["start_s", ask.start_s], ["stop_s", ask.stop_s], ["band", ask.band], ["final", ask.final], ...ask.at.map((t): [string, number] => ["at", t])])}`),
  csv: async (name: string, circuit: string, run: string, signals: string[], stale: boolean) => (await send(`${runAt(name, circuit, run)}/csv?${query([...signals.map((s): [string, string] => ["signal", s]), ["allow_stale", stale ? "true" : null]])}`)).blob(),
  report: async (name: string, circuit: string, run: string, format: "pdf" | "markdown", ask: { goals: Record<string, number>; band: number }, stale: boolean) =>
    (await send(`${runAt(name, circuit, run)}/report?${query([["format", format], ...Object.entries(ask.goals).map(([k, v]): [string, string] => ["goal", `${k}=${v}`]), ["band", ask.band], ["allow_stale", stale ? "true" : null]])}`)).blob(),
  startReplay: (name: string, circuit: string, run: string) => call<{ run_id: string }>(`${runAt(name, circuit, run)}/replay`, "POST", {}),
  replay: (name: string, run: string) => call<{ envelope: Envelope; result: Same | null }>(`/projects/${p(name)}/circuits/replay/${p(run)}`),
};
/** Live events of one run. Calls lost() once if the connection ends before the run does. */
export function watch(project: string, run: string, seen: (event: RunEvent) => void, lost: () => void) {
  const source = new EventSource(`/api/v1/projects/${p(project)}/runs/${p(run)}/events`);
  source.onmessage = (message) => {
    const event = JSON.parse(message.data) as RunEvent;
    if (event.type === "finished") source.close();
    seen(event);
  };
  source.onerror = () => {
    source.close();
    lost();
  };
  return () => source.close();
}

/** Follows a job to its end and gives back what `ask` then reads, or null when `still` says that nobody waits any more.
 *  A lost connection is not the end of the job: ask whether the result is stored, else connect again. The service sends all events from the start. */
export async function follow<T>(project: string, run: string, seen: (event: RunEvent) => void, ask: () => Promise<T>, still: () => boolean, pause = 1500, lost: () => void = () => undefined): Promise<T | null> {
  for (let unknown = 0; ; ) {
    const ended = await new Promise<boolean>((done) => {
      const stop = watch(project, run, (event) => {
        unknown = 0;
        if (!still()) { stop(); done(false); return; }
        seen(event);
        if (event.type === "finished") done(true);
      }, () => done(false));
    });
    if (!ended && still()) lost();
    if (!ended) await new Promise((r) => setTimeout(r, pause));
    if (!still()) return null;
    try { const found = await ask(); return still() ? found : null; }
    catch (e) {
      if (!still()) return null;
      // Without a stored result the job still runs, or the service is away. When it answers again and again that it knows neither, the job is gone.
      const waiting = e instanceof ApiError && (e.status === 0 || !ended && (e.status !== 404 || ++unknown < 4));
      if (!waiting) throw e;
    }
  }
}
