/** Dialogs of the circuit screens. Each change of the document is one step of undo. */
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api, type BillRow, type Diagnostic } from "../api";
import { Modal, Tabs } from "../dialogs/Modal";
import { describe } from "../store";
import { boxSides } from "./parts";
import { ID, NAME, SYMBOLS, endKey, engineering, groups, labelled, nodeAt, numbered, sheetOf, limitFault, limitsText, parseValue, systemOf, valueText, words, type Element, type End, type Field, type Parameter, type Port, type PortKind, type Solver, type Value } from "./model";
import { circ, useCircuits } from "./store";

const close = () => circ.set({ dialog: null });
const unitText = (u: string) => (u === "1" ? "" : SYMBOLS[u] ?? u.replaceAll("**", "^").replaceAll("*", " "));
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
    case "net": return <NetDialog ends={d.ends} />;
    case "bus": return <BusDialog />;
    case "bill": return <BillDialog />;
    case "sheet": return <NameDialog title="New sheet" value="" action="Create" hint="A part of the circuit on a sheet of its own, for example input-filter" check={(id) => (!ID.test(id) ? "Letters, digits, spaces, dots and dashes" : circ.sheet.elements.some((e) => e.id === id) ? "This name is taken" : null)} done={(name) => circ.addSheet(name)} />;
    case "element": { const e = circ.sheet.elements.find((x) => x.id === d.id); return e ? <ElementDialog key={e.id} element={e} field={d.field} /> : null; }
  }
}
function NameDialog({ title, value, action, done, hint = "What the circuit does, for example Servo position loop", check = () => null }: { title: string; value: string; action: string; done: (name: string) => void; hint?: string; check?: (name: string) => string | null }) {
  const [name, setName] = useState(value), fault = name.trim() ? check(name.trim()) : null, go = () => { if (name.trim() && !fault) done(name.trim()); };
  return <Modal title={title} onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!name.trim() || !!fault} onClick={go}>{action}</button></>}>
    <Box label="Name" first fault={fault} hint={hint}>{(p) => <input {...p} type="text" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }} />}</Box></Modal>;
}
function ImportDialog() {
  const [file, setFile] = useState<File | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); try { await circ.import(await file!.text()); } catch (e) { setError(textOf(e)); setBusy(false); } };
  return <Modal title="Add a circuit from a file" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!file || busy} onClick={() => void go()}>{busy ? "Reading" : "Add"}</button></>}>
    <Box label="File" hint="A simulation model as JSON, with or without its drawing. The file is read, never run.">{(p) => <input {...p} type="file" accept=".json" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(""); }} />}</Box>{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}

/** Lines without a mouse: choose the output and the input. */
function ConnectDialog({ from }: { from: End | null }) {
  type Row = End & { key: string; kind: PortKind; net: string | undefined };
  const system = circ.sheet, driven = new Set((system.lines ?? []).flatMap((l) => l.to.map(endKey)));
  const all: Row[] = system.elements.flatMap((e) => circ.ports(e).map((p) => ({ element: e.id, port: p.id, key: `${e.id}/${p.id}`, kind: p.kind, net: nodeAt(system, { element: e.id, port: p.id })?.id })));
  const outputs = all.filter((p) => p.kind !== "input"), [a, setA] = useState(from ? endKey(from) : outputs[0]?.key ?? ""), start = outputs.find((p) => p.key === a);
  // From an output to a free input; from a terminal to any terminal of its kind on another net, those of other parts and without a net first.
  const inputs = !start ? [] : start.kind === "output" ? all.filter((p) => p.kind === "input" && !driven.has(p.key)) : all.filter((p) => p.kind === start.kind && p.key !== start.key && (!start.net || p.net !== start.net)).sort((x, y) => Number(x.element === start.element) - Number(y.element === start.element) || Number(!!x.net) - Number(!!y.net));
  const [chosen, setB] = useState(""), b = inputs.some((p) => p.key === chosen) ? chosen : inputs.find((p) => p.element !== start?.element)?.key ?? inputs[0]?.key ?? "", [error, setError] = useState("");
  const go = () => { const x = outputs.find((p) => p.key === a), y = inputs.find((p) => p.key === b); if (!x || !y) return; const fault = circ.join(x, y); if (fault) setError(fault); else { const back = x.element; close(); circ.set({ selected: [back], wires: [] }); } };
  const choice = (rows: typeof outputs) => rows.map((p) => <option key={p.key} value={p.key}>{p.element}: {words(p.port).toLowerCase()}{p.net ? ` (net ${p.net})` : ""}</option>);
  return <Modal title="Draw a line" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!a || !b} onClick={go}>Join</button></>}>
    {outputs.length ? <><Box label="From">{(p) => <select {...p} value={a} onChange={(e) => setA(e.target.value)}>{choice(outputs)}</select>}</Box>
      <Box label={start && start.kind !== "output" ? "To terminal" : "To input"} first hint={start && start.kind !== "output" ? "Terminals of the same kind on other nets" : "Only inputs without a line are listed"}>{(p) => <select {...p} value={b} onChange={(e) => setB(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }}>{choice(inputs)}</select>}</Box></> : <p>No block has an output or a terminal yet.</p>}
    {outputs.length > 0 && !inputs.length && <p>Nothing is left to join with this one.</p>}{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}

/** The net at a terminal: its name, and whether it is drawn as wires or as labels. */
function NetDialog({ ends }: { ends: End[] }) {
  const system = circ.sheet, sheet = sheetOf(circ.circuit!, circ.system), kindOf = (e: End) => circ.ports(system.elements.find((x) => x.id === e.element)!).find((p) => p.id === e.port)!.kind;
  const [at, setAt] = useState(endKey(ends.find((e) => !nodeAt(system, e)) ?? ends[0]!)), end = ends.find((e) => endKey(e) === at)!, net = nodeAt(system, end), [typed, setTyped] = useState<string | null>(null), name = typed ?? (net && !numbered(net.id) ? net.id : "");
  const [look, setLook] = useState<boolean | null>(null), labels = look ?? (net ? labelled(sheet, net.id) : true), [error, setError] = useState(""), others = (system.nodes ?? []).filter((n) => !numbered(n.id) && n.kind === kindOf(end) && n.id !== net?.id).map((n) => n.id);
  const go = () => { const fault = circ.net({ ...end, kind: kindOf(end) }, name, labels); if (fault) setError(fault); };
  return <Modal title={net ? `Net ${net.id}` : "Name a net"} onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" onClick={go}>OK</button></>}>
    {ends.length > 1 && <Box label="Terminal">{(p) => <select {...p} value={at} onChange={(e) => { setAt(e.target.value); setTyped(null); setLook(null); setError(""); }}>{ends.map((e) => <option key={endKey(e)} value={endKey(e)}>{e.element}: {words(e.port).toLowerCase()}{nodeAt(system, e) ? ` (net ${nodeAt(system, e)!.id})` : ""}</option>)}</select>}</Box>}
    <Box label="Name" first hint="The same name at two places joins them. Without a name the net gets a number">{(p) => <><input {...p} type="text" spellCheck={false} list="net-names" value={name} onChange={(e) => { setTyped(e.target.value); setError(""); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); go(); } }} /><datalist id="net-names">{others.map((n) => <option key={n} value={n} />)}</datalist></>}</Box>
    <label className="check"><input type="checkbox" checked={labels} onChange={(e) => setLook(e.target.checked)} /> Show as labels at the terminals, without wires</label>
    {net && <p className="note">Joined here: {net.terminals.map((t) => `${t.element} ${words(t.port).toLowerCase()}`).join(", ")}</p>}{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}
/** Many equal nets between two parts in one step. */
function BusDialog() {
  const system = circ.sheet, rows = system.elements.flatMap((e) => groups(circ.ports(e)).map((g) => ({ key: `${e.id}/${g.stem}`, element: e.id, ...g, kind: g.pins[0]!.port.kind, right: boxSides(circ.ports(e))[1].includes(g.pins[0]!.port) })));
  const [a, setA] = useState(rows[0]?.key ?? ""), first = rows.find((r) => r.key === a), others = rows.filter((r) => r.key !== a && r.kind === first?.kind), [wish, setB] = useState(""), second = others.find((r) => r.key === wish) ?? others.find((r) => r.element !== first?.element), [name, setName] = useState("D"), [error, setError] = useState(""), n = Math.min(first?.pins.length ?? 0, second?.pins.length ?? 0);
  const text = (r: (typeof rows)[number]) => `${r.element}: ${r.pins[0]!.port.id} to ${r.pins[r.pins.length - 1]!.port.id}`, ends = (r: (typeof rows)[number]) => r.pins.map((p) => ({ element: r.element, port: p.port.id }));
  const go = () => { if (!first || !second || !name.trim()) return; const fault = circ.bus(ends(first), ends(second), first.kind, name.trim()); if (fault) setError(fault); };
  return <Modal title="Join as a bus" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!first || !second || !name.trim()} onClick={go}>Join {n || ""} nets</button></>}>
    {rows.length < 2 ? <p>A bus joins pins with the same letters and a number, such as d0 to d7. This sheet has no two parts with such pins.</p> : <>
      <Box label="Pins of" first>{(p) => <select {...p} value={a} onChange={(e) => setA(e.target.value)}>{rows.map((r) => <option key={r.key} value={r.key}>{text(r)}</option>)}</select>}</Box>
      <Box label="With pins of">{(p) => <select {...p} value={second?.key ?? ""} onChange={(e) => setB(e.target.value)}>{others.map((r) => <option key={r.key} value={r.key}>{text(r)}</option>)}</select>}</Box>
      <Box label="Name" hint={`The nets are ${name}0 to ${name}${Math.max(0, n - 1)}, shown as labels`}>{(p) => <input {...p} type="text" value={name} onChange={(e) => { setName(e.target.value); setError(""); }} />}</Box></>}{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}
function BillDialog() {
  const model = circ.circuit!.model, [rows, setRows] = useState<BillRow[] | null>(null), [error, setError] = useState("");
  useEffect(() => { let open = true; api.circuits.bill(model).then((r) => { if (open) setRows(r.parts); }, (e: unknown) => { if (open) setError(textOf(e)); }); return () => { open = false; }; }, []);
  const save = async () => { try { const url = URL.createObjectURL(await api.circuits.billFile(model)), a = document.createElement("a"); a.href = url; a.download = `${model.model_id}-parts.csv`; a.click(); URL.revokeObjectURL(url); } catch (e) { setError(textOf(e)); } };
  return <Modal wide title={`Parts of ${model.name}`} onClose={close} actions={<><button disabled={!rows?.length} onClick={() => void save()}>Save as CSV</button><button className="primary" onClick={close}>Close</button></>}>
    {error ? <p className="error" role="alert">Error: {error}</p> : !rows ? <p>Counting the parts</p> : rows.length ? <table><thead><tr><th>Quantity</th><th>Names</th><th>Part</th><th>Value</th><th>Type</th><th>Further values</th></tr></thead><tbody>{rows.map((r) => <tr key={r.names[0]}><td>{r.quantity}</td><td>{r.names.join(", ")}</td><td>{r.title}</td><td>{r.value}{r.tolerance ? `, ${100 * r.tolerance} %` : ""}</td><td>{r.name}</td><td>{r.fields}</td></tr>)}</tbody></table> : <p>This circuit has signal blocks only. Nothing has to be bought.</p>}
    <p className="note">Ground, meters and parts that exist only in the calculation are left out.</p></Modal>;
}

function FieldBox({ field, value, fault, first, typical, onChange }: { field: Field; value: Value | undefined; fault: string | null | undefined; first?: boolean; typical?: number | undefined; onChange: (v: Value | undefined) => void }) {
  const [text, setText] = useState(valueText(value)), sent = useRef(value);
  useEffect(() => { if (value !== sent.current) { sent.current = value; setText(valueText(value)); } }, [value]);
  const put = (next: string) => { setText(next); const v = next === valueText(value) ? value : parseValue(field, next); sent.current = v; onChange(v); };
  const usual = field.default_text ?? valueText(field.default), hint = [field.help, typical === undefined ? "" : `A real instrument: ${engineering(typical, field.unit)}`, limitsText(field)].filter(Boolean).join(". ");
  return <Box label={`${words(field.name)}${field.required ? " *" : ""}`} unit={unitText(field.unit)} fault={fault} hint={hint} first={first ?? false}>{(p) => field.kind === "choice" || field.kind === "logical"
    ? <select {...p} aria-required={field.required} value={text} onChange={(e) => put(e.target.value)}><option value="">{field.required ? "Choose" : `Usual: ${usual}`}</option>{(field.choices ?? ["true", "false"]).map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}</select>
    : <input {...p} aria-required={field.required} type="text" spellCheck={false} value={text} placeholder={usual} onChange={(e) => put(e.target.value)} />}</Box>;
}
function ElementDialog({ element, field }: { element: Element; field?: string | undefined }) {
  const kind = circ.kind(element.type), inner = element.type === "subsystem" ? circ.circuit!.model.systems.find((s) => s.id === element.system) : null;
  const fields: Field[] = inner ? (inner.parameters ?? []).map((p) => ({ name: p.name, unit: p.unit ?? "1", kind: "any", required: false, help: p.description ?? "", default: p.value })) : kind.fields;
  const [row, setRow] = useState(element), [page, setPage] = useState<"form" | "json">(kind.type || inner ? "form" : "json"), [json, setJson] = useState(""), [error, setError] = useState(""), [lost, setLost] = useState<End[] | null>(null), [busy, setBusy] = useState(false), body = useRef<HTMLDivElement>(null);
  const taken = circ.sheet.elements, older = circ.problems.filter((p) => p.element === element.id), names = new Set(fields.map((f) => f.name));
  const start = field && names.has(field) ? field : fields[0]?.name;
  const set = (next: Element) => { setRow(next); setLost(null); setError(""); };
  const nameFault = (id: string) => (!ID.test(id) ? "Letters, digits, spaces, dots and dashes, beginning with a letter or digit" : id !== element.id && taken.some((e) => e.id === id) ? "This name is taken" : null);
  // A message of the last check counts as long as its field was not touched.
  const faultOf = (f: Field) => limitFault(f, row.parameters?.[f.name]) ?? (JSON.stringify(row.parameters?.[f.name]) === JSON.stringify(element.parameters?.[f.name]) ? older.find((p) => p.field === f.name)?.message : null);
  // Many fields: those that are used come first, the others wait in a fold.
  const [near] = useState(() => (fields.length <= 9 ? fields : fields.filter((f, k) => k < 6 || f.required || element.parameters?.[f.name] !== undefined || f.name === field))), far = fields.filter((f) => !near.includes(f));
  const box = (f: Field) => <FieldBox key={f.name} field={f} value={row.parameters?.[f.name]} fault={faultOf(f)} first={f.name === start} typical={kind.typical?.[f.name]} onChange={(v) => { const { [f.name]: _, ...rest } = row.parameters ?? {}; set({ ...row, parameters: v === undefined ? rest : Object.fromEntries([...fields.map((x) => x.name), ...Object.keys(rest)].flatMap((n) => (n === f.name ? [[n, v]] : n in rest ? [[n, rest[n]!]] : []))) }); }} />;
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
        {near.map(box)}
        {far.length > 0 && <details open={far.some((f) => faultOf(f))}><summary>{far.length} more fields, all with their usual values</summary>{far.map(box)}</details>}
        {fields.length > 0 && <p className="note">A number, a number with its unit such as 5 ms, a value as printed on a part such as 4k7 or 100n, or an expression with parameters of the circuit such as 2*K. An empty box takes the usual value.</p>}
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
