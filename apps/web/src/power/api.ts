import type { Network, Row } from "./model";
import type { Diagrams } from "./diagram/layout";

export type LibraryType = { group: string; source: string; note: string; type: { id: string; name: string } & Record<string, unknown> };
export type Library = { library_id: string; name: string; source: string; license: string; notes: string[]; types: LibraryType[] };
export type Diagnostic = { code: string; message: string; severity: string; element_ref: { element_type: string; element_id: string; field?: string } | null };
export type Studies = { schema_version: string; cases: Row[]; commands: Record<string, any>[] };
export type Documents = { network: Network; diagrams: Diagrams; studies: Studies };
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
