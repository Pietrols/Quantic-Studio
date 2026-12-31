/** Studies side by side, and everything about one result. */
import { useEffect, useMemo, useState } from "react";
import { api, type ExportFormat } from "../api";
import { Modal } from "../dialogs/Modal";
import { Chart } from "../plant/Chart";
import { bench } from "../store";
import { MONTHS, fresh, number, type Study } from "./model";
import { Series } from "./Series";
import { Meter } from "./Meter";
import { Replay } from "./Replay";
import { solar, useSolar, type SolarRun } from "./store";

export function Studies() {
  const { doc, state } = useSolar(), { files, running, runs, shown } = state, weather = files.filter((f) => f.kind === "weather");
  const missing: [string, () => void][] = [
    ...(doc.designs.some((d) => d.segments.length && d.zones.length) ? [] : [["a design with an area and an inverter", () => solar.set({ tab: "plan" })] as [string, () => void]]), ...(weather.length ? [] : [["weather", () => solar.set({ tab: "place" })] as [string, () => void]]), ...(doc.conditions.length ? [] : [["conditions", () => solar.set({ tab: "conditions" })] as [string, () => void]])];
  const change = (s: Study, more: Partial<Study>) => solar.edit({ studies: doc.studies.map((x) => (x.id === s.id ? { ...x, ...more } : x)) });
  const add = (from?: Study) => { const id = fresh(doc.studies, "study"); solar.edit({ studies: [...doc.studies, from ? { ...from, id, name: `${from.name}, copy` } : { id, name: `Study ${doc.studies.length + 1}`, design_id: (solar.design ?? doc.designs[0]!).id, conditions_id: doc.conditions[0]!.id, weather_id: weather[0]!.id, operation_id: doc.operations[0]?.id ?? null }] }); };
  const pick = (s: Study, key: "design_id" | "conditions_id" | "weather_id" | "operation_id", rows: { id: string; name: string }[], label: string, none?: string) => <select aria-label={`${label} of ${s.name}`} value={s[key] ?? ""} onChange={(e) => change(s, { [key]: e.target.value || null })}>{none && <option value="">{none}</option>}{rows.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>;
  return <div className="scroll page"><h2>Studies</h2>
    {missing.length > 0 && <p className="message">Still needed before the first study: {missing.map(([what, go], k) => <span key={what}>{k > 0 && ", "}<button className="link" onClick={go}>{what}</button></span>)}.</p>}
    {doc.studies.length > 0 && <div className="scroll"><table className="studies"><thead><tr><th>Name</th><th>Design</th><th>Conditions</th><th>Weather</th><th>Operation</th><th>Energy</th><th>Yield</th><th>Performance ratio</th><th>State</th><th /></tr></thead><tbody>{doc.studies.map((s) => {
      const last = runs[s.id]?.[0], t = last?.totals, mine = running?.study === s.id;
      return <tr key={s.id} className={shown?.study === s.id ? "selected" : ""}><td><input type="text" aria-label={`Name of ${s.name}`} defaultValue={s.name} key={s.name} onBlur={(e) => { const v = e.target.value.trim(); if (v && v !== s.name) change(s, { name: v }); }} /></td><td>{pick(s, "design_id", doc.designs, "Design")}</td><td>{pick(s, "conditions_id", doc.conditions, "Conditions")}</td><td>{pick(s, "weather_id", weather, "Weather", weather.some((w) => w.id === s.weather_id) ? undefined : "Choose")}</td><td>{pick(s, "operation_id", doc.operations, "Operation", "none")}</td>
        <td className="number">{t ? <>{number(t.energy_kwh! / 1000, 1)}&nbsp;MWh</> : "-"}</td><td className="number">{t ? <>{number(t.yield_kwh_per_kw)}&nbsp;kWh/kWp</> : "-"}</td><td className="number">{t?.performance_ratio ? `${number(100 * t.performance_ratio, 1)} %` : "-"}</td><td>{mine ? <span role="status">{running!.text} {running!.done} %</span> : !last ? "not run" : last.envelope.lifecycle !== "completed" ? last.envelope.lifecycle : solar.fresh(s.id, last.envelope.run_id) ? "current" : <span className="stale">inputs changed</span>}</td>
        <td className="buttons">{mine ? <button onClick={() => void api.cancel(solar.project, running!.id)}>Stop</button> : <button className="primary" disabled={!!running} onClick={() => void solar.run(s.id)}>Run</button>}<button disabled={!last} onClick={() => void solar.show(s.id, last!.envelope.run_id)}>Result</button><button onClick={() => add(s)}>Copy</button><button aria-label={`Delete ${s.name}`} onClick={() => solar.edit({ studies: doc.studies.filter((x) => x.id !== s.id) })}>Delete</button></td></tr>; })}</tbody></table></div>}
    <button disabled={missing.length > 0} className={doc.studies.length ? "" : "primary"} onClick={() => add()}>New study</button>
    {doc.studies.length > 0 && missing.length === 0 && <Series />}
    <Replay />
    {shown && doc.studies.some((s) => s.id === shown.study) && <Result key={shown.run.envelope.run_id} study={doc.studies.find((s) => s.id === shown.study)!} run={shown.run} />}
  </div>;
}

function Result({ study, run }: { study: Study; run: SolarRun }) {
  const r = run.result, notes = run.envelope.diagnostics, [asking, setAsking] = useState(false), [error, setError] = useState("");
  const old = !solar.fresh(study.id, run.envelope.run_id);
  const messages = notes.length > 0 && <><h3>Notices</h3><ul className="notices">{notes.map((n) => <li key={n.code + n.message} className={n.severity}><b>{{ error: "Error", warning: "Check", info: "Note" }[n.severity]}</b> {n.element_ref ? `${n.element_ref.element_id}: ` : ""}{n.message}</li>)}</ul></>;
  if (!r) return <section><h2>{study.name}</h2><p>This run has no result: {run.envelope.lifecycle}.</p>{messages}</section>;
  const save = async (format: ExportFormat) => {
    try {
      const url = URL.createObjectURL(await api.solar.export(solar.project, study.id, run.envelope.run_id, format, old)), a = document.createElement("a");
      a.href = url; a.download = `${solar.project}-${study.id}.${format === "markdown" ? "md" : format === "archive" ? "zip" : format}`; a.click(); URL.revokeObjectURL(url); setError("");
    } catch (e) { setError((e as Error).message); }
  };
  const t = r.totals, p = r.plant, o = r.operation;
  return <section className="solar-result" aria-label={`Result of ${study.name}`}>
    <div className="bar"><h2>{study.name}</h2>{old && <span className="badge stale">Inputs changed since this run</span>}<span className="running"><button className="primary" onClick={() => void save("pdf")}>Report (PDF)</button><button onClick={() => void save("csv")}>Hours (CSV)</button><button onClick={() => void save("dxf")}>Layout (DXF)</button><button onClick={() => void save("svg")}>Single-line diagram (SVG)</button><button disabled={old || bench.dirty} title="Inputs and result together, to calculate again on another computer" onClick={() => void save("archive")}>Archive (ZIP)</button><button disabled={old || bench.dirty} onClick={() => setAsking(true)}>Use in the load flow</button></span></div>
    {error && <p className="error" role="alert">{error}</p>}{!t.complete_year && <p className="message">The weather covers {number(t.hours / 24, 1)} days. All sums are for this time and not for a year.</p>}
    <div className="tiles"><Tile value={`${number(t.energy_kwh / 1000, 1)} MWh`} name={t.complete_year ? "energy in a year" : "energy"} /><Tile value={number(t.yield_kwh_per_kw)} name="kWh for each kWp" /><Tile value={`${number(100 * (t.performance_ratio ?? 0), 1)} %`} name="performance ratio" /><Tile value={`${number(p.dc_kw, 1)} kWp`} name={`${number(p.modules)} modules, ${number(p.ac_kw)} kW of inverters`} />{o?.bill && <Tile value={`${number(o.bill.saving)} ${o.bill.currency}`} name="saved on the bill" />}{o?.money && <Tile value={o.money.payback_years ? `${number(o.money.payback_years, 1)} years` : "never"} name="until it is paid back" />}</div>
    {messages}
    <Losses losses={r.losses} />
    <MonthBars months={r.months} />
    <Day series={r.series} zone={r.about.time_zone} operation={!!o} />
    {o && <OperationTables o={o} />}
    <Tables r={r} />
    <Meter study={study} run={run.envelope.run_id} old={old || bench.dirty} />
    {asking && <ToNetwork study={study} run={run} operation={!!o} onClose={() => setAsking(false)} />}
  </section>;
}
const Tile = ({ value, name }: { value: string; name: string }) => <div className="tile"><b>{value}</b><span>{name}</span></div>;

/** Chart and table in one: the bar shows what is left, its dark end what the step takes away. */
function Losses({ losses }: { losses: Record<string, any>[] }) {
  const part = (rows: Record<string, any>[], unit: string, title: string) => {
    const most = Math.max(...rows.map((x) => Math.max(x.before, x.before - x.lost)));
    return <table className="losses"><caption>{title}</caption><thead><tr><th>Step</th><th className="bar-cell">What is left</th><th>Change</th><th>After it, {unit}</th></tr></thead><tbody>{rows.map((x) => { const after = x.before - x.lost; return <tr key={x.id} title={`${x.label}: ${number(x.lost, 1)} ${unit} of ${number(x.before, 1)}`}><th scope="row">{x.label}</th><td className="bar-cell"><span className="left-over" style={{ width: `${(100 * Math.min(after, x.before)) / most}%` }} />{Math.abs(x.lost) / most > 0.0005 && <span className={x.lost > 0 ? "lost" : "gained"} style={{ width: `${(100 * Math.abs(x.lost)) / most}%` }} />}</td><td className="number">{Math.abs(x.percent) < 0.005 ? "" : x.lost > 0 ? "-" : "+"}{number(Math.abs(x.percent), 2)} %</td><td className="number">{number(after, unit === "MWh" ? 1 : 0)}</td></tr>; })}</tbody></table>;
  };
  const light = losses.filter((x) => x.group === "light"), power = losses.filter((x) => x.group !== "light").map((x) => ({ ...x, before: x.before / 1000, lost: x.lost / 1000 }));
  return <><h3>Where the energy goes</h3>{part(light, "kWh/m2", "Light")}{part(power, "MWh", "Electricity")}</>;
}
function MonthBars({ months }: { months: Record<string, any>[] }) {
  const [over, setOver] = useState<number | null>(null), W = 720, H = 220, L = 56, B = 26, T = 10, most = Math.max(...months.map((m) => m.energy_kwh), 1) / 1000;
  const raw = most / 4, unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].find((m) => m * unit >= raw)! * unit, top = Math.ceil(most / step) * step, y = (v: number) => T + (1 - v / top) * (H - T - B), wide = (W - L) / months.length, ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, k) => k * step);
  const m = over === null ? null : months[over]!;
  return <figure className="chart"><figcaption>Energy of each month, MWh</figcaption><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Energy of each month in MWh. The same numbers are in the table below" onPointerLeave={() => setOver(null)}>{ticks.map((v) => <g key={v}><line className="rule" x1={L} x2={W} y1={y(v)} y2={y(v)} /><text x={L - 6} y={y(v) + 4} textAnchor="end">{number(v, step < 1 ? 1 : 0)}</text></g>)}
    {months.map((x, k) => { const h = Math.max(0, y(0) - y(x.energy_kwh / 1000)), b = Math.min(28, wide * 0.6), left = L + wide * k + (wide - b) / 2, r = Math.min(4, h); return <g key={x.month} onPointerEnter={() => setOver(k)}><rect x={L + wide * k} y={T} width={wide} height={H - T - B} fill="transparent" /><path d={`M${left} ${y(0)}v${-(h - r)}q0 ${-r} ${r} ${-r}h${b - 2 * r}q${r} 0 ${r} ${r}v${h - r}z`} fill="var(--series-1)" opacity={over === null || over === k ? 1 : 0.45} /><text x={left + b / 2} y={H - 8} textAnchor="middle">{MONTHS[x.month - 1]}</text></g>; })}</svg>
    <p className="reading">{m ? `${MONTHS[m.month - 1]}: ${number(m.energy_kwh / 1000, 1)} MWh, light ${number(m.plane_kwh_m2)} kWh/m2 on the modules, performance ratio ${number(100 * m.performance_ratio, 1)} %` : "Point at a month to read it."}</p>
    <details><summary>Numbers</summary><table><thead><tr><th>Month</th><th>Level ground kWh/m2</th><th>Modules kWh/m2</th><th>Air degC</th><th>Energy MWh</th><th>Performance ratio %</th></tr></thead><tbody>{months.map((x) => <tr key={x.month}><td>{MONTHS[x.month - 1]}</td><td className="number">{number(x.ghi_kwh_m2, 1)}</td><td className="number">{number(x.plane_kwh_m2, 1)}</td><td className="number">{number(x.air_c, 1)}</td><td className="number">{number(x.energy_kwh / 1000, 2)}</td><td className="number">{number(x.performance_ratio === null ? null : 100 * x.performance_ratio, 1)}</td></tr>)}</tbody></table></details></figure>;
}
/** One day in local time: the plant alone, or the whole site with its battery. */
function Day({ series, zone, operation }: { series: { start_utc: string; step_minutes: number; columns: Record<string, (number | null)[]> }; zone: string; operation: boolean }) {
  const days = useMemo(() => {
    const f = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }), first = Date.parse(series.start_utc), step = series.step_minutes * 60000, found = new Map<string, { k: number; h: number }[]>();
    series.columns.meter_kw!.forEach((_, k) => { const p = Object.fromEntries(f.formatToParts(first + (k + 0.5) * step).map((x) => [x.type, x.value])), day = `${p.year}-${p.month}-${p.day}`; found.set(day, [...(found.get(day) ?? []), { k, h: Number(p.hour) + Number(p.minute) / 60 }]); });
    return found;
  }, [series, zone]);
  const names = [...days.keys()], sum = (d: string, c: string) => days.get(d)!.reduce((s, { k }) => s + (series.columns[c]?.[k] ?? 0), 0), best = (c: string) => names.reduce((a, b) => (sum(b, c) > sum(a, c) ? b : a));
  const [day, setDay] = useState(() => best("meter_kw")), rows = days.get(day) ?? [], at = names.indexOf(day);
  const lines: [string, string][] = operation ? [["meter_kw", "Sun"], ["demand_kw", "Demand"], ["imported_kw", "From grid"], ["discharged_kw", "From battery"], ["generated_kw", "Generator"], ["pump_kw", "Pump"]] : [["dc_kw", "Modules"], ["inverter_kw", "Inverters"], ["meter_kw", "Meter"]];
  const shown = lines.filter(([c]) => rows.some((r) => (series.columns[c]?.[r.k] ?? 0) > 0.001)), line = ([c, name]: [string, string]) => ({ name, x: rows.map((r) => r.h), y: rows.map((r) => Math.max(0, series.columns[c]![r.k] ?? 0)) });
  return <><h3>One day</h3><div className="bar"><button aria-label="Day before" disabled={at <= 0} onClick={() => setDay(names[at - 1]!)}>&lt;</button><input type="date" aria-label="Day" value={day} min={names[0]} max={names.at(-1)} onChange={(e) => { if (days.has(e.target.value)) setDay(e.target.value); }} /><button aria-label="Next day" disabled={at >= names.length - 1} onClick={() => setDay(names[at + 1]!)}>&gt;</button><button onClick={() => setDay(best("meter_kw"))}>Best day</button>{operation && <button onClick={() => setDay(best("unmet_kw"))}>Day with most missing power</button>}</div>
    {shown.length === 0 ? <p className="note">No power on this day.</p> : <Chart data={{ title: `Power on ${day}`, x: { label: "Local time", unit: "h", log: false }, y: { label: "Power", unit: "kW", log: false }, series: shown.map(line) }} />}
    {operation && series.columns.charge_kwh?.some((v) => (v ?? 0) > 0) && <Chart data={{ title: `Energy in the battery on ${day}`, x: { label: "Local time", unit: "h", log: false }, y: { label: "Energy", unit: "kWh", log: false }, series: [line(["charge_kwh", "Battery"])] }} />}
    {operation && series.columns.tank_m3 && <Chart data={{ title: `Water in the tank on ${day}`, x: { label: "Local time", unit: "h", log: false }, y: { label: "Water", unit: "m3", log: false }, series: [line(["tank_m3", "Tank"])] }} />}</>;
}
const Facts = ({ rows, head }: { rows: [string, ...(string | null)[]][]; head: string[] }) => <table><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(([name, ...v]) => <tr key={name}><th scope="row">{name}</th>{v.map((x, k) => <td key={k} className="number">{x ?? "-"}</td>)}</tr>)}</tbody></table>;
function OperationTables({ o }: { o: Record<string, any> }) {
  const e = o.energy, mwh = (v: number) => `${number(v / 1000, 1)} MWh`, money = (v: number) => number(v);
  return <><h3>The plant at work</h3>
    <Facts head={["", "Without the plant", "With the plant"]} rows={[["From the grid", mwh(o.before.imported_kwh), mwh(e.imported_kwh)], ["Generator", mwh(o.before.generated_kwh), mwh(e.generated_kwh)], ["Fuel", `${number(o.before.fuel_l)} l`, `${number(e.fuel_l)} l`], ["Highest import", `${number(o.highest_import_kw.before)} kW`, `${number(o.highest_import_kw.after)} kW`], ["Hours with missing power", number(o.dark_hours_before), number(o.dark_hours)], ["Missing for the critical part", mwh(o.before.critical_unmet_kwh), mwh(e.critical_unmet_kwh)]]} />
    <p>{number(o.shares.own_use_percent, 1)} % of the sun is used on site and covers {number(o.shares.covered_percent, 1)} % of the demand. {mwh(e.exported_kwh)} go into the grid and {mwh(e.not_made_kwh + e.no_voltage_kwh)} cannot be used.{o.battery ? ` The battery makes ${number(o.battery.cycles)} full cycles.` : ""} The grid is away for {number(o.outage_hours)} hours.</p>
    {o.water && <><h3>Water</h3><Facts head={["", "Without the plant", "With the plant"]} rows={[["Pumped", `${number(o.water.before.moved_m3)} m3`, `${number(o.water.moved_m3)} m3`], ["Missing for the users", `${number(o.water.before.missing_m3)} m3`, `${number(o.water.missing_m3)} m3`], ["Overflow", `${number(o.water.before.overflow_m3)} m3`, `${number(o.water.overflow_m3)} m3`], ["Energy of the pump", mwh(o.water.before.pump_kwh), mwh(o.water.pump_kwh)]]} /><p>At full speed the pump moves {number(o.water.rated_m3_h, 1)} m3/h with {number(o.water.rated_kw, 1)} kW. On average it needs {number(o.water.kwh_per_m3, 3)} kWh for each m3.</p></>}
    {o.bill && <><h3>Bill, {o.bill.currency}</h3><Facts head={["", "Without the plant", "With the plant"]} rows={([["energy", "Energy"], ["demand", "Highest import of each month"], ["fixed", "Fixed"], ["export", "Paid for export"], ["fuel", "Fuel"], ["total", "Total"]] as [string, string][]).map(([k, name]) => [name, money(o.bill.before[k]), money(o.bill.after[k])])} /></>}
    {o.money && <><h3>Money over the years, {o.money.currency}</h3><Facts head={["", "Value"]} rows={[["Present value", money(o.money.present_value)], ["Internal rate of return", o.money.return_percent === null ? null : `${number(o.money.return_percent, 1)} %`], ["Paid back after", o.money.payback_years === null ? "not within the time" : `${number(o.money.payback_years, 1)} years`], ["Cost of solar energy", `${number(o.money.cost_per_kwh, 3)} per kWh`]]} />
      <Chart data={{ title: "Sum of all money so far", x: { label: "Year", unit: "", log: false }, y: { label: "Sum", unit: `thousand ${o.money.currency}`, log: false }, series: [{ name: "Sum", x: o.years.map((y: any) => y.year), y: o.years.map((y: any) => y.sum / 1000) }] }} /><p className="note">From the prices that you gave. This is no advice to invest.</p></>}
    {o.exceedance && <><h3>How sure the energy is</h3><Facts head={["Reached with", "Energy"]} rows={o.exceedance.levels.map((x: any) => [`${x.probability_percent} % probability (P${x.probability_percent})`, mwh(x.energy_kwh)])} /></>}</>;
}
function Tables({ r }: { r: Record<string, any> }) {
  const table = (title: string, rows: Record<string, any>[], columns: [string, string, number?][]) => <details><summary>{title} ({rows.length})</summary><div className="scroll shelf"><table><thead><tr>{columns.map(([, h]) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((x, k) => <tr key={k}>{columns.map(([c, , digits]) => <td key={c} className={typeof x[c] === "number" ? "number" : ""}>{typeof x[c] === "number" ? number(x[c], digits ?? 0) : x[c] ?? "-"}</td>)}</tr>)}</tbody></table></div></details>;
  return <><h3>Details</h3><p className="note">The best fixed plane here has a tilt of {number(r.best_plane.tilt_deg)} degrees, looks to {number(r.best_plane.azimuth_deg)} degrees and catches {number(r.best_plane.light_kwh_m2)} kWh/m2.</p>
    {table("Areas", r.areas, [["area", "Area"], ["modules", "Modules"], ["dc_kw", "kWp", 1], ["rows", "Rows"], ["pitch_m", "Row distance m", 2], ["orientation_percent", "Light against the best plane %", 1], ["shade_percent", "Lost to shadows %", 2]])}
    {table("Inverters", r.inverters, [["number", "No."], ["zone", "Zone"], ["strings", "Strings"], ["dc_kw", "kWp", 1], ["dc_ac_ratio", "kWp per kW", 2], ["energy_kwh", "Energy kWh"], ["lost_at_limit_kwh", "Lost at the limit kWh"], ["hours_at_limit", "Hours at the limit"], ["efficiency_percent", "Efficiency %", 2], ["ac_drop_percent", "Voltage drop to the meter %", 2]])}
    {table("Strings", r.strings, [["number", "No."], ["inverter", "Inverter"], ["input", "Input"], ["modules", "Modules"], ["cable_m", "Cable m", 1], ["drop_percent", "Voltage drop %", 2], ["shade_percent", "Lost to shadows %", 2]])}
    {table("Material", r.material, [["item", "Item"], ["detail", "Detail"], ["quantity", "Quantity"], ["unit", "Unit"]])}
    <details><summary>How it was calculated ({r.working.length} steps)</summary><p className="note">The interval with the highest power at the meter, for the string with the most light.</p><ol className="working">{r.working.map((x: any, k: number) => <li key={k}><b>{x.equation}</b><br />{Object.entries(x.substitutions as Record<string, { value: number; unit: string }>).map(([n, v]) => `${n} = ${Number(v.value.toPrecision(6))} ${v.unit}`).join(", ")}<br />Result: {Number(x.result.value.toPrecision(6))} {x.result.unit}. <span className="note">{x.source.citation}, {x.source.locator}</span></li>)}</ol></details>
    <details><summary>What this study leaves out</summary><ul>{r.left_out.map((x: string) => <li key={x}>{x}</li>)}</ul></details></>;
}
function ToNetwork({ study, run, operation, onClose }: { study: Study; run: SolarRun; operation: boolean; onClose: () => void }) {
  const terminals = bench.state.doc!.network.terminals, design = solar.doc.designs.find((d) => d.id === study.design_id)!;
  const [terminal, setTerminal] = useState<string>(terminals.some((t: { id: string }) => t.id === design.terminal_id) ? design.terminal_id! : terminals[0]?.id ?? ""), [moment, setMoment] = useState("highest_sun"), [answer, setAnswer] = useState<Awaited<ReturnType<typeof api.solar.toNetwork>> | null>(null), [error, setError] = useState("");
  useEffect(() => {
    let here = true;
    setAnswer(null); // the last preview belongs to another terminal or moment
    if (terminal) api.solar.toNetwork(solar.project, { study_id: study.id, run_id: run.envelope.run_id, terminal_id: terminal, moment }).then((a) => { if (here) { setAnswer(a); setError(""); } }, (e: Error) => { if (here) { setAnswer(null); setError(e.message); } });
    return () => { here = false; };
  }, [terminal, moment]);
  const use = () => {
    // Taken from the answer, but joined to the network on screen, so nothing that was edited meanwhile is lost.
    const network = bench.state.doc!.network, g = answer!.generator;
    bench.commit({ network: { ...network, static_generators: [...network.static_generators.filter((x: { id: string }) => x.id !== g.id), g] } as typeof network, solar: { ...solar.doc, designs: solar.doc.designs.map((d) => (d.id === design.id ? { ...d, terminal_id: terminal } : d)) } });
    bench.say("info", `${g.name}: ${number(g.p_mw * 1000, 1)} kW at ${terminal}. Draw it with Edit, Draw missing elements`);
    onClose(); bench.set({ view: "diagram" });
  };
  const when = answer && new Date(Date.parse(answer.start_utc) + answer.interval * answer.step_minutes * 60000).toLocaleString("en-GB", { timeZone: solar.doc.site.time_zone, dateStyle: "medium", timeStyle: "short" });
  return <Modal title="Use in the load flow" onClose={onClose} actions={<><button onClick={onClose}>Cancel</button><button className="primary" disabled={!answer} onClick={use}>Put into the network</button></>}>
    <p>The plant becomes a generator with the power of one moment. A load flow then shows voltages and loading with the sun.</p>
    {terminals.length ? <div className="option"><label htmlFor="to-terminal">Terminal</label><select id="to-terminal" value={terminal} onChange={(e) => setTerminal(e.target.value)}>{terminals.map((t: { id: string; name: string; nominal_kv: number }) => <option key={t.id} value={t.id}>{t.name} ({t.nominal_kv} kV)</option>)}</select></div> : <p className="message">The network has no terminal yet. Draw one first.</p>}
    <div className="option"><label htmlFor="to-moment">Moment</label><select id="to-moment" value={moment} onChange={(e) => setMoment(e.target.value)}><option value="highest_sun">highest power of the sun</option>{operation && <><option value="highest_import">highest import from the grid</option><option value="highest_export">highest export into the grid</option></>}</select></div>
    {answer && <p>{when} local time: <b>{number(answer.generator.p_mw * 1000, 1)} kW</b>{answer.generator.q_mvar ? ` and ${number(Math.abs(answer.generator.q_mvar) * 1000, 1)} kvar ${answer.generator.q_mvar > 0 ? "given" : "taken"}` : ""} from {operation ? `the plant (sun ${number(answer.sun_kw, 1)} kW, with battery and generator)` : "the sun"}{answer.demand_kw !== null ? `, demand ${number(answer.demand_kw, 1)} kW. The loads of the network stay as they are; set them to the demand if they should match` : ""}.</p>}{error && <p className="error" role="alert">{error}</p>}</Modal>;
}
