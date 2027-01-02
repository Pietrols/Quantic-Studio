import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { CLASSES, classOf, find, terminalsOf } from "../model";
import { bench, useBench } from "../store";
import { boxLines, format, usePreferences } from "../preferences";
import { barsOf, boundsOf, reach, routesOf, snap, type Diagram as Drawing, type Point, type Sym } from "./layout";
import { around, besideBar, besideMark, besideSymbol, besideWire, factorOf, folded, legible, LINE, PAD, place, type Ask, type Part, type Rect } from "./labels";
import { newFault, newRelay, newZone, protection, takesRelay } from "../plant/PartDialog";
import { faultMarks, good, ordinal, RADIUS, relayMarks, sideAt, tripKey, VERDICTS, zoneEnds, zoneOf, type Differential, type Fault, type Operation, type Relay, type Trip, type ZoneEnd } from "../plant/relays";
import { SYMBOLS } from "./symbols";

type Drag = { kind: "move"; start: Point; dx: number; dy: number } | { kind: "box"; start: Point; end: Point } | { kind: "pan"; start: Point; view: Box } | { kind: "resize"; sym: Sym; half: number } | null;
type Box = { x: number; y: number; w: number; h: number };
type Size = { w: number; h: number };
const LEGEND = 34; // pixels kept free under a fitted drawing, so that the legend covers nothing
const scaleOf = (view: Box, size: Size) => (size.w && size.h ? Math.min(size.w / view.w, size.h / view.h) : 1);
/** The whole drawing with room for its names, which take more of it the smaller it is shown. */
function fit(diagram: Drawing, size: Size): Box {
  let view: Box = boundsOf(diagram);
  if (!size.w || !size.h || !diagram.symbols.length) return view;
  for (let n = 0; n < 3; n += 1) {
    const scale = scaleOf(view, { w: size.w, h: size.h - LEGEND });
    view = boundsOf(diagram, factorOf(scale));
  }
  return { ...view, h: view.h + LEGEND / scaleOf(view, { w: size.w, h: size.h - LEGEND }) };
}

export function Diagram() {
  const { state, stale } = useBench(), { preferences } = usePreferences();
  const { doc, selection, shown, tool, picked, focus } = state;
  const diagram = bench.diagram!, network = doc!.network;
  const svg = useRef<SVGSVGElement>(null), [drag, setDrag] = useState<Drag>(null);
  const [view, show] = useState<Box>(() => boundsOf(diagram)), [size, setSize] = useState<Size>({ w: 0, h: 0 });
  const untouched = useRef(true); // until the user moves or edits the drawing it follows the size of its panel
  const setView = (next: Box | ((v: Box) => Box)) => { untouched.current = false; show(next); };
  useLayoutEffect(() => {
    const node = svg.current!, measure = () => setSize((old) => (old.w === node.clientWidth && old.h === node.clientHeight ? old : { w: node.clientWidth, h: node.clientHeight }));
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(measure);
    watch.observe(node);
    return () => watch.disconnect();
  }, []);
  useLayoutEffect(() => { untouched.current = true; }, [state.project, state.diagramId]);
  useLayoutEffect(() => { if (untouched.current) show(fit(bench.diagram!, size)); }, [state.project, state.diagramId, size]);
  const first = useRef(diagram.symbols);
  useEffect(() => { if (first.current !== diagram.symbols) untouched.current = false; first.current = diagram.symbols; }, [diagram.symbols]);
  useLayoutEffect(() => { first.current = bench.diagram!.symbols; }, [state.project, state.diagramId]);
  useEffect(() => {
    const sym = focus && bench.diagram?.symbols.find((s) => s.element_id === focus.id);
    if (sym) setView((v) => (sym.x > v.x && sym.x < v.x + v.w && sym.y > v.y && sym.y < v.y + v.h ? v : { ...v, x: sym.x - v.w / 2, y: sym.y - v.h / 2 }));
  }, [focus]);
  const zoom = (factor: number, at?: Point) => setView((v) => {
    const w = Math.min(Math.max(v.w * factor, 200), 40000), k = w / v.w, c = at ?? { x: v.x + v.w / 2, y: v.y + v.h / 2 };
    return { x: c.x - (c.x - v.x) * k, y: c.y - (c.y - v.y) * k, w, h: v.h * k };
  });
  const point = (e: { clientX: number; clientY: number }): Point => {
    const m = svg.current?.getScreenCTM?.();
    return m ? { x: (e.clientX - m.e) / m.a, y: (e.clientY - m.f) / m.d } : { x: 0, y: 0 };
  };
  useEffect(() => {
    const node = svg.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, point(e));
      else setView((v) => ({ ...v, x: v.x + (e.deltaX * v.w) / node.clientWidth, y: v.y + (e.deltaY * v.w) / node.clientWidth }));
    };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, []);

  const moving = drag?.kind === "move" ? new Set(diagram.symbols.filter((s) => selection.includes(s.element_id)).map((s) => s.id)) : null;
  const symbols = !drag || drag.kind === "pan" || drag.kind === "box" ? diagram.symbols : diagram.symbols.map((s) =>
    moving?.has(s.id) && drag?.kind === "move" ? { ...s, x: snap(s.x + drag.dx), y: snap(s.y + drag.dy) } : drag?.kind === "resize" && drag.sym.id === s.id ? { ...s, side_anchors: { right: { x: drag.half, y: 0 } } } : s);
  const routes = useMemo(() => routesOf(symbols, network, barsOf({ ...diagram, symbols })), [symbols, network]);
  const results = shown?.result && "terminals" in shown.result && shown.envelope.valid_result ? shown.result : null;
  const byTerminal = useMemo(() => new Map<string, any>(results?.terminals.map((t: any) => [t.terminal_id, t])), [results]);
  const byBranch = useMemo(() => new Map<string, any>(results?.branches.map((b: any) => [b.element_id, b])), [results]);
  const bySource = useMemo(() => new Map<string, any>(results?.sources.map((s: any) => [s.node_id, s])), [results]);
  // The relays and faults of the protection study. The order of tripping is shown as long as it belongs to what is drawn.
  const guard = bench.command("protection") as { id: string; devices: Relay[]; faults?: Fault[]; differentials?: Differential[] } | undefined;
  // A study case may hold several protection commands, and their relays may have the same ids. A result counts only for its own command.
  const foreign = !stale && !!shown?.result?.relay_operations && shown.envelope.command_id !== guard?.id;
  const operations: Operation[] = (!stale && !foreign && shown?.result?.relay_operations) || [], operation = operations.find((o) => o.fault_id === state.faultId) ?? operations[0];
  const relays = useMemo(() => relayMarks<Relay | ZoneEnd>([...(guard?.devices ?? []), ...zoneEnds(guard?.differentials ?? [], symbols, routes)], symbols, routes), [guard, symbols, routes]), marks = useMemo(() => faultMarks(guard?.faults ?? [], symbols, routes), [guard, symbols, routes]);
  const trips = useMemo(() => new Map<string, Trip>(operation?.trips.map((t) => [tripKey(t), t])), [operation]);
  const exceeded = useMemo(() => new Set<string>(results?.violations.map((v: any) => v.element_id)), [results]);

  const down = (e: PointerEvent, sym?: Sym) => {
    if (e.button === 1 || (e.button === 0 && e.altKey)) { setDrag({ kind: "pan", start: { x: e.clientX, y: e.clientY }, view }); capture(e); return; }
    if (e.button !== 0) return;
    e.stopPropagation();
    const at = point(e);
    if (tool) { draw(at, sym); return; }
    if (!sym) { if (!e.shiftKey) bench.select([]); setDrag({ kind: "box", start: at, end: at }); capture(e); return; }
    const id = sym.element_id;
    if (e.shiftKey) { bench.select(selection.includes(id) ? selection.filter((s) => s !== id) : [...selection, id]); return; }
    if (!selection.includes(id)) bench.select([id]);
    setDrag({ kind: "move", start: at, dx: 0, dy: 0 });
    capture(e);
  };
  const capture = (e: PointerEvent) => svg.current?.setPointerCapture?.(e.pointerId);
  /** Pick a tool, then click one terminal per side; the dialog opens for the data. */
  const draw = (at: Point, sym?: Sym) => {
    if (tool === "relay" || tool === "fault" || tool === "zone") {
      const winding = !!sym && ["transformers_2w", "transformers_3w"].includes(sym.symbol), fits = sym && (tool === "relay" ? takesRelay(sym.symbol) : winding || ["terminals", "lines"].includes(sym.symbol));
      if (!fits) { bench.say("warning", tool === "relay" ? "Relay: click a line, transformer, switch or source" : `${tool === "zone" ? "Differential zone" : "Fault"}: click a busbar, a line or a transformer`); return; }
      if (tool === "fault" && !protection().devices.length && !protection().differentials?.length) { bench.say("warning", "Fault: place at least one relay or differential zone first"); return; }
      const end = sideAt(at, routes.get(sym.id) ?? []);
      const part = tool === "relay" ? newRelay(sym.element_id, end) : tool === "zone" ? newZone(sym.element_id) : newFault(sym.element_id, sym.symbol === "lines", winding ? end : undefined);
      bench.set({ tool: null, picked: [], dialog: { kind: "plant", study: "protection", part } });
      return;
    }
    const { sides, short } = classOf(tool!);
    if (!sides.length) { bench.begin(tool!, [], { x: snap(at.x), y: snap(at.y) }); return; }
    if (sym?.symbol !== "terminals") { bench.say("warning", `${short}: click a terminal for side ${sides[picked.length]}`); return; }
    if (picked.includes(sym.element_id)) return;
    const next = [...picked, sym.element_id];
    if (next.length === sides.length) bench.begin(tool!, next);
    else bench.set({ picked: next });
  };
  const move = (e: PointerEvent) => {
    if (!drag) return;
    if (drag.kind === "pan") {
      const k = view.w / svg.current!.clientWidth;
      setView({ ...drag.view, x: drag.view.x - (e.clientX - drag.start.x) * k, y: drag.view.y - (e.clientY - drag.start.y) * k });
      return;
    }
    const at = point(e);
    if (drag.kind === "move") setDrag({ ...drag, dx: at.x - drag.start.x, dy: at.y - drag.start.y });
    if (drag.kind === "box") setDrag({ ...drag, end: at });
    if (drag.kind === "resize") setDrag({ ...drag, half: Math.max(30, snap(at.x - drag.sym.x)) });
  };
  const up = () => {
    if (drag?.kind === "move") bench.move(moving!, snap(drag.dx), snap(drag.dy));
    if (drag?.kind === "resize") bench.setDiagram({ ...diagram, symbols: symbols });
    if (drag?.kind === "box") {
      const [x1, x2] = [drag.start.x, drag.end.x].sort((a, b) => a - b), [y1, y2] = [drag.start.y, drag.end.y].sort((a, b) => a - b);
      if (x2! - x1! > 4 || y2! - y1! > 4) bench.select([...new Set([...selection, ...symbols.filter((s) => s.x >= x1! && s.x <= x2! && s.y >= y1! && s.y <= y2!).map((s) => s.element_id)])]);
    }
    setDrag(null);
  };
  /** Pointer capture sends the double click to the drawing itself, so look up what lies under it. */
  const open = (e: React.MouseEvent) => {
    const node = tool ? null : document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-element], [data-mark]"), id = node?.getAttribute("data-element");
    if (id) bench.edit(id);
    else if (node) editMark(node.getAttribute("data-mark")!);
  };
  const editMark = (name: string) => {
    const [kind, id] = name.split(/:(.*)/s) as ["relay" | "fault" | "zone", string], row = ({ relay: guard?.devices, fault: guard?.faults, zone: guard?.differentials }[kind] as { id: string }[] | undefined)?.find((x) => x.id === id);
    if (row) bench.set({ dialog: { kind: "plant", study: "protection", part: { kind, row, isNew: false } } });
  };
  const key = (e: React.KeyboardEvent, sym: Sym) => {
    const step = { ArrowUp: [0, -10], ArrowDown: [0, 10], ArrowLeft: [-10, 0], ArrowRight: [10, 0] }[e.key];
    if (step) { e.preventDefault(); bench.move(new Set([sym.id]), step[0]!, step[1]!); }
    else if (e.key === "Enter") { e.preventDefault(); if (tool) draw(sym, sym); else bench.edit(sym.element_id); }
    else if (e.key === " ") { e.preventDefault(); bench.select([sym.element_id]); }
  };

  // The symbols are drawn again only when something visible changes, not on every message or progress step.
  const live = useRef({ down, key });
  live.current = { down, key };
  const scenario = bench.scenarioId, resizable = selection.length === 1 && !tool;
  // A fault study shows the current at every faulted terminal, and what flows into the one that is selected.
  const faults = useMemo(() => new Map<string, any>((shown?.result?.faults ?? []).map((f: any) => [f.terminal_id, f])), [shown]);
  const into = useMemo(() => new Map<string, any>((selection.length === 1 ? faults.get(selection[0]!)?.contributions ?? [] : []).map((c: any) => [`${c.element_id}|${c.side}`, c.currents])), [faults, selection]);
  const scale = scaleOf(view, size), k = factorOf(scale), readable = legible(scale);
  const rows = useMemo(() => symbols.flatMap((sym) => {
    const found = find(network, sym.element_id);
    if (!found) return [];
    const { key: kind, row } = found;
    const out = bench.effective(row.id, "out_of_service").value === true, isOpen = kind === "switches" && bench.effective(row.id, "closed").value === false;
    const dead = !!results && !stale && terminalsOf(kind, row).concat(kind === "terminals" ? [{ side: "bus", terminal: row.id }] : []).some((t) => byTerminal.get(t.terminal)?.supplied === false);
    return [{ sym, kind, row, out, isOpen, dead, over: exceeded.has(row.id) && !stale, half: kind === "terminals" ? reach(sym) : 0 }];
  }), [symbols, network, scenario, results, stale]);
  const labels = useMemo(() => {
    const all = (chosen: string[]) => {
      const solid: Part[] = [], asks: Ask[] = [];
      const ends = new Map<string, number>(); // wires on one side of a symbol
      for (const { sym, kind, row, out, isOpen, over, half } of rows) {
        solid.push({ owner: sym.id, ...(half ? { x: sym.x - half, y: sym.y - 4, w: 2 * half, h: 8 } : { x: sym.x - 14, y: sym.y - 22, w: 28, h: 44 }) });
        const note = [half ? `${row.nominal_kv} kV` : "", out ? "out of service" : isOpen ? "open" : ""].filter(Boolean), title = `${over ? "! " : ""}${row.name}`;
        asks.push({ id: `n:${sym.id}`, rank: half ? 0 : 1, variants: folded(title).map((lines) => [...lines, ...note]), places: half ? besideBar(sym, half, "left") : besideSymbol(sym), glyph: 6.3, always: true });
        if (!readable) continue;
        const important = chosen.includes(row.id) || over ? 0 : 1;
        const values = (id: string, rank: number, lines: string[], places: Ask["places"], named = true) => { if (lines.length) asks.push({ id: `v:${sym.id}:${id}`, owner: sym.id, rank, variants: lines.map((_, n) => lines.slice(0, lines.length - n)), places, glyph: 6.1, named: named ? `${row.name}: ${lines[0]}` : undefined }); };
        if (kind === "terminals") {
          const t = byTerminal.get(row.id), fault = faults.get(row.id);
          if (fault) values("f", 2 + important, fault.status === "solved" ? [`Ik ${format(fault.ik_ka, 3)} kA`, ...(shown!.result!.fault_type.endsWith("earth") ? [`3I0 ${format(fault.ik_earth_ka, 3)} kA`] : []), ...(fault.iec ? [`ip ${format(fault.iec.ip_ka, 3)} kA`] : [])] : ["no source"], besideBar(sym, half, "right"));
          if (t) values("v", 2 + important, t.supplied ? boxLines(t, preferences.terminal, preferences.decimals) : ["no supply"], besideBar(sym, half, "right"));
        }
        for (const wire of routes.get(sym.id)!) {
          const data = classOf(kind).sides.length > 1 ? byBranch.get(row.id)?.sides.find((x: any) => x.side === wire.side) : null, part = into.get(`${row.id}|${wire.side}`);
          const number = ends.get(sym.id) ?? 0, beside = besideWire(wire.port, wire.up, Math.abs(wire.points[1]!.y - wire.port.y));
          ends.set(sym.id, number + 1);
          if (part) values(`f${wire.side}`, 2, [`I ${format(Math.max(part.i_a.magnitude, part.i_b.magnitude, part.i_c.magnitude), 3)} kA`], beside, false);
          // A branch has a value at each end, so its name would not say which end is meant: without a clear place it is left out.
          // The far end of a branch has nearly the same values, so it is the first to go when the drawing is small.
          if (data) values(wire.side, important ? 4 + number : 2, boxLines(data, preferences.side, preferences.decimals), beside, false);
          const source = classOf(kind).sides.length === 1 ? bySource.get(row[wire.side].terminal) : null;
          if (source && "control" in row && row.control !== "pq") values(wire.side, 3 + important, [`P ${format(source.p_mw, preferences.decimals)} MW`, `Q ${format(source.q_mvar, preferences.decimals)} Mvar`], besideSymbol(sym));
        }
      }
      for (const [number, { row, at }] of relays.entries()) {
        const owner = `relay:${number}`, trip = trips.get(tripKey({ device_id: row.id, ...row })), when = trip && `${ordinal(trip.order)} ${format(trip.relay_s, 3)} s${zoneOf(trip) && `, ${zoneOf(trip)}`}`;
        solid.push({ owner, x: at.x - RADIUS, y: at.y - RADIUS, w: 2 * RADIUS, h: 2 * RADIUS });
        if ("zone" in row && relays.findIndex((r) => r.row.id === row.id) !== number) continue; // the name stands at the first end of a zone only
        if (readable) asks.push({ id: `v:${owner}`, owner, rank: trip ? 0.5 + trip.order / 10 : 3, variants: when ? [[row.name, when], [when]] : [[row.name]], places: besideMark(at), glyph: 6.1, named: when && `${row.name}: ${when}` });
      }
      for (const [number, { row, at }] of marks.entries()) {
        const owner = `fault:${row.id}`, result = operations.find((o) => o.fault_id === row.id);
        solid.push({ owner, x: at.x - 8, y: at.y - 14, w: 16, h: 28 });
        if (readable) asks.push({ id: `v:${owner}:${number}`, owner, rank: 0.4, variants: result?.fault_ka ? [[row.name, `${format(result.fault_ka, 3)} kA`], [row.name]] : [[row.name]], places: besideMark(at), glyph: 6.1, named: row.name });
      }
      return place(asks, solid, [...routes].flatMap(([owner, wires]) => wires.map((w) => ({ owner, points: w.points }))), k, boundsOf(diagram, k));
    };
    // Choosing an element only moves labels when some are hidden: then its own values come first.
    const plain = all([]);
    return plain.hidden.length && selection.length ? all(selection) : plain;
  }, [rows, routes, k, readable, selection, results, faults, into, preferences, relays, marks, trips, operations.length]);
  const drawn = useMemo(() => rows.map(({ sym, kind, row, out, isOpen, dead, over, half: wide }) => {
    const info = classOf(kind), wires = routes.get(sym.id)!, name = labels.placed.get(`n:${sym.id}`)!;
    const classes = ["symbol", selection.includes(row.id) && "selected", out && "out", dead && "dead", over && "exceeded", picked.includes(row.id) && "picked"].filter(Boolean).join(" ");
    const state = [out && "out of service", isOpen && "open", dead && "no supply", over && "limit exceeded"].filter(Boolean).join(", ");
    const notes = (wide ? 1 : 0) + (out || isOpen ? 1 : 0), toLeft = name.x + name.w / 2 < sym.x;
    // The name can be clicked like the element. A busbar and its name are one area: assistive tools click the middle, which must not fall between the two.
    const grip = wide ? around(name, { x: sym.x - wide, y: sym.y - 12, w: 2 * wide, h: 24 }) : name;
    return { wires: <g key={sym.id}>
        {wires.map((w) => <polyline key={w.side} className={`wire${isOpen || out ? " idle" : ""}${dead ? " dead" : ""}`} points={w.points.map((p) => `${p.x},${p.y}`).join(" ")} />)}
      </g>, body: <g key={sym.id}>
        <g className={classes} tabIndex={0} role="button" aria-label={`${info.short} ${row.name}${state ? `, ${state}` : ""}`} aria-pressed={selection.includes(row.id)} data-element={row.id}
          transform={`translate(${sym.x} ${sym.y})`} onPointerDown={(e) => live.current.down(e, sym)} onKeyDown={(e) => live.current.key(e, sym)}>
          {wide ? <><rect className="hit" x={-wide} y="-12" width={2 * wide} height="24" /><path className="bar" d={`M${-wide} 0H${wide}`} /></>
            : <><rect className="hit" x="-18" y="-24" width="36" height="48" />{SYMBOLS[kind]}{kind === "switches" && !isOpen && <rect className="closed" x="-8" y="-8" width="16" height="16" />}</>}
          <rect className="grip" x={grip.x - sym.x} y={grip.y - sym.y} width={grip.w} height={grip.h} />
          {name.lines.map((line, n) => <text key={n} className={n >= name.lines.length - notes ? "state" : "name"} style={{ fontSize: 11 * name.k }} textAnchor={toLeft ? "end" : "start"}
            x={(toLeft ? name.x + name.w - PAD * name.k : name.x + PAD * name.k) - sym.x} y={name.y - sym.y + (n + 0.85) * LINE * name.k}>{line}</text>)}
        </g>
        {wide > 0 && resizable && selection[0] === row.id &&
          <rect className="handle" x={sym.x + wide - 4} y={sym.y - 5} width="10" height="10" onPointerDown={(e) => { e.stopPropagation(); setDrag({ kind: "resize", sym, half: wide }); capture(e); }}><title>Drag to change the busbar length</title></rect>}
      </g> };
  }), [rows, routes, labels, selection, resizable, picked]);
  const boxes = useMemo(() => [...labels.placed.values()].filter((l) => l.id.startsWith("v:")).map((l) => <g key={l.id} className={stale ? "result stale" : "result"} transform={`translate(${l.x} ${l.y})`}>
    <rect width={l.w} height={l.h} />{l.lines.map((line, n) => <text key={n} x={PAD * l.k} y={(n + 0.85) * LINE * l.k} style={{ fontSize: 10 * l.k }}>{line}</text>)}
  </g>), [labels, stale]);
  const protect = <>
    {relays.map(({ row, at }) => { const trip = trips.get(tripKey({ device_id: row.id, ...row })), first = trip?.order === 1, zone = "zone" in row, mark = `${zone ? "zone" : "relay"}:${row.id}`; return <g key={`${mark}|${row.element_id}|${row.side}`} className={`relay${trip ? " trips" : ""}${first && trip.open_s !== null ? " first" : ""}${first && !trip.nearest ? " wrong" : ""}`} data-mark={mark} tabIndex={0} role="button"
      aria-label={`${zone ? "Zone" : "Relay"} ${row.name}${zone ? ` at ${row.element_id} ${row.side.toUpperCase()}` : ""}${trip ? `, trips ${ordinal(trip.order)} after ${format(trip.relay_s, 3)} s${zoneOf(trip) && ` in ${zoneOf(trip)}`}${first ? (trip.open_s === null ? ", clearing not assured" : ", breaker open") : ""}${first && !trip.nearest ? ", not the nearest" : ""}` : operation ? ", does not trip" : ""}`}
      transform={`translate(${at.x} ${at.y})`} onPointerDown={(e) => e.stopPropagation()} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); editMark(mark); } }}>
      <title>{row.name}. Double-click to change it</title>{zone ? <rect x={-RADIUS + 1} y={-RADIUS + 1} width={2 * RADIUS - 2} height={2 * RADIUS - 2} /> : <circle r={RADIUS} />}{first && trip.open_s !== null ? <path d="M-5-5L5 5M5-5L-5 5" /> : trip ? <text y="3.5" textAnchor="middle">{first ? "?" : trip.order}</text> : zone ? <path d="M0-4.5L4.5 4H-4.5Z" /> : <path d="M-3-4V4M1-3.5L4.5 0L1 3.5" />}</g>; })}
    {marks.map(({ row, at }) => <g key={row.id} className={`fault${row.id === operation?.fault_id ? " shown" : ""}`} data-mark={`fault:${row.id}`} tabIndex={0} role="button" aria-pressed={row.id === operation?.fault_id} aria-label={`Fault ${row.name}`}
      transform={`translate(${at.x} ${at.y})`} onPointerDown={(e) => { e.stopPropagation(); bench.set({ faultId: row.id }); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); editMark(`fault:${row.id}`); } else if (e.key === " ") { e.preventDefault(); bench.set({ faultId: row.id }); } }}>
      <title>{row.name}. Click to see its order of tripping, double-click to change it</title><rect className="hit" x="-10" y="-16" width="20" height="32" /><path d="M5-15L-7 2H3L-4 15" /></g>)}
  </>;
  const over = !stale && rows.some((r) => r.over), unsupplied = rows.some((r) => r.dead), any = !!results || faults.size > 0 || !!operation || foreign || (stale && !!shown?.result?.relay_operations);
  return (
    <div className={`canvas${tool ? " drawing" : ""}`}>
      <svg ref={svg} role="group" aria-label={`Diagram ${diagram.name}`} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} onPointerDown={(e) => down(e)} onPointerMove={move} onPointerUp={up} onDoubleClick={open}>
        {drawn.map((d) => d.wires)}{drawn.map((d) => d.body)}{protect}{boxes}
        {drag?.kind === "box" && <rect className="marquee" x={Math.min(drag.start.x, drag.end.x)} y={Math.min(drag.start.y, drag.end.y)} width={Math.abs(drag.end.x - drag.start.x)} height={Math.abs(drag.end.y - drag.start.y)} />}
      </svg>
      <div className="canvas-tools">
        <button onClick={() => zoom(1 / 1.25)} aria-label="Zoom in">+</button><button onClick={() => zoom(1.25)} aria-label="Zoom out">-</button>
        <button onClick={() => { show(fit(diagram, size)); untouched.current = true; }}>Fit</button>
      </div>
      {(tool === "relay" || tool === "fault" || tool === "zone") && <p className="hint" role="status">{tool === "relay" ? "Relay: click a line, transformer, switch or source, near the end where it measures" : `${tool === "zone" ? "Differential zone" : "Fault"}: click a busbar, a line or a transformer`}. Esc stops.</p>}
      {tool && tool !== "relay" && tool !== "fault" && tool !== "zone" && <p className="hint" role="status">{classOf(tool).sides.length ? `${classOf(tool).short}: click the terminal for side ${classOf(tool).sides[picked.length]}` : "Click where the busbar goes"}. Esc stops.</p>}
      {!diagram.symbols.length && !tool && <p className="empty">This diagram is empty. Pick <b>Terminal</b> on the right to draw the first busbar{bench.missing.length ? ", or use Edit, Draw missing elements" : ""}.</p>}
      {any && (!!operation || foreign || stale || over || unsupplied || !readable || labels.hidden.length > 0) && <p className="legend">
        {foreign && <span className="mark-exceeded">The result belongs to the protection study {shown!.envelope.command_id}, the relays drawn here to {guard?.id ?? "no study of this case"}</span>}
        {operation && <span className={good(operation) ? "" : "mark-exceeded"}><b>{operation.name}:</b> {VERDICTS[operation.verdict]}{operation.cleared_s !== null && `. Cleared after ${format(operation.cleared_s, 3)} s`}</span>}{operations.length > 1 && <span>Click another fault to see its order</span>}
        {stale && <span>Results are stale: the inputs changed after this run</span>}{over && <span><span className="mark-exceeded">! thick</span> limit exceeded</span>}{unsupplied && <span><span className="mark-dead">- - -</span> no supply</span>}
        {(!readable || labels.hidden.length > 0) && <span>Zoom in to see {readable ? "all values" : "the values"}</span>}</p>}
    </div>
  );
}
export const DRAWABLE = CLASSES;
