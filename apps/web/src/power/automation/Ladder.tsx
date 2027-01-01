/** The editor of ladder programs. Rungs lay themselves out: parts from left to right, branches below each other, outputs at the right rail. */
import { memo, useEffect, useId, useMemo, useRef, useState } from "react";
import type { Diagnostic } from "../api";
import { walker } from "./debugger";
import { Text, cell, having } from "./Fields";
import { addOutput, addRung, branch, copyRung, elementsOf, EMPTY, findElement, flow, insert, moveRung, newRung, numbering, OPS, removeElement, setElement, valueOf, versioned, type Block, type Coil, type Element, type Node, type Output, type Part, type Rung } from "./ladder";
import { baseOf, freshId, freshName, type Ladder as Body, type Model, type Unit, type Variable } from "./model";
import { interfaceOf, NO_SYMBOLS, type Symbols } from "./st";
import { plc, usePlc } from "./store";

type Ports = { inputs: string[]; outputs: string[]; powerIn: string[]; powerOut: string[] };
type Selected = { rung: string; from: string; to: string };
const NO_PORTS: Ports = { inputs: [], outputs: [], powerIn: [], powerOut: [] };
const COILS: Record<Coil["coil"], [string, string, Coil["coil"]]> = { normal: ["", "coil", "negated"], negated: ["/", "negated coil", "set"], set: ["S", "set coil", "reset"], reset: ["R", "reset coil", "normal"] };

/** The ports of a block type, and those that can carry the power of a rung. */
export function portsOf(type: string, model: Model, symbols: Symbols): Ports {
  const found = interfaceOf(type, model, symbols), names = (rows: { name: string }[]) => rows.map((r) => r.name), power = (rows: { name: string; type?: unknown }[]) => names(rows.filter((r) => r.type !== undefined && baseOf(r.type as string, model) === "BOOL"));
  return found ? { inputs: [...names(found.inputs), ...names(found.shared)], outputs: names(found.outputs), powerIn: power(found.inputs), powerOut: power(found.outputs) } : NO_PORTS;
}
/** What the words of an element say aloud. */
export const nameOf = (e: Element): string => ("contact" in e ? `${e.contact} contact` : "compare" in e ? "comparison" : "block" in e ? "function block" : "coil" in e ? COILS[e.coil][1] : "calculation");
const shortly = (d: Diagnostic) => d.message.replace(/^rung \d+, element \d+: /, "");

/** A text at an element. It counts when the user leaves the box or presses Enter. An empty box is stored as not filled in yet. */
function Operand({ label, value, list, wrong, optional, onChange }: { label: string; value: string; list: string; wrong?: boolean; optional?: boolean; onChange: (text: string) => void }) {
  const shown = value === EMPTY ? "" : value, [text, setText] = useState(shown), sent = useRef(value);
  useEffect(() => { if (value !== sent.current) { sent.current = value; setText(shown); } }, [value]);
  const take = () => { const next = text.trim() || EMPTY; if (next === value) return; sent.current = next; onChange(next); };
  return <input type="text" spellCheck={false} autoCapitalize="off" aria-label={label} aria-invalid={!!wrong || (!optional && value === EMPTY)} list={list} placeholder={optional ? "" : "?"} maxLength={1000} size={Math.min(28, Math.max(8, text.length + 1))} title={text.length > 27 ? text : undefined} value={text}
    onChange={(e) => setText(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); if (e.key === "Escape") setText(shown); }} />;
}

type RungProps = {
  rung: Rung; number: number; last: boolean; lists: Lists; messages: string; selected: string; broken: boolean; idle: boolean;
  /** In a session: what has power, where it stands, and the values of its variables. As text, so that a rung that did not change is not drawn again. */
  live: string; put: (e: Element) => void; act: (action: Action, id: string) => void; pick: (id: string, more: boolean) => void; toggle: (rung: number) => void; comment: (id: string, text: string | undefined) => void; portsOf: (block: string) => Ports;
};
type Lists = { bool: string; any: string; coil: string; blocks: string };
type Live = { lit: [number, number][] | null; at?: { element: number; kind: string }; values: Record<string, unknown> };
type Action = "up" | "down" | "copy" | "drop" | "below";

const RungView = memo(function RungView({ rung, number, last, lists, messages, selected, broken, idle, live, put, act, pick, toggle, comment, portsOf: ports }: RungProps) {
  const now = JSON.parse(live) as Live, notes = JSON.parse(messages) as Record<string, { text: string; error: boolean; empty: boolean }>, chosen = new Set(JSON.parse(selected) as string[]);
  const order = useMemo(() => new Map(elementsOf(rung).map((e, k) => [e.id, k + 1])), [rung]), power = now.lit ? flow(rung, number, now.lit) : null;
  const lit = (x: Node | Output, side: "on" | "arrives") => (power?.[side].has(x) ? " lit" : "");
  const one = (e: Element) => {
    const n = order.get(e.id)!, place = `Rung ${number}, element ${n}`, note = notes[e.id], here = now.at?.element === n ? now.at.kind : "", on = lit(e, "on"), arrives = lit(e, "arrives"), operand = (label: string, value: string, list: string, next: (text: string) => Element) => <Operand label={`${place}, ${label}`} value={value} list={list} wrong={!!note?.error} onChange={(text) => put(next(text))} />;
    const known = (text: string) => (text in now.values ? <span className="value">{cell(now.values[text])}</span> : null);
    let top, symbol, rest;
    if ("contact" in e) { top = operand("operand", e.operand, lists.bool, (operand) => ({ ...e, operand })); symbol = <button type="button" className={`contact ${e.contact}`} aria-label={`${place}, ${nameOf(e)}. Change to ${e.contact === "open" ? "closed" : "open"}`} title={`${e.contact === "open" ? "Open contact: power passes while the operand is TRUE" : "Closed contact: power passes while the operand is FALSE"}. Click to change`} onClick={() => put({ ...e, contact: e.contact === "open" ? "closed" : "open" })}>{e.contact === "closed" ? "/" : ""}</button>; rest = known(e.operand); }
    else if ("coil" in e) { const [sign, , next] = COILS[e.coil]; top = operand("operand", e.operand, lists.coil, (operand) => ({ ...e, operand })); symbol = <button type="button" className="coil" aria-label={`${place}, ${nameOf(e)}. Change to ${COILS[next][1]}`} title={`${{ normal: "Coil: takes the power of the rung in every scan", negated: "Negated coil: takes the opposite of the power in every scan", set: "Set coil: makes TRUE while the rung has power", reset: "Reset coil: makes FALSE while the rung has power" }[e.coil]}. Click to change`} onClick={() => put({ ...e, coil: next })}>{sign}</button>; rest = known(e.operand); }
    else if ("compare" in e) { top = operand("left side", e.left, lists.any, (left) => ({ ...e, left })); symbol = <select className="op" aria-label={`${place}, comparison`} value={e.compare} onChange={(x) => put({ ...e, compare: x.target.value as typeof e.compare })}>{OPS.map((o) => <option key={o}>{o}</option>)}</select>; rest = <>{operand("right side", e.right, lists.any, (right) => ({ ...e, right }))}{known(e.left)}</>; }
    else if ("calculate" in e) { top = operand("target", e.calculate, lists.any, (calculate) => ({ ...e, calculate })); symbol = <span className="becomes" title="While the rung has power, the target takes the value below">:=</span>; rest = <>{operand("value", e.value, lists.any, (value) => ({ ...e, value }))}{known(e.calculate)}</>; }
    else {
      const p = ports(e.block), others = [...new Set([...p.inputs.filter((x) => x !== e.power_in), ...p.outputs.filter((x) => x !== e.power_out), ...Object.keys(e.arguments)])];
      const port = (side: "power_in" | "power_out", names: string[]) => (names.length > 1 || (names.length === 1 && names[0] !== e[side]) ? <select aria-label={`${place}, ${side === "power_in" ? "input" : "output"} for the power`} value={e[side]} onChange={(x) => put({ ...e, [side]: x.target.value, arguments: Object.fromEntries(Object.entries(e.arguments).filter(([k]) => k !== x.target.value)) })}>{[...new Set([e[side], ...names])].map((x) => <option key={x}>{x}</option>)}</select> : <b>{e[side]}</b>);
      top = operand("function block", e.block, lists.blocks, (block) => { const q = ports(block); return { ...e, block, power_in: q.powerIn.includes(e.power_in) ? e.power_in : q.powerIn[0] ?? e.power_in, power_out: q.powerOut.includes(e.power_out) ? e.power_out : q.powerOut[0] ?? e.power_out }; });
      symbol = <span className="box">{port("power_in", p.powerIn)}{port("power_out", p.powerOut)}</span>;
      rest = others.length > 0 && <table className="pins"><tbody>{others.map((x) => { const give = x in e.arguments, out = p.outputs.includes(x) && !p.inputs.includes(x); return <tr key={x}><th scope="row">{x}{out ? " =>" : " :="}</th><td><Operand optional label={`${place}, ${out ? "output" : "input"} ${x}`} value={give ? e.arguments[x]! : EMPTY} list={lists.any} wrong={give && !!note?.error} onChange={(text) => put({ ...e, arguments: having(e.arguments, x, text === EMPTY ? undefined : text) })} /></td></tr>; })}</tbody></table>;
    }
    return <div key={e.id} data-element={e.id} role="group" aria-label={`${place}: ${nameOf(e)}`} className={`element${chosen.has(e.id) ? " chosen" : ""}${note ? (note.error ? " wrong" : " check") : ""}${here ? ` ${here}` : ""}`} title={note && !note.empty ? note.text : undefined}
      onFocus={() => pick(e.id, false)} onMouseDown={(x) => { if (x.shiftKey && !isOut(e)) { x.preventDefault(); pick(e.id, true); } else if (x.target === x.currentTarget) { x.preventDefault(); x.currentTarget.querySelector("input")?.focus(); } }}>
      <div className="top">{top}</div><div className="wire-row"><i className={`wire${arrives}`} /><span className={`symbol${on}`}>{symbol}</span><i className={`wire${on}`} /></div><div className="rest">{rest}</div></div>;
  };
  const draw = (n: Node): React.ReactNode => {
    if (!("parallel" in n)) return "series" in n ? n.series.map(draw) : one(n);
    const arrives = lit(n, "arrives"), on = lit(n, "on");
    return <div key={keyOf(n)} className={`parallel${arrives ? " lit-in" : ""}${on ? " lit-out" : ""}`}>{n.parallel.map((w, k) => <div key={k} className="branch">{draw(w)}<i className={`wire fill${lit(w, "on")}`} /></div>)}</div>;
  };
  const out = power?.on.has(rung.condition) ? " lit" : "", at = now.at && !now.at.element;
  return <section className={`rung${at ? " here" : ""}`} aria-label={`Rung ${number}`}>
    <div className="gutter"><button type="button" aria-label={`Breakpoint on rung ${number}`} aria-pressed={broken} title={idle ? "This rung does not run in this session, so nothing stops here" : broken ? "Remove the breakpoint" : "Set a breakpoint: the session stops before this rung"} onClick={() => toggle(number)}><i aria-hidden="true">{broken ? (idle ? "○" : "●") : ""}</i>{number}</button></div>
    <div className="sheet"><div className="head"><Text hidden optional label={`Comment of rung ${number}`} value={rung.comment} parse={(t) => (t.length > 2000 ? new Error("At most 2000 characters") : t.trim())} onChange={(t) => comment(rung.id, t)} />
        <span className="buttons"><button type="button" aria-label={`New rung below rung ${number}`} onClick={() => act("below", rung.id)}>Add below</button><button type="button" disabled={number === 1} aria-label={`Move rung ${number} up`} onClick={() => act("up", rung.id)}>Up</button><button type="button" disabled={last} aria-label={`Move rung ${number} down`} onClick={() => act("down", rung.id)}>Down</button><button type="button" aria-label={`Copy rung ${number}`} onClick={() => act("copy", rung.id)}>Copy</button><button type="button" aria-label={`Delete rung ${number}`} onClick={() => act("drop", rung.id)}>Delete</button></span></div>
      <div className="diagram"><button type="button" data-element={rung.id} className={`rail${now.lit ? " lit" : ""}${chosen.has(rung.id) ? " chosen" : ""}`} aria-label={`Start of rung ${number}`} title="Select the start of the rung, to put a part in front" onFocus={() => pick(rung.id, false)} />
        {draw(rung.condition)}<i className={`wire fill${out}`} />
        <div className={`outputs parallel${out ? " lit-in" : ""}`}>{rung.outputs.map((o) => <div key={o.id} className="branch">{one(o)}</div>)}</div><i className="rail right" /></div></div></section>;
});
const MOST_DRAWN = 60;
/** About how high a rung is, for its place while it is not drawn. */
function heightOf(r: Rung): number {
  const high = (n: Node): number => ("series" in n ? Math.max(66, ...n.series.map(high)) : "parallel" in n ? n.parallel.reduce((sum, w) => sum + high(w), 0) : "block" in n ? 96 : "compare" in n ? 80 : 54);
  return 48 + Math.max(high(r.condition), r.outputs.length * 54);
}
const isOut = (e: Element) => "coil" in e || "calculate" in e;
/** A key for a group: the elements in it. */
const keyOf = (n: Node): string => ("series" in n ? n.series.map(keyOf).join() : "parallel" in n ? `(${n.parallel.map(keyOf).join("|")})` : n.id);

export function LadderEditor({ unit, problems, symbols = NO_SYMBOLS }: { unit: Unit & { body: Body }; problems: Diagnostic[]; symbols?: Symbols }) {
  const { state: { mark, debug }, doc } = usePlc(), m = doc.model, rungs = unit.body.rungs, box = useRef<HTMLDivElement>(null), id = useId();
  const [selected, setSelected] = useState<Selected | null>(null), wanted = useRef<string | null>(null), anchor = useRef<Selected | null>(null);
  anchor.current = selected;
  const lists: Lists = useMemo(() => ({ bool: `${id}-bool`, any: `${id}-any`, coil: `${id}-coil`, blocks: `${id}-blocks` }), [id]);
  const names = useMemo(() => {
    const isBlock = (v: Variable) => { const b = baseOf(v.type, m); return typeof b === "string" && interfaceOf(b, m, symbols) !== null; }, bool = (v: Variable) => baseOf(v.type, m) === "BOOL";
    const blocks = unit.variables.filter(isBlock), plain = unit.variables.filter((v) => !isBlock(v)), behind = blocks.flatMap((v) => { const p = portsOf(baseOf(v.type, m) as string, m, symbols); return { bool: p.powerOut.map((x) => `${v.name}.${x}`), any: p.outputs.map((x) => `${v.name}.${x}`) }; });
    return { blocks, bool: [...plain.filter(bool).map((v) => v.name), ...behind.flatMap((b) => b.bool)], any: [...plain.map((v) => v.name), ...behind.flatMap((b) => b.any)], coil: plain.filter((v) => bool(v) && v.section !== "input" && !v.constant).map((v) => v.name) };
  }, [unit.variables, m.data_types, m.program_units, symbols]);
  const portsFor = useMemo(() => (block: string): Ports => { const v = unit.variables.find((x) => x.name.toUpperCase() === block.trim().toUpperCase()), type = v && baseOf(v.type, m); return typeof type === "string" ? portsOf(type, m, symbols) : NO_PORTS; }, [unit.variables, m.data_types, m.program_units, symbols]);

  // Changes always start from the document as it is now: a text that was open may have been taken over a moment ago.
  const change = useMemo(() => (edit: (rungs: Rung[], fresh: () => string, unit: Unit) => { rungs: Rung[]; focus?: string; variables?: Variable[] } | null) => {
    const model = plc.doc.model, now = model.program_units.find((u) => u.id === unit.id);
    if (!now || now.body.language !== "ld") return;
    const found = edit(now.body.rungs, numbering(model, "e"), now);
    if (!found || (found.rungs === now.body.rungs && !found.variables)) return;
    if (found.focus) wanted.current = found.focus;
    const next: Unit = { ...now, variables: found.variables ?? now.variables, body: { language: "ld", rungs: found.rungs } };
    plc.editModel(versioned({ ...model, program_units: model.program_units.map((u) => (u.id === next.id ? next : u)) }));
  }, [unit.id]);
  const focusOn = (element: string) => { const found = [...(box.current?.querySelectorAll<HTMLElement>("[data-element]") ?? [])].find((e) => e.dataset.element === element), to = found?.matches("button") ? found : found?.querySelector<HTMLElement>("input"); 
    if (to) { to.focus(); to.scrollIntoView?.({ block: "nearest", inline: "nearest" }); return; }
    const body = plc.doc.model.program_units.find((u) => u.id === unit.id)?.body, at = body?.language === "ld" ? findElement(body.rungs, element) : null;
    if (at && body?.language === "ld") { wanted.current = element; setSelected({ rung: body.rungs[at.rung - 1]!.id, from: element, to: element }); } // it is drawn first
  };
  useEffect(() => { if (wanted.current) { const w = wanted.current; wanted.current = null; focusOn(w); } }, [rungs, selected]);
  useEffect(() => { if (mark?.unit === unit.id) { const r = rungs[mark.line - 1]; if (r) focusOn(elementsOf(r)[mark.column - 1]?.id ?? r.id); } }, [mark?.tick]);

  const act = useMemo(() => (action: Action, rung: string) => change((now, fresh) => {
    const k = now.findIndex((r) => r.id === rung);
    if (action === "below") { const r = newRung(fresh); return { rungs: addRung(now, rung, r), focus: elementsOf(r)[0]!.id }; }
    if (action === "copy") { const next = copyRung(now, rung, fresh); return { rungs: next, focus: next[k + 1]!.id }; }
    if (action === "drop") { const next = now.filter((r) => r.id !== rung), near = next[Math.min(k, next.length - 1)]; return { rungs: next, ...(near ? { focus: near.id } : {}) }; }
    return { rungs: moveRung(now, rung, action === "up" ? -1 : 1), focus: rung };
  }), [change]);
  const put = useMemo(() => (e: Element) => change((now) => ({ rungs: setElement(now, e) })), [change]);
  const comment = useMemo(() => (rung: string, text: string | undefined) => change((now) => ({ rungs: now.map((r) => (r.id === rung ? having(r, "comment", text) : r)) })), [change]);
  const pick = useMemo(() => (element: string, more: boolean) => {
    const model = plc.doc.model, body = model.program_units.find((u) => u.id === unit.id)?.body, rung = body?.language === "ld" ? body.rungs.find((r) => r.id === element || elementsOf(r).some((e) => e.id === element)) : undefined, old = anchor.current;
    if (rung) setSelected(more && old && old.rung === rung.id && old.from !== rung.id && !rung.outputs.some((o) => o.id === old.from) ? { ...old, to: element } : { rung: rung.id, from: element, to: element });
  }, [unit.id]);
  const toggle = (n: number) => walker.toggle(plc.doc.model.program_units.find((u) => u.id === unit.id)!, n);

  /** The selected place, as far as it still exists. Without one, new parts go to the end of the last rung. */
  const place = (now: Rung[]) => { const s = anchor.current, r = now.find((x) => x.id === s?.rung), has = (x: string | undefined) => r && (r.id === x || elementsOf(r).some((e) => e.id === x)); return s && r && has(s.from) ? { ...s, to: has(s.to) ? s.to : s.from } : null; };
  const leave = () => { const a = document.activeElement; if (a instanceof HTMLInputElement && box.current?.contains(a)) a.blur(); };
  const add = (make: (fresh: () => string) => Part | Output, way: "behind" | "branch" = "behind") => { leave(); change((now, fresh) => {
    const at = place(now), part = make(fresh), end = now.at(-1);
    if (!end) { const r = { ...newRung(fresh), ...(isOut(part) ? { outputs: [part as Output] } : { condition: { series: [part as Part] } }) }; return { rungs: [r], focus: part.id }; }
    const from = at?.from ?? end.outputs[0]!.id;
    return { rungs: isOut(part) ? addOutput(now, from, part as Output) : way === "branch" ? branch(now, from, at?.to ?? from, part as Part) : insert(now, at && at.to !== at.from ? at.to : from, part as Part), focus: part.id };
  }); };
  const addBlock = (choice: string) => { leave(); change((now, fresh, current) => {
    const own = choice.startsWith("v|") ? choice.slice(2) : null, type = choice.slice(2), variable: Variable | null = own ? null : { id: freshId(plc.doc.model, "variable"), name: freshName(current.variables.map((v) => v.name), type.replace(/_/g, "").slice(0, 20)), section: "internal", type };
    const name = own ?? variable!.name, p = own ? portsFor(own) : portsOf(type, plc.doc.model, symbols), part: Block = { id: fresh(), block: name, power_in: p.powerIn[0] ?? "IN", power_out: p.powerOut[0] ?? "Q", arguments: {} };
    const at = place(now), end = now.at(-1), variables = variable ? [...current.variables, variable] : current.variables;
    return end ? { rungs: insert(now, at ? at.to : end.outputs[0]!.id, part), focus: part.id, variables } : { rungs: [{ ...newRung(fresh), condition: { series: [part] } }], focus: part.id, variables };
  }); };
  const contact = (kind: "open" | "closed") => (fresh: () => string): Part => ({ id: fresh(), contact: kind, operand: EMPTY });
  const addRow = () => { leave(); change((now, fresh) => { const r = newRung(fresh); return { rungs: addRung(now, place(now)?.rung ?? null, r), focus: elementsOf(r)[0]!.id }; }); };
  const drop = () => { leave(); change((now) => {
    const at = place(now);
    if (!at) return null;
    if (at.from === at.rung) return null;
    const r = now.find((x) => x.id === at.rung)!, all = elementsOf(r).map((e) => e.id), a = all.indexOf(at.from), b = all.indexOf(at.to), gone = all.slice(Math.min(a, b), Math.max(a, b) + 1), next = gone.reduce(removeElement, now), left = elementsOf(next.find((x) => x.id === r.id)!).map((e) => e.id);
    return { rungs: next, focus: all.slice(0, Math.min(a, b)).reverse().find((x) => left.includes(x)) ?? r.id };
  }); };

  const key = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const stop = () => { e.preventDefault(); e.stopPropagation(); }, target = e.target as HTMLElement;
    if (e.altKey && !e.ctrlKey && !e.metaKey) {
      const made: Record<string, () => void> = { KeyC: () => add(contact("open")), KeyN: () => add(contact("closed")), KeyB: () => add(contact("open"), "branch"), KeyM: () => add((f) => ({ id: f(), compare: ">", left: EMPTY, right: EMPTY })), KeyO: () => add((f) => ({ id: f(), coil: "normal", operand: EMPTY })), KeyA: () => add((f) => ({ id: f(), calculate: EMPTY, value: EMPTY })), KeyR: addRow, Delete: drop, Backspace: drop };
      const found = made[e.code];
      if (found) { stop(); found(); }
      return;
    }
    if (!(target instanceof HTMLInputElement) && !target.matches("button")) return;
    const s = anchor.current, all = rungs.flatMap((r) => [r.id, ...elementsOf(r).map((x) => x.id)]), text = target instanceof HTMLInputElement ? target : null, holder = target.closest<HTMLElement>("[data-element]")?.dataset.element;
    if (!holder) return;
    const first = !text || (text.selectionStart === 0 && text.selectionEnd === 0), end = !text || (text.selectionStart === text.value.length && text.selectionEnd === text.value.length);
    if (e.key === "Enter" && text) { const inputs = [...box.current!.querySelectorAll<HTMLInputElement>("[data-element] input")], next = inputs[inputs.indexOf(text) + 1]; if (next) { stop(); next.focus(); } }
    else if ((e.key === "ArrowRight" && end) || (e.key === "ArrowLeft" && first)) {
      const by = e.key === "ArrowRight" ? 1 : -1, r = rungs.find((x) => x.id === s?.rung);
      if (e.shiftKey && s && r) { const own = elementsOf(r).filter((x) => !isOut(x)).map((x) => x.id), to = own[own.indexOf(s.to) + by]; if (to && own.includes(s.from)) { stop(); setSelected({ ...s, to }); } }
      else if (!e.shiftKey) { const to = all[all.indexOf(holder) + by]; if (to) { stop(); focusOn(to); } }
    }
    else if (e.key === "PageDown" || e.key === "PageUp") { const k = rungs.findIndex((r) => r.id === s?.rung), to = rungs[k + (e.key === "PageDown" ? 1 : -1)]; if (to) { stop(); focusOn(elementsOf(to)[0]!.id); } }
    else if (e.key === "F9") { const k = rungs.findIndex((r) => r.id === s?.rung); if (k >= 0) { stop(); toggle(k + 1); } }
  };

  // A long program draws only what is on the screen and near it, and the rung that is being edited. The others keep their place.
  const long = rungs.length > MOST_DRAWN && typeof IntersectionObserver !== "undefined", [near, setNear] = useState<ReadonlySet<string>>(new Set()), ids = rungs.map((r) => r.id).join("\n");
  useEffect(() => {
    if (!long) return;
    const root = box.current!.querySelector(".rungs"), eye = new IntersectionObserver((seen) => setNear((old) => { const next = new Set(old); for (const s of seen) { const r = (s.target as HTMLElement).dataset.id!; if (s.isIntersecting) next.add(r); else next.delete(r); } return next; }), { root, rootMargin: "600px 0px" });
    root!.querySelectorAll("[data-rung]").forEach((e) => eye.observe(e));
    return () => eye.disconnect();
  }, [long, ids]);

  // The session -----------------------------------------------------------------------------
  const live = debug && !walker.old ? debug : null, picked = live?.now.frames[live.frame], frame = picked?.unit_id === unit.id ? picked : live?.now.frames.find((f) => f.unit_id === unit.id), top = !!frame && frame === live?.now.frames.at(-1);
  const stand = frame?.span ?? (live?.now.status === "fault" && top ? live.now.place?.span : undefined), kind = !stand ? "" : live!.now.status === "fault" && top ? "fault" : top ? "next" : "call", bound = new Map(live?.now.breakpoints.filter((b) => b.unit_id === unit.id).map((b) => [b.line, b.at]));
  useEffect(() => { if (stand) box.current?.querySelector(`[data-rung="${stand[0]}"]`)?.scrollIntoView?.({ block: "nearest" }); }, [debug?.tick, stand?.[0]]);
  const breaks = walker.breaks(unit), lit = new Map<number, [number, number][]>();
  for (const p of frame?.power ?? []) lit.set(p[0], [...(lit.get(p[0]) ?? []), p]);
  const notes = new Map<string, { text: string; error: boolean; empty: boolean }>();
  for (const d of problems) { const e = d.element_ref?.element_id; if (e && (d.element_ref!.element_type === "elements" || d.element_ref!.element_type === "rungs") && !notes.has(e)) notes.set(e, { text: shortly(d), error: d.severity === "error", empty: d.code === "INCOMPLETE" }); }
  const range = (r: Rung): string[] => { if (selected?.rung !== r.id) return []; const all = elementsOf(r).map((e) => e.id), a = all.indexOf(selected.from), b = all.indexOf(selected.to); return a < 0 || b < 0 ? [selected.from] : all.slice(Math.min(a, b), Math.max(a, b) + 1); };
  const liveOf = (r: Rung, n: number): Live => { if (!frame?.power) return { lit: null, values: {} }; const values: Record<string, unknown> = {}; for (const e of elementsOf(r)) for (const text of "operand" in e ? [e.operand] : "left" in e ? [e.left] : "calculate" in e ? [e.calculate] : []) { const v = valueOf(text, frame.variables); if (v !== undefined) values[text] = v; } return { lit: lit.get(n) ?? [], values, ...(stand?.[0] === n ? { at: { element: stand[1], kind } } : {}) }; };

  const own = m.program_units.filter((u) => u.kind === "function_block" && u.id !== unit.id).map((u) => u.name), types = [...Object.keys(symbols.blocks), ...own].filter((t) => { const p = portsOf(t, m, symbols); return p.powerIn.length && p.powerOut.length; });
  const button = (text: string, keys: string, title: string, go: () => void) => <button type="button" title={`${title} (Alt+${keys})`} aria-keyshortcuts={`Alt+${keys}`} onMouseDown={(e) => e.preventDefault()} onClick={go}>{text}</button>;
  return <div className="ladder" ref={box} onKeyDown={key}>
    <div className="bar tools" role="toolbar" aria-label="Parts of a rung">{button("Contact", "C", "An open contact behind the selected place", () => add(contact("open")))}{button("Closed contact", "N", "A closed contact behind the selected place", () => add(contact("closed")))}{button("Comparison", "M", "A comparison behind the selected place", () => add((f) => ({ id: f(), compare: ">", left: EMPTY, right: EMPTY })))}
      {unit.kind !== "function" && <select aria-label="Add a function block" value="" onChange={(e) => addBlock(e.target.value)}><option value="">Block...</option>{names.blocks.length > 0 && <optgroup label="Declared">{names.blocks.map((v) => <option key={v.id} value={`v|${v.name}`}>{v.name}</option>)}</optgroup>}<optgroup label="New">{types.map((t) => <option key={t} value={`n|${t}`}>{t}</option>)}</optgroup></select>}
      {button("Branch", "B", "A branch around the selected parts. Shift and the arrows select several", () => add(contact("open"), "branch"))}{button("Coil", "O", "An output", () => add((f) => ({ id: f(), coil: "normal", operand: EMPTY })))}{button("Calculation", "A", "An output that calculates while the rung has power", () => add((f) => ({ id: f(), calculate: EMPTY, value: EMPTY })))}{button("Rung", "R", "A new rung below the selected one", addRow)}{button("Delete part", "Delete", "Takes the selected parts away", drop)}</div>
    {([["bool", names.bool], ["any", names.any], ["coil", names.coil], ["blocks", names.blocks.map((v) => v.name)]] as const).map(([k, list]) => <datalist key={k} id={lists[k]}>{list.map((n) => <option key={n} value={n} />)}</datalist>)}
    <div className="rungs" aria-label={`Rungs of ${unit.name}`} role="region" tabIndex={-1}>{rungs.map((r, k) => <div key={r.id} data-rung={k + 1} data-id={r.id}>{long && !near.has(r.id) && selected?.rung !== r.id ? <section className="rung away" aria-label={`Rung ${k + 1}`} style={{ height: heightOf(r) }}><div className="gutter">{k + 1}</div></section> : <RungView rung={r} number={k + 1} last={k + 1 === rungs.length} lists={lists} selected={JSON.stringify(range(r))} broken={breaks.includes(k + 1)} idle={bound.get(k + 1) === null}
      messages={JSON.stringify(Object.fromEntries([r.id, ...elementsOf(r).map((e) => e.id)].flatMap((x) => (notes.has(x) ? [[x, notes.get(x)]] : []))))} live={JSON.stringify(liveOf(r, k + 1))} put={put} act={act} pick={pick} toggle={toggle} comment={comment} portsOf={portsFor} />}</div>)}
      {!rungs.length && <p className="empty">No rung yet. <button type="button" className="primary" onClick={addRow}>New rung</button></p>}</div></div>;
}
