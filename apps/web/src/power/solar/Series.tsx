/** The same study with one value changed step by step, to find the best tilt, row distance or inverter size. */
import { useState } from "react";
import { Chart } from "../plant/Chart";
import { NumberBox } from "./Form";
import { fresh, inputKey, number, type Design } from "./model";
import { solar, useSolar } from "./store";

type Parameter = "tilt_deg" | "azimuth_deg" | "pitch_m" | "dc_ac_ratio";
const CHOICES: Record<Parameter, { label: string; unit: string; from: number; to: number; step: number; min: number; max: number }> = {
  tilt_deg: { label: "Tilt", unit: "deg", from: 5, to: 30, step: 5, min: 0, max: 90 }, azimuth_deg: { label: "Direction", unit: "deg", from: -60, to: 60, step: 20, min: -360, max: 360 },
  pitch_m: { label: "Row distance", unit: "m", from: 5, to: 9, step: 1, min: 0.1, max: 200 }, dc_ac_ratio: { label: "Modules to inverters", unit: "kWp per kW", from: 1, to: 1.6, step: 0.1, min: 0.2, max: 4 },
};
const MOST = 15;
const steps = (from: number, to: number, step: number) => (step > 0 && to > from ? Array.from({ length: Math.min(200, Math.floor((to - from) / step + 1e-9) + 1) }, (_, k) => Number((from + k * step).toFixed(6))) : []);

function withValue(d: Design, parameter: Parameter, v: number): Design {
  if (parameter === "dc_ac_ratio") return { ...d, zones: d.zones.map((z) => ({ ...z, dc_ac_ratio: v, inverter_count: null })) };
  return { ...d, segments: d.segments.map((s) => (s.racking === "flush" || (s.racking === "tracker" && parameter !== "pitch_m") ? s : parameter === "pitch_m" ? { ...s, row_spacing: { ...(s.row_spacing.ridge_gap_m !== undefined ? { ridge_gap_m: s.row_spacing.ridge_gap_m } : {}), mode: "pitch", pitch_m: v } } : { ...s, [parameter]: parameter === "azimuth_deg" ? ((v % 360) + 360) % 360 : v })) };
}

export function Series() {
  const { doc, state } = useSolar(), [chosen, setChosen] = useState(""), [parameter, setParameter] = useState<Parameter>("tilt_deg"), [range, setRange] = useState(CHOICES.tilt_deg), [answer, setAnswer] = useState<{ study: string; key: string | null; result: Record<string, any> | null; problem: string } | null>(null);
  const study = doc.studies.find((s) => s.id === chosen) ?? doc.studies[0]!, c = CHOICES[parameter], values = steps(range.from, range.to, range.step), r = answer?.study === study.id ? answer.result : null, running = state.running?.study === study.id, stale = !!r && (!answer!.key || answer!.key !== inputKey(doc, study.id));
  const run = () => { setAnswer(null); void solar.series(study.id, parameter, values, ({ envelope, result, key }) => setAnswer({ study: study.id, key, result, problem: result ? "" : envelope.diagnostics.map((d) => d.message).join(". ") || envelope.lifecycle })); };
  const take = (v: number) => {
    const from = doc.designs.find((d) => d.id === study.design_id)!, design = fresh(doc.designs, "design"), id = fresh(doc.studies, "study"), name = `${from.name}, ${r!.label.toLowerCase()} ${v} ${r!.unit}`;
    solar.edit({ designs: [...doc.designs, { ...withValue(from, r!.parameter, v), id: design, name }], studies: [...doc.studies, { ...study, id, name, design_id: design }] });
  };
  const good = (r?.rows ?? []).filter((x: any) => !x.problem) as Record<string, any>[], best = (key: string) => (good.length ? good.reduce((a, b) => (b[key] > a[key] ? b : a)).value : null);
  return <details className="series-box"><summary><h3>Find the best value</h3></summary>
    <p className="note">Runs one study again for each value. Everything else stays as it is.</p>
    <div className="bar"><label>Study <select aria-label="Study to repeat" value={study.id} onChange={(e) => setChosen(e.target.value)}>{doc.studies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label>Change <select aria-label="Value to change" value={parameter} onChange={(e) => { const p = e.target.value as Parameter; setParameter(p); setRange(CHOICES[p]); }}>{Object.entries(CHOICES).map(([k, x]) => <option key={k} value={k}>{x.label}</option>)}</select></label>
      {(["from", "to", "step"] as const).map((k) => <label key={k}>{k === "step" ? "in steps of" : k} <span className="short"><NumberBox label={`Series ${k}`} value={range[k]} min={k === "step" ? 0.001 : c.min} max={c.max} onChange={(v) => setRange({ ...range, [k]: v! })} /></span></label>)}<span className="unit">{c.unit}</span>
      <button className="primary" disabled={!!state.running || values.length < 2 || values.length > MOST} onClick={run}>Run {values.length} values</button></div>
    {values.length > MOST && <p className="error" role="alert">At most {MOST} values. Take larger steps</p>}{running && <p role="status">{state.running!.text} {state.running!.done} %</p>}{answer?.problem && <p className="error" role="alert">{answer.problem}</p>}
    {stale && <p className="error" role="alert">Old: the inputs of this study have changed since these values were calculated. Run them again</p>}
    {r && <><Chart data={{ title: `How far below the best value, by ${r.label.toLowerCase()}`, x: { label: r.label, unit: r.unit, log: false }, y: { label: "Below the best", unit: "%", log: false }, series: ([["yield_kwh_per_kw", "Yield"], ["energy_kwh", "Energy"]] as const).map(([k, name]) => { const most = Math.max(...good.map((x) => x[k])); return { name, x: good.map((x) => x.value), y: good.map((x) => 100 * (1 - x[k] / most)) }; }) }} />
      <div className="scroll"><table><thead><tr><th>{r.label} {r.unit}</th><th>Modules kWp</th><th>Energy MWh</th><th>Yield kWh/kWp</th><th>Lost to shadows %</th><th>Lost at the inverter limit %</th>{r.currency && <th>Saved, {r.currency}</th>}<th /></tr></thead><tbody>{r.rows.map((x: any) => <tr key={x.value}><th scope="row">{number(x.value, Number.isInteger(x.value) ? 0 : 2)}</th>{x.problem ? <td colSpan={r.currency ? 7 : 6}>{x.problem}</td> : <>
        <td className="number">{number(x.dc_kw, 1)}</td><td className="number">{number(x.energy_kwh / 1000, 1)}{x.value === best("energy_kwh") && <b> highest</b>}</td><td className="number">{number(x.yield_kwh_per_kw)}{x.value === best("yield_kwh_per_kw") && <b> highest</b>}</td><td className="number">{number(x.shade_percent, 2)}</td><td className="number">{number(x.limit_percent, 2)}</td>{r.currency && <td className="number">{number(x.saving)}</td>}<td><button disabled={stale} onClick={() => take(x.value)}>Make a design of it</button></td></>}</tr>)}</tbody></table></div>
      <p className="note">Closer rows hold more modules: more energy from the area, less from each module.{r.currency ? " The saving does not count what the larger or smaller plant costs." : ""}</p></>}
  </details>;
}
