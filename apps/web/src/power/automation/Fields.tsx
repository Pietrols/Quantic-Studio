/** Inputs of the PLC screens. Each has a label; a wrong text keeps its message beside the box and is not taken over. */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { valueText } from "./model";

/** A value in a table: the parts of a structure or block with their names. */
export const cell = (v: unknown): string => (typeof v === "object" && v !== null ? Object.entries(v).map(([k, x]) => `${k} = ${valueText(x)}`).join(", ") : valueText(v));

type ParsedProps<T> = {
  label: string; value: T | undefined; show: (v: T | undefined) => string; parse: (text: string) => T | Error; onChange: (v: T | undefined) => void;
  /** In a dialog each letter counts at once. In a table a change counts when the user leaves the box or presses Enter. */
  live?: boolean; optional?: boolean; hidden?: boolean; hint?: string; error?: string | undefined; list?: string[]; unit?: string; disabled?: boolean;
};
export function Parsed<T>({ label, value, show, parse, onChange, live, optional, hidden, hint, error, list, unit, disabled }: ParsedProps<T>) {
  const id = useId(), [text, setText] = useState(show(value)), [bad, setBad] = useState(""), sent = useRef(JSON.stringify(value));
  useEffect(() => { if (JSON.stringify(value) !== sent.current) { sent.current = JSON.stringify(value); setText(show(value)); setBad(""); } }, [value]);
  const take = (next: string) => {
    if (next === show(value)) { setBad(""); return; }
    let found: T | undefined | Error;
    try { found = next.trim() || !optional ? parse(next) : undefined; } catch { found = new Error("This cannot be read"); }
    if (found instanceof Error) { setBad(found.message); return; }
    setBad("");
    sent.current = JSON.stringify(found);
    if (!live) setText(show(found));
    if (JSON.stringify(found) !== JSON.stringify(value)) onChange(found);
  };
  const message = bad || error, note = message || hint ? `${id}-note` : undefined;
  const box = <input id={id} type="text" spellCheck={false} disabled={disabled} aria-label={hidden ? label : undefined} aria-invalid={!!message} data-bad={bad ? "" : undefined} aria-describedby={note} list={list ? `${id}-list` : undefined} value={text}
    onChange={(e) => { setText(e.target.value); if (live) take(e.target.value); }} onBlur={() => { if (!live) take(text); }} onKeyDown={(e) => { if (live) return; if (e.key === "Enter") take(text); if (e.key === "Escape") { setText(show(value)); setBad(""); } }} />;
  const more = <>{list && <datalist id={`${id}-list`}>{list.map((t) => <option key={t} value={t} />)}</datalist>}{(message || hint) && <small id={note} className={message ? "error" : ""} role={bad ? "alert" : undefined}>{message ? `Error: ${message}` : hint}</small>}</>;
  return hidden ? <span className="box">{box}{more}</span> : <div className={`field${message ? " invalid" : ""}`}><label htmlFor={id}>{label}</label>{box}<span className="unit">{unit}</span>{more}</div>;
}
export const Text = (p: Omit<ParsedProps<string>, "show" | "parse"> & { parse?: (text: string) => string | Error }) => <Parsed show={(v) => v ?? ""} parse={(t) => (t.trim() ? t : new Error("Must not be empty"))} {...p} />;
export const Whole = ({ min, max, ...p }: Omit<ParsedProps<number>, "show" | "parse"> & { min: number; max: number }) => <Parsed {...p} show={(v) => (v === undefined ? "" : String(v))} parse={(t) => { const v = Number(t.trim()); return !/^-?\d+$/.test(t.trim()) ? new Error("A whole number") : v < min ? new Error(`At least ${min}`) : v > max ? new Error(`At most ${max}`) : v; }} />;

export const Real = (p: Omit<ParsedProps<number>, "show" | "parse">) => <Parsed {...p} show={(v) => (v === undefined ? "" : String(v))} parse={(t) => { const n = t.trim().replace(",", "."), v = Number(n); return /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(n) && Number.isFinite(v) ? v : new Error("A number"); }} />;

export function Pick({ label, value, options, onChange, hidden, empty, hint, error }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void; hidden?: boolean; empty?: string; hint?: string; error?: string | undefined }) {
  const id = useId(), known = options.some(([v]) => v === value), note = error || hint ? `${id}-note` : undefined;
  const box = <select id={id} aria-label={hidden ? label : undefined} aria-invalid={!!error} aria-describedby={note} value={known ? value : ""} onChange={(e) => onChange(e.target.value)}>{(empty !== undefined || !known) && <option value="">{empty ?? "Choose"}</option>}{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>;
  return hidden ? box : <div className={`field${error ? " invalid" : ""}`}><label htmlFor={id}>{label}</label>{box}<span />{(error || hint) && <small id={note}>{error ? `Error: ${error}` : hint}</small>}</div>;
}
export function Check({ label, value, onChange, hint }: { label: string; value: boolean; onChange: (v: boolean) => void; hint?: string }) {
  const id = useId();
  return <div className="field"><label htmlFor={id}>{label}</label><input id={id} type="checkbox" checked={value} aria-describedby={hint ? `${id}-note` : undefined} onChange={(e) => onChange(e.target.checked)} /><span />{hint && <small id={`${id}-note`}>{hint}</small>}</div>;
}
export const Actions = ({ children }: { children: ReactNode }) => <td className="buttons">{children}</td>;
/** A row without the key when the value is empty, so that a stored element holds only what was said. */
export function having<T extends object>(row: T, key: keyof T & string, value: unknown): T {
  const { [key]: _, ...rest } = row as Record<string, unknown>;
  return (value === undefined || value === "" || value === false ? rest : { ...rest, [key]: value }) as T;
}
