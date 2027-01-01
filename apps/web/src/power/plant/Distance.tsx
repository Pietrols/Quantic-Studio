/** The distance element of a relay: angle, residual compensation and zones, with a start from the data of the line. */
import { useState } from "react";
import { format } from "../preferences";
import { rowsOf, type Network, type Row } from "../model";
import { inner, label, optional, problem, type Spec } from "./commands";
import { Input } from "./PlantDialog";

type Zone = { direction?: string; reach_ohm?: number; time_s?: number };
type Element = { line_angle_degree?: number; k0_magnitude?: number; k0_degree?: number; zones: Zone[] };
const FIELDS = ["line_angle_degree", "k0_magnitude", "k0_degree"], MOST = 5;

export type LineData = { ohm: number; degree: number; k0: { magnitude: number; degree: number } | null };
const degrees = (re: number, im: number) => (Math.atan2(im, re) * 180) / Math.PI, exact = (v: number) => Number(v.toPrecision(6));
/** Impedance of a line at 20 degC: its type, then the values that replace those of the type, then its own. k0 = (Z0 - Z1) / (3 Z1). */
export function lineData(network: Network, id: unknown): LineData | null {
  const row = rowsOf(network, "lines").find((l) => l.id === id);
  if (!row) return null;
  const type = row.type_id ? (network.types[row.type_kind === "cable" ? "cable" : "line"] ?? []).find((t) => t.id === row.type_id) : undefined;
  const of = (key: string): number | undefined => row[key] ?? row.overrides?.[key] ?? type?.[key], unit = of("r_pu") === undefined ? "ohm_per_km" : "pu";
  const r = of(`r_${unit}`), x = of(`x_${unit}`), r0 = of(`r0_${unit}`), x0 = of(`x0_${unit}`);
  // Imported lines are in per unit of the network base. Parallel circuits share the current, so the relay of all of them measures less.
  const level = rowsOf(network, "terminals").find((t) => t.id === row.from.terminal)?.nominal_kv, scale = (unit === "pu" ? level ** 2 / network.base_mva : row.length_km) / (of("parallel") ?? 1);
  if (r === undefined || x === undefined || !(scale > 0) || !(r > 0 || x > 0)) return null;
  const dr = (r0 ?? 0) - r, dx = (x0 ?? 0) - x, square = 3 * (r * r + x * x), re = (dr * r + dx * x) / square, im = (dx * r - dr * x) / square;
  return { ohm: Math.hypot(r, x) * scale, degree: degrees(r, x), k0: r0 === undefined || x0 === undefined ? null : { magnitude: Math.hypot(re, im), degree: degrees(re, im) } };
}
/** Zone 1 ends at 80 % so that errors never make it trip for the next line; zone 2 goes to 120 % so that it surely covers the rest.
 *  Alstom Grid, Network Protection and Automation Guide (May 2011), section 11.6, printed pages 11-4 and 11-5. Times are a choice of the engineer. */
export function fromLine(data: LineData, old: Element | null): Element {
  const zone = (n: number, share: number): Zone => ({ direction: "forward", reach_ohm: exact(share * data.ohm), time_s: old?.zones[n]?.time_s });
  return { line_angle_degree: exact(data.degree), k0_magnitude: data.k0 ? exact(data.k0.magnitude) : old?.k0_magnitude, k0_degree: data.k0 ? exact(data.k0.degree) : old?.k0_degree, zones: [zone(0, 0.8), zone(1, 1.2), ...(old?.zones.slice(2) ?? [])] };
}
export function distanceProblems(spec: Spec | undefined, value: unknown): string[] {
  if (!spec || !value) return [];
  const fields = inner(spec).properties as Record<string, Spec>, element = value as Record<string, unknown> & Element;
  return [...FIELDS.map((k) => problem(k, fields[k]!, element[k])), ...element.zones.flatMap((z) => Object.entries(fields.zones!.items.properties as Record<string, Spec>).map(([k, s]) => problem(k, s, z[k as keyof Zone])))].filter(Boolean);
}

export function Distance({ spec, value, onChange, network, command, row }: { spec: Spec; value: unknown; onChange: (value: Element | null) => void; network: Network; command: Row; row: Row }) {
  const element = (value ?? null) as Element | null, fields = inner(spec).properties as Record<string, Spec>, zone = Object.entries(fields.zones!.items.properties as Record<string, Spec>);
  const [filled, setFilled] = useState(0), line = lineData(network, row.element_id), blank: Zone = { direction: "forward" }; // the key of the inputs, so that filled values are shown
  return (
    <fieldset className="rows"><legend>Distance</legend>
      <label className="check"><input type="checkbox" checked={!!element} onChange={(e) => onChange(e.target.checked ? { zones: [blank] } : null)} /> Distance element, measures the impedance up to the fault</label>
      {element && <div key={filled}>
        {line ? <p className="note"><button onClick={() => { onChange(fromLine(line, element)); setFilled(filled + 1); }}>Fill from the line</button> {format(line.ohm, 4)} ohm at {format(line.degree, 1)} degree. Zone 1 reaches 80 %, zone 2 reaches 120 %.{line.k0 ? "" : " The line has no zero-sequence data, so k0 stays empty."}</p>
          : <p className="note">This element is not a line with an impedance, so enter the reach yourself.</p>}
        <div className="grid">{FIELDS.map((k) => <Input key={k} name={k} spec={fields[k]!} value={element[k as keyof Element]} network={network} command={command} row={row} onChange={(v) => onChange({ ...element, [k]: v })} />)}</div>
        <div className="scroll"><table><thead><tr><th>Zone</th>{zone.map(([k, s]) => <th key={k} title={inner(s).description}>{label(k)}{optional(s) ? "" : " *"}</th>)}</tr></thead>
          <tbody>{element.zones.map((z, n) => <tr key={n}><td>{n + 1}</td>{zone.map(([k, s]) => <td key={k}><Input name={k} spec={s} value={z[k as keyof Zone]} network={network} command={command} row={row} compact shown={`zone ${n + 1}`} onChange={(v) => onChange({ ...element, zones: element.zones.map((old, j) => (j === n ? { ...old, [k]: v } : old)) })} /></td>)}</tr>)}</tbody></table></div>
        <button className="plain" disabled={element.zones.length >= MOST} onClick={() => onChange({ ...element, zones: [...element.zones, blank] })}>Add a zone</button>
        <button className="plain" disabled={element.zones.length < 2} onClick={() => onChange({ ...element, zones: element.zones.slice(0, -1) })}>Remove zone {element.zones.length}</button>
      </div>}
    </fieldset>
  );
}
