/** Modules and inverters of the project: from the open library, from PAN and OND files, or typed from a data sheet. */
import { useState } from "react";
import { api, ApiError } from "../api";
import { bench } from "../store";
import { Form, NumberBox, type F } from "./Form";
import { fresh, newZone, number, withOwnCurve, type Item } from "./model";
import { solar, useSolar } from "./store";

type Kind = "modules" | "inverters";
const MODULE: F[] = [{ path: "name", label: "Name", kind: "text" }, { path: "source", label: "Source of the data", kind: "text" }, { path: "technology", label: "Cells", kind: "select", options: [["mono", "monocrystalline"], ["poly", "polycrystalline"], ["cdte", "CdTe"], ["cis", "CIS"], ["a_si", "amorphous silicon"]] },
  { path: "length_m", label: "Length", unit: "m", min: 0.1, max: 5 }, { path: "width_m", label: "Width", unit: "m", min: 0.1, max: 5 }, { path: "p_mpp_w", label: "Rated power", unit: "W", min: 0.1 }, { path: "v_mpp_v", label: "Voltage at the best point", unit: "V", min: 0.1 }, { path: "i_mpp_a", label: "Current at the best point", unit: "A", min: 0.01 },
  { path: "v_oc_v", label: "Open-circuit voltage", unit: "V", min: 0.1 }, { path: "i_sc_a", label: "Short-circuit current", unit: "A", min: 0.01 }, { path: "gamma_pmpp_percent_per_k", label: "Power with temperature", unit: "%/K", min: -2, max: 0 }, { path: "beta_voc_percent_per_k", label: "Voltage with temperature", unit: "%/K", min: -2, max: 0 }, { path: "alpha_isc_percent_per_k", label: "Current with temperature", unit: "%/K", min: -1, max: 1 },
  { path: "v_system_max_v", label: "Largest system voltage", unit: "V", min: 1, max: 3000 }, { path: "bifaciality_percent", label: "Back side", unit: "% of front", min: 0, max: 100, hint: "0 for a module with one active side" }, { path: "weak_light_efficiency_percent", label: "Efficiency at 200 W/m2", unit: "% of full", min: 50, max: 120, empty: "estimated from the other data" },
  { path: "cells.in_series", label: "Cells in series", whole: true, min: 1, max: 1000 }, { path: "cells.across", label: "Cells across the short side", whole: true, min: 1, max: 100 }, { path: "cells.along", label: "Cells along the long side", whole: true, min: 1, max: 200, hint: "Half cells count one by one" }, { path: "cells.diodes", label: "Bypass diodes", whole: true, min: 1, max: 12 }, { path: "cells.half_cut", label: "Half cells", kind: "check" }];
const INVERTER: F[] = [{ path: "name", label: "Name", kind: "text" }, { path: "source", label: "Source of the data", kind: "text" }, { path: "p_ac_kw", label: "Rated output", unit: "kW", min: 0.01 }, { path: "p_ac_max_kw", label: "Largest output", unit: "kW", min: 0.01, empty: "the rated output" }, { path: "s_ac_max_kva", label: "Largest apparent power", unit: "kVA", min: 0.01, empty: "not limited" }, { path: "output", label: "Output", kind: "select", options: [["ac", "alternating current, three phases"], ["dc", "direct current, for a DC network"]], usual: "ac" }, { path: "v_ac_v", label: "Output voltage", unit: "V", min: 1 },
  { path: "v_mpp_min_v", label: "Tracking from", unit: "V", min: 1 }, { path: "v_mpp_max_v", label: "Tracking to", unit: "V", min: 1 }, { path: "v_dc_max_v", label: "Largest input voltage", unit: "V", min: 1 }, { path: "mppt_count", label: "Tracking inputs", whole: true, min: 1, max: 200 }, { path: "i_dc_max_a", label: "Working current of one input", unit: "A", min: 0.1, empty: "not checked" }, { path: "i_sc_max_a", label: "Short-circuit current of one input", unit: "A", min: 0.1, empty: "not checked" },
  { path: "p_dc_start_kw", label: "Starts at", unit: "kW", min: 0 }, { path: "night_w", label: "Own use at night", unit: "W", min: 0 }];
const BLANK: Record<Kind, Omit<Item, "id">> = {
  modules: { name: "New module", source: "Data sheet", technology: "mono", length_m: 2.278, width_m: 1.134, p_mpp_w: 550, i_sc_a: 14, v_oc_v: 49.9, i_mpp_a: 13.16, v_mpp_v: 41.8, alpha_isc_percent_per_k: 0.045, beta_voc_percent_per_k: -0.27, gamma_pmpp_percent_per_k: -0.35, v_system_max_v: 1500, bifaciality_percent: 0, cells: { in_series: 72, across: 6, along: 24, diodes: 3, half_cut: true } },
  inverters: { name: "New inverter", source: "Data sheet", p_ac_kw: 50, v_ac_v: 400, p_dc_start_kw: 0.2, v_mpp_min_v: 200, v_mpp_max_v: 1000, v_dc_max_v: 1100, mppt_count: 4, night_w: 2, efficiency: [{ v_dc_v: null, points: [[5, 95], [10, 97], [20, 98], [30, 98.3], [50, 98.5], [100, 98.2]] }] },
};

export function Equipment() {
  return <div className="scroll page"><One kind="modules" title="Modules" fields={MODULE} /><One kind="inverters" title="Inverters" fields={INVERTER} /></div>;
}
function One({ kind, title, fields }: { kind: Kind; title: string; fields: F[] }) {
  const { doc } = useSolar(), rows = doc[kind], [open, setOpen] = useState(""), [notes, setNotes] = useState<string[]>([]), [error, setError] = useState("");
  const used = (id: string) => doc.designs.filter((d) => (kind === "modules" ? d.segments.some((s) => s.module_id === id) : d.zones.some((z) => z.inverter_id === id)));
  const add = (value: Item, more: string[]) => {
    const id = rows.some((r) => r.id === value.id) ? fresh(rows, value.id) : value.id;
    // Areas that were drawn before there was any inverter get their zone now.
    const designs = kind === "modules" || rows.length ? doc.designs : doc.designs.map((d) => ({ ...d, zones: [...d.zones, ...d.segments.filter((s) => !d.zones.some((z) => z.segment_ids.includes(s.id))).map((s, k) => newZone(`zone-${d.zones.length + k + 1}`, [s.id], id))] }));
    solar.edit({ [kind]: [...rows, { ...value, id }], designs });
    setOpen(id); setNotes(more); setError("");
    bench.say("info", `${value.name} added to the project`);
  };
  const file = async (f: File) => {
    try { const { value, notes: more } = await api.solar.equipmentFile(kind === "modules" ? "pan" : "ond", await f.text()); add(value, more); } catch (e) { if (e instanceof ApiError) setError(e.message); else throw e; }
  };
  const change = (edited: Item) => {
    const next = kind === "modules" ? withOwnCurve(rows.find((r) => r.id === edited.id)!, edited) : edited;
    if (next !== edited) bench.say("info", `${next.name}: the imported curve does not belong to the new numbers. The curve is now made from the data on the screen`);
    solar.edit({ [kind]: rows.map((r) => (r.id === next.id ? next : r)) });
  };
  return <section><h2>{title}</h2>
    {rows.length > 0 && <table><thead><tr><th>Name</th>{kind === "modules" ? <><th>Power</th><th>Size</th><th>Open circuit</th></> : <><th>Output</th><th>Tracking range</th><th>Inputs</th></>}<th>Source</th><th /></tr></thead><tbody>{rows.map((r) => <tr key={r.id} className={open === r.id ? "selected" : ""}><td>{r.name}</td>{kind === "modules" ? <><td>{number(r.p_mpp_w, 1)} W</td><td>{r.length_m} x {r.width_m} m</td><td>{r.v_oc_v} V</td></> : <><td>{number(r.p_ac_kw, 1)} kW</td><td>{r.v_mpp_min_v} to {r.v_mpp_max_v} V</td><td>{r.mppt_count}</td></>}<td>{r.source}</td><td><button aria-expanded={open === r.id} onClick={() => { setOpen(open === r.id ? "" : r.id); setNotes([]); }}>{open === r.id ? "Close" : "Data"}</button> <button disabled={used(r.id).length > 0} title={used(r.id).length ? `Used by ${used(r.id).map((d) => d.name).join(", ")}` : ""} onClick={() => solar.edit({ [kind]: rows.filter((x) => x.id !== r.id) })}>Remove</button></td></tr>)}</tbody></table>}
    {rows.filter((r) => r.id === open).map((r) => <div key={r.id} className="data-sheet">{notes.length > 0 && <ul className="notices">{notes.map((n) => <li key={n} className="warning"><b>Check</b> {n}</li>)}</ul>}<Form fields={fields} value={r} onChange={change} />{kind === "inverters" && <Curves inverter={r} onChange={change} />}</div>)}
    <div className="ways"><Search kind={kind} onAdd={add} /><section className="way"><h3>From a file or a data sheet</h3><p>{kind === "modules" ? "A PAN file from the maker" : "An OND file from the maker"}, or an empty form for the numbers of a data sheet.</p><input type="file" aria-label={kind === "modules" ? "PAN file" : "OND file"} accept={kind === "modules" ? ".pan,.PAN" : ".ond,.OND"} onChange={(e) => { const f = e.target.files?.[0]; if (f) void file(f); e.target.value = ""; }} /><button onClick={() => add({ id: fresh(rows, kind === "modules" ? "module" : "inverter"), ...BLANK[kind] } as Item, ["These are only starting values. Replace all of them with the numbers of your data sheet"])}>Empty form</button>{error && <p className="error" role="alert">{error}</p>}</section></div>
  </section>;
}
function Search({ kind, onAdd }: { kind: Kind; onAdd: (value: Item, notes: string[]) => void }) {
  const [words, setWords] = useState(""), [found, setFound] = useState<Awaited<ReturnType<typeof api.solar.search>> | null>(null);
  const look = async () => { try { setFound(await api.solar.search(kind, words)); } catch (e) { solar.complain(e); } };
  return <section className="way wide"><h3>From the library</h3><p>{kind === "modules" ? "21,535 modules" : "3,264 inverters"} of the California Energy Commission, state of 2019. Newer models come as {kind === "modules" ? "PAN" : "OND"} files from their maker.</p>
    <form className="bar" onSubmit={(e) => { e.preventDefault(); void look(); }}><input type="text" aria-label={`Search ${kind}`} placeholder={kind === "modules" ? "Maker, model or watts" : "Maker or model"} value={words} onChange={(e) => setWords(e.target.value)} /><button className="primary">Search</button></form>
    {found && <><p className="note">{found.total ? `${found.total} found${found.total > found.rows.length ? `, the ${found.rows.length} largest are shown` : ""}` : "Nothing found. Try fewer words"}</p><div className="scroll shelf"><table><tbody>{found.rows.map((r) => <tr key={r.name}><td>{r.name.replaceAll("_", " ")}</td><td>{r.watt >= 1000 ? `${number(r.watt / 1000, 1)} kW` : `${number(r.watt, 1)} W`}</td><td>{r.note}</td><td><button onClick={() => void api.solar.equipment(kind, r.name).then(({ value, notes }) => onAdd(value, notes), (e) => solar.complain(e))}>Add</button></td></tr>)}</tbody></table></div></>}</section>;
}
function Curves({ inverter, onChange }: { inverter: Item; onChange: (next: Item) => void }) {
  type Curve = { v_dc_v: number | null; points: [number, number][] };
  const curves = inverter.efficiency as Curve[], set = (k: number, next: Curve) => onChange({ ...inverter, efficiency: curves.map((c, j) => (j === k ? next : c)) });
  const heat = (inverter.derating ?? []) as [number, number][], warm = (next: [number, number][]) => onChange({ ...inverter, derating: next.length ? next : null });
  return <><fieldset><legend>Efficiency</legend><p className="note">Output in percent of the rated output, and the efficiency there. Up to three curves at different input voltages.</p><div className="curves">{curves.map((c, k) => <table key={k}><caption>{curves.length > 1 || c.v_dc_v !== null ? <>At <NumberBox label={`Voltage of curve ${k + 1}`} value={c.v_dc_v} empty min={1} onChange={(v) => set(k, { ...c, v_dc_v: v })} /> V</> : "At any voltage"}</caption><thead><tr><th>Output %</th><th>Efficiency %</th></tr></thead><tbody>{c.points.map((p, j) => <tr key={j}>{([0, 1] as const).map((a) => <td key={a}><NumberBox label={`Curve ${k + 1}, point ${j + 1}, ${a ? "efficiency" : "output"}`} value={p[a]} min={0.01} max={a ? 100 : 200} onChange={(v) => set(k, { ...c, points: c.points.map((q, i) => (i === j ? (a ? [q[0], v!] : [v!, q[1]]) : q)) })} /></td>)}</tr>)}</tbody></table>)}</div></fieldset>
    <fieldset><legend>Less output in the heat</legend>{heat.length > 0 && <table><thead><tr><th>Air degC</th><th>Output %</th></tr></thead><tbody>{heat.map((p, j) => <tr key={j}>{([0, 1] as const).map((a) => <td key={a}><NumberBox label={`Heat point ${j + 1}, ${a ? "output" : "air"}`} value={p[a]} min={a ? 0 : -60} max={a ? 100 : 110} onChange={(v) => warm(heat.map((q, i) => (i === j ? (a ? [q[0], v!] : [v!, q[1]]) : q)))} /></td>)}</tr>)}</tbody></table>}{heat.length ? <button onClick={() => warm([])}>Remove</button> : <button onClick={() => warm([[45, 100], [60, 70]])}>Add points of the data sheet</button>}</fieldset></>;
}
