import { useEffect, useId, useState } from "react";
import { UNITS, parseField, type Field, type Network } from "../model";

type Props = { field: Field; value: unknown; onChange: (value: unknown | Error) => void; network: Network; error?: string | undefined; hint?: string; label?: string };

/** One labelled input. Numbers may be typed in another unit; the stored value keeps the contract unit. */
export function FieldInput({ field, value, onChange, network, error, hint, label }: Props) {
  const id = useId(), units = UNITS[field.unit], [unit, setUnit] = useState(field.unit), factor = units?.[unit] ?? 1;
  const shown = (v: unknown) => (v === undefined || v === null ? "" : Array.isArray(v) ? v.join("; ") : typeof v === "number" ? String(Number((v / factor).toPrecision(12))) : String(v));
  const [text, setText] = useState(shown(value)), [bad, setBad] = useState("");
  useEffect(() => {
    // Keep what the user is typing; follow changes that come from elsewhere.
    const typed = parseField(field, text);
    const same = typeof typed === "number" && typeof value === "number" ? Math.abs(typed * factor - value) <= 1e-12 * Math.abs(value) : JSON.stringify(typed) === JSON.stringify(value);
    if (!(typed instanceof Error) && !same) { setText(shown(value)); setBad(""); }
  }, [value, factor]);
  const enter = (next: string) => {
    setText(next);
    const parsed = parseField(field, next);
    setBad(parsed instanceof Error ? parsed.message : "");
    onChange(typeof parsed === "number" ? Number((parsed * factor).toPrecision(12)) : parsed);
  };
  const message = bad || error, describedBy = message || hint ? `${id}-note` : undefined;
  const common = { id, "aria-invalid": !!message, "aria-describedby": describedBy, "aria-required": field.required };
  const choices: [string, string][] | null = field.kind === "terminal" ? network.terminals.map((t: { id: string; name: string; nominal_kv: number }) => [t.id, `${t.name} (${t.nominal_kv} kV)`] as [string, string])
    : field.kind === "grid" ? network.grids.map((g) => [g.id, g.name]) : field.kind === "enum" ? field.options.map((o) => [o, o.replaceAll("_", " ")]) : null;
  const raw = field.kind === "terminal" && typeof value === "object" && value ? (value as { terminal: string }).terminal : value;
  return (
    <div className={`field${message ? " invalid" : ""}`}>
      <label htmlFor={id}>{label ?? field.label}{field.required ? " *" : ""}</label>
      {field.kind === "boolean" ? <input {...common} type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />
        : choices ? <select {...common} value={(raw as string) ?? ""} onChange={(e) => onChange(e.target.value || undefined)}><option value="">{field.required ? "Choose" : "Not set"}</option>{choices.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
        : <input {...common} type="text" inputMode={field.kind === "string" ? undefined : "decimal"} value={text} onChange={(e) => enter(e.target.value)} />}
      {units ? <select className="unit" aria-label={`Unit of ${field.label}`} value={unit} onChange={(e) => { setUnit(e.target.value); setText(value === undefined || value === null ? "" : String(Number(((value as number) / units[e.target.value]!).toPrecision(12)))); }}>{Object.keys(units).map((u) => <option key={u}>{u}</option>)}</select>
        : <span className="unit">{field.unit}</span>}
      {(message || hint) && <small id={describedBy}>{message ? `Error: ${message}` : hint}</small>}
    </div>
  );
}
