/** The sheet: blocks, lines and ports. Everything the mouse can do here has a key as well. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { LOOKS, isGate } from "./parts";
import { boundsOf, boxOf, labelsOf, pathText, snap, spotsOf, wireKey, wiresOf, type Box, type Point, type Spot } from "./geometry";
import { endKey, nodeAt, numbered, sheetOf, systemOf, valueLine, words, type End, type PortKind, type Sym } from "./model";
import { Face } from "./Symbol";
import { circ, useCircuits } from "./store";

export const LIBRARY_DRAG = "application/x-quantic-block";
type From = End & { kind: PortKind };
type Drag = { kind: "move"; start: Point; dx: number; dy: number } | { kind: "box"; start: Point; end: Point } | { kind: "pan"; start: Point; view: Box } | { kind: "wire"; from: From; start: Point; end: Point } | null;
const REACH = 14;

export function Canvas() {
  const { state } = useCircuits(), c = circ.circuit!, system = circ.sheet, sheet = sheetOf(c, circ.system), svg = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag>(null), [held, setHeld] = useState<{ from: From; end: Point } | null>(null); // held: a port was clicked, the next click joins
  const symbols = circ.symbols(c), chosen = new Set(state.selected), marked = new Set(state.wires);
  const shown = drag?.kind === "move" ? symbols.map((s) => (chosen.has(s.element) ? { ...s, x: snap(s.x + drag.dx), y: snap(s.y + drag.dy) } : s)) : symbols;
  const placed = useMemo(() => {
    const at = new Map(shown.map((s) => [s.element, s])), boxes = new Map<string, Box>(), spots = new Map<string, Spot[]>();
    const rows = system.elements.flatMap((element) => {
      const sym = at.get(element.id), title = circ.titleOf(element), ports = circ.ports(element);
      if (!sym) return [];
      boxes.set(element.id, boxOf(element, ports, sym, title));
      spots.set(element.id, spotsOf(element, ports, sym, title));
      return [{ element, sym, title, ports }];
    });
    return { rows, boxes, spots, wires: wiresOf(system, spots, boxes, sheet), labels: labelsOf(system, sheet, spots) };
  }, [system, sheet.routes, JSON.stringify(shown), state.ports, state.kinds]);
  const { rows, boxes, spots, wires, labels } = placed, driven = new Set([...wires.map(wireKey), ...labels.map((l) => endKey(l.end))]), used = new Set(wires.map((w) => endKey(w.from)));

  const whole = () => boundsOf([...boxes.values()]);
  const [view, setView] = useState<Box>(whole);
  // The sheet follows its contents until the user moves the view or draws.
  const fitted = useRef("");
  useLayoutEffect(() => { const key = `${circ.id}/${circ.path.join("/")}|${state.kinds.length > 0}`; if (fitted.current !== key) { fitted.current = key; setView(whole()); } }, [c.model.model_id, circ.path.join("/"), state.kinds]);
  const zoom = (factor: number, at?: Point) => setView((v) => { const w = Math.min(Math.max(v.w * factor, 150), 40000), k = w / v.w, m = at ?? { x: v.x + v.w / 2, y: v.y + v.h / 2 }; return { x: m.x - (m.x - v.x) * k, y: m.y - (m.y - v.y) * k, w, h: v.h * k }; });
  const point = (e: { clientX: number; clientY: number }): Point => { const m = svg.current?.getScreenCTM?.(); return m ? { x: (e.clientX - m.e) / m.a, y: (e.clientY - m.f) / m.d } : { x: 0, y: 0 }; };
  useEffect(() => {
    const node = svg.current!, wheel = (e: WheelEvent) => { e.preventDefault(); if (e.ctrlKey || e.metaKey) zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, point(e)); else setView((v) => ({ ...v, x: v.x + (e.deltaX * v.w) / node.clientWidth, y: v.y + (e.deltaY * v.w) / node.clientWidth })); };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, []);
  // A block that was just placed, or that a message leads to, gets the keyboard and comes into view.
  const seen = useRef(state.focus);
  useEffect(() => {
    const id = state.focus?.id, box = id ? boxes.get(id) : undefined;
    if (!id || !box || seen.current === state.focus) return;
    seen.current = state.focus;
    setView((v) => (box.x >= v.x && box.y >= v.y && box.x + box.w <= v.x + v.w && box.y + box.h + 20 <= v.y + v.h ? v : { ...v, x: box.x + box.w / 2 - v.w / 2, y: box.y + box.h / 2 - v.h / 2 }));
    if (!circ.state.dialog) svg.current?.querySelector<SVGGElement>(`[data-block="${CSS.escape(id)}"]`)?.focus();
  }, [state.focus, placed]);
  useEffect(() => { setHeld(null); setDrag(null); }, [c.model.model_id, circ.path.join("/")]);

  const capture = (e: PointerEvent) => svg.current?.setPointerCapture?.(e.pointerId);
  const portAt = (p: Point): Spot & End | null => {
    let best: (Spot & End) | null = null, least = REACH;
    for (const [element, list] of spots) for (const s of list) { const d = Math.hypot(s.x - p.x, s.y - p.y); if (d < least) { least = d; best = { ...s, element, port: s.id }; } }
    return best;
  };
  const wireAt = (p: Point) => wires.find((w) => w.path.slice(1).some((b, k) => { const a = w.path[k]!; return p.x >= Math.min(a.x, b.x) - 5 && p.x <= Math.max(a.x, b.x) + 5 && p.y >= Math.min(a.y, b.y) - 5 && p.y <= Math.max(a.y, b.y) + 5; }));
  /** Ends a line at a port, or at another line: then the source of that line feeds the input. */
  const land = (from: From, at: Point): boolean => {
    const port = portAt(at);
    if (port && endKey(port) !== endKey(from)) { circ.join(from, { element: port.element, port: port.port, kind: port.kind }); return true; }
    const wire = port ? undefined : wireAt(at);
    if (wire && wire.net === (from.kind !== "input" && from.kind !== "output")) { circ.join(from, { ...wire.from, kind: spots.get(wire.from.element)!.find((s) => s.id === wire.from.port)!.kind }); return true; }
    return false;
  };
  const down = (e: PointerEvent, block?: string) => {
    if (e.button === 1 || (e.button === 0 && e.altKey)) { setDrag({ kind: "pan", start: { x: e.clientX, y: e.clientY }, view }); capture(e); return; }
    if (e.button !== 0) return;
    e.stopPropagation();
    const at = point(e);
    if (state.placing) { circ.add(state.placing, at, true); return; }
    const port = portAt(at);
    if (held) { if (!land(held.from, at) || port) setHeld(null); if (port || wireAt(at)) return; setHeld(null); }
    if (port) { setDrag({ kind: "wire", from: { element: port.element, port: port.port, kind: port.kind }, start: at, end: at }); capture(e); return; }
    if (block) {
      if (e.shiftKey) { circ.set({ selected: chosen.has(block) ? state.selected.filter((s) => s !== block) : [...state.selected, block] }); return; }
      if (!chosen.has(block)) circ.set({ selected: [block], wires: [] });
      setDrag({ kind: "move", start: at, dx: 0, dy: 0 }); capture(e); return;
    }
    const wire = wireAt(at);
    if (wire) { const key = wireKey(wire); circ.set({ selected: e.shiftKey ? state.selected : [], wires: e.shiftKey ? [...new Set([...state.wires, key])] : [key] }); return; }
    if (!e.shiftKey) circ.set({ selected: [], wires: [] });
    setDrag({ kind: "box", start: at, end: at }); capture(e);
  };
  const move = (e: PointerEvent) => {
    if (held && !drag) { setHeld({ ...held, end: point(e) }); return; }
    if (!drag) return;
    if (drag.kind === "pan") { const k = view.w / svg.current!.clientWidth; setView({ ...drag.view, x: drag.view.x - (e.clientX - drag.start.x) * k, y: drag.view.y - (e.clientY - drag.start.y) * k }); return; }
    const at = point(e);
    if (drag.kind === "move") setDrag({ ...drag, dx: at.x - drag.start.x, dy: at.y - drag.start.y }); else setDrag({ ...drag, end: at });
  };
  const up = () => {
    if (drag?.kind === "move") circ.move(chosen, snap(drag.dx), snap(drag.dy));
    if (drag?.kind === "wire") { if (!land(drag.from, drag.end)) { if (Math.hypot(drag.end.x - drag.start.x, drag.end.y - drag.start.y) < 5) setHeld({ from: drag.from, end: drag.end }); else circ.say("No line was made: it did not end at a port"); } }
    if (drag?.kind === "box") {
      const [x1, x2] = [Math.min(drag.start.x, drag.end.x), Math.max(drag.start.x, drag.end.x)], [y1, y2] = [Math.min(drag.start.y, drag.end.y), Math.max(drag.start.y, drag.end.y)];
      if (x2 - x1 > 4 || y2 - y1 > 4) circ.set({ selected: [...new Set([...state.selected, ...shown.filter((s) => s.x >= x1 && s.x <= x2 && s.y >= y1 && s.y <= y2).map((s) => s.element)])] });
    }
    setDrag(null);
  };
  const open = (e: React.MouseEvent) => { const id = !state.placing && document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-block]")?.getAttribute("data-block"); if (id) { if (system.elements.find((x) => x.id === id)?.system) circ.enterSheet(id); else circ.set({ dialog: { kind: "element", id } }); return; } const wire = !state.placing && wireAt(point(e)); if (wire && wire.net) circ.set({ dialog: { kind: "net", ends: [wire.to] } }); };
  /** Keys that work on what is chosen, wherever the focus is on the sheet. */
  const common = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const far = e.shiftKey ? 50 : 10, step = { ArrowUp: [0, -far], ArrowDown: [0, far], ArrowLeft: [-far, 0], ArrowRight: [far, 0] }[e.key];
    if (step && chosen.size) { e.preventDefault(); circ.move(chosen, step[0]!, step[1]!, `move ${[...chosen].join()}`); }
    else if ((e.key === "F2" || (e.key === "Enter" && e.target === svg.current)) && state.selected.length === 1) { e.preventDefault(); circ.set({ dialog: { kind: "element", id: state.selected[0]! } }); }
    else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); circ.remove(); svg.current?.focus(); }
    else if (e.key === "Escape") { setHeld(null); setDrag(null); circ.set({ placing: null, selected: [], wires: [] }); }
    else if (e.key.toLowerCase() === "u" && circ.path.length) circ.open(circ.path.slice(0, -1));
    else if (e.key.toLowerCase() === "r") circ.turn("rotate");
    else if (e.key.toLowerCase() === "m") circ.turn("mirror");
  };
  const keys = (e: React.KeyboardEvent, id: string, sym: Sym) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const far = e.shiftKey ? 50 : 10, step = { ArrowUp: [0, -far], ArrowDown: [0, far], ArrowLeft: [-far, 0], ArrowRight: [far, 0] }[e.key];
    const own = () => { if (!chosen.has(id)) circ.set({ selected: [id], wires: [] }); };
    if (step) { e.preventDefault(); e.stopPropagation(); circ.move(chosen.has(id) ? chosen : new Set([id]), step[0]!, step[1]!, `move ${chosen.has(id) ? [...chosen].join() : sym.element}`); }
    else if (e.key === "Enter" || e.key === "F2") { e.preventDefault(); e.stopPropagation(); own(); circ.set({ dialog: { kind: "element", id } }); }
    else if (e.key === " ") { e.preventDefault(); e.stopPropagation(); circ.set({ selected: chosen.has(id) ? state.selected.filter((s) => s !== id) : [...state.selected, id], wires: [] }); }
    else if (e.key.toLowerCase() === "c") { e.preventDefault(); e.stopPropagation(); own(); const all = circ.ports(system.elements.find((x) => x.id === id)!), out = all.find((p) => p.kind === "output") ?? all.find((p) => p.kind !== "input" && !nodeAt(system, { element: id, port: p.id })) ?? all.find((p) => p.kind !== "input"); circ.set({ dialog: { kind: "connect", from: out ? { element: id, port: out.id } : null } }); }
    else if (e.key.toLowerCase() === "n") { const ends = circ.ports(system.elements.find((x) => x.id === id)!).filter((p) => p.kind !== "input" && p.kind !== "output").map((p) => ({ element: id, port: p.id })); if (ends.length) { e.preventDefault(); e.stopPropagation(); own(); circ.set({ dialog: { kind: "net", ends } }); } }
    else if (e.key.toLowerCase() === "o") { e.stopPropagation(); circ.enterSheet(id); }
    else if (["Delete", "Backspace", "r", "m", "R", "M"].includes(e.key)) own();
  };
  const problems = new Map<string, string[]>(), faulty = new Set<string>();
  for (const p of circ.problems) if (p.element) { problems.set(p.element, [...(problems.get(p.element) ?? []), p.message]); if (p.severity === "error") faulty.add(p.element); }
  const rubber = drag?.kind === "wire" ? drag : held && { from: held.from, end: held.end }, start = rubber && spots.get(rubber.from.element)?.find((s) => s.id === rubber.from.port), goal = rubber && portAt(rubber.end);
  const box = drag?.kind === "box" ? drag : null, percent = svg.current?.clientWidth ? Math.round((100 * Math.min(svg.current.clientWidth / view.w, svg.current.clientHeight / view.h))) : 100;
  return <div className={`canvas circuit${state.placing ? " drawing" : ""}`} onDragOver={(e) => { if (e.dataTransfer.types.includes(LIBRARY_DRAG)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } }} onDrop={(e) => { const type = e.dataTransfer.getData(LIBRARY_DRAG); if (type) { e.preventDefault(); circ.add(type, point(e), true); } }}>
    <svg ref={svg} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} tabIndex={0} role="group" aria-label={`Sheet of ${c.model.name}${circ.path.map((p) => `, ${p}`).join("")}`} onPointerDown={(e) => down(e)} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)} onDoubleClick={open} onKeyDown={common}>
      <defs><pattern id="circuit-grid" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="0" cy="0" r="1" /><circle cx="20" cy="0" r="1" /><circle cx="0" cy="20" r="1" /><circle cx="20" cy="20" r="1" /></pattern></defs>
      <rect className="paper" x={view.x - view.w} y={view.y - view.h} width={3 * view.w} height={3 * view.h} fill="url(#circuit-grid)" />
      {rows.map(({ element: e, sym, title, ports }) => {
        const b = boxes.get(e.id)!, own = spots.get(e.id)!, wrong = problems.get(e.id), below = !own.some((s) => s.dy > 0), above = !own.some((s) => s.dy < 0), part = !!LOOKS[e.type] || isGate(e.type), text = part ? e.id : e.name || e.id, under = part ? valueLine(e, circ.kind(e.type).fields) : "", standing = !below || !above, crossed = standing && own.some((s) => s.dx > 0);
        const read = circ.isMeter(e.type) ? circ.meter(e.id) : null, face = read ? [...read.meter.face, ...(read.fresh ? [] : ["before the change"])] : [], tight = !!under || face.length > 0;
        const name = e.type === "inport" || e.type === "outport" || e.type === "ground" ? null : part ? (crossed ? { x: b.w / 2 - 14, y: -17, a: "start" as const } : standing ? { x: b.w / 2 + 5, y: tight ? -2 : 4, a: "start" as const } : { x: 0, y: -b.h / 2 - 5, a: "middle" as const }) : below ? { x: 0, y: b.h / 2 + 13, a: "middle" as const } : above ? { x: 0, y: -b.h / 2 - 5, a: "middle" as const } : { x: b.w / 2 - 4, y: b.h / 2 + 10, a: "start" as const };
        return <g key={e.id} data-block={e.id} className={["block", chosen.has(e.id) && "selected", wrong && (faulty.has(e.id) ? "wrong" : "doubt")].filter(Boolean).join(" ")} transform={`translate(${sym.x} ${sym.y})`} tabIndex={0} role="button" aria-pressed={chosen.has(e.id)}
          aria-label={`${title} ${text}${under ? `, ${under}` : ""}${read ? `, ${read.fresh ? "reads" : "read before the circuit changed:"} ${read.meter.face.join(", ")}` : ""}${wrong ? `, ${wrong.length} ${faulty.has(e.id) ? "problem" : "warning"}${wrong.length > 1 ? "s" : ""}: ${wrong.join("; ")}` : ""}`} onPointerDown={(x) => down(x, e.id)} onKeyDown={(x) => keys(x, e.id, sym)}>
          <rect className="hit" x={-b.w / 2 - 5} y={-b.h / 2 - 5} width={b.w + 10} height={b.h + 10} /><Face element={e} ports={ports} sym={sym} title={title} style={state.style} />
          {name && <text className="name" x={name.x} y={name.y} textAnchor={name.a}>{text}</text>}
          {name && under && <text className="value" x={name.x} y={crossed ? 25 : standing ? 11 : b.h / 2 + 13} textAnchor={name.a}>{under}</text>}
          {name && face.map((t, k) => <text key={k} className={`reading${read!.fresh ? "" : " old"}`} x={name.x} y={(part ? (crossed ? 25 : standing ? 11 : b.h / 2 + 13) : name.y + 13) + 13 * (k + (under ? 1 : 0))} textAnchor={name.a}>{t}</text>)}
          {wrong && <g className="flag" transform={`translate(${b.w / 2} ${-b.h / 2})`}>{faulty.has(e.id) ? <circle r="8" /> : <path d="M0-9L9 7H-9Z" />}<text textAnchor="middle" y="4.5">!</text><title>{wrong.join("\n")}</title></g>}</g>;
      })}
      {wires.map((w) => { const key = wireKey(w), last = w.path[w.path.length - 1]!, spot = spots.get(w.to.element)!.find((s) => s.id === w.to.port)!, name = system.lines?.find((l) => l.id === w.line)?.name; return <g key={key} data-wire={key} className={`line${marked.has(key) ? " selected" : ""}`} tabIndex={0} role="button" aria-pressed={marked.has(key)} aria-label={w.net ? `Net ${w.line}, from ${words(w.from.port).toLowerCase()} of ${w.from.element} to ${words(w.to.port).toLowerCase()} of ${w.to.element}` : `Line from ${w.from.element} to ${words(w.to.port).toLowerCase()} of ${w.to.element}`}
        onKeyDown={(e) => { if (w.net && (e.key === "Enter" || e.key.toLowerCase() === "n")) { e.preventDefault(); e.stopPropagation(); circ.set({ wires: [key], selected: [], dialog: { kind: "net", ends: [w.to] } }); } else if (e.key === " " || e.key === "Enter") { e.preventDefault(); circ.set({ wires: [key], selected: [] }); } else if (e.key === "Delete" || e.key === "Backspace") circ.set({ wires: [key], selected: [] }); }}>
        <path d={pathText(w.path)} />{name && <text className="name" x={w.path[0]!.x + 6} y={w.path[0]!.y - 5}>{name}</text>}{!w.net && <path className="tip" transform={`translate(${last.x} ${last.y}) rotate(${(Math.atan2(-spot.dy, -spot.dx) * 180) / Math.PI})`} d="M0 0L-8-4V4Z" />}{w.forks.map((f) => <circle key={`${f.x},${f.y}`} className="fork" cx={f.x} cy={f.y} r="3" />)}</g>; })}
      {[...new Map(wires.filter((w) => w.net && !numbered(w.line)).map((w) => [w.line, w])).values()].map((w) => { const [a, b] = [w.path[0]!, w.path[1]!]; return <text key={w.line} className="net-name" x={(a.x + b.x) / 2 + (a.x === b.x ? 5 : 0)} y={(a.y + b.y) / 2 - (a.x === b.x ? 0 : 4)} textAnchor={a.x === b.x ? "start" : "middle"}>{w.line}</text>; })}
      {labels.map((l) => { const { x, y, dx, dy } = l.spot, tail = dx ? 8 : 10, long = 7 * l.net.length + 10; return <g key={endKey(l.end)} className={`label${marked.has(endKey(l.end)) ? " selected" : ""}`} data-label={l.net} tabIndex={0} role="button" aria-pressed={marked.has(endKey(l.end))} aria-label={`Label ${l.net} at ${words(l.end.port).toLowerCase()} of ${l.end.element}`} transform={`translate(${x} ${y})`}
        onPointerDown={(e) => { if (e.button === 0 && !state.placing && !held && Math.hypot(point(e).x - x, point(e).y - y) > 9) { e.stopPropagation(); circ.set({ wires: [endKey(l.end)], selected: [] }); } }} onDoubleClick={(e) => { e.stopPropagation(); circ.set({ dialog: { kind: "net", ends: [l.end] } }); }}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key.toLowerCase() === "n") { e.preventDefault(); e.stopPropagation(); circ.set({ dialog: { kind: "net", ends: [l.end] } }); } else if (e.key === " " || e.key === "Delete" || e.key === "Backspace") { if (e.key === " ") e.preventDefault(); circ.set({ wires: [endKey(l.end)], selected: [] }); } }}>
        <path d={`M0 0L${dx * tail} ${dy * tail}`} /><g transform={dx ? `translate(${dx * tail} 0)` : `translate(${-long / 2} ${dy > 0 ? tail + 8 : -tail - 8})`}><path className="tag" d={dx < 0 ? `M0 0L-5-8H${-long}V8H-5Z` : `M0 0L5-8H${long}V8H5Z`} /><text x={dx < 0 ? -long + 5 : 8} y="4">{l.net}</text></g></g>; })}
      <g className="ports" aria-hidden="true">{rows.flatMap(({ element: e }) => spots.get(e.id)!.map((s) => { const key = endKey({ element: e.id, port: s.id }), plain = s.kind !== "input" && s.kind !== "output", free = plain ? !used.has(key) && !driven.has(key) : s.kind === "output" ? !used.has(key) : !driven.has(key), near = goal && goal.element === e.id && goal.port === s.id;
        return <g key={key} data-port={key} className={`port${near ? " near" : ""}`} transform={`translate(${s.x} ${s.y})`}><circle className="grip" r="9" />{free && plain && <circle className="open" r="3" />}{free && !plain && <path transform={`rotate(${(Math.atan2(s.dy, s.dx) * 180) / Math.PI})`} d={s.kind === "output" ? "M0-4L6 0L0 4" : "M6-4L0 0L6 4"} />}<title>{`${words(s.id)} of ${e.id}`}</title></g>; }))}</g>
      {start && rubber && <path className="rubber" d={`M${start.x} ${start.y}L${(goal ?? rubber.end).x} ${(goal ?? rubber.end).y}`} />}
      {box && <rect className="marquee" x={Math.min(box.start.x, box.end.x)} y={Math.min(box.start.y, box.end.y)} width={Math.abs(box.end.x - box.start.x)} height={Math.abs(box.end.y - box.start.y)} />}
    </svg>
    <div className="canvas-tools"><button aria-label="Zoom in" onClick={() => zoom(1 / 1.25)}>+</button><button aria-label="Zoom out" onClick={() => zoom(1.25)}>-</button><button onClick={() => setView(whole())} title={`Shown at ${percent} %`}>Fit</button></div>
    {(state.placing || held) && <p className="hint" role="status">{state.placing ? `Click where ${circ.kind(state.placing).title} goes. Esc ends it` : `Click the other end of the line from ${held!.from.element}. Esc ends it`}</p>}
    {!system.elements.length && !state.placing && <p className="empty">Choose a block in the library. Drag it here, or press Enter to place it.</p>}
  </div>;
}
