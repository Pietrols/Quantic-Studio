/** The site plan: draw areas and obstacles, and see the modules, strings and voltages that the engine makes of them. */
import { useEffect, useMemo, useRef, useState, type PointerEvent as Pointer } from "react";
import { api } from "../api";
import { bench } from "../store";
import { Form, NumberBox, type F } from "./Form";
import { aligned, area, compass, distance, frameOf, fresh, inside, moduleAt, newDesign, newSegment, newZone, number, outline, put, tidy, withRacking, type Design, type Drawing, type Keepout, type Segment, type XY, type Zone } from "./model";
import { solar, useSolar, type Tool } from "./store";
import { CadImport, Ground } from "./Terrain";

const TOOLS: [Tool, string, string][] = [["select", "Select", "Click a shape. Drag it or its corners. Drag the empty plan to move the view"], ["area", "Draw area", "Click the corners. Click the first corner, or press Enter, to close. Shift keeps steps of 15 degrees"], ["obstacle", "Draw obstacle", "Click the corners of a wall, tank, tree or road. Give its height afterwards"],
  ["module", "Remove modules", "Click a module to take it out, or a gap to bring it back"], ["inverter", "Place inverter", "Click the place of the inverters of the selected zone"], ["meter", "Place meter", "Click where the plant meets the network"], ["height", "Set height", "Click a point of the ground, then give its height in the table Heights of the ground"], ["measure", "Measure", "Click two points"]];
/** Eight tones without blue. The number of a string always stands in the status line too, so colour is never the only sign. */
const TONES = ["#c9824e", "#7f9c6a", "#b26a8f", "#c8b04a", "#8d6f57", "#5f8f7a", "#d2a08a", "#9a9a62"];
const LOSS: [number, string, string][] = [[1, "#f3e3c8", "under 1 %"], [3, "#e9c58e", "1 to 3 %"], [6, "#dc9c55", "3 to 6 %"], [10, "#b96a2c", "6 to 10 %"], [Infinity, "#7c3a12", "over 10 %"]];

export function Plan() {
  const { state, doc, design } = useSolar(), { tool, selected, drawing, notes, colour } = state;
  useEffect(() => { solar.preview(); }, [doc, design?.id]);
  if (!design) return <div className="empty"><p>No design yet. A design is one way to fill the site: areas, obstacles and strings.</p><button className="primary" onClick={() => { const id = fresh(doc.designs, "design"); solar.edit({ designs: [...doc.designs, newDesign(id, "First design")] }); solar.set({ designId: id }); }}>New design</button></div>;
  const current = state.drawingFor === design.id ? drawing : null;
  return <div className="plan">
    <Canvas design={design} drawing={current} />
    <aside className="properties" aria-label="Properties">
      <DesignHead design={design} drawing={current} />
      <Selected design={design} />
      {notes.length > 0 && state.drawingFor === design.id && <section><h3>Notices</h3><ul className="notices">{notes.map((n) => <li key={n.code + n.message} className={n.severity}><b>{{ error: "Error", warning: "Check", info: "Note" }[n.severity] ?? n.severity}</b> {n.element_ref ? `${n.element_ref.element_id}: ` : ""}{n.message}</li>)}</ul></section>}
    </aside>
    <div className="hintbar"><span>{TOOLS.find(([t]) => t === tool)?.[2] ?? "Click two points whose distance you know"}</span><label>Colour by <select value={colour} onChange={(e) => solar.set({ colour: e.target.value as typeof colour })}><option value="string">string</option><option value="inverter">inverter</option><option value="light">light lost to shadows (last result)</option><option value="none">nothing</option></select></label>{selected && <button onClick={() => remove(design, selected)}>Delete {selected}</button>}</div>
  </div>;
}
export function PlanTools() {
  const { state, design } = useSolar();
  return <div className="tools">{TOOLS.map(([t, label]) => <button key={t} disabled={!design || state.tab !== "plan"} aria-pressed={state.tool === t} onClick={() => solar.set({ tool: t })}>{label}</button>)}</div>;
}

function remove(design: Design, id: string) {
  solar.editDesign({ segments: design.segments.filter((s) => s.id !== id), keepouts: design.keepouts.filter((k) => k.id !== id), zones: design.zones.map((z) => ({ ...z, segment_ids: z.segment_ids.filter((s) => s !== id) })).filter((z) => z.segment_ids.length && z.id !== id) });
  solar.set({ selected: null });
}
function addShape(design: Design, kind: "area" | "obstacle", polygon: XY[]) {
  const doc = solar.doc;
  if (kind === "obstacle") {
    const id = fresh(design.keepouts, "obstacle");
    solar.editDesign({ keepouts: [...design.keepouts, { id, name: id, polygon, height_m: 0, setback_m: 0.5, clear: null }] });
    solar.set({ selected: id, tool: "select" });
    return;
  }
  const module = design.segments[0]?.module_id ?? doc.modules[0]?.id;
  if (!module) { bench.say("warning", "Choose a module under Equipment first. An area is filled with modules of one kind"); solar.set({ tab: "equipment" }); return; }
  const id = fresh(design.segments, "area"), like = design.segments[design.segments.length - 1];
  // A second area starts like the last one, because the areas of one site mostly share their settings.
  const segment = like ? { ...like, id, name: id, polygon, removed: [], max_modules: null } : newSegment(id, polygon, module, doc.site.latitude_deg);
  const inverter = design.zones[0]?.inverter_id ?? doc.inverters[0]?.id;
  solar.editDesign({ segments: [...design.segments, segment], zones: inverter ? [...design.zones, newZone(fresh(design.zones, "zone"), [id], inverter)] : design.zones });
  if (!inverter) bench.say("info", "The area has no inverter yet. Choose one under Equipment, then give the area a zone");
  solar.set({ selected: id, tool: "select" });
}

function Canvas({ design, drawing }: { design: Design; drawing: Drawing | null }) {
  const { state, doc } = useSolar(), { tool, selected, colour, shown } = state, svg = useRef<SVGSVGElement>(null);
  const [view, setView] = useState(() => frameOf(design, doc.site)), [size, setSize] = useState({ w: 900, h: 600 }), [points, setPoints] = useState<XY[]>([]), [mouse, setMouse] = useState<XY | null>(null), [ghost, setGhost] = useState<{ id: string; polygon: XY[] } | null>(null), [over, setOver] = useState(-1);
  const drag = useRef<{ kind: "pan" | "move" | "corner"; id: string; k: number; from: XY; screen: XY; polygon: XY[]; view: typeof view; moved: boolean } | null>(null);
  useEffect(() => { setView(frameOf(design, doc.site)); setPoints([]); }, [design.id]);
  useEffect(() => { setPoints([]); }, [tool]);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setSize({ w: Math.max(50, e!.contentRect.width), h: Math.max(50, e!.contentRect.height) }));
    watch.observe(svg.current!);
    return () => watch.disconnect();
  }, []);
  const scale = Math.min(size.w / view.w, size.h / view.h), w = size.w / scale, h = size.h / scale, left = view.x - (w - view.w) / 2, bottom = view.y - (h - view.h) / 2;
  const place = (e: { clientX: number; clientY: number }): XY => { const r = svg.current!.getBoundingClientRect(); return [left + (e.clientX - r.left) / scale, bottom + (r.bottom - e.clientY) / scale]; };
  const zoom = (factor: number, about: XY = [left + w / 2, bottom + h / 2]) => setView({ x: about[0] - (about[0] - left) * factor, y: about[1] - (about[1] - bottom) * factor, w: w * factor, h: h * factor });
  useEffect(() => {
    const node = svg.current!, wheel = (e: WheelEvent) => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, place(e)); };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  });
  const shapes = [...design.segments, ...design.keepouts];
  const close = (kind: "area" | "obstacle", all: XY[]) => { setPoints([]); if (all.length > 2 && area(all) > 0.05) addShape(design, kind, all.map(tidy)); };
  const next = (e: { shiftKey: boolean }, p: XY): XY => (e.shiftKey && points.length ? aligned(points[points.length - 1]!, p, points[points.length - 2]) : p);
  const zone = design.zones.find((z) => z.id === selected || (selected !== null && z.segment_ids.includes(selected))) ?? design.zones[0];

  const down = (e: Pointer<SVGSVGElement>) => {
    const p = place(e), screen: XY = [e.clientX, e.clientY];
    svg.current!.focus({ preventScroll: true });
    if (e.button === 1 || e.altKey || tool === "select") {
      const near = 9 / scale, mine = shapes.find((s) => s.id === selected);
      const k = mine ? mine.polygon.findIndex((c) => distance(c, p) < near) : -1;
      const hit = [...design.keepouts, ...design.segments].find((s) => inside(p, s.polygon));
      const pan = e.button === 1 || e.altKey || (k < 0 && !hit);
      const id = k >= 0 ? mine!.id : hit?.id ?? "";
      if (!pan && id !== selected) solar.set({ selected: id });
      drag.current = { kind: pan ? "pan" : k >= 0 ? "corner" : "move", id, k, from: p, screen, polygon: shapes.find((s) => s.id === id)?.polygon ?? [], view: { x: left, y: bottom, w, h }, moved: false };
      e.currentTarget.setPointerCapture(e.pointerId);
      return;
    }
    if (e.button !== 0) return;
    if (tool === "area" || tool === "obstacle") {
      const q = next(e, p);
      if (points.length > 2 && distance(points[0]!, p) < 10 / scale) close(tool, points); else setPoints([...points, q]);
    } else if (tool === "module") toggleModule(design, drawing, p);
    else if (tool === "height") { const all = design.ground ?? []; if (all.length < 5000) solar.editDesign({ ground: [...all, [...tidy(p), all.at(-1)?.[2] ?? 0]] }); }
    else if (tool === "meter") { solar.editDesign({ meter_at: tidy(p) }); solar.set({ tool: "select" }); }
    else if (tool === "inverter") { if (zone) solar.editDesign({ zones: design.zones.map((z) => (z.id === zone.id ? { ...z, inverter_at: tidy(p) } : z)) }); solar.set({ tool: "select" }); }
    else setPoints(points.length > 1 ? [p] : [...points, next(e, p)]);
  };
  const move = (e: Pointer<SVGSVGElement>) => {
    const p = place(e), d = drag.current;
    if (!d) { setMouse(next(e, p)); if (drawing) setOver(moduleAt(drawing, p)); return; }
    if (Math.hypot(e.clientX - d.screen[0], e.clientY - d.screen[1]) > 3) d.moved = true;
    if (!d.moved) return;
    if (d.kind === "pan") { setView({ ...d.view, x: d.view.x - (e.clientX - d.screen[0]) / scale, y: d.view.y + (e.clientY - d.screen[1]) / scale }); return; }
    const dx = p[0] - d.from[0], dy = p[1] - d.from[1];
    setGhost({ id: d.id, polygon: d.polygon.map((c, k) => (d.kind === "move" || k === d.k ? tidy([c[0] + dx, c[1] + dy]) : c)) });
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (d && !d.moved && d.kind === "pan") solar.set({ selected: null });
    if (d?.moved && ghost) solar.editDesign({ segments: design.segments.map((s) => (s.id === ghost.id ? { ...s, polygon: ghost.polygon } : s)), keepouts: design.keepouts.map((s) => (s.id === ghost.id ? { ...s, polygon: ghost.polygon } : s)) });
    setGhost(null);
  };
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && (tool === "area" || tool === "obstacle")) close(tool, points);
    else if (e.key === "Escape") { setPoints([]); solar.set({ tool: "select" }); e.stopPropagation(); }
    else if (e.key === "Backspace" && points.length) setPoints(points.slice(0, -1));
    else if (e.key === "Delete" && selected) { e.stopPropagation(); remove(design, selected); }
    else if (e.key === "+" || e.key === "=") zoom(1 / 1.25); else if (e.key === "-") zoom(1.25);
  };
  const result = shown?.run.result && doc.studies.find((s) => s.id === shown.study)?.design_id === design.id && solar.fresh(shown.study, shown.run.envelope.run_id) && shown.run.result.modules.light_left_percent.length === drawing?.modules.length ? shown.run.result : null;
  const paths = useMemo(() => {
    if (!drawing) return [];
    const groups = new Map<string, Drawing["modules"]>();
    drawing.modules.forEach((m, k) => {
      const s = m[7], tone = colour === "light" ? (result ? LOSS.find(([most]) => 100 - result.modules.light_left_percent[k] < most)![1] : "#e2e0dc") : s < 0 ? "#ffffff" : colour === "none" ? "#d8d3c8" : TONES[(colour === "string" ? s : drawing.strings[s]!.inverter) % TONES.length]!;
      const group = groups.get(tone);
      if (group) group.push(m); else groups.set(tone, [m]); // 40,000 modules: a copy of the group for each of them would take seconds
    });
    return [...groups].map(([tone, rows]) => ({ tone, d: outline(rows) }));
  }, [drawing, colour, result]);
  const line = (p: XY[]) => p.map(([x, y]) => `${x},${-y}`).join(" "), shape = (s: Segment | Keepout) => (ghost?.id === s.id ? ghost.polygon : s.polygon);
  const chosen = shapes.find((s) => s.id === selected), text = 11 / scale, underlay = doc.site.underlay, reading = drawing && over >= 0 ? drawing.modules[over] : null, string = reading && reading[7] >= 0 ? drawing!.strings[reading[7]] : null;
  const drawn = [...points, ...(mouse && points.length && (tool === "area" || tool === "obstacle" || points.length === 1) ? [mouse] : [])], long = drawn.length > 1 ? distance(drawn[drawn.length - 2]!, drawn[drawn.length - 1]!) : 0;
  const bar = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((m) => m * scale > 60) ?? 1000;
  return <div className={`canvas site${tool === "select" ? "" : " drawing"}`}>
    <svg ref={svg} tabIndex={0} role="application" aria-label="Site plan. North is up" viewBox={`${left} ${-(bottom + h)} ${w} ${h}`} preserveAspectRatio="none" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => { setMouse(null); setOver(-1); }} onDoubleClick={() => { if (tool === "area" || tool === "obstacle") close(tool, points.slice(0, -1)); }} onKeyDown={key}>
      <defs><pattern id="hatch" width={8 / scale} height={8 / scale} patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2={8 / scale} stroke="#86817a" strokeWidth={1 / scale} /></pattern></defs>
      {underlay && <Underlay id={underlay.picture_id} />}
      {design.segments.map((s) => <polygon key={s.id} className={`area${s.id === selected ? " selected" : ""}`} points={line(shape(s))} />)}
      <g className={`modules${state.busy || ghost ? " old" : ""}`}>{paths.map((p) => <path key={p.tone} d={p.d} fill={p.tone} />)}</g>
      {design.keepouts.map((s) => <polygon key={s.id} className={`obstacle${s.id === selected ? " selected" : ""}`} fill="url(#hatch)" points={line(shape(s))} />)}
      {string && <polyline className="chain" points={line(string.modules.map((m) => { const [, x, y, ax, ay, ux, uy] = drawing!.modules[m]!; return [x + (ax + ux) / 2, y + (ay + uy) / 2]; }))} />}
      {drawing?.combiners.map((c, k) => <rect key={k} className="box-mark" x={c.at[0] - 3 / scale} y={-c.at[1] - 3 / scale} width={6 / scale} height={6 / scale}><title>{`Combiner box ${k + 1}`}</title></rect>)}
      {drawing?.inverters.map((i, k) => <g key={k} className="inverter-mark"><rect x={i.at[0] - 7 / scale} y={-i.at[1] - 7 / scale} width={14 / scale} height={14 / scale} /><text x={i.at[0]} y={-i.at[1] + 4 / scale} fontSize={text} textAnchor="middle">{k + 1}</text><title>{`Inverter ${k + 1}, ${i.strings.length} strings`}</title></g>)}
      {design.meter_at && <g className="meter-mark"><circle cx={design.meter_at[0]} cy={-design.meter_at[1]} r={8 / scale} /><text x={design.meter_at[0]} y={-design.meter_at[1] + 4 / scale} fontSize={text} textAnchor="middle">M</text><title>Meter</title></g>}
      {shapes.map((s) => { const p = shape(s), x = Math.min(...p.map((c) => c[0])), y = Math.max(...p.filter((c) => c[0] < x + 1).map((c) => c[1])); return <text key={s.id} className="shape-name" x={x} y={-y - 5 / scale} fontSize={text}>{s.name}{"height_m" in s && s.height_m ? `, ${s.height_m} m high` : ""}</text>; })}
      {(design.ground?.length ?? 0) <= 400 && design.ground?.map(([x, y, z], k) => <g key={k} className="height-mark"><path d={`M${x - 4 / scale} ${-y}h${8 / scale}M${x} ${-y - 4 / scale}v${8 / scale}`} /><text x={x + 5 / scale} y={-y + 12 / scale} fontSize={text}>{number(z, 1)}</text></g>)}
      {chosen && shape(chosen).map((c, k) => <circle key={k} className="corner" cx={c[0]} cy={-c[1]} r={5 / scale} />)}
      {drawn.length > 0 && <><polyline className="sketch" points={line(drawn)} />{points.map((c, k) => <circle key={k} className="corner" cx={c[0]} cy={-c[1]} r={4 / scale} />)}</>}
    </svg>
    <div className="canvas-tools"><button aria-label="Zoom in" onClick={() => zoom(1 / 1.3)}>+</button><button aria-label="Zoom out" onClick={() => zoom(1.3)}>-</button><button onClick={() => setView(frameOf(design, doc.site))}>Whole site</button></div>
    <svg className="north" viewBox="0 0 24 34" aria-hidden="true"><path d="M12 2 L18 18 L12 14 L6 18 Z" /><text x="12" y="32" textAnchor="middle">N</text></svg>
    <p className="reading">{long > 0 ? `${number(long, 2)} m${drawn.length > 3 ? `, ${number(area(drawn))} m2` : ""}` : string ? `String ${reading![7] + 1}: ${string.modules.length} modules, inverter ${string.inverter + 1}, input ${string.input}, ${number(string.cable_m)} m of cable${result ? `. This module keeps ${number(result.modules.light_left_percent[over], 1)} % of its light` : ""}` : reading ? "This module belongs to no string" : mouse ? `${number(mouse[0], 1)} m east, ${number(mouse[1], 1)} m north` : ""}{state.busy ? " Filling the areas..." : ""}</p>
    <div className="ruler" style={{ width: bar * scale }}>{bar} m</div>
    {colour === "light" && <ul className="key" aria-label="Light lost to shadows">{result ? LOSS.map(([, tone, words]) => <li key={words}><i style={{ background: tone }} />{words}</li>) : <li>Run a study of this design, then the plan shows its shadows</li>}</ul>}
    {tool === "scale" && points.length > 1 && <ScaleBox length={distance(points[0]!, points[1]!)} onDone={() => setPoints([])} />}
  </div>;
}
function toggleModule(design: Design, drawing: Drawing | null, p: XY) {
  if (!drawing) return;
  const hit = moduleAt(drawing, p);
  if (hit >= 0) {
    const name = drawing.modules[hit]![0], id = name.split("/")[0]!;
    solar.editDesign({ segments: design.segments.map((s) => (s.id === id ? { ...s, removed: [...(s.removed ?? []), name] } : s)) });
    return;
  }
  const s = design.segments.find((x) => inside(p, x.polygon));
  if (s?.removed?.length) { solar.editDesign({ segments: design.segments.map((x) => (x.id === s.id ? { ...x, removed: x.removed!.slice(0, -1) } : x)) }); bench.say("info", "The module that was taken out last is back"); }
}
const pictures = new Map<string, Promise<Record<string, any>>>();
function Underlay({ id }: { id: string }) {
  const u = solar.doc.site.underlay!, key = `${solar.project}/${id}`, [data, setData] = useState<Record<string, any> | null>(null);
  useEffect(() => {
    let here = true;
    if (!pictures.has(key)) pictures.set(key, api.solar.file(solar.project, id));
    pictures.get(key)!.then((d) => { if (here) setData(d); }, () => pictures.delete(key));
    return () => { here = false; };
  }, [key]);
  if (!data) return null;
  const h = u.width_m / data.aspect;
  return <image href={data.data_url} x={u.at[0]} y={-u.at[1] - h} width={u.width_m} height={h} preserveAspectRatio="none" opacity={0.75} transform={`rotate(${u.turn_deg} ${u.at[0]} ${-u.at[1]})`} />;
}
function ScaleBox({ length, onDone }: { length: number; onDone: () => void }) {
  const [real, setReal] = useState<number | null>(null), u = solar.doc.site.underlay;
  return <div className="scale-box" role="group" aria-label="Scale of the picture"><label>Real distance <NumberBox value={real} min={0.1} onChange={setReal} empty /> m</label><button className="primary" disabled={!real || !u} onClick={() => { solar.edit({ site: { ...solar.doc.site, underlay: { ...u!, width_m: Math.round((u!.width_m * real!) / length * 100) / 100 } } }); solar.set({ tool: "select" }); onDone(); }}>Set scale</button></div>;
}

function DesignHead({ design, drawing }: { design: Design; drawing: Drawing | null }) {
  const { state, doc } = useSolar(), site = doc.site, [error, setError] = useState("");
  const copy = () => { const id = fresh(doc.designs, "design"); solar.edit({ designs: [...doc.designs, { ...design, id, name: `${design.name}, copy` }] }); solar.set({ designId: id, selected: null }); };
  const drop = () => { solar.edit({ designs: doc.designs.filter((d) => d.id !== design.id), studies: doc.studies.filter((s) => s.design_id !== design.id) }); solar.set({ designId: "", selected: null }); };
  const picture = async (file: File) => {
    const still = solar.stay(), url = await shrink(file), id = fresh(solar.state.files, "picture");
    if (!still()) return;
    const problem = await solar.file(api.solar.addFile(solar.project, { id, name: file.name, kind: "picture", text: `${url.aspect}|${url.data}` }), `Picture ${file.name} added`);
    if (!still()) return;
    setError(problem);
    if (!problem) { solar.edit({ site: { ...solar.doc.site, underlay: { picture_id: id, width_m: 100, at: [0, 0], turn_deg: 0 } } }); solar.set({ tool: "scale" }); }
  };
  return <section><div className="bar"><label>Design <select aria-label="Design" value={design.id} onChange={(e) => solar.set({ designId: e.target.value, selected: null })}>{doc.designs.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label><button onClick={() => { const id = fresh(doc.designs, "design"); solar.edit({ designs: [...doc.designs, newDesign(id, `Design ${doc.designs.length + 1}`)] }); solar.set({ designId: id, selected: null }); }}>New</button><button onClick={copy}>Copy</button><button onClick={drop}>Delete</button></div>
    {drawing && <dl className="facts"><dt>Modules</dt><dd>{number(drawing.module_count)}{drawing.idle.length ? `, ${drawing.idle.length} left over` : ""}{drawing.removed_by_shade.length ? `, ${drawing.removed_by_shade.length} left out for shade` : ""}</dd><dt>Power</dt><dd>{number(drawing.dc_kw, 1)} kWp</dd><dt>Strings</dt><dd>{drawing.strings.length} on {drawing.inverters.length} inverter{drawing.inverters.length === 1 ? "" : "s"}</dd></dl>}
    {drawing && drawing.zones.map((z) => <details key={z.zone} open={drawing.zones.length === 1}><summary>{z.zone}: {z.modules_in_series} in series, {number(z.dc_ac_ratio, 2)} kWp per kW</summary><dl className="facts"><dt>Allowed</dt><dd>{z.shortest} to {z.longest} in series</dd><dt>Cold, open</dt><dd>{number(z.open_cold_v)} V, limit {number(z.voltage_limit_v)} V</dd><dt>Working</dt><dd>{number(z.best_hot_v)} V hot to {number(z.best_cold_v)} V cold, range {number(z.tracking_from_v)} to {number(z.tracking_to_v)} V</dd><dt>One input</dt><dd>{number(z.working_current_a, 1)} A{z.current_limit_a ? `, limit ${number(z.current_limit_a, 1)} A` : ""}</dd></dl></details>)}
    <details><summary>Name and background picture</summary><Form fields={[{ path: "name", label: "Name", kind: "text" }]} value={design} onChange={(d) => solar.editDesign({ name: d.name })} />
      <p><label>Site picture <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) void picture(f); }} /></label></p><p className="note">A drone photo, a map cut-out you may use, or a scanned plan with north up. Then click two points whose distance you know.</p>{error && <p className="error" role="alert">{error}</p>}
      {site.underlay && <><Form fields={[{ path: "width_m", label: "Width", unit: "m", min: 0.1 }, { path: "turn_deg", label: "Turn", unit: "deg" }, { path: "at.0", label: "Left edge", unit: "m" }, { path: "at.1", label: "Lower edge", unit: "m" }]} value={site.underlay} onChange={(underlay) => solar.edit({ site: { ...site, underlay } })} /><button onClick={() => solar.set({ tool: "scale" })}>Set scale with two points</button> <button onClick={() => solar.edit({ site: { ...site, underlay: null } })}>Remove picture</button></>}</details>
    <CadImport key={`${solar.project}/${design.id}/cad`} design={design} /><Ground key={`${solar.project}/${design.id}/ground`} design={design} />
  </section>;
}
/** Phone photos are far larger than the plan needs. */
async function shrink(file: File) {
  const picture = await createImageBitmap(file), f = Math.min(1, 1800 / Math.max(picture.width, picture.height)), canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.width * f); canvas.height = Math.round(picture.height * f);
  canvas.getContext("2d")!.drawImage(picture, 0, 0, canvas.width, canvas.height);
  return { data: canvas.toDataURL("image/jpeg", 0.8), aspect: canvas.width / canvas.height };
}

const RACKING: [string, string][] = [["fixed", "Rows at a fixed tilt"], ["flush", "In the plane of a roof"], ["east_west", "East-west pairs"], ["tracker", "Single-axis trackers"]];
function Selected({ design }: { design: Design }) {
  const { state } = useSolar(), s = design.segments.find((x) => x.id === state.selected), k = design.keepouts.find((x) => x.id === state.selected);
  const everything = <section><h3>Shapes</h3>{design.segments.length + design.keepouts.length ? <ul className="shapes">{[...design.segments, ...design.keepouts].map((x) => <li key={x.id}><button className={x.id === state.selected ? "current" : ""} onClick={() => solar.set({ selected: x.id })}>{x.name}<span className="count">{number(area(x.polygon))} m2</span></button></li>)}</ul> : <p className="note">Nothing drawn yet. Take Draw area on the right, or add a rectangle.</p>}<Rectangle design={design} /></section>;
  return <>{everything}{s && <AreaForm key={s.id} design={design} s={s} />}{k && <ObstacleForm key={k.id} design={design} k={k} />}</>;
}
/** The same as drawing, for the keyboard and for exact sizes. */
function Rectangle({ design }: { design: Design }) {
  const [r, setR] = useState({ x: 0, y: 0, w: 40, d: 20 });
  const make = (kind: "area" | "obstacle") => addShape(design, kind, [[r.x, r.y], [r.x + r.w, r.y], [r.x + r.w, r.y + r.d], [r.x, r.y + r.d]]);
  return <details><summary>Add a rectangle by numbers</summary><Form fields={[{ path: "x", label: "From west", unit: "m" }, { path: "y", label: "From south", unit: "m" }, { path: "w", label: "Width, east", unit: "m", min: 0.1 }, { path: "d", label: "Depth, north", unit: "m", min: 0.1 }]} value={r} onChange={setR} /><button onClick={() => make("area")}>Add as area</button> <button onClick={() => make("obstacle")}>Add as obstacle</button></details>;
}
function Corners({ polygon, onChange }: { polygon: XY[]; onChange: (p: XY[]) => void }) {
  return <details><summary>Corners</summary><table><thead><tr><th>No.</th><th>East m</th><th>North m</th><th /></tr></thead><tbody>{polygon.map((c, k) => <tr key={k}><td>{k + 1}</td>{([0, 1] as const).map((a) => <td key={a}><NumberBox label={`Corner ${k + 1}, ${a ? "north" : "east"}`} value={c[a]} onChange={(v) => onChange(polygon.map((x, j) => (j === k ? (a ? [x[0], v!] : [v!, x[1]]) : x)))} /></td>)}<td><button className="plain" aria-label={`Remove corner ${k + 1}`} disabled={polygon.length < 4} onClick={() => onChange(polygon.filter((_, j) => j !== k))}>x</button></td></tr>)}</tbody></table><button onClick={() => { const a = polygon[polygon.length - 1]!, b = polygon[0]!; onChange([...polygon, tidy([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])]); }}>Add a corner</button></details>;
}
function AreaForm({ design, s }: { design: Design; s: Segment }) {
  const { doc } = useSolar(), change = (next: Segment) => solar.editDesign({ segments: design.segments.map((x) => (x.id === s.id ? next : x)) });
  const zone = design.zones.find((z) => z.segment_ids.includes(s.id)), module = doc.modules.find((m) => m.id === s.module_id), mode = s.row_spacing.mode, tracker = s.racking === "tracker";
  const spacing: F[] = s.racking === "flush" ? [{ path: "row_spacing.gap_m", label: "Gap between rows", unit: "m", min: 0, max: 5 }] : [
    { path: "row_spacing.mode", label: "Row distance by", kind: "select", options: [["pitch", "distance"], ["ground_cover", "ground cover"], ...(s.racking === "fixed" ? [["shade_free", "hours without shade"] as [string, string]] : [])] },
    ...(mode === "pitch" ? [{ path: "row_spacing.pitch_m", label: "Row to row", unit: "m", min: 0.1, max: 200 }] : mode === "ground_cover" ? [{ path: "row_spacing.ratio", label: "Ground cover", unit: "", min: 0.01, max: 1, hint: "Length of the slope divided by the row distance" }] : [{ path: "row_spacing.from_h", label: "No shade from", unit: "h", min: 0, max: 24, hint: "Solar time on the darkest day of the year" }, { path: "row_spacing.to_h", label: "until", unit: "h", min: 0, max: 24 }]),
    ...(s.racking === "east_west" ? [{ path: "row_spacing.ridge_gap_m", label: "Gap at the ridge", unit: "m", min: 0, max: 5 }] : [])];
  const setMode = (next: Segment) => { const r = next.row_spacing, need = { pitch: { pitch_m: 7 }, ground_cover: { ratio: 0.45 }, shade_free: { from_h: 9, to_h: 15 } }[r.mode as "pitch"]; change({ ...next, row_spacing: { ...need, ...r } }); };
  return <section><h3>Area {s.name}</h3>
    <Form fields={[{ path: "name", label: "Name", kind: "text" }, { path: "module_id", label: "Module", kind: "select", options: doc.modules.map((m) => [m.id, m.name]) }]} value={s} onChange={change} />
    <div className="field"><label htmlFor="racking">Racking</label><select id="racking" value={s.racking} onChange={(e) => change(withRacking(s, e.target.value as Segment["racking"], module))}>{RACKING.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select><span /></div>
    <Form fields={[...(tracker ? [{ path: "tracker.largest_angle_deg", label: "Largest angle", unit: "deg", min: 1, max: 90 }, { path: "tracker.backtrack", label: "Turn back to avoid shade", kind: "check" as const }] : [{ path: "tilt_deg", label: "Tilt", unit: "deg", min: 0, max: 90 }]),
      { path: "azimuth_deg", label: tracker ? "Turns towards" : "Looks to", unit: "deg", min: 0, max: 360, hint: `${compass(s.azimuth_deg)}, clockwise from north${s.racking === "east_west" ? "; the other half looks the other way" : tracker ? "; the axis runs across" : ""}` },
      { path: "orientation", label: "Modules stand", kind: "select", options: [["portrait", "upright (portrait)"], ["landscape", "across (landscape)"]] }, { path: "frame.up", label: "Modules up the slope", whole: true, min: 1, max: 20 }]} value={s} onChange={change} />
    <Form fields={spacing} value={s} onChange={setMode} />
    <Form fields={[{ path: "setback_m", label: "Free edge", unit: "m", min: 0, max: 100 }, { path: "base_height_m", label: tracker ? "Height of the axis" : "Lower edge above ground", unit: "m", min: 0, max: 200 }]} value={s} onChange={change} />
    <details><summary>More</summary><Form fields={[{ path: "frame.wide", label: "Modules in one frame", whole: true, min: 1, max: 200 }, { path: "module_gap_m", label: "Gap between modules", unit: "m", min: 0, max: 2 }, { path: "frame_gap_m", label: "Gap between frames", unit: "m", min: 0, max: 20 }, { path: "alignment", label: "Rows start", kind: "select", options: [["left", "left"], ["right", "right"], ["centre", "in the middle"], ["justify", "spread out"]] }, { path: "shift_row_m", label: "Move rows", unit: "m" }, { path: "max_modules", label: "At most", unit: "modules", empty: "as many as fit", whole: true, min: 1, max: 40000 }, { path: "extra_dust_percent", label: "More dust than the site", unit: "%", min: 0, max: 100, usual: 0, hint: "For example beside a haul road" }]} value={s} onChange={change} />{!!s.removed?.length && <p>{s.removed.length} modules taken out by hand. <button onClick={() => change({ ...s, removed: [] })}>Bring all back</button></p>}<button onClick={() => { const id = fresh(design.segments, "area"); solar.editDesign({ segments: [...design.segments, { ...s, id, name: id, removed: [], polygon: s.polygon.map(([x, y]) => [x + 5, y + 5]) }] }); solar.set({ selected: id }); }}>Copy this area</button></details>
    <Corners polygon={s.polygon} onChange={(polygon) => change({ ...s, polygon })} />
    <ZoneForm design={design} zone={zone} area={s.id} />
  </section>;
}
function ZoneForm({ design, zone, area: id }: { design: Design; zone: Zone | undefined; area: string }) {
  const { doc } = useSolar(), change = (next: Zone) => solar.editDesign({ zones: design.zones.map((z) => (z.id === next.id ? next : z)) });
  const join = (to: string) => {
    const without = design.zones.map((z) => ({ ...z, segment_ids: z.segment_ids.filter((x) => x !== id) })).filter((z) => z.segment_ids.length || z.id === to);
    solar.editDesign({ zones: to === "+" ? [...without, newZone(fresh(design.zones, "zone"), [id], zone?.inverter_id ?? doc.inverters[0]!.id)] : without.map((z) => (z.id === to ? { ...z, segment_ids: [...z.segment_ids, id] } : z)) });
  };
  const metals: [string, string][] = [["copper", "copper"], ["aluminium", "aluminium"]];
  if (!doc.inverters.length) return <><h3>Electrical zone</h3><p className="note">No inverter yet.</p><button onClick={() => solar.set({ tab: "equipment" })}>Choose an inverter</button></>;
  return <><h3>Electrical zone</h3>
    <div className="field"><label htmlFor="zone">Belongs to</label><select id="zone" value={zone?.id ?? ""} onChange={(e) => join(e.target.value)}><option value="">no zone: makes no energy</option>{design.zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}<option value="+">a new zone</option></select><span /></div>
    {zone && <><Form fields={[{ path: "inverter_id", label: "Inverter", kind: "select", options: doc.inverters.map((i) => [i.id, i.name]) }, { path: "inverter_count", label: "Number of inverters", whole: true, min: 1, max: 2000, empty: "from the ratio below" }, { path: "dc_ac_ratio", label: "Modules to inverters", unit: "kWp/kW", min: 0.2, max: 4 }, { path: "modules_per_string", label: "Modules in series", whole: true, min: 1, max: 100, empty: "the longest that the voltages allow" },
      { path: "strategy", label: "Strings run", kind: "select", options: [["along", "along the rows"], ["up_down", "up and down the slope"]], hint: "In rows that shade each other, strings along the rows lose less" }]} value={zone} onChange={change} />
      <label className="check"><input type="checkbox" checked={!!zone.optimizer} onChange={(e) => change({ ...zone, optimizer: e.target.checked ? { efficiency_percent: 98.5 } : null })} />An optimiser on every module</label>{zone.optimizer && <Form fields={[{ path: "optimizer.efficiency_percent", label: "Efficiency of the optimiser", unit: "%", min: 50, max: 100, hint: "From its data sheet" }]} value={zone} onChange={change} />}
      <details><summary>Cables and boxes</summary><Form fields={[{ path: "string_cable.mm2", label: "String cable", unit: "mm2", min: 0.5, max: 2000 }, { path: "string_cable.material", label: "of", kind: "select", options: metals }, { path: "combiner_strings", label: "Strings on one combiner box", whole: true, min: 1, max: 100, empty: "no combiner boxes" }, ...(zone.combiner_strings ? [{ path: "main_cable.mm2", label: "Cable from box to inverter", unit: "mm2", min: 0.5, max: 2000 }, { path: "main_cable.material", label: "of", kind: "select" as const, options: metals }] : []), { path: "ac_cable.mm2", label: "Cable from inverter to meter", unit: "mm2", min: 0.5, max: 2000 }, { path: "ac_cable.material", label: "of", kind: "select", options: metals }]} value={zone} onChange={change} />{zone.inverter_at && <button onClick={() => change(put(zone, "inverter_at", null))}>Inverters back to the middle of their strings</button>}{!design.meter_at && <p className="note">Place the meter, so that the cable to it counts.</p>}</details></>}</>;
}
function ObstacleForm({ design, k }: { design: Design; k: Keepout }) {
  const change = (next: Keepout) => solar.editDesign({ keepouts: design.keepouts.map((x) => (x.id === k.id ? next : x)) });
  return <section><h3>Obstacle {k.name}</h3><Form fields={[{ path: "name", label: "Name", kind: "text" }, { path: "height_m", label: "Height", unit: "m", min: 0, max: 500, hint: "0 for a road or a path that throws no shadow" }, { path: "setback_m", label: "Distance to modules", unit: "m", min: 0, max: 100 }]} value={k} onChange={change} />
    <label className="check"><input type="checkbox" checked={!!k.clear} onChange={(e) => change({ ...k, clear: e.target.checked ? { from_h: 10, to_h: 14 } : null })} />Leave out modules that it shades on the darkest day</label>
    {k.clear && <Form fields={[{ path: "clear.from_h", label: "from", unit: "h", min: 0, max: 24 }, { path: "clear.to_h", label: "until", unit: "h", min: 0, max: 24 }]} value={k} onChange={change} />}
    <Corners polygon={k.polygon} onChange={(polygon) => change({ ...k, polygon })} /></section>;
}
