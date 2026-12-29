import type { PVYieldResult, PlcScanResult } from "@quantic/contracts";
import { useState, type ReactNode } from "react";
import { api, ApiError, type Diagnostic, type InputEventRow, type StudyResponse } from "../api";
import type { WorkspaceProps } from "./types";
export type ModelData = Record<string, unknown>;
export function SuitePanel({ context, title, graph, editor }: {
  context: WorkspaceProps; title: string;
  graph: (data: ModelData) => ReactNode;
  editor?: (data: ModelData, update: (data: ModelData) => void) => ReactNode;
}) {
  const [data, setData] = useState<ModelData>(context.model.data as unknown as ModelData);
  const [text, setText] = useState(JSON.stringify(data, null, 2));
  const [etag, setEtag] = useState(context.model.etag);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [issues, setIssues] = useState<Diagnostic[]>([]);
  const [result, setResult] = useState<StudyResponse>();
  const [events, setEvents] = useState<InputEventRow[]>([]);
  const [page, setPage] = useState(0);
  const update = (value: ModelData) => {
    setData(value); setText(JSON.stringify(value, null, 2)); setDirty(true); setResult(undefined);
  };
  const fail = (error: unknown) => setIssues(error instanceof ApiError ? error.diagnostics :
    [{ code: "MODEL_INPUT", message: String(error), severity: "error" }]);
  async function save() {
    setBusy(true); setIssues([]);
    try {
      const value: unknown = JSON.parse(text);
      if (!value || typeof value !== "object" || Array.isArray(value)) throw Error("Model must be an object");
      const saved = await api.save(context.projectPath, { ...context.model, etag }, value as ModelData);
      setEtag(saved.etag); setData(value as ModelData); setDirty(false);
    } catch (error) { fail(error); } finally { setBusy(false); }
  }
  async function run(preview?: InputEventRow[]) {
    setBusy(true); setIssues([]); setResult(undefined); setPage(0);
    try {
      const response = await api.run(context.projectPath, context.studyId, context.reportFormat, preview);
      setResult(response); setEvents(response.input_events ?? []);
    }
    catch (error) { fail(error); } finally { setBusy(false); }
  }
  function download(name: string, content: string) {
    const url = URL.createObjectURL(new Blob([content], {type: "text/plain"}));
    const link = document.createElement("a"); link.href = url; link.download = name; link.click(); URL.revokeObjectURL(url);
  }
  const pv = result?.study_type === "pv.yield" ? result.result as PVYieldResult : undefined;
  const plc = result?.study_type === "plc.scan" ? result.result as PlcScanResult : undefined;
  const execution = (pv ?? plc)?.execution;
  const rows = execution?.series.samples ?? [];
  const signals = execution?.series.signals ?? [];
  const pageSize = 25;
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  function pdfDownload(name: string, encoded: string) {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], {type: "application/pdf"}));
    const link = document.createElement("a"); link.href = url; link.download = name; link.click(); URL.revokeObjectURL(url);
  }
  return <section className="suite-workspace" aria-label={title}>
    <h2>{title}</h2>
    <p>Local studies only. No live equipment or online data access.</p>
    <div className="suite-graph">{graph(data)}</div>
    {editor && <fieldset disabled={busy}>{editor(data, update)}</fieldset>}
    <details><summary>Model properties JSON</summary>
      <textarea aria-label="Suite model JSON" value={text} disabled={busy}
        onChange={event => {setText(event.target.value); setDirty(true); setResult(undefined);}} />
    </details>
    <div className="suite-actions">
      <button onClick={save} disabled={!dirty || busy}>Save suite model</button>
      <button onClick={() => run()} disabled={dirty || busy || !context.studyId}>Run suite study</button>
      <span role="status">{dirty ? "Unsaved model changes" : "Saved suite model"}</span>
    </div>
    {events.length > 0 && <fieldset disabled={busy || dirty} className="event-preview">
      <legend>PLC input events</legend>
      <p>Changes apply to this preview only. Run suite study reloads the saved events.</p>
      <div className="table-scroll"><table>
        <thead><tr><th>Time (ms)</th>{Object.keys(events[0].values).map(k => <th key={k}>{k}</th>)}</tr></thead>
        <tbody>{events.map((row,i) => {
          function change(next: InputEventRow) {
            setResult(undefined);
            setEvents(events.map((item,j) => i === j ? next : item));
          }
          return <tr key={i}>
            <td><input type="number" min={0} step={1} disabled={!i} aria-label={`Time at row ${i+1}`}
              value={Number.isFinite(row.time_ms) ? row.time_ms : ""}
              onChange={e => change({...row, time_ms:e.target.valueAsNumber})}/></td>
            {Object.keys(events[0].values).map(k => <td key={k}>
              <input type="checkbox" aria-label={`${k} at row ${i+1}`} checked={row.values[k]}
                onChange={e => change({...row, values:{...row.values,[k]:e.target.checked}})}/>
            </td>)}
          </tr>;
        })}</tbody>
      </table></div>
      <button onClick={() => run(events)}>Run event preview</button>
      {result?.preview && <strong role="status"> Unsaved input-event preview</strong>}
    </fieldset>}
    <ul aria-label="Suite diagnostics">{issues.map((issue, i) => <li key={i}>
      <strong>{issue.code}</strong>: {issue.message}
    </li>)}</ul>
    {result && <section aria-label="Suite result">
      <div className="study-summary">
        {execution && <>
          <div><small>Execution status</small><strong>{execution.status}</strong></div>
          <div><small>Reached time (s)</small><strong>{execution.reached_time_s}</strong></div>
        </>}
        {pv && <>
          <div><small>Valid intervals</small><strong>{pv.coverage.valid_intervals} / {pv.coverage.expected_intervals}</strong></div>
          <div><small>Covered AC energy (Wh)</small><strong>{pv.period.ac_energy_wh?.toFixed(2) ?? "Unavailable"}</strong></div>
        </>}
        {plc && <div><small>Completed scans</small><strong>{plc.scans.length}</strong></div>}
      </div>
      {execution && <section aria-label="Study trace">
        <h3>Time-series results</h3>
        <ul aria-label="Execution diagnostics">{execution.diagnostics.map((d, i) => <li key={i}><strong>{d.code}</strong>: {d.message}</li>)}</ul>
        <div className="table-scroll"><table>
          <thead><tr><th scope="col">Time ({execution.series.time_axis.kind === "utc" ? "UTC" : "s"})</th>
            {signals.map(signal => <th key={signal.signal_id} scope="col">{signal.name} ({signal.unit})</th>)}</tr></thead>
          <tbody>{rows.slice(page*pageSize, (page+1)*pageSize).map((row, i) => <tr key={i}>
            <th scope="row">{row.time}</th>
            {signals.map(signal => { const cell = row.values[signal.signal_id]; return <td key={signal.signal_id}>{cell?.status === "valid" ? (typeof cell.value === "number" ? Number(cell.value.toPrecision(6)).toString() : String(cell.value)) : cell?.status ?? "Unavailable"}</td>; })}
          </tr>)}</tbody>
        </table></div>
        <div className="suite-actions"><button onClick={() => setPage(p => Math.max(0,p-1))} disabled={page === 0}>Previous</button>
          <span aria-live="polite">Page {page+1} of {pageCount}</span>
          <button onClick={() => setPage(p => Math.min(pageCount-1,p+1))} disabled={page+1 >= pageCount}>Next</button></div>
      </section>}
      <div className="suite-actions"><button onClick={() => download(`${context.studyId}-report.md`, result.report_markdown)}>Download suite Markdown</button>
      <button onClick={() => download(`${context.studyId}-results.json`, JSON.stringify(result.result, null, 2))}>Download suite results</button>
      {result.report_pdf_base64 && <button onClick={() => pdfDownload(`${context.studyId}-report.pdf`, result.report_pdf_base64!)}>Download suite PDF</button>}</div>
      <details><summary>Report text</summary><pre>{result.report_markdown}</pre></details>
      <details><summary>Raw result JSON</summary><pre>{JSON.stringify(result.result, null, 2)}</pre></details>
    </section>}
  </section>;
}
