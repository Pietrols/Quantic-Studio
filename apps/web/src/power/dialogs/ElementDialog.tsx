import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Diagnostic } from "../api";
import { classOf, controllerOf, CONTROLLERS, fieldsOf, labelOf, neutralsOf, overrideKeys, pageOf, putRow, rowsOf, unitOf, whereUsed, type Field, type Row } from "../model";
import { bench, useBench } from "../store";
import { FieldInput } from "./FieldInput";
import { Modal, Tabs } from "./Modal";
import { NeutralGroup } from "./NeutralGroup";

type Page = "basic" | "loadflow" | "shortcircuit" | "description" | "json";
const PAGES: [Page, string][] = [["basic", "Basic Data"], ["loadflow", "Load Flow"], ["shortcircuit", "Short Circuit"], ["description", "Description"], ["json", "JSON"]];

export function ElementDialog({ kind, initial, isNew, at }: { kind: string; initial: Row; isNew: boolean; at?: { x: number; y: number } | undefined }) {
  const { state } = useBench(), network = state.doc!.network, info = classOf(kind);
  const [page, setPage] = useState<Page>("basic"), [row, setRow] = useState<Row>(initial), [json, setJson] = useState(""), [jsonError, setJsonError] = useState("");
  const [typing, setTyping] = useState<Record<string, string>>({}), [problems, setProblems] = useState<Diagnostic[] | null>(null), [touched, setTouched] = useState(!isNew);
  const [follows, setFollows] = useState(isNew && initial.name === initial.id); // a new element is called by its ID until you give it a name
  const fields = useMemo(() => fieldsOf(info.def), [info.def]), own = overrideKeys(info.def), neutrals = neutralsOf(info.def);
  const usesType = row.model === "type", typeKey = info.type ? `types.${row.type_kind ?? info.type}` : "";
  const type = row.type_id ? rowsOf(network, typeKey).find((t) => t.id === row.type_id) : undefined;

  // The same checks as saving, on a copy of the network that contains this draft.
  useEffect(() => {
    let live = true;
    const timer = setTimeout(async () => {
      try {
        const { diagnostics } = await api.validate(state.project!, "network", putRow(network, kind, row));
        if (live) setProblems(diagnostics.filter((d) => d.element_ref?.element_id === row.id));
      } catch (error) {
        if (live) setProblems([{ code: "API", severity: "error", message: error instanceof ApiError ? error.message : String(error), element_ref: null }]);
      }
    }, 200);
    setProblems(null);
    return () => { live = false; clearTimeout(timer); };
  }, [row, network, kind, state.project]);

  const put = (key: string, value: unknown) => {
    setTouched(true);
    if (key === "name") setFollows(false);
    if (value instanceof Error) { setTyping((t) => ({ ...t, [key]: value.message })); return; }
    setTyping(({ [key]: _, ...rest }) => rest);
    setRow((r) => {
      const next = { ...r };
      if (value === undefined) delete next[key];
      if (key === "id" && follows) next.name = String(value ?? "");
      if (value !== undefined) next[key] = fields.find((f) => f.key === key)?.kind === "terminal" && key !== "controlled_terminal" ? { terminal: value } : value;
      if (key === "model" && info.def !== "load") {
        if (value === "type") for (const k of own) delete next[k];
        else { delete next.type_id; delete next.type_kind; delete next.overrides; }
      }
      if (key === "model" && info.def === "load") {
        if (value !== "zip") { delete next.p_zip; delete next.q_zip; }
        if (value !== "exponential") { delete next.p_exponent; delete next.q_exponent; }
      }
      return next;
    });
  };
  const putOverride = (key: string, value: unknown) => {
    if (value instanceof Error) { put(key, value); return; }
    setTyping(({ [key]: _, ...rest }) => rest);
    setTouched(true);
    setRow((r) => {
      const overrides = { ...r.overrides };
      if (value === undefined) delete overrides[key];
      else overrides[key] = value;
      const { overrides: _old, ...rest } = r;
      return (Object.keys(overrides).length ? { ...rest, overrides } : rest) as Row;
    });
  };
  const controller = controllerOf(info.def);
  const putControl = (key: string, value: unknown) => {
    if (value instanceof Error) { put(`${controller}.${key}`, value); return; }
    setTyping(({ [`${controller}.${key}`]: _, ...rest }) => rest);
    setRow((r) => {
      const control = { ...r[controller!] };
      if (value === undefined) delete control[key];
      else control[key] = value;
      return { ...r, [controller!]: control };
    });
  };
  const errorOf = (key: string) => {
    if (typing[key]) return typing[key];
    if (!touched) return undefined;
    const names = [key, `${kind}.${key}`, `${key}.terminal`, `overrides.${key}`];
    return problems?.find((d) => names.includes(d.element_ref?.field ?? ""))?.message;
  };
  const turn = (next: Page) => {
    if (page === "json" && next !== "json" && !fromJson()) return;
    if (next === "json") { setJson(JSON.stringify(row, null, 2)); setJsonError(""); }
    setPage(next);
  };
  const fromJson = (): Row | null => {
    try {
      const value = JSON.parse(json) as Row;
      if (typeof value !== "object" || value === null || Array.isArray(value)) throw new Error("Enter one JSON object");
      if (!isNew && value.id !== initial.id) throw new Error(`The id must stay ${initial.id}; other elements and results refer to it`);
      setRow(value);
      if (value.name !== value.id) setFollows(false);
      setJsonError("");
      return value;
    } catch (error) { setJsonError((error as Error).message); return null; }
  };
  const open = useRef(true);
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  const accept = async () => {
    setTouched(true);
    const value = page === "json" ? fromJson() : row;
    if (!value || Object.keys(typing).length) return;
    if (isNew && rowsOf(network, kind).some((r) => r.id === value.id)) { setProblems([{ code: "DUPLICATE_ID", severity: "error", message: "ID is already in use", element_ref: { element_type: kind, element_id: value.id, field: "id" } }]); return; }
    try {
      const { diagnostics } = await api.validate(state.project!, "network", putRow(network, kind, value));
      if (!open.current) return; // cancelled, or already accepted by a second click
      const mine = diagnostics.filter((d) => d.element_ref?.element_id === value.id);
      if (mine.length) {
        setProblems(mine);
        // Show the page that holds the first problem, so OK never seems to do nothing.
        const field = (mine[0]!.element_ref?.field ?? "").replace(`${kind}.`, "").split(".")[0]!;
        if (page !== "json" && (fields.some((f) => f.key === field) || neutrals.includes(field))) setPage(pageOf(field));
        return;
      }
    } catch (error) { setProblems([{ code: "API", severity: "error", message: (error as Error).message, element_ref: null }]); return; }
    bench.apply(kind, value, isNew, at);
  };
  const visible = (f: Field) => {
    if (own.includes(f.key) && usesType) return false;
    if (["p_zip", "q_zip"].includes(f.key)) return row.model === "zip";
    if (["p_exponent", "q_exponent"].includes(f.key)) return row.model === "exponential";
    return true;
  };
  const input = (f: Field) => <FieldInput key={f.key} field={!isNew && f.key === "id" ? { ...f, label: "ID (fixed)" } : f} value={row[f.key]} network={network} error={errorOf(f.key)}
    hint={scenarioHint(row.id, f.key, isNew)} onChange={(v) => (!isNew && f.key === "id" ? undefined : put(f.key, v))} />;
  const pageFields = (p: Page) => fields.filter((f) => pageOf(f.key) === p && visible(f));
  const placed = new Set(fields.filter(visible).flatMap((f) => [f.key, `${kind}.${f.key}`, `${f.key}.terminal`]).concat(neutrals.flatMap((n) => [n, `${kind}.${n}`, `${n}.r_ohm`, `${n}.x_ohm`, `${n}.earthing`])));
  const loose = touched ? (problems ?? []).filter((d) => !placed.has(d.element_ref?.field ?? "") && !own.some((k) => d.element_ref?.field === `overrides.${k}`)) : [];
  const neutralError = (key: string) => Object.keys(typing).find((k) => k.startsWith(`${key}.`)) ? typing[Object.keys(typing).find((k) => k.startsWith(`${key}.`))!]
    : touched ? problems?.find((d) => (d.element_ref?.field ?? "").replace(`${kind}.`, "").split(".")[0] === key)?.message : undefined;
  const count = (p: Page) => pageFields(p).filter((f) => errorOf(f.key)).length + (p === "shortcircuit" ? neutrals.filter((n) => neutralError(n)).length : 0);
  const used = kind.startsWith("types.") ? whereUsed(network, kind, row.id) : [];
  const typeKinds = info.key === "lines" ? ["line", "cable"] : info.type ? [info.type] : [];

  return (
    <Modal wide title={`${isNew ? "New " : ""}${info.short}: ${row.name || row.id}`} onClose={() => bench.set({ dialog: null })} actions={<>
      <span className="note">{problems === null ? "Checking" : problems.length && touched ? `${problems.length} item${problems.length > 1 ? "s" : ""} to complete or correct` : problems.length ? "* required" : "Data complete"}</span>
      <button onClick={() => bench.set({ dialog: null })}>Cancel</button><button className="primary" onClick={() => void accept()}>OK</button></>}>
      <Tabs label="Element pages" value={page} onChange={turn} tabs={PAGES.filter(([p]) => p === "basic" || p === "description" || p === "json" || pageFields(p).length > 0 || (p === "shortcircuit" && neutrals.length > 0)).map(([p, t]) => [p, count(p) ? `${t} (${count(p)})` : t])} />
      <div role="tabpanel" className="page">
        {(page === "basic" || page === "loadflow" || page === "shortcircuit") && <div className="fields">{pageFields(page).map(input)}</div>}
        {page === "basic" && typeKinds.length > 0 && (usesType || !("model" in Object.fromEntries(fields.map((f) => [f.key, 1]))) || info.def.includes("machine") || info.def === "load") && <>
          <div className="field"><label htmlFor="type-picker">Type{usesType ? " *" : ""}</label>
            <select id="type-picker" value={row.type_id ? `${row.type_kind ?? info.type}:${row.type_id}` : ""} aria-invalid={!!errorOf("type_id")} onChange={(e) => {
              const [k, ...id] = e.target.value.split(":");
              setTouched(true);
              setRow(({ type_id: _a, type_kind: _b, ...r }) => (e.target.value ? { ...r, type_id: id.join(":"), ...(info.key === "lines" ? { type_kind: k } : {}) } : r) as Row);
            }}><option value="">{usesType ? "Choose a type" : "No type"}</option>
              {typeKinds.flatMap((k) => rowsOf(network, `types.${k}`).map((t) => <option key={`${k}:${t.id}`} value={`${k}:${t.id}`}>{t.name}</option>))}</select>
            <button disabled={!type} onClick={() => bench.edit(row.type_id)}>Edit type</button>
            <small>{errorOf("type_id") ? `Error: ${errorOf("type_id")}` : typeKinds.every((k) => !rowsOf(network, `types.${k}`).length) ? "The project library has no matching type yet. Create one, or copy a shipped type, under Library in the project tree." : ""}</small></div>
          {type && usesType && <table className="overrides"><caption>Type values and overrides for this element</caption>
            <thead><tr><th>Parameter</th><th>Type value</th><th>Override</th></tr></thead>
            <tbody>{own.filter((k) => type[k] !== undefined || row.overrides?.[k] !== undefined).map((k) => {
              const f = fieldsOf(`${row.type_kind ?? info.type}_type`).find((x) => x.key === k) ?? { key: k, kind: "number" as const, options: [], required: false, unit: unitOf(k), label: labelOf(k) };
              return <tr key={k}><th scope="row">{labelOf(k)}</th><td>{String(type[k] ?? "-")} {unitOf(k)}</td><td><FieldInput field={{ ...f, required: false }} label={`Override ${labelOf(k)}`} value={row.overrides?.[k] ?? undefined} network={network} error={errorOf(k)} onChange={(v) => putOverride(k, v)} /></td></tr>;
            })}</tbody></table>}
        </>}
        {page === "loadflow" && controller && <fieldset><legend>{CONTROLLERS[controller]!.legend}</legend>
          <label className="check"><input type="checkbox" checked={!!row[controller]} onChange={(e) => setRow(({ [controller]: _, ...r }) => (e.target.checked ? { ...r, [controller]: CONTROLLERS[controller]!.start(row) } : r) as Row)} /> {CONTROLLERS[controller]!.text}</label>
          {row[controller] && <div className="fields">{fieldsOf(controller).map((f) => <FieldInput key={f.key} field={f} value={row[controller][f.key]} network={network}
            error={typing[`${controller}.${f.key}`] ?? problems?.find((d) => d.element_ref?.field === `${controller}.${f.key}`)?.message} onChange={(v) => putControl(f.key, v)} />)}</div>}</fieldset>}
        {page === "shortcircuit" && neutrals.map((n) => <NeutralGroup key={n} name={n} value={row[n]} network={network} error={neutralError(n)} onChange={(v) => put(n, v)}
          onTyping={(field, message) => setTyping(({ [`${n}.${field}`]: _, ...rest }) => (message ? { ...rest, [`${n}.${field}`]: message } : rest))} />)}
        {page === "description" && <div className="field"><label htmlFor="description">Description</label><textarea id="description" rows={6} value={row.description ?? ""} onChange={(e) => put("description", e.target.value || undefined)} /></div>}
        {page === "json" && <><label htmlFor="json">The same element as stored</label><textarea id="json" className="code" spellCheck={false} rows={18} value={json} aria-invalid={!!jsonError} onChange={(e) => setJson(e.target.value)} onBlur={fromJson} />{jsonError && <p className="error" role="alert">Error: {jsonError}</p>}</>}
        {loose.length > 0 && <ul className="error" role="alert">{loose.map((d, k) => <li key={k}>Error: {d.element_ref?.field ? `${d.element_ref.field}: ` : ""}{d.message}</li>)}</ul>}
        {kind.startsWith("types.") && !isNew && <p className="note">{used.length ? `Changing this type affects ${used.length} element${used.length > 1 ? "s" : ""}: ${used.map((u) => u.row.name).join(", ")}` : "No element uses this type."}</p>}
      </div>
    </Modal>
  );
}
function scenarioHint(id: string, field: string, isNew: boolean) {
  if (isNew) return "";
  const { value, from } = bench.effective(id, field);
  return from === "scenario" ? `Scenario ${bench.scenarioId} uses ${String(value)} instead of this base value` : "";
}
