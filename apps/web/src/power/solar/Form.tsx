import { useEffect, useId, useState } from "react";
import { MONTHS, at, put } from "./model";

export type F = { path: string; label: string; unit?: string; kind?: "number" | "text" | "select" | "check"; options?: [string, string][]; hint?: string; empty?: string; whole?: boolean; min?: number; max?: number; usual?: number | string };

/** A number that is taken over when the user leaves the field or presses Enter, so that each change is one step of undo. */
export function NumberBox({ value, onChange, label, id, empty, whole, min, max, describedBy, disabled }: { value: number | null | undefined; onChange: (v: number | null) => void; label?: string; id?: string; empty?: boolean; whole?: boolean | undefined; min?: number | undefined; max?: number | undefined; describedBy?: string | undefined; disabled?: boolean }) {
  const shown = value === null || value === undefined ? "" : String(Number(value.toPrecision(12))), [text, setText] = useState(shown), [bad, setBad] = useState("");
  useEffect(() => { setText(shown); setBad(""); }, [shown]);
  const take = () => {
    if (text.trim() === shown) { setBad(""); return; }
    if (!text.trim()) { if (empty) { setBad(""); onChange(null); } else setBad("A number is needed"); return; }
    const v = Number(text.trim().replace(",", "."));
    const wrong = !Number.isFinite(v) ? "This is not a number" : whole && !Number.isInteger(v) ? "A whole number is needed" : min !== undefined && v < min ? `At least ${min}` : max !== undefined && v > max ? `At most ${max}` : "";
    setBad(wrong);
    if (!wrong) onChange(v);
  };
  return <><input type="text" inputMode="decimal" id={id} aria-label={label} aria-invalid={!!bad} aria-describedby={describedBy} disabled={disabled} value={text} onChange={(e) => setText(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); if (e.key === "Escape") { setText(shown); setBad(""); } }} />{bad && <small className="error" role="alert">{bad}</small>}</>;
}

function TextBox({ value, onChange, id }: { value: string; onChange: (v: string) => void; id: string }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const take = () => { if (text.trim() && text !== value) onChange(text.trim()); else setText(value); };
  return <input type="text" id={id} value={text} onChange={(e) => setText(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); }} />;
}

export function Field<T>({ f, value, onChange }: { f: F; value: T; onChange: (next: T) => void }) {
  const id = useId(), now = at(value, f.path) ?? f.usual, set = (v: unknown) => onChange(put(value, f.path, v)), note = f.hint ? `${id}-note` : undefined;
  return <div className="field">
    <label htmlFor={id}>{f.label}</label>
    {f.kind === "select" ? <select id={id} aria-describedby={note} value={now ?? ""} onChange={(e) => set(e.target.value || null)}>{f.empty && <option value="">{f.empty}</option>}{f.options!.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
      : f.kind === "check" ? <input id={id} type="checkbox" aria-describedby={note} checked={!!now} onChange={(e) => set(e.target.checked)} />
      : f.kind === "text" ? <TextBox id={id} value={now ?? ""} onChange={set} />
      : <span className="box"><NumberBox id={id} value={now} onChange={set} empty={!!f.empty} whole={f.whole} min={f.min} max={f.max} describedBy={note} /></span>}
    <span className="unit">{f.unit}</span>
    {(f.hint || f.empty) && <small id={note}>{[f.hint, f.kind !== "select" && f.empty ? `Empty: ${f.empty}.` : ""].filter(Boolean).join(" ")}</small>}
  </div>;
}
export function Form<T>({ fields, value, onChange, legend }: { fields: F[]; value: T; onChange: (next: T) => void; legend?: string }) {
  const body = <div className="fields solar-fields">{fields.map((f) => <Field key={f.path} f={f} value={value} onChange={onChange} />)}</div>;
  return legend ? <fieldset><legend>{legend}</legend>{body}</fieldset> : body;
}

/** Twelve or twenty-four numbers in a row, with one button that copies the first into all. */
export function Row({ label, names, values, onChange, unit, min, max }: { label: string; names: string[]; values: number[]; onChange: (v: number[]) => void; unit: string; min?: number; max?: number }) {
  return <fieldset className="series"><legend>{label} <span className="unit">{unit}</span></legend><div className="cells">{names.map((n, k) => <label key={n}>{n}<NumberBox value={values[k]!} min={min} max={max} onChange={(v) => onChange(values.map((x, j) => (j === k ? v! : x)))} /></label>)}</div><button type="button" onClick={() => onChange(values.map(() => values[0]!))}>Use the first for all</button></fieldset>;
}
export const Months = (p: { label: string; values: number[]; onChange: (v: number[]) => void; unit: string; min?: number; max?: number }) => <Row {...p} names={MONTHS} />;
export const Hours = (p: { label: string; values: number[]; onChange: (v: number[]) => void; unit: string; min?: number; max?: number }) => <Row {...p} names={Array.from({ length: 24 }, (_, k) => String(k).padStart(2, "0"))} />;

/** Check boxes for hours, weekdays or months. */
export function Choice({ label, names, chosen, onChange, first = 0 }: { label: string; names: string[]; chosen: number[]; onChange: (v: number[]) => void; first?: number }) {
  return <fieldset className="choice"><legend>{label}</legend>{names.map((n, k) => <label key={n} className="check"><input type="checkbox" checked={chosen.includes(k + first)} onChange={(e) => onChange(e.target.checked ? [...chosen, k + first].sort((a, b) => a - b) : chosen.filter((x) => x !== k + first))} />{n}</label>)}</fieldset>;
}
export const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
