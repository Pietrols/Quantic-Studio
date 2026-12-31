/** Dialogs of the circuit screens. Each change of the document is one step of undo. */
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Diagnostic } from "../api";
import { Modal, Tabs } from "../dialogs/Modal";
import { describe } from "../store";
import { ID, NAME, limitFault, limitsText, parseValue, systemOf, valueText, words, type Element, type End, type Field, type Parameter, type Port, type Solver, type Value } from "./model";
import { circ, useCircuits } from "./store";

const close = () => circ.set({ dialog: null });
const unitText = (u: string) => (u === "1" ? "" : u.replaceAll("*", " "));
const textOf = (e: unknown) => (e && typeof e === "object" && "diagnostics" in e ? (e.diagnostics as Diagnostic[]).map(describe).join("; ") : (e as Error).message);

/** One labelled box. The message stands under it and is tied to it for a screen reader. */
function Box({ label, unit, fault, hint, first, children }: { label: string; unit?: string; fault?: string | null | undefined; hint?: ReactNode; first?: boolean; children: (props: { id: string; "aria-invalid": boolean; "aria-describedby": string | undefined}) => ReactNode }) {
  const id = useId(), note = fault || hint ? `${id}-note` : undefined;
  // The dialog gives the keyboard to the box with this attribute when it opens. React does not write the attribute by itself.
  useLayoutEffect(() => { if (first) document.getElementById(id)?.setAttribute("autofocus", ""); }, []);
  return <div className={`field${fault ? " invalid" : ""}`}><label htmlFor={id}>{label}</label>{children({ id, "aria-invalid": !!fault, "aria-describedby": note })}<span className="unit">{unit}</span>{note && <small id={note} className={fault ? "error" : ""}>{fault ? `Error: ${fault}` : hint}</small>}</div>;
}

export function CircuitDialogs() {
  const { state } = useCircuits(), d = state.dialog, c = circ.circuit;
  if (!d) return null;
  if (d.kind === "new") return <NameDialog title="New circuit" value="" action="Create" done={(name) => circ.create(name)} />;
  if (d.kind === "import") return <ImportDialog />;
  if (!c) return null;
  switch (d.kind) {
    case "rename": return <NameDialog title="Rename circuit" value={c.model.name} action="OK" done={(name) => circ.rename(name)} />;
    case "remove": return <Modal title="Delete circuit" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" onClick={() => circ.removeCircuit()}>Delete</button></>}><p>{c.model.name} and its drawing are deleted. Its stored runs stay on disk. Undo brings the circuit back.</p></Modal>;
    case "parameters": return <ParametersDialog />;
    case "solver": return <SolverDialog />;
    case "connect": return <ConnectDialog from={d.from} />;
    case "element": { const e = systemOf(c).elements.find((x) => x.id === d.id); return e ? <ElementDialog key={e.id} element={e} field={d.field} /> : null; }
  }
}
function NameDialog({ title, value, action, done }: { title: string; value: string; action: string; done: (name: string) => void }) {
  const [name, setName] = useState(value), go = () => { if (name.trim()) done(name.trim()); };
  return <Modal title={title} onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!name.trim()} onClick={go}>{action}</button></>}>
    <Box label="Name" first hint="What the circuit does, for example Servo position loop">{(p) => <input {...p} type="text" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }} />}</Box></Modal>;
}
function ImportDialog() {
  const [file, setFile] = useState<File | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); try { await circ.import(await file!.text()); } catch (e) { setError(textOf(e)); setBusy(false); } };
  return <Modal title="Add a circuit from a file" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!file || busy} onClick={() => void go()}>{busy ? "Reading" : "Add"}</button></>}>
    <Box label="File" hint="A simulation model as JSON, with or without its drawing. The file is read, never run.">{(p) => <input {...p} type="file" accept=".json" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(""); }} />}</Box>{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}

/** Lines without a mouse: choose the output and the input. */
function ConnectDialog({ from }: { from: End | null }) {
  const system = systemOf(circ.circuit!), driven = new Set((system.lines ?? []).flatMap((l) => l.to.map((e) => `${e.element}/${e.port}`)));
  const list = (kind: "input" | "output") => system.elements.flatMap((e) => circ.ports(e).filter((p) => p.kind === kind).map((p) => ({ element: e.id, port: p.id, key: `${e.id}/${p.id}` })));
  const outputs = list("output"), inputs = list("input").filter((p) => !driven.has(p.key));
  const [a, setA] = useState(from ? `${from.element}/${from.port}` : outputs[0]?.key ?? ""), [b, setB] = useState(inputs.find((p) => p.element !== from?.element)?.key ?? inputs[0]?.key ?? ""), [error, setError] = useState("");
  const go = () => { const x = outputs.find((p) => p.key === a), y = inputs.find((p) => p.key === b); if (!x || !y) return; const fault = circ.join({ ...x, kind: "output" }, { ...y, kind: "input" }); if (fault) setError(fault); else { const back = x.element; close(); circ.set({ selected: [back], wires: [] }); } };
  const choice = (rows: typeof outputs) => rows.map((p) => <option key={p.key} value={p.key}>{p.element}: {words(p.port).toLowerCase()}</option>);
  return <Modal title="Draw a line" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!a || !b} onClick={go}>Join</button></>}>
    {inputs.length ? <><Box label="From output">{(p) => <select {...p} value={a} onChange={(e) => setA(e.target.value)}>{choice(outputs)}</select>}</Box>
      <Box label="To input" first hint="Only inputs without a line are listed">{(p) => <select {...p} value={b} onChange={(e) => setB(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }}>{choice(inputs)}</select>}</Box></> : <p>Every input has a line.</p>}{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}

function FieldBox({ field, value, fault, first, onChange }: { field: Field; value: Value | undefined; fault: string | null | undefined; first?: boolean; onChange: (v: Value | undefined) => void }) {
  const [text, setText] = useState(valueText(value)), sent = useRef(value);
  useEffect(() => { if (value !== sent.current) { sent.current = value; setText(valueText(value)); } }, [value]);
  const put = (next: string) => { setText(next); const v = next === valueText(value) ? value : parseValue(field, next); sent.current = v; onChange(v); };
  const usual = field.default_text ?? valueText(field.default), hint = [field.help, limitsText(field)].filter(Boolean).join(". ");
  return <Box label={`${words(field.name)}${field.required ? " *" : ""}`} unit={unitText(field.unit)} fault={fault} hint={hint} first={first ?? false}>{(p) => field.kind === "choice" || field.kind === "logical"
    ? <select {...p} aria-required={field.required} value={text} onChange={(e) => put(e.target.value)}><option value="">{field.required ? "Choose" : `Usual: ${usual}`}</option>{(field.choices ?? ["true", "false"]).map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}</select>
    : <input {...p} aria-required={field.required} type="text" spellCheck={false} value={text} placeholder={usual} onChange={(e) => put(e.target.value)} />}</Box>;
}
function ElementDialog({ element, field }: { element: Element; field?: string | undefined }) {
  const kind = circ.kind(element.type), inner = element.type === "subsystem" ? circ.circuit!.model.systems.find((s) => s.id === element.system) : null;
  const fields: Field[] = inner ? (inner.parameters ?? []).map((p) => ({ name: p.name, unit: p.unit ?? "1", kind: "any", required: false, help: p.description ?? "", default: p.value })) : kind.fields;
  const [row, setRow] = useState(element), [page, setPage] = useState<"form" | "json">(kind.type || inner ? "form" : "json"), [json, setJson] = useState(""), [error, setError] = useState(""), [lost, setLost] = useState<End[] | null>(null), [busy, setBusy] = useState(false), body = useRef<HTMLDivElement>(null);
  const taken = systemOf(circ.circuit!).elements, older = circ.problems.filter((p) => p.element === element.id), names = new Set(fields.map((f) => f.name));
  const start = field && names.has(field) ? field : fields[0]?.name;
  const set = (next: Element) => { setRow(next); setLost(null); setError(""); };
  const nameFault = (id: string) => (!ID.test(id) ? "Letters, digits, spaces, dots and dashes, beginning with a letter or digit" : id !== element.id && taken.some((e) => e.id === id) ? "This name is taken" : null);
  // A message of the last check counts as long as its field was not touched.
  const faultOf = (f: Field) => limitFault(f, row.parameters?.[f.name]) ?? (JSON.stringify(row.parameters?.[f.name]) === JSON.stringify(element.parameters?.[f.name]) ? older.find((p) => p.field === f.name)?.message : null);
  const read = (): Element | null => {
    try {
      const v = JSON.parse(json) as Element;
      if (typeof v !== "object" || v === null || Array.isArray(v)) throw new Error("Enter one JSON object");
      if (v.type !== element.type) throw new Error(`The type must stay ${element.type}. Place another block for another type`);
      if (v.parameters !== undefined && (typeof v.parameters !== "object" || v.parameters === null || Array.isArray(v.parameters))) throw new Error("parameters must be an object of fields and values");
      const extra = Object.keys(v).find((k) => !["id", "type", "name", "system", "parameters"].includes(k)), unknown = Object.keys(v.parameters ?? {}).find((k) => !names.has(k));
      if (extra) throw new Error(`An element has no ${extra}`);
      if (unknown && kind.type) throw new Error(`${kind.title} has no field ${unknown}. It has: ${[...names].join(", ") || "none"}`);
      const fault = nameFault(String(v.id));
      if (fault) throw new Error(`id: ${fault}`);
      setError("");
      return v;
    } catch (e) { setError((e as Error).message); return null; }
  };
  const turn = (next: "form" | "json") => { if (next === page) return; if (next === "json") { setJson(JSON.stringify(row, null, 2)); setError(""); } else { const v = read(); if (!v) return; set(v); } setPage(next); };
  const accept = async (sure: boolean) => {
    const v = page === "json" ? read() : row;
    if (!v || busy) return;
    if (nameFault(v.id)) { body.current?.querySelector("input")?.focus(); return; }
    setBusy(true);
    try {
      let ports: Port[];
      // Wrong fields may be stored: the block then shows what is wrong. Its ports stay as they were.
      try { ports = await circ.learn(v); } catch (e) { if (!(e && typeof e === "object" && "status" in e && e.status === 422)) throw e; ports = circ.ports(element); }
      const cut = circ.replace(element.id, v, ports, sure);
      if (cut.length) setLost(cut);
    } catch (e) { setError(textOf(e)); } finally { setBusy(false); }
  };
  return <Modal title={`${kind.title} ${element.id}`} onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={busy} onClick={() => void accept(!!lost)}>{lost ? "Delete these lines" : "OK"}</button></>}>
    <Tabs label="Pages of the dialog" value={page} onChange={turn} tabs={[["form", "Form"], ["json", "JSON"]]} />
    <div role="tabpanel" className="page" ref={body} onKeyDown={(e) => { if (e.key === "Enter" && e.target instanceof HTMLInputElement) { e.preventDefault(); void accept(!!lost); } }}>
      {page === "form" ? <>
        {(kind.equation || kind.fidelity) && <p className="equation">{kind.equation && <code>{kind.equation}</code>}{kind.fidelity && <small>{kind.fidelity}</small>}</p>}
        <Box label="Name" fault={nameFault(row.id)} first={!start} hint="Shown under the block. Results are listed by it">{(p) => <input {...p} type="text" spellCheck={false} value={row.id} onChange={(e) => set({ ...row, id: e.target.value })} />}</Box>
        {fields.map((f) => <FieldBox key={f.name} field={f} value={row.parameters?.[f.name]} fault={faultOf(f)} first={f.name === start} onChange={(v) => { const { [f.name]: _, ...rest } = row.parameters ?? {}; set({ ...row, parameters: v === undefined ? rest : Object.fromEntries([...fields.map((x) => x.name), ...Object.keys(rest)].flatMap((n) => (n === f.name ? [[n, v]] : n in rest ? [[n, rest[n]!]] : []))) }); }} />)}
        {fields.length > 0 && <p className="note">A number, a number with its unit such as 5 ms, or an expression with parameters of the circuit such as 2*K. An empty box takes the usual value.</p>}
        {older.filter((p) => !names.has(p.field)).map((p) => <p key={p.message} className="error">{p.message}</p>)}
      </> : <><label htmlFor="element-json">The same element as stored</label><textarea id="element-json" className="code" rows={16} spellCheck={false} value={json} aria-invalid={!!error} onChange={(e) => { setJson(e.target.value); setLost(null); setError(""); }} /></>}
      {error && <p className="error" role="alert">Error: {error}</p>}
      {lost && <div className="error" role="alert"><p>The block has fewer ports with these values. These lines would be deleted:</p><ul>{lost.map((e) => <li key={`${e.element}/${e.port}`}>line to {words(e.port).toLowerCase()} of {e.element}</li>)}</ul></div>}
    </div></Modal>;
}

type Row = { key: number; name: string; value: string; unit: string; description: string; old: Parameter | null };
function ParametersDialog() {
  const [rows, setRows] = useState<Row[]>(() => (circ.circuit!.model.parameters ?? []).map((p, key) => ({ key, name: p.name, value: valueText(p.value), unit: p.unit ?? "", description: p.description ?? "", old: p }))), next = useRef(rows.length), [tried, setTried] = useState(false), table = useRef<HTMLTableElement>(null);
  const faults = (r: Row, k: number) => ({ name: !NAME.test(r.name) ? "A letter, then letters, digits or _" : rows.findIndex((x) => x.name === r.name) !== k ? "Used twice" : null, value: r.value.trim() ? null : "A value is needed" });
  const put = (k: number, change: Partial<Row>) => setRows(rows.map((r, n) => (n === k ? { ...r, ...change } : r)));
  const add = () => { setRows([...rows, { key: next.current, name: "", value: "", unit: "", description: "", old: null }]); next.current += 1; setTimeout(() => table.current?.querySelector<HTMLElement>("tbody tr:last-child input")?.focus()); };
  const go = () => {
    setTried(true);
    if (rows.some((r, k) => Object.values(faults(r, k)).some(Boolean))) return;
    circ.editModel({ parameters: rows.map((r) => { const same = r.old && valueText(r.old.value) === r.value; return { name: r.name, value: same ? r.old!.value : parseValue({ kind: "any" }, r.value)!, ...(r.unit.trim() ? { unit: r.unit.trim() } : {}), ...(r.description.trim() ? { description: r.description.trim() } : {}) }; }) });
  };
  const cell = (r: Row, k: number, key: "name" | "value" | "unit" | "description", label: string) => { const fault = tried && (key === "name" || key === "value") ? faults(r, k)[key] : null; return <td><input type="text" spellCheck={false} aria-label={`${label} of parameter ${r.name || k + 1}`} aria-invalid={!!fault} value={r[key]} onChange={(e) => put(k, { [key]: e.target.value })} />{fault && <small className="error">Error: {fault}</small>}</td>; };
  return <Modal wide title="Parameters of the circuit" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" onClick={go}>OK</button></>}>
    <p>A parameter has one place for its value. Blocks use it by name, alone or in an expression such as 2*K.</p>
    <table ref={table}><thead><tr><th>Name</th><th>Value</th><th>Unit</th><th>Meaning</th><th><span className="hidden">Delete</span></th></tr></thead><tbody>{rows.map((r, k) => <tr key={r.key}>{cell(r, k, "name", "Name")}{cell(r, k, "value", "Value")}{cell(r, k, "unit", "Unit")}{cell(r, k, "description", "Meaning")}<td><button aria-label={`Delete parameter ${r.name || k + 1}`} onClick={() => setRows(rows.filter((_, n) => n !== k))}>Delete</button></td></tr>)}</tbody></table>
    <button onClick={add}>Add a parameter</button><p className="note">Units as in kg*m**2, N*m*s or ohm. A later parameter can use an earlier one.</p></Modal>;
}

const METHODS: [Solver["method"], string][] = [["rk45", "Variable step, Dormand and Prince 5(4)"], ["rosenbrock23", "Variable step for stiff models, Rosenbrock 2(3)"], ["rk4", "Fixed step, Runge and Kutta 4"], ["heun", "Fixed step, Heun 2"], ["euler", "Fixed step, Euler 1"]];
const PARTS: [string, string][] = [["trapezoidal", "Circuits, trapezoidal"], ["gear2", "Circuits, Gear 2"]];
const SETTINGS: { key: Exclude<keyof Solver, "method">; label: string; unit: string; hint: string; only?: "fixed" | "variable" }[] = [
  { key: "start_s", label: "Start", unit: "s", hint: "Usual: 0" }, { key: "stop_s", label: "Stop *", unit: "s", hint: "Later than the start" },
  { key: "step_s", label: "Step *", unit: "s", hint: "A small part of the shortest time constant. Halve it and compare", only: "fixed" },
  { key: "relative_tolerance", label: "Relative tolerance", unit: "", hint: "Usual: 1e-6", only: "variable" }, { key: "absolute_tolerance", label: "Absolute tolerance", unit: "", hint: "Usual: 1e-9, in the unit of each state", only: "variable" },
  { key: "max_step_s", label: "Longest step", unit: "s", hint: "Usual: a fiftieth of the run", only: "variable" }, { key: "min_step_s", label: "Shortest step", unit: "s", hint: "The run stops with a message when it needs a shorter one", only: "variable" },
  { key: "refine", label: "Points in each step", unit: "", hint: "More points for a smooth curve, without more steps. Usual: 1", only: "variable" }, { key: "max_steps", label: "Most steps", unit: "", hint: "The run is refused when it would need more" },
];
function SolverDialog() {
  const solver = circ.circuit!.model.solver, [method, setMethod] = useState(solver.method), [text, setText] = useState<Record<string, string>>(() => Object.fromEntries(SETTINGS.map((s) => [s.key, solver[s.key] === undefined ? "" : String(solver[s.key])])));
  const fixed = ["rk4", "heun", "euler"].includes(method), part = method === "trapezoidal" || method === "gear2", rows = SETTINGS.filter((s) => part || !s.only || s.only === (fixed ? "fixed" : "variable"));
  const number = (key: string) => (text[key]!.trim() ? Number(text[key]) : undefined);
  const fault = (key: string): string | null => {
    const v = number(key);
    if (v === undefined) return key === "stop_s" || (key === "step_s" && fixed) ? "A value is needed" : null;
    if (!Number.isFinite(v)) return "A number";
    if (key === "stop_s") return v > (number("start_s") ?? 0) ? null : "Later than the start";
    if (key === "start_s") return null;
    if ((key === "refine" || key === "max_steps") && !Number.isInteger(v)) return "A whole number";
    return v > 0 ? null : "Greater than 0";
  };
  const older = circ.problems.find((p) => p.element_ref?.element_type === "solver")?.message;
  const go = () => { if (rows.some((s) => fault(s.key))) return; circ.editModel({ solver: { method, ...Object.fromEntries(rows.flatMap((s) => { const v = number(s.key); return v === undefined ? [] : [[s.key, v]]; })) } as Solver }); };
  return <Modal title="Settings of the run" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" onClick={go}>OK</button></>}>
    <Box label="Method">{(p) => <select {...p} value={method} onChange={(e) => setMethod(e.target.value as Solver["method"])}>{(part ? [...METHODS, ...PARTS] : METHODS).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>}</Box>
    {rows.map((s) => <Box key={s.key} label={s.label} unit={s.unit} fault={fault(s.key)} hint={s.hint} first={s.key === "stop_s"}>{(p) => <input {...p} type="text" inputMode="decimal" value={text[s.key]} onChange={(e) => setText({ ...text, [s.key]: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }} />}</Box>)}
    {older && <p className="error">{older}</p>}</Modal>;
}
