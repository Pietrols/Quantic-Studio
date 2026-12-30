/** A result beside the meter of the real plant. */
import { useRef, useState } from "react";
import { api } from "../api";
import { number, type Study } from "./model";
import { solar, useSolar } from "./store";

export function Meter({ study, run, old }: { study: Study; run: string; old: boolean }) {
  const { state } = useSolar(), files = state.files.filter((f) => f.kind === "profile"), [chosen, setChosen] = useState(""), [r, setR] = useState<Record<string, any> | null>(null), [error, setError] = useState(""), id = files.some((f) => f.id === chosen) ? chosen : files[0]?.id ?? "", asked = useRef("");
  const go = async () => {
    asked.current = id;
    const mine = () => asked.current === id; // another meter may have been chosen while the answer was on its way
    try { const found = await api.solar.compare(solar.project, { study_id: study.id, run_id: run, profile_id: id }); if (mine()) { setR(found); setError(""); } } catch (e) { if (mine()) { setR(null); setError((e as Error).message); } }
  };
  const h = r?.hourly, more = (v: number) => (v >= 0 ? `${number(v, 1)} % more` : `${number(-v, 1)} % less`);
  return <details><summary>Compare with a meter</summary>{files.length === 0 ? <p className="note">Add the power that a meter measured under Site and weather, Demand files.</p> : <><div className="bar"><label>Measured power <select aria-label="Measured power" value={id} onChange={(e) => { setChosen(e.target.value); setR(null); asked.current = ""; }}>{files.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label><button disabled={old} onClick={() => void go()}>Compare</button></div>{old && <p className="note">Run the study again first.</p>}</>}{error && <p className="error" role="alert">{error}</p>}
    {r && !old && <div role="region" aria-label="Comparison with the meter"><p>The study has <b>{more(r.difference_percent)}</b> energy than the meter: {number(r.calculated_kwh)} against {number(r.measured_kwh)} kWh in {number(r.hours / 24)} days.</p>
      {h ? <><p>Hour by hour the two differ by {number(h.spread_percent, 1)} % of the mean measured power (root mean square){h.correlation !== null ? `, correlation ${number(h.correlation, 3)}` : ""}.</p>{h.hours_apart > 0 && <p className="message">For {number(h.hours_apart)} hours the sun was there and the meter showed nothing: an outage, a fault, or a meter that failed. The study has {number(h.lost_when_apart_kwh)} kWh in these hours. Without them it has {more(h.difference_without_percent ?? 0)} energy. Days: {h.days_apart.join(", ")}.</p>}</> : <p className="note">The weather is no real year ({r.weather_nature.replace("_", " ")}), so only whole months are compared, and part of the difference is simply another year. For hours, use weather that was measured on the same dates.</p>}
      <table><thead><tr><th>Month</th><th>Study kWh</th><th>Meter kWh</th><th>Difference %</th></tr></thead><tbody>{r.months.map((m: any) => <tr key={m.month}><th scope="row">{m.month}</th><td className="number">{number(m.calculated_kwh)}</td><td className="number">{number(m.measured_kwh)}</td><td className="number">{m.measured_kwh > 0 ? number((100 * (m.calculated_kwh - m.measured_kwh)) / m.measured_kwh, 1) : "-"}</td></tr>)}</tbody></table></div>}
  </details>;
}
