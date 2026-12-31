/** Programs, function blocks and functions: variables in a table, the statements as text, and the errors of both. */
import { useEffect, useRef } from "react";
import type { Diagnostic } from "../api";
import { bench } from "../store";
import { profileOf, newVariable, typeNames } from "./Dialogs";
import { Actions, Parsed, Pick, Text, having } from "./Fields";
import { SECTIONS, parseName, parseType, parseValue, places, putIn, removeVariable, typeText, valueText, without, type TypeRef, type Unit, type Variable } from "./model";
import { removeSafely } from "./RowDialog";
import { placeOf, plc, usePlc } from "./store";

const KIND = { program: "program", function_block: "function block", function: "function" };
export function Programs() {
  const { state, doc, unit } = usePlc(), m = doc.model;
  const errors = (u: Unit) => state.problems.filter((d) => d.severity === "error" && placeOf(doc, d)?.unit === u.id).length;
  return <div className="programs"><aside aria-label="Program units"><button onClick={() => plc.open({ kind: "unit" })}>New program</button><ul>{m.program_units.map((u) => <li key={u.id}><button className={u.id === unit?.id ? "current" : ""} aria-current={u.id === unit?.id} onClick={() => plc.set({ unitId: u.id })}>{u.name}<small>{KIND[u.kind]}</small>{errors(u) > 0 && <span className="count error">{errors(u)}</span>}</button></li>)}</ul></aside>
    {unit ? <Editor key={unit.id} unit={unit} /> : <div className="empty"><p>No program yet. A program has variables and statements in Structured Text.</p><button className="primary" onClick={() => plc.open({ kind: "unit" })}>New program</button></div>}</div>;
}
function Editor({ unit }: { unit: Unit }) {
  const { state, doc } = usePlc(), m = doc.model, types = typeNames(m, profileOf(state.profiles, m, unit.id));
  const put = (next: Unit, key?: string) => plc.editModel({ program_units: putIn(plc.doc.model.program_units, next) }, key), change = (v: Variable) => put({ ...unit, variables: putIn(unit.variables, v) });
  const mine = state.problems.filter((d) => placeOf(doc, d)?.unit === unit.id), users = places(m).flatMap((p) => p.resource.program_instances.filter((i) => i.unit_id === unit.id).map((i) => `${i.name} in ${p.controller.name}`));
  const wrong = (v: Variable, field: string) => mine.find((d) => d.element_ref?.element_id === v.id && d.element_ref.field === field)?.message;
  const run = () => { const p = places(m)[0]; if (p) { plc.set({ tab: "controllers" }); plc.open({ kind: "instance", parent: p.resource.id, unit: unit.id }); } else plc.set({ tab: "controllers" }); };
  return <div className="editor"><div className="bar"><h2>{unit.name}</h2><span className="note">{KIND[unit.kind]}{unit.kind === "function" ? `, gives ${typeText(unit.return_type)}` : ""}{unit.kind === "program" ? (users.length ? `, runs as ${users.join(", ")}` : ", runs nowhere yet") : ""}</span>
      {unit.kind === "program" && !users.length && <button className="primary" onClick={run}>Run it in a controller</button>}<button onClick={() => plc.open({ kind: "unit", id: unit.id })}>Name and JSON</button><button aria-label={`Delete ${unit.name}`} onClick={() => void removeSafely({ ...doc, model: { ...m, program_units: without(m.program_units, unit.id) } }, unit.name)}>Delete</button></div>
    <details open><summary>Variables ({unit.variables.length})</summary>{unit.variables.length > 0 && <div className="variables"><table aria-label="Variables"><thead><tr><th>Name</th><th>Section</th><th>Type</th><th>Start value</th><th>Unit</th><th>Description</th><th /></tr></thead><tbody>{unit.variables.map((v) => <tr key={v.id}>
      <td><Text hidden label={`Name of ${v.name}`} value={v.name} parse={parseName} error={wrong(v, "name")} onChange={(name) => change({ ...v, name: name! })} /></td><td><Pick hidden label={`Section of ${v.name}`} value={v.section} options={SECTIONS} error={wrong(v, "section")} onChange={(section) => change({ ...v, section: section as Variable["section"] })} /></td>
      <td><Parsed<TypeRef> hidden label={`Type of ${v.name}`} value={v.type} show={typeText} parse={parseType} list={types} error={wrong(v, "type")} onChange={(type) => change(having({ ...v, type: type! }, "initial", undefined))} /></td>
      <td><Parsed<unknown> key={typeText(v.type)} hidden optional label={`Start value of ${v.name}`} value={v.initial} show={valueText} parse={(t) => parseValue(t, v.type, m)} error={wrong(v, "initial")} onChange={(x) => change(x === false ? { ...v, initial: false } : having(v, "initial", x))} /></td>
      <td><Text hidden optional label={`Unit of ${v.name}`} value={v.unit} error={wrong(v, "unit")} onChange={(x) => change(having(v, "unit", x?.trim()))} /></td><td><Text hidden optional label={`Description of ${v.name}`} value={v.description} onChange={(x) => change(having(v, "description", x?.trim()))} /></td>
      <Actions><button aria-label={`More about ${v.name}`} onClick={() => plc.open({ kind: "variable", id: v.id, parent: unit.id })}>More</button><button aria-label={`Delete ${v.name}`} onClick={() => plc.edit(removeVariable(plc.doc, unit.id, v.id))}>Delete</button></Actions></tr>)}</tbody></table></div>}
      <p className="bar">{([["input", "Add input"], ["output", "Add output"], ["internal", "Add internal"]] as const).map(([section, text]) => <button key={section} onClick={() => put({ ...unit, variables: [...unit.variables, newVariable(m, unit, section)] })}>{text}</button>)}</p></details>
    <Code unit={unit} problems={mine} onChange={(text) => put({ ...unit, body: { ...unit.body, text } }, `body:${unit.id}`)} />
    <Problems rows={mine} /></div>;
}
const LINE = 18; // px, as in the style sheet
function Code({ unit, problems, onChange }: { unit: Unit; problems: Diagnostic[]; onChange: (text: string) => void }) {
  const { state: { mark } } = usePlc(), area = useRef<HTMLTextAreaElement>(null), gutter = useRef<HTMLDivElement>(null), text = unit.body.text, lines = text.split("\n");
  const bad = new Map<number, string>();
  for (const d of problems) { const [part, line] = (d.element_ref?.field ?? "").split(":"); if (part === "body" && line && !bad.has(Number(line))) bad.set(Number(line), d.message); }
  useEffect(() => {
    const box = area.current;
    if (!mark || mark.unit !== unit.id || !box) return;
    const before = lines.slice(0, mark.line - 1).reduce((n, l) => n + l.length + 1, 0), line = lines[mark.line - 1] ?? "", from = Math.min(Math.max(mark.column - 1, 0), line.length);
    box.focus();
    box.setSelectionRange(before + from, before + Math.max(line.length, from));
    box.scrollTop = Math.max(0, (mark.line - 5) * LINE);
  }, [mark?.tick]);
  return <div className="st"><div className="gutter" ref={gutter} aria-hidden="true">{lines.map((_, k) => <div key={k} className={bad.has(k + 1) ? "wrong" : ""} title={bad.get(k + 1)}>{bad.has(k + 1) ? "x " : ""}{k + 1}</div>)}</div>
    <textarea ref={area} aria-label={`Statements of ${unit.name}`} spellCheck={false} wrap="off" value={text} placeholder={"Statements only, for example\nLamp := Start AND NOT Stop;"} onChange={(e) => onChange(e.target.value)} onBlur={() => bench.pause()} onScroll={(e) => { if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop; }} /></div>;
}
/** Messages of the check. Each leads to its source. */
export function Problems({ rows }: { rows: Diagnostic[] }) {
  const { state, doc } = usePlc();
  const where = (d: Diagnostic) => { const [part, line] = (d.element_ref?.field ?? "").split(":"); return part === "body" && line ? `line ${line}: ` : ""; };
  return <section className="problems" aria-label="Problems"><h3>{state.checking ? "Checking" : rows.length ? `${rows.length} problem${rows.length === 1 ? "" : "s"}` : "No problems"}</h3>
    {rows.length > 0 && <ul>{rows.slice(0, 200).map((d, k) => <li key={k} className={d.severity}><b>{d.severity === "error" ? "Error" : "Check"}</b> {placeOf(doc, d) ? <button className="link" onClick={() => plc.goTo(d)}>{where(d)}{d.message}</button> : d.message}</li>)}</ul>}</section>;
}
