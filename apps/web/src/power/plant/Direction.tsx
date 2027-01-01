/** One-way overcurrent elements: into the element, or away from it. */
import type { Network, Row } from "../model";
import { inner, problem, type Spec } from "./commands";
import { Input } from "./PlantDialog";

type Way = Record<string, unknown>;
const fieldsOf = (spec: Spec) => Object.entries(inner(spec).properties as Record<string, Spec>);
export const directionProblems = (spec: Spec | undefined, value: unknown): string[] => (spec && value ? fieldsOf(spec).map(([k, s]) => problem(k, s, (value as Way)[k])).filter(Boolean) : []);

export function Direction({ spec, value, what, onChange, network, command }: { spec: Spec; value: unknown; what: "phase" | "earth"; onChange: (value: Way | null) => void; network: Network; command: Row }) {
  const way = (value ?? null) as Way | null;
  return <>
    <label className="check"><input type="checkbox" checked={!!way} onChange={(e) => onChange(e.target.checked ? { looks: "forward" } : null)} /> Acts in one direction only, {what}</label>
    {way && <div className="grid">{fieldsOf(spec).map(([k, s]) => <Input key={k} name={k} shown={`${what} direction`} spec={s} value={way[k]} network={network} command={command} onChange={(v) => onChange({ ...way, [k]: v })} />)}</div>}
    {way && <p className="note">{what === "phase" ? "Usual angles: 45 degree, or 60 degree on plain feeders." : "Usual angles for the residual voltage: 0 degree behind a neutral resistor, 45 degree in solidly earthed distribution, 60 degree in transmission."}</p>}
  </>;
}
