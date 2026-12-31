/** Two ways to bring a real site into the plan: outlines from a CAD file, and heights of the ground. */
import { useRef, useState } from "react";
import { api, ApiError } from "../api";
import { NumberBox } from "./Form";
import { area, fresh, heights, newSegment, newZone, number, onPlan, type Design, type Sketch } from "./model";
import { solar, useSolar } from "./store";

const UNITS: [string, string][] = [["1", "metres"], ["0.001", "millimetres"], ["0.01", "centimetres"], ["0.3048", "feet"], ["0.0254", "inches"]];

/** The most that one design can hold: contracts/pv/solar.schema.json. */
export const ROOM = { segments: 200, zones: 200, keepouts: 500 };

export function CadImport({ design }: { design: Design }) {
  const { doc } = useSolar(), [text, setText] = useState(""), [name, setName] = useState(""), [sketch, setSketch] = useState<Sketch | null>(null), [use, setUse] = useState<Record<string, "" | "area" | "obstacle">>({}), [error, setError] = useState(""), turn = useRef(0);
  /** `unit_m` null: a new file, in the unit that it names, or in metres until the user says otherwise. Only the last question counts. */
  const read = async (source: string | File, unit_m: number | null) => {
    const mine = (turn.current += 1);
    setSketch(null); // outlines in the old unit must not be added while the new ones are on their way
    const content = typeof source === "string" ? source : await source.text();
    if (mine !== turn.current) return;
    if (typeof source !== "string") { setText(content); setName(source.name); setUse({}); }
    try { const found = await api.solar.sketch({ text: content, unit_m }); if (mine === turn.current) { setSketch(found); setError(""); } } catch (e) { if (!(e instanceof ApiError)) throw e; if (mine !== turn.current) return; setError(e.diagnostics.map((d) => d.message).join(". ")); }
  };
  const layers = sketch ? [...new Set(sketch.shapes.map((s) => s.layer))].sort() : [], of = (layer: string) => sketch!.shapes.filter((s) => s.layer === layer), usable = (s: Sketch["shapes"][number]) => s.closed && s.points.length > 2 && s.points.length <= 200 && area(s.points) > 0.05;
  const chosen = sketch ? sketch.shapes.filter((s) => use[s.layer] && usable(s)) : [], module = design.segments[0]?.module_id ?? doc.modules[0]?.id, needs = Object.values(use).includes("area") && !module;
  const areas = chosen.filter((s) => use[s.layer] === "area").length, walls = chosen.length - areas, spare = Math.max(0, Math.min(ROOM.segments - design.segments.length, ROOM.zones - design.zones.length)), free = Math.max(0, ROOM.keepouts - design.keepouts.length);
  const full = [areas > spare ? `${areas} areas are chosen and this design has room for ${spare}` : "", walls > free ? `${walls} obstacles are chosen and this design has room for ${free}` : ""].filter(Boolean).join(". ");
  const add = () => {
    const moved = onPlan(chosen.map((s) => s.points), design.segments.length + design.keepouts.length > 0), segments = [...design.segments], keepouts = [...design.keepouts], zones = [...design.zones], inverter = design.zones[0]?.inverter_id ?? doc.inverters[0]?.id;
    chosen.forEach((s, k) => {
      if (use[s.layer] === "obstacle") { const id = fresh(keepouts, "obstacle"); keepouts.push({ id, name: `${s.layer} ${k + 1}`, polygon: moved[k]!, height_m: 0, setback_m: 0.5, clear: null }); return; }
      const id = fresh(segments, "area");
      segments.push({ ...newSegment(id, moved[k]!, module!, doc.site.latitude_deg), name: `${s.layer} ${k + 1}` });
      if (inverter) zones.push(newZone(fresh(zones, "zone"), [id], inverter));
    });
    solar.editDesign({ segments, keepouts, zones });
    setSketch(null); setText(""); setUse({});
  };
  return <details><summary>Outlines from a CAD file</summary><p><label>DXF file <input type="file" accept=".dxf,.DXF" onChange={(e) => { const f = e.target.files?.[0]; if (f) void read(f, null); e.target.value = ""; }} /></label></p>
    <p className="note">Closed lines become areas or obstacles. The upper edge of the drawing must be north.</p>{error && <p className="error" role="alert">{error}</p>}
    {sketch && <><p>{name}: {sketch.shapes.length} outlines{Object.keys(sketch.skipped).length ? `. Not read: ${Object.entries(sketch.skipped).map(([k, n]) => `${n} ${k}`).join(", ")}` : ""}.</p>
      {!sketch.unit_known && <label>The file does not say its unit. One unit is <select aria-label="Unit of the drawing" value={String(sketch.unit_m)} onChange={(e) => void read(text, Number(e.target.value))}>{UNITS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>}
      <table><thead><tr><th>Layer</th><th>Outlines</th><th>Largest</th><th>Use as</th></tr></thead><tbody>{layers.map((l) => { const good = of(l).filter(usable), bad = of(l).length - good.length; return <tr key={l}><td>{l}</td><td>{good.length}{bad ? `, ${bad} open or too complex` : ""}</td><td>{good.length ? `${number(Math.max(...good.map((s) => area(s.points))))} m2` : "-"}</td><td><select aria-label={`Use of layer ${l}`} disabled={!good.length} value={use[l] ?? ""} onChange={(e) => setUse({ ...use, [l]: e.target.value as "" })}><option value="">nothing</option><option value="area">areas</option><option value="obstacle">obstacles</option></select></td></tr>; })}</tbody></table>
      {needs && <p className="message">Choose a module under Equipment first. An area is filled with modules of one kind.</p>}
      {full && <p className="error" role="alert">{full}. Choose fewer layers, or divide the drawing among several designs.</p>}
      <button className="primary" disabled={!chosen.length || needs || !!full} onClick={add}>Add {chosen.length} outline{chosen.length === 1 ? "" : "s"}</button></>}
  </details>;
}

export function Ground({ design }: { design: Design }) {
  const points = design.ground ?? [], [error, setError] = useState(""), set = (ground: [number, number, number][]) => solar.editDesign({ ground });
  const file = async (f: File) => { const still = solar.stay(), found = heights(await f.text()); if (!still() || solar.design?.id !== design.id) return; if (typeof found === "string") setError(found); else { setError(""); set(found); } };
  const z = points.map((p) => p[2]);
  return <details><summary>Heights of the ground{points.length ? ` (${points.length} points)` : ""}</summary><p className="note">Without points the ground is level. With points, rows are built in level pieces of up to 12 m that follow the ground, and shadows count the difference in height. Take the tool Set height and click, or read a table.</p>
    <p><label>Table with east, north, height in metres <input type="file" accept=".csv,.txt" onChange={(e) => { const f = e.target.files?.[0]; if (f) void file(f); e.target.value = ""; }} /></label></p>{error && <p className="error" role="alert">{error}</p>}
    {points.length > 0 && <><p>From {number(Math.min(...z), 1)} m to {number(Math.max(...z), 1)} m. <button onClick={() => set([])}>Level ground again</button></p>
      {points.length <= 60 ? <table><thead><tr><th>East m</th><th>North m</th><th>Height m</th><th /></tr></thead><tbody>{points.map((p, k) => <tr key={k}>{([0, 1, 2] as const).map((a) => <td key={a}><NumberBox label={`Point ${k + 1}, ${["east", "north", "height"][a]}`} value={p[a]} onChange={(v) => set(points.map((q, j) => (j === k ? (q.map((x, i) => (i === a ? v! : x)) as [number, number, number]) : q)))} /></td>)}<td><button className="plain" aria-label={`Remove point ${k + 1}`} onClick={() => set(points.filter((_, j) => j !== k))}>x</button></td></tr>)}</tbody></table> : <p className="note">Change so many points in the table and read it again.</p>}</>}
  </details>;
}
