import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type StoredRun } from "../api";
import { download } from "../datamanager/DataManager";
import { Tabs } from "../dialogs/Modal";
import { StudyResults } from "../plant/StudyResults";
import { format } from "../preferences";
import { FaultResults } from "../shortcircuit/FaultResults";
import { bench, outcome, useBench } from "../store";

type Page = "summary" | "terminals" | "branches" | "sources" | "contingencies" | "working" | "compare";
export function Table({ head, rows, caption }: { head: string[]; caption: string; rows: { id?: string; cells: ReactNode[] }[] }) {
  const { state } = useBench();
  if (!rows.length) return <p className="note">{caption}: none.</p>;
  return <table><caption>{caption}</caption><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((r, k) => (
    <tr key={k} className={r.id && state.selection.includes(r.id) ? "selected" : ""}>{r.cells.map((c, j) => <td key={j}>{j === 0 && r.id ? <button className="link" onClick={() => bench.select([r.id!], true)} onDoubleClick={() => bench.edit(r.id!)}>{c}</button> : c}</td>)}</tr>))}</tbody></table>;
}
const UNITS: Record<string, [number, string]> = { percent: [1, "%"], pu: [4, "pu"], MW: [3, "MW"] };
const violation = (v: any) => { const [digits, unit] = UNITS[v.unit]!; return { id: v.element_id, cells: [v.element_id, v.kind.replaceAll("_", " "), `${format(v.value, digits)} ${unit}`, `${format(v.limit, digits)} ${unit}`] }; };

export function Results() {
  const { state, stale } = useBench(), { shown, runs, doc } = state;
  const [page, setPage] = useState<Page>("summary"), [other, setOther] = useState<StoredRun | null>(null);
  const result = shown?.result, contingency = !!result && "contingencies" in result, faults = !!result && "faults" in result, plant = !!result && "study" in result;
  const pages: [Page, string][] = !result ? [] : contingency ? [["contingencies", "Outages"], ["summary", "Base case"]] : [["summary", "Summary"], ["terminals", "Terminals"], ["branches", "Branches"], ["sources", "Sources"], ["working", "Working"], ["compare", "Compare"]];
  useEffect(() => { if (contingency) setPage("contingencies"); }, [shown?.envelope.run_id, contingency]);
  const active = pages.some(([p]) => p === page) ? page : contingency ? "contingencies" : "summary";
  const exportReport = async (kind: "markdown" | "pdf") => {
    if (stale && !window.confirm("The inputs changed after this run. Export this historical result? The report says that it is not current.")) return;
    const { envelope } = shown!;
    try {
      download(`${state.project}-${envelope.run_id}.${kind === "pdf" ? "pdf" : "md"}`, await api.report(state.project!, envelope, kind, stale));
    } catch (error) { bench.say("error", `No report was made. ${(error as Error).message}`); }
  };
  const picked = useRef(""), place = `${state.project}/${state.caseId}`;
  useEffect(() => { picked.current = ""; setOther(null); }, [place]);
  const pick = async (id: string) => {
    picked.current = id;
    if (!id) { setOther(null); return; }
    try {
      const run = await api.result(state.project!, state.caseId, id);
      if (picked.current === id) setOther(run);
    } catch (error) { if (picked.current === id) bench.say("error", `That run could not be read. ${(error as Error).message}`); }
  };
  return (
    <section className="results" aria-label="Results">
      <aside aria-label="Runs"><h2>Runs of this study case</h2>{!runs.length && <p className="note">No runs yet. Press F10 for a load flow.</p>}
        <ul>{runs.map(({ envelope: e, freshness }) => <li key={e.run_id}><button className={shown?.envelope.run_id === e.run_id ? "current" : ""} onClick={() => void bench.show(e)}><b>{e.command_id}</b><br />{e.run_id.slice(4, 20)}<br />{outcome(e)}, {freshness}</button></li>)}</ul></aside>
      <div className="scroll">
        {!shown ? <p className="empty">Run a study, or choose a stored run on the left.</p> : <>
          <div className="bar"><h2>{shown.envelope.command_id}</h2><span className={`badge ${stale ? "stale" : ""}`}>{stale ? "Stale: inputs changed after this run" : "Current"}</span><span className="note">{outcome(shown.envelope)}</span>
            <button disabled={!result} onClick={() => void exportReport("pdf")}>Report PDF</button><button disabled={!result} onClick={() => void exportReport("markdown")}>Report text</button>
            {!contingency && ["tap_positions", "shunt_steps"].some((k) => Object.keys(result?.controls?.[k] ?? {}).length > 0) && <button disabled={stale || !bench.scenarioId} title={bench.scenarioId ? "" : "Activate a scenario first; solved taps and steps are written there"} onClick={() => void bench.previewUpdate()}>Update model</button>}</div>
          {faults && <FaultResults result={result!} />}{plant && <StudyResults key={shown.envelope.run_id} result={result as any} />}
          {!result && <p className="empty">This run has no result: {shown.envelope.diagnostics.map((d) => d.message).join("; ") || shown.envelope.lifecycle}</p>}
          {result && !faults && !plant && <><Tabs label="Result pages" value={active} onChange={setPage} tabs={pages} /><div role="tabpanel" className="page">
            {active === "summary" && contingency && <Table caption="Limits exceeded in the base case" head={["Element", "Check", "Value", "Limit"]} rows={result.base_case.violations.map(violation)} />}
            {active === "summary" && !contingency && <>
              <dl><dt>Method</dt><dd>{result.method}</dd><dt>Status</dt><dd>{result.status} in {result.iterations} iterations</dd><dt>Scenario</dt><dd>{result.scenario_id ?? "base data"}</dd>
                <dt>Engine</dt><dd>{shown.envelope.engine} {shown.envelope.engine_version}</dd><dt>Input SHA-256</dt><dd className="hash">{shown.envelope.input_hash}</dd><dt>Signs</dt><dd>{result.sign_convention}</dd></dl>
              {result.totals && <><p>Generation = load + shunts + losses + residual</p><p className="sum">{format(result.totals.generation_mw, 3)} = {format(result.totals.load_mw, 3)} + {format(result.totals.shunt_mw, 3)} + {format(result.totals.losses_mw, 3)} + ({result.totals.balance_residual_mw.toExponential(1)}) MW</p>
                {result.totals.unsupplied_load_mw > 0 && <p>Load without supply: {format(result.totals.unsupplied_load_mw, 3)} MW</p>}</>}
              {result.valid ? <Table caption="Limits exceeded" head={["Element", "Check", "Value", "Limit"]} rows={result.violations.map(violation)} /> : <p className="error">Not converged. No voltages or flows are shown, because the last iteration is not a solution.</p>}
              <Table caption="Control state" head={["Element", "State"]} rows={[...Object.entries(result.controls?.tap_positions ?? {}).map(([k, v]) => ({ id: k, cells: [k, `tap ${Number.isInteger(v) ? v : format(v as number, 3)}`] })), ...Object.entries(result.controls?.shunt_steps ?? {}).map(([k, v]) => ({ id: k, cells: [k, `${v} steps on`] })), ...Object.entries(result.controls?.at_reactive_limit ?? {}).map(([k, v]) => ({ id: k, cells: [k, `machines held at Q${v}`] }))]} /></>}
            {active === "terminals" && <Table caption="Terminal voltages" head={["Terminal", "u (pu)", "U (kV)", "Angle (deg)"]} rows={result.terminals.map((t: any) => ({ id: t.terminal_id, cells: t.supplied ? [t.terminal_id, format(t.vm_pu, 4), format(t.vm_kv, 3), format(t.va_degree, 3)] : [t.terminal_id, "no supply", "-", "-"] }))} />}
            {active === "branches" && <Table caption="Branch flows" head={["Element", "Side", "Terminal", "P (MW)", "Q (Mvar)", "I (kA)", "Loading (%)"]} rows={result.branches.flatMap((b: any) => (b.sides.length ? b.sides : [{ side: "-", terminal_id: "-", p_mw: b.p_mw }]).map((s: any) => ({ id: b.element_id, cells: [b.element_id, s.side, s.terminal_id, format(s.p_mw, 3), format(s.q_mvar, 3), format(s.i_ka, 4), format(s.loading_percent, 1)] })))} />}
            {active === "sources" && <Table caption="Voltage-controlling sources" head={["Terminal", "Control", "P (MW)", "Q (Mvar)", "Qmin", "Qmax"]} rows={result.sources.map((s: any) => ({ id: s.node_id, cells: [s.node_id, s.control, format(s.p_mw, 3), format(s.q_mvar, 3), format(s.q_min_mvar, 2), format(s.q_max_mvar, 2)] }))} />}
            {active === "working" && <><p>Mismatch = specified power - calculated power, with S = V conj(Y V). The solver stops when the largest mismatch times the base is within the tolerance.</p>
              <Table caption="Iterations" head={["Terminal", "Control round", "Iteration", "Largest mismatch (pu)", "Action"]} rows={shown.trace.slice(0, 200).map((t: any) => ({ ...(t.worst_node ? { id: t.worst_node } : {}), cells: [t.worst_node ?? "-", t.outer ?? 0, t.iteration ?? "-", t.max_mismatch_pu?.toExponential(3) ?? "-", t.control_actions?.join("; ") ?? ""] }))} />
              {shown.trace.length > 200 && <p className="note">First 200 of {shown.trace.length} rows. The stored run file has all of them.</p>}
              {shown.trace[0]?.jacobian_diagonal_of_worst_node && <Table caption={`Jacobian entries of ${shown.trace[0].worst_node} in the first iteration`} head={["Derivative", "Value (pu)"]} rows={Object.entries(shown.trace[0].jacobian_diagonal_of_worst_node).map(([k, v]) => ({ cells: [k, format(v as number, 5)] }))} />}</>}
            {active === "compare" && <><label>Compare with <select value={other?.envelope.run_id ?? ""} onChange={(e) => void pick(e.target.value)}><option value="">Choose a run</option>{runs.filter((r) => r.envelope.valid_result && r.envelope.run_id !== shown.envelope.run_id).map((r) => <option key={r.envelope.run_id} value={r.envelope.run_id}>{r.envelope.run_id.slice(4, 20)} {r.envelope.command_id}, {r.freshness}</option>)}</select></label>
              {other?.result && !("terminals" in other.result) && <p className="note">That run is another kind of study. Choose a load flow run.</p>}
              {other?.result && "terminals" in other.result && <><p className="note">This run: {result.scenario_id ?? "base data"}, {result.method}. Other run: {other.result.scenario_id ?? "base data"}, {other.result.method}, engine {other.envelope.engine_version}, input {other.envelope.input_hash.slice(0, 12)}.</p>
                <Table caption="Voltage difference" head={["Terminal", "This run (pu)", "Other run (pu)", "Difference (pu)"]} rows={result.terminals.map((t: any) => { const o = other.result!.terminals.find((x: any) => x.terminal_id === t.terminal_id); return { id: t.terminal_id, cells: [t.terminal_id, format(t.vm_pu, 4), format(o?.vm_pu, 4), t.vm_pu !== null && o?.vm_pu != null ? format(t.vm_pu - o.vm_pu, 4) : "-"] }; })} />
                <Table caption="Loading difference" head={["Element", "This run (%)", "Other run (%)"]} rows={result.branches.map((b: any) => ({ id: b.element_id, cells: [b.element_id, format(b.loading_percent, 1), format(other.result!.branches.find((x: any) => x.element_id === b.element_id)?.loading_percent, 1)] }))} /></>}</>}
            {active === "contingencies" && <>{result.contingencies.map((c: any) => <details key={c.id} open={c.violations.length > 0 || c.unsupplied_terminal_ids.length > 0}><summary><b>{c.id}</b> {c.evaluation !== "full_ac" ? "not evaluated" : c.status === "partial" ? "solved, part of the network has no supply" : c.status.replaceAll("_", " ")}{c.worst_loading_percent !== null ? `, worst loading ${format(c.worst_loading_percent, 1)} %` : ""}{c.unsupplied_load_mw > 1e-9 ? `, ${format(c.unsupplied_load_mw, 2)} MW lost` : ""}{c.dc_worst_loading_percent !== null ? `, DC ${format(c.dc_worst_loading_percent, 1)} %` : ""}{c.violations.length ? `, ${c.violations.length} limits exceeded` : ""}</summary>
              <p>Out: {c.element_ids.map((id: string, k: number) => <span key={id}>{k > 0 && ", "}<button className="link" onClick={() => bench.select([id], true)}>{id}</button></span>)}</p>{c.unsupplied_terminal_ids.length > 0 && <p>Without supply: {c.unsupplied_terminal_ids.join(", ")}</p>}{c.violations.length > 0 && <Table caption="Limits exceeded" head={["Element", "Check", "Value", "Limit"]} rows={c.violations.map(violation)} />}{c.diagnostics.filter((d: string) => !d.startsWith("unsupplied: ")).map((d: string) => <p key={d} className="note">{d}</p>)}</details>)}
              {result.contingencies.some((c: any) => c.evaluation !== "full_ac") && <p className="note">Outages marked not evaluated were ranked by DC only. They are not shown to be safe.</p>}</>}
          </div></>}
        </>}
        {!doc && null}
      </div>
    </section>
  );
}
