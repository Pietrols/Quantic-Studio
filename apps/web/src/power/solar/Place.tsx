/** Where the plant stands, and its weather. */
import { useEffect, useRef, useState } from "react";
import { api, type Diagnostic } from "../api";
import { Form, Months, NumberBox, type F } from "./Form";
import { MONTHS, fresh, identifier, number, placed, type SolarFile } from "./model";
import { solar, useSolar } from "./store";

const SITE: F[] = [{ path: "name", label: "Name", kind: "text" }, { path: "latitude_deg", label: "Latitude", unit: "deg", min: -90, max: 90, hint: "South is negative" }, { path: "longitude_deg", label: "Longitude", unit: "deg", min: -180, max: 180, hint: "West is negative" }, { path: "altitude_m", label: "Height above the sea", unit: "m", min: -500, max: 6000 },
  { path: "design_temperatures.cold_cell_c", label: "Coldest cell by day", unit: "degC", min: -60, max: 60, hint: "Decides the longest string. Take the lowest air temperature ever measured there by day" }, { path: "design_temperatures.hot_cell_c", label: "Hottest cell", unit: "degC", min: 0, max: 120, hint: "Decides the shortest string" }];
const NATURE: Record<string, string> = { typical_year: "typical year", measured: "measured", satellite: "satellite", average_days: "twelve average days", made_up: "made up" };
const zones = () => { try { return Intl.supportedValuesOf("timeZone"); } catch { return ["UTC", "Africa/Lusaka"]; } };

export function Place() {
  const { doc, state } = useSolar(), site = doc.site, set = (next: typeof site) => solar.edit({ site: next });
  const [checked, setChecked] = useState<Record<string, Diagnostic[]>>({});
  const here = useRef(site); // a check belongs to the site that it was made for
  useEffect(() => { here.current = site; setChecked({}); }, [site]);
  const weather = state.files.filter((f) => f.kind === "weather"), profiles = state.files.filter((f) => f.kind === "profile");
  const check = async (f: SolarFile) => { try { const { diagnostics } = await api.solar.checkFile(solar.project, f.id, doc); if (here.current === site) setChecked((c) => ({ ...c, [f.id]: diagnostics })); } catch (e) { solar.complain(e); } };
  return <div className="scroll page"><h2>Site</h2>
    {!placed(site) && <p className="message">Enter the place first. Sun height, shade and weather all depend on it.</p>}
    <Form fields={SITE} value={site} onChange={set} />
    <div className="field"><label htmlFor="zone-name">Time zone</label><input id="zone-name" list="zone-names" defaultValue={site.time_zone} key={site.time_zone} onBlur={(e) => { const v = e.target.value.trim(); if (v !== site.time_zone && zones().concat("UTC").includes(v)) set({ ...site, time_zone: v }); else e.target.value = site.time_zone; }} /><datalist id="zone-names">{zones().map((z) => <option key={z} value={z} />)}</datalist><span /><small>Used for months, tariffs and outages, for example Africa/Lusaka</small></div>
    <details><summary>Ground and horizon</summary><Months label="Ground reflection (albedo)" unit="0 to 1" values={site.albedo} min={0} max={1} onChange={(albedo) => set({ ...site, albedo })} />
      <fieldset><legend>Horizon</legend><p className="note">Hills far away. Direction clockwise from north and height, both in degrees.</p><table><thead><tr><th>Direction</th><th>Height</th><th /></tr></thead><tbody>{site.horizon.map((p, k) => <tr key={k}>{([0, 1] as const).map((a) => <td key={a}><NumberBox label={`Horizon ${k + 1}, ${a ? "height" : "direction"}`} min={a ? 0 : 0} max={a ? 90 : 360} value={p[a]} onChange={(v) => set({ ...site, horizon: site.horizon.map((x, j) => (j === k ? (a ? [x[0], v!] : [v!, x[1]]) : x)) })} /></td>)}<td><button className="plain" aria-label={`Remove point ${k + 1}`} onClick={() => set({ ...site, horizon: site.horizon.filter((_, j) => j !== k) })}>x</button></td></tr>)}</tbody></table><button onClick={() => set({ ...site, horizon: [...site.horizon, [Math.min(360, (site.horizon.at(-1)?.[0] ?? -30) + 30), 0]] })}>Add a point</button></fieldset></details>
    <h2>Weather</h2>
    {weather.length ? <table><thead><tr><th>Name</th><th>Kind</th><th>Covers</th><th>Light on level ground</th><th>Mean air</th><th>Source</th><th /></tr></thead><tbody>{weather.map((f) => <tr key={f.id}><td>{f.name}</td><td>{NATURE[f.nature]}, {f.step_minutes} min</td><td>{number(f.days)} days</td><td>{number(f.ghi_kwh_m2)} kWh/m2</td><td>{number(f.mean_air_c, 1)} degC</td><td>{f.source}{f.rights === "own_use" ? ". For your own use only: tables of hours leave it out" : ""}</td><td><button onClick={() => void check(f)}>Check against the sun</button> <button onClick={() => void solar.file(api.solar.removeFile(solar.project, f.id), `${f.name} removed`).then((m) => { if (m) setChecked((c) => ({ ...c, [f.id]: [{ code: "", severity: "error", message: m, element_ref: null }] })); })}>Remove</button>{checked[f.id] && <ul className="notices">{checked[f.id]!.length ? checked[f.id]!.map((d) => <li key={d.message} className={d.severity}><b>{{ error: "Refused", warning: "Check", info: "Note" }[d.severity]}</b> {d.message}</li>) : <li>The light fits the sun at this site.</li>}</ul>}</td></tr>)}</tbody></table> : <p className="note">No weather yet. Take one of the three ways below.</p>}
    <div className="ways"><Pvgis /><ImportFile kind="weather" /><Averages /></div>
    <h2>Demand files</h2>
    {profiles.length ? <table><thead><tr><th>Name</th><th>Covers</th><th>Energy</th><th>Highest</th><th /></tr></thead><tbody>{profiles.map((f) => <tr key={f.id}><td>{f.name}</td><td>{number(f.days)} days, {f.step_minutes} min</td><td>{number(f.energy_kwh)} kWh</td><td>{number(f.highest_kw, 1)} kW</td><td><button onClick={() => void solar.file(api.solar.removeFile(solar.project, f.id), `${f.name} removed`)}>Remove</button></td></tr>)}</tbody></table> : <p className="note">Only needed when you have the meter data of a whole year. A typical day is enough otherwise.</p>}
    <div className="ways"><ImportFile kind="profile" /></div>
  </div>;
}
function useWork() {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const work = async (job: Promise<unknown>, said: string) => { setBusy(true); setError(await solar.file(job, said)); setBusy(false); };
  return { busy, work, message: error && <p className="error" role="alert">{error}</p> };
}
function Pvgis() {
  const { doc, state } = useSolar(), { busy, work, message } = useWork(), s = doc.site;
  return <section className="way"><h3>From the internet: PVGIS</h3><p>A typical year for most places in Africa, Europe, Asia and America, made by the European Commission from satellite data. This sends only latitude and longitude.</p>
    <button className="primary" disabled={busy || !placed(s)} onClick={() => void work(api.solar.pvgis(solar.project, { id: fresh(state.files, "pvgis"), name: `PVGIS, ${s.name}`, latitude_deg: s.latitude_deg, longitude_deg: s.longitude_deg }), "Typical year of PVGIS added")}>{busy ? "Asking PVGIS" : "Get the typical year"}</button>{message}</section>;
}
function ImportFile({ kind }: { kind: "weather" | "profile" }) {
  const { doc, state } = useSolar(), { busy, work, message } = useWork(), [file, setFile] = useState<File | null>(null), [mark, setMark] = useState("start"), [rights, setRights] = useState("unknown");
  const add = async () => { const still = solar.stay(), text = await file!.text(); if (!still()) return; const name = file!.name.replace(/\.[^.]*$/, ""), id = identifier(name); await work(api.solar.addFile(solar.project, { id: state.files.some((f) => f.id === id) ? fresh(state.files, id) : id, name, kind, text, time_zone: doc.site.time_zone, mark, source: null, rights }), `${name} added`); };
  return <section className="way"><h3>{kind === "weather" ? "From a file" : "Add a demand file"}</h3><p>{kind === "weather" ? "EPW, TMY3, PVGIS or NSRDB. Or a table whose first line is time, ghi, air_c, and if you have them dhi and wind_ms." : "A table whose first line is time, kw, with one line for each interval of a whole year."}</p>
    <input type="file" aria-label={kind === "weather" ? "Weather file" : "Demand file"} accept=".epw,.csv,.txt,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
    <label>In a plain table, each time marks <select value={mark} onChange={(e) => setMark(e.target.value)}><option value="start">the start of its interval</option><option value="middle">the middle</option><option value="end">the end</option></select></label>
    {kind === "weather" && <label>May this weather be passed on? <select value={rights} onChange={(e) => setRights(e.target.value)}><option value="unknown">I do not know</option><option value="may_share">yes</option><option value="own_use">no, only for my own use</option></select></label>}
    <button className="primary" disabled={!file || busy} onClick={() => void add()}>{busy ? "Reading" : "Import"}</button>{message}</section>;
}
function Averages() {
  const { doc, state } = useSolar(), { busy, work, message } = useWork(), [ghi, setGhi] = useState<number[]>(MONTHS.map(() => 0)), [air, setAir] = useState<number[]>(MONTHS.map(() => 20)), [range, setRange] = useState(12);
  return <section className="way"><h3>From twelve monthly sums</h3><p>When you only have a table or a map. Good for a first estimate of the energy, not for batteries and outages, because every day of a month is the same.</p>
    <details><summary>Enter the months</summary><Months label="Light on level ground" unit="kWh/m2 in the month" values={ghi} min={0} max={400} onChange={setGhi} /><Months label="Mean air temperature" unit="degC" values={air} min={-60} max={60} onChange={setAir} /><label>From the coldest to the warmest hour <NumberBox value={range} min={0} max={40} onChange={(v) => setRange(v!)} /> K</label></details>
    <button className="primary" disabled={busy || !placed(doc.site) || ghi.some((v) => v <= 0)} onClick={() => void work(api.solar.averageDays(solar.project, { id: fresh(state.files, "average-days"), name: `Average days, ${doc.site.name}`, site: doc.site, ghi_kwh_m2: ghi, air_c: air, daily_range_k: range }), "Average days added")}>Make the weather</button>{message}</section>;
}
