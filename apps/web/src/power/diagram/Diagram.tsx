import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { CLASSES, classOf, find, terminalsOf } from "../model";
import { bench, useBench } from "../store";
import { boxLines, format, usePreferences } from "../preferences";
import { barsOf, boundsOf, reach, routesOf, snap, type Point, type Sym } from "./layout";
import { SYMBOLS } from "./symbols";

type Drag = { kind: "move"; start: Point; dx: number; dy: number } | { kind: "box"; start: Point; end: Point } | { kind: "pan"; start: Point; view: Box } | { kind: "resize"; sym: Sym; half: number } | null;
type Box = { x: number; y: number; w: number; h: number };

export function Diagram() {
  const { state, stale } = useBench(), { preferences } = usePreferences();
  const { doc, selection, shown, tool, picked, focus } = state;
  const diagram = bench.diagram!, network = doc!.network;
  const svg = useRef<SVGSVGElement>(null), [drag, setDrag] = useState<Drag>(null);
  const [view, setView] = useState<Box>(() => boundsOf(diagram));
  useEffect(() => setView(boundsOf(bench.diagram!)), [state.project, state.diagramId]);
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
    const id = !tool && document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-element]")?.getAttribute("data-element");
    if (id) bench.edit(id);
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
  const drawn = useMemo(() => symbols.map((sym) => {
    const found = find(network, sym.element_id);
    if (!found) return null;
    const { key: kind, row } = found, info = classOf(kind);
    const out = bench.effective(row.id, "out_of_service").value === true;
    const isOpen = kind === "switches" && bench.effective(row.id, "closed").value === false;
    const dead = !!results && !stale && terminalsOf(kind, row).concat(kind === "terminals" ? [{ side: "bus", terminal: row.id }] : []).some((t) => byTerminal.get(t.terminal)?.supplied === false);
    const classes = ["symbol", selection.includes(row.id) && "selected", out && "out", dead && "dead", exceeded.has(row.id) && !stale && "exceeded", picked.includes(row.id) && "picked"].filter(Boolean).join(" ");
    const state = [out && "out of service", isOpen && "open", dead && "no supply", exceeded.has(row.id) && !stale && "limit exceeded"].filter(Boolean).join(", ");
    const boxes: ReactNode[] = [];
    const box = (id: string, x: number, y: number, lines: string[], leftOf = false) => {
      if (!lines.length) return;
      const width = Math.max(...lines.map((l) => l.length)) * 6.1 + 6;
      boxes.push(<g key={id} className={stale ? "result stale" : "result"} transform={`translate(${leftOf ? x - 16 - width + 6 : x} ${y})`}>
        <rect x="-3" y="-10" width={width} height={lines.length * 11 + 3} />
        {lines.map((line, k) => <text key={k} y={k * 11 - 1}>{line}</text>)}
      </g>);
    };
    const wires = routes.get(sym.id)!;
    if (kind === "terminals") {
      const t = byTerminal.get(row.id);
      const fault = faults.get(row.id);
      if (fault) box("f", sym.x + reach(sym) + 8, sym.y - 8, fault.status === "solved" ? [`Ik ${format(fault.ik_ka, 3)} kA`, ...(shown!.result!.fault_type.endsWith("earth") ? [`3I0 ${format(fault.ik_earth_ka, 3)} kA`] : []), ...(fault.iec ? [`ip ${format(fault.iec.ip_ka, 3)} kA`] : [])] : ["no source"]);
      if (t) box("v", sym.x + reach(sym) + 8, sym.y - 8, t.supplied ? boxLines(t, preferences.terminal, preferences.decimals) : ["no supply"]);
    }
    for (const wire of wires) {
      // Two wires that leave on the same side: the left one gets its results on its left, or the boxes would cover each other.
      const leftOf = wires.some((w) => w !== wire && w.up === wire.up && w.port.x > wire.port.x);
      const data = info.sides.length > 1 ? byBranch.get(row.id)?.sides.find((s: any) => s.side === wire.side) : null;
      const part = into.get(`${row.id}|${wire.side}`);
      if (part) box(`f${wire.side}`, wire.port.x + 8, wire.up ? wire.port.y - 11 : wire.port.y + 14, [`I ${format(Math.max(part.i_a.magnitude, part.i_b.magnitude, part.i_c.magnitude), 3)} kA`], leftOf);
      const source = info.sides.length === 1 ? bySource.get(row[wire.side].terminal) : null;
      if (data) box(wire.side, wire.port.x + 8, wire.up ? wire.port.y - 22 : wire.port.y + 14, boxLines(data, preferences.side, preferences.decimals), leftOf);
      if (source && "control" in row && row.control !== "pq") box(wire.side, sym.x + 20, sym.y - 2, [`P ${format(source.p_mw, preferences.decimals)} MW`, `Q ${format(source.q_mvar, preferences.decimals)} Mvar`]);
    }
    const wide = kind === "terminals" ? reach(sym) : 0;
    return { boxes: <g key={sym.id}>{boxes}</g>, wires: <g key={sym.id}>
        {wires.map((w) => <polyline key={w.side} className={`wire${isOpen || out ? " idle" : ""}${dead ? " dead" : ""}`} points={w.points.map((p) => `${p.x},${p.y}`).join(" ")} />)}
      </g>, body: <g key={sym.id}>
        <g className={classes} tabIndex={0} role="button" aria-label={`${info.short} ${row.name}${state ? `, ${state}` : ""}`} aria-pressed={selection.includes(row.id)} data-element={row.id}
          transform={`translate(${sym.x} ${sym.y})`} onPointerDown={(e) => live.current.down(e, sym)} onKeyDown={(e) => live.current.key(e, sym)}>
          {wide ? <><rect className="hit" x={-wide} y="-9" width={2 * wide} height="18" /><path className="bar" d={`M${-wide} 0H${wide}`} /></>
            : <><rect className="hit" x="-18" y="-24" width="36" height="48" />{SYMBOLS[kind]}{kind === "switches" && !isOpen && <rect className="closed" x="-8" y="-8" width="16" height="16" />}</>}
          <text className="name" x={wide ? -wide - 6 : -20} y={wide ? -1 : 4} textAnchor="end">{exceeded.has(row.id) && !stale ? "! " : ""}{row.name}</text>
          {wide > 0 && <text className="state" x={-wide - 6} y="11" textAnchor="end">{row.nominal_kv} kV</text>}
          {(out || isOpen) && <text className="state" x={wide ? wide : -20} y={wide ? -8 : 16} textAnchor="end">{out ? "out of service" : "open"}</text>}
        </g>
        {wide > 0 && resizable && selection[0] === row.id &&
          <rect className="handle" x={sym.x + wide - 4} y={sym.y - 5} width="10" height="10" onPointerDown={(e) => { e.stopPropagation(); setDrag({ kind: "resize", sym, half: wide }); capture(e); }}><title>Drag to change the busbar length</title></rect>}
      </g> };
  }), [symbols, routes, network, scenario, selection, resizable, picked, results, faults, into, stale, preferences]);
  return (
    <div className={`canvas${tool ? " drawing" : ""}`}>
      <svg ref={svg} role="group" aria-label={`Diagram ${diagram.name}`} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} onPointerDown={(e) => down(e)} onPointerMove={move} onPointerUp={up} onDoubleClick={open}>
        {drawn.map((d) => d?.wires)}{drawn.map((d) => d?.body)}{drawn.map((d) => d?.boxes)}
        {drag?.kind === "box" && <rect className="marquee" x={Math.min(drag.start.x, drag.end.x)} y={Math.min(drag.start.y, drag.end.y)} width={Math.abs(drag.end.x - drag.start.x)} height={Math.abs(drag.end.y - drag.start.y)} />}
      </svg>
      <div className="canvas-tools">
        <button onClick={() => zoom(1 / 1.25)} aria-label="Zoom in">+</button><button onClick={() => zoom(1.25)} aria-label="Zoom out">-</button>
        <button onClick={() => setView(boundsOf(diagram))}>Fit</button>
      </div>
      {tool && <p className="hint" role="status">{classOf(tool).sides.length ? `${classOf(tool).short}: click the terminal for side ${classOf(tool).sides[picked.length]}` : "Click where the busbar goes"}. Esc stops.</p>}
      {!diagram.symbols.length && !tool && <p className="empty">This diagram is empty. Pick <b>Terminal</b> on the right to draw the first busbar{bench.missing.length ? ", or use Edit, Draw missing elements" : ""}.</p>}
      {results && <p className="legend">{stale ? "Results are stale: the inputs changed after this run" : <><span className="mark-exceeded">! thick</span> limit exceeded &nbsp; <span className="mark-dead">- - -</span> no supply</>}</p>}
    </div>
  );
}
export const DRAWABLE = CLASSES;
