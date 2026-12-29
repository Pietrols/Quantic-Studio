import { useId, useState } from "react";
import { Modal } from "../dialogs/Modal";
import { freshId, rowsOf, type Network, type Row } from "../model";
import { bench, useBench, type PlantStudy } from "../store";
import { storeCommand } from "../studycase/StudyDialogs";
import { applies, choice, conflicts, inner, label, newCommand, newRow, NOTES, optional, parseSpectrum, PLANT, problem, SCHEMAS, spectrumText, targets, type Spec } from "./commands";

type InputProps = { name: string; spec: Spec; value: unknown; onChange: (value: unknown) => void; network: Network; command: Row; row?: Record<string, unknown>; shown?: string; compact?: boolean };

/** One value of a command. In a table the column head is the label, so the input carries its full name itself. */
function Input({ name, spec, value, onChange, network, command, row, shown, compact }: InputProps) {
  const id = useId(), s = inner(spec), numeric = s.type === "number" || s.type === "integer", list = targets(name, network, command, row);
  const written = (v: unknown) => (name === "spectrum" ? spectrumText(v as any[]) : v == null ? "" : String(v));
  const [text, setText] = useState(written(value)), [left, setLeft] = useState(false);
  const wrong = problem(name, spec, value), visible = wrong && (left || (text !== "" && wrong !== "Needed"));
  const common = { id, "aria-invalid": !!visible, "aria-label": compact ? `${label(name)}, ${shown}` : undefined, "aria-describedby": visible || (!compact && s.description) ? `${id}-help` : undefined, onBlur: () => setLeft(true) };
  const enter = (next: string) => {
    setText(next);
    if (name === "spectrum") onChange(parseSpectrum(next) ?? undefined);
    else if (next.trim() === "") onChange(optional(spec) ? null : undefined);
    else onChange(numeric ? (/^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(next.trim()) ? Number(next) : NaN) : next);
  };
  const options = s.enum && !list ? (s.enum as string[]).map((o) => [o, choice(o)] as [string, string]) : list;
  const field = options ? <select {...common} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value || (optional(spec) ? null : undefined))}><option value="">{optional(spec) ? "None" : "Choose"}</option>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
    : <input {...common} type="text" inputMode={numeric ? "decimal" : undefined} value={text} placeholder={name === "spectrum" ? "5, 20, 180; 7, 14, 0" : undefined} onChange={(e) => enter(e.target.value)} />;
  const help = visible ? <small id={`${id}-help`} className="error">Error: {wrong}</small> : !compact && s.description ? <small id={`${id}-help`}>{s.description}{optional(spec) ? ". Empty: no limit" : ""}</small> : null;
  return compact ? <>{field}{help}</> : <div className="option"><label htmlFor={id}>{label(name)}{optional(spec) ? "" : " *"}</label>{field}{help}</div>;
}

function Rows({ name, spec, rows, onChange, network, command }: { name: string; spec: Spec; rows: Record<string, unknown>[]; onChange: (rows: Record<string, unknown>[]) => void; network: Network; command: Row }) {
  const fields = Object.entries(spec.items.properties as Record<string, Spec>);
  // Rows need a stable key while they are edited, and the contract has no place for one.
  const [keys, setKeys] = useState(() => rows.map((_, k) => k)), add = () => { setKeys([...keys, Math.max(-1, ...keys) + 1]); onChange([...rows, newRow(spec.items, rows.map((r) => String(r.id)))]); };
  return (
    <fieldset className="rows"><legend>{label(name)}</legend>
      {rows.length > 0 && <div className="scroll"><table><thead><tr>{fields.map(([k, s]) => <th key={k} title={inner(s).description}>{label(k)}{optional(s) ? "" : " *"}</th>)}<th><span className="hidden">Remove</span></th></tr></thead>
        <tbody>{rows.map((row, n) => <tr key={keys[n]}>{fields.map(([k, s]) => <td key={k}><Input name={k} spec={s} value={row[k]} network={network} command={command} row={row} compact shown={`${label(name)} ${n + 1}`}
          onChange={(v) => onChange(rows.map((r, j) => (j === n ? { ...r, [k]: v, ...(k === "element_id" ? { side: undefined } : {}) } : r)))} /></td>)}
          <td><button className="plain" aria-label={`Remove ${label(name)} ${n + 1}`} onClick={() => { setKeys(keys.filter((_, j) => j !== n)); onChange(rows.filter((_, j) => j !== n)); }}>x</button></td></tr>)}</tbody></table></div>}
      <button onClick={add}>Add</button></fieldset>
  );
}

export function PlantDialog({ study }: { study: PlantStudy }) {
  const { state } = useBench(), { network, studies } = state.doc!, schema = SCHEMAS[study];
  const [draft, setDraft] = useState<Row>(() => (bench.command(study) as Row | undefined) ?? newCommand(study, freshId(new Set(studies.commands.map((c) => c.id)), study.replaceAll("_", "-")), network));
  const fields = Object.entries(schema.properties as Record<string, Spec>).filter(([k]) => !["schema_version", "study", "id"].includes(k) && applies(k, draft));
  const bad = fields.some(([k, s]) => (s.type === "array" ? s.items.properties && (draft[k] as Record<string, unknown>[]).some((row) => Object.entries(s.items.properties as Record<string, Spec>).some(([f, t]) => problem(f, t, row[f]))) : problem(k, s, draft[k])));
  const clashes = conflicts(draft), title = PLANT.find(([s]) => s === study)![1], put = (key: string, value: unknown) => setDraft((d) => ({ ...d, [key]: value }));
  const accept = (run: boolean) => {
    storeCommand(Object.fromEntries(Object.entries(draft).filter(([k]) => applies(k, draft))));
    if (run) void bench.run(study);
  };
  return (
    <Modal wide title={title} onClose={() => bench.set({ dialog: null })} actions={<><button onClick={() => bench.set({ dialog: null })}>Cancel</button><button disabled={bad || clashes.length > 0} onClick={() => accept(false)}>OK</button><button className="primary" disabled={bad || clashes.length > 0 || !!state.running} onClick={() => accept(true)}>Execute</button></>}>
      <p className="note">{NOTES[study]}</p>
      <div className="grid">{fields.filter(([, s]) => s.type !== "array").map(([k, s]) => <Input key={k} name={k} spec={s} value={draft[k]} network={network} command={draft} onChange={(v) => put(k, v)} />)}</div>
      {fields.filter(([, s]) => s.type === "array").map(([k, s]) => (s.items.properties
        ? <Rows key={k} name={k} spec={s} rows={draft[k]} network={network} command={draft} onChange={(rows) => put(k, rows)} />
        : <fieldset key={k}><legend>{label(k)}</legend><div className="places">{rowsOf(network, "terminals").map((t) => <label key={t.id} className="check"><input type="checkbox" checked={draft[k].includes(t.id)} onChange={() => put(k, draft[k].includes(t.id) ? draft[k].filter((x: string) => x !== t.id) : [...draft[k], t.id])} /> {t.name} ({t.nominal_kv} kV)</label>)}</div></fieldset>))}
      {(bad || clashes.length > 0) && <p className="note" role="status">{clashes.length ? clashes.join(". ") : "Fields marked * still need a value."}</p>}
    </Modal>
  );
}
