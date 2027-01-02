import type { StudyResultV1 } from "@quantic/contracts";
import { format } from "../preferences";
import { Table } from "../results/Results";
import { Chart } from "./Chart";
import { PLANT } from "./commands";

const cell = (value: number | string | null, digits: number) => (typeof value === "string" ? value : format(value, digits));
const head = (c: { label: string; unit: string }) => (c.unit ? `${c.label} (${c.unit})` : c.label);

/** One view for every plant study: outcome, checks, charts, tables, working. */
export function StudyResults({ result }: { result: StudyResultV1 }) {
  return (
    <div className="page">
      <p><b>{PLANT.find(([s]) => s === result.study)![1]}</b>, scenario {result.scenario_id ?? "base data"}.</p>
      {result.messages.map((m) => <p key={m} className="message">{m}.</p>)}
      {result.summary.length > 0 && <dl>{result.summary.map((f) => <div key={f.label} className="fact"><dt>{f.label}</dt><dd>{cell(f.value, f.digits)} {f.value === null ? "" : f.unit}</dd></div>)}</dl>}
      {result.messages.some((m) => m.startsWith("Not verified")) && <p className="note">Some checks stay open, because the input does not say enough. They are not passed.</p>}
      {result.limits_checked || result.violations.length > 0 ? <Table caption="Limits exceeded" head={["Element", "Check", "Value", "Limit"]} rows={result.violations.map((v) => ({ id: v.element_id, cells: [v.element_id, v.kind, format(v.value, 3), `${format(v.limit, 3)} ${v.unit}`] }))} /> : !result.messages.some((m) => m.startsWith("Not verified")) && <p className="note">No limit was given, so nothing was checked.</p>}
      {result.charts.map((c) => <Chart key={c.title} data={c} />)}
      {result.tables.map((t) => <div key={t.title}><Table caption={t.title} head={t.columns.map(head)} rows={t.rows.map((r) => ({ ...(r.element_id ? { id: r.element_id } : {}), cells: r.cells.map((v, k) => cell(v, t.columns[k]!.digits)) }))} />{t.note && t.rows.length > 0 && <p className="note">{t.note}</p>}</div>)}
      <h3>Working</h3><ul>{result.working.map((w) => <li key={w}>{w}</li>)}</ul>
      <h3>Assumptions</h3><ul>{result.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}
