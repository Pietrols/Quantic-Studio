import { useId } from "react";
import { NEUTRALS, type Field, type Network } from "../model";
import { FieldInput } from "./FieldInput";

type Point = { earthing: "isolated" | "solid" | "impedance"; r_ohm?: number; x_ohm?: number };
const FIELDS: Field[] = [["r_ohm", "Resistance"], ["x_ohm", "Reactance"]].map(([key, label]) => ({ key: key!, label: label!, kind: "number", options: [], required: true, unit: "ohm" }));

/** How a star point is connected to earth. "Not given" stays possible; an earth-fault study then asks for it. */
export function NeutralGroup({ name, value, network, error, onChange, onTyping }: { name: string; value: Point | undefined; network: Network; error: string | undefined; onChange: (value: Point | undefined) => void; onTyping: (field: string, message: string) => void }) {
  const id = useId();
  const choose = (earthing: string) => {
    FIELDS.forEach((f) => onTyping(f.key, ""));
    onChange(!earthing ? undefined : earthing === "impedance" ? { earthing, r_ohm: value?.r_ohm ?? 0, x_ohm: value?.x_ohm ?? 0 } : { earthing: earthing as "solid" | "isolated" });
  };
  return (
    <fieldset><legend>{NEUTRALS[name]}</legend>
      <div className="fields">
        <div className={`field${error ? " invalid" : ""}`}><label htmlFor={id}>{NEUTRALS[name]} earthing</label>
          <select id={id} value={value?.earthing ?? ""} aria-invalid={!!error} aria-describedby={error ? `${id}-note` : undefined} onChange={(e) => choose(e.target.value)}>
            <option value="">Not given</option><option value="isolated">Isolated</option><option value="solid">Solidly earthed</option><option value="impedance">Through an impedance</option></select>
          {error && <small id={`${id}-note`}>Error: {error}</small>}</div>
        {value?.earthing === "impedance" && FIELDS.map((f) => <FieldInput key={f.key} field={f} label={`${NEUTRALS[name]} ${f.label.toLowerCase()}`} network={network} value={value[f.key as "r_ohm" | "x_ohm"]}
          onChange={(v) => { if (v instanceof Error || v === undefined) onTyping(f.key, v instanceof Error ? v.message : "Enter a value"); else { onTyping(f.key, ""); onChange({ ...value, [f.key]: v as number }); } }} />)}
      </div></fieldset>
  );
}
