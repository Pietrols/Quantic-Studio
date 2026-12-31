/** One element in a dialog: a form and the same element as JSON. The service checks the whole document before OK takes it over. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type Diagnostic } from "../api";
import { Modal, Tabs } from "../dialogs/Modal";
import { bench, describe } from "../store";
import { SHAPE, allIds, type AutomationDoc } from "./model";
import { plc, usePlc } from "./store";

const same = (d: Diagnostic) => [d.code, d.element_ref?.element_id, d.element_ref?.field, d.message].join("|");
/** Errors that a draft has and the document on the screen does not have. Older errors elsewhere must not block this dialog. */
export async function newErrors(draft: AutomationDoc, base = plc.doc): Promise<Diagnostic[]> {
  const [before, after] = await Promise.all([base, draft].map((d) => api.validate(plc.project, "automation", d)));
  const known = new Set(before!.diagnostics.map(same));
  return after!.diagnostics.filter((d) => d.severity === "error" && !known.has(same(d)));
}
/** True until the dialog is gone. An answer that comes later must not change anything. */
export function useOpen() {
  const open = useRef(true);
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  return open;
}
type Props<T> = { title: string; initial: T; isNew: boolean; draft: (row: T) => AutomationDoc; children?: (row: T, set: (next: T) => void, errorOf: (...fields: string[]) => string | undefined) => ReactNode; done?: (row: T) => void; wide?: boolean; taken?: (id: string) => boolean };
export function RowDialog<T extends { id: string }>({ title, initial, isNew, draft, children, done, wide, taken = (id) => allIds(plc.doc.model).has(id) }: Props<T>) {
  usePlc();
  const [row, setRow] = useState(initial), [page, setPage] = useState<"form" | "json">(children ? "form" : "json"), [json, setJson] = useState(() => JSON.stringify(initial, null, 2)), [wrong, setWrong] = useState("");
  const [problems, setProblems] = useState<Diagnostic[]>([]), [busy, setBusy] = useState(false), body = useRef<HTMLDivElement>(null), edits = useRef(0);
  const close = () => plc.set({ dialog: null }), open = useOpen();
  const read = (): T | null => {
    try {
      const value = JSON.parse(json) as T;
      if (typeof value !== "object" || value === null || Array.isArray(value)) throw new Error("Enter one JSON object");
      if (!isNew && value.id !== initial.id) throw new Error(`The id must stay ${initial.id}; other elements and results refer to it`);
      // The document takes a row with a known ID as a new version of that row, so the service could not see the mistake.
      if (isNew && taken(value.id)) throw new Error(`The id ${value.id} is already in use`);
      setWrong("");
      return value;
    } catch (e) { setWrong((e as Error).message); return null; }
  };
  const turn = async (next: "form" | "json") => {
    if (next === page || busy) return;
    const stored = JSON.stringify(row, null, 2);
    if (next === "json") { setJson(stored); setWrong(""); } else if (json !== stored) {
      const value = read();
      if (!value) return;
      setBusy(true);
      try {
        const found = (await newErrors(draft(value), draft(row))).filter((d) => SHAPE.has(d.code));
        if (!open.current) return;
        setProblems(found);
        if (found.length) return;
        setRow(value);
      } catch (e) { setProblems([{ code: "FORM", severity: "error", message: (e as Error).message, element_ref: null }]); return; }
      finally { setBusy(false); }
    }
    setPage(next);
  };
  const accept = async () => {
    // A box that shows an error holds a text that is not in the row, so OK must not pass over it.
    if (page === "form" && body.current?.querySelector("[data-bad]")) return;
    const value = page === "json" ? read() : row;
    if (!value || busy) return;
    setBusy(true);
    try {
      const before = plc.doc, version = edits.current, next = draft(value), found = await newErrors(next);
      if (!open.current) return; // cancelled while the service was asked
      if (edits.current !== version) throw new Error("The dialog changed while it was checked. Press OK again");
      if (plc.doc !== before) throw new Error("The project changed while this was checked. Press OK again");
      if (found.length) { setProblems(found); return; }
      plc.edit(next);
      close();
      done?.(value);
    } catch (e) { setProblems([{ code: "FORM", severity: "error", message: (e as Error).message, element_ref: null }]); }
    finally { setBusy(false); }
  };
  const errorOf = (...fields: string[]) => problems.find((d) => d.element_ref?.element_id === row.id && fields.includes(d.element_ref.field ?? ""))?.message;
  return <Modal wide={wide ?? true} title={title} onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={busy} onClick={() => void accept()}>OK</button></>}>
    {children && <Tabs label="Pages of the dialog" value={page} onChange={(next) => void turn(next)} tabs={[["form", "Form"], ["json", "JSON"]]} />}
    <div role={children ? "tabpanel" : undefined} className="page" ref={body} inert={busy}>
      {page === "form" && children ? children(row, (next) => { edits.current += 1; setRow(next); if (problems.length) setProblems([]); }, errorOf)
        : <><label htmlFor="plc-json">The same element as stored</label><textarea id="plc-json" className="code" spellCheck={false} rows={20} readOnly={busy} value={json} aria-invalid={!!wrong} onChange={(e) => { edits.current += 1; setJson(e.target.value); if (problems.length) setProblems([]); }} onBlur={read} />{wrong && <p className="error" role="alert">Error: {wrong}</p>}</>}
      {problems.length > 0 && <ul className="error" role="alert">{problems.slice(0, 12).map((d) => <li key={same(d)}>Error: {describe(d)}</li>)}</ul>}
    </div></Modal>;
}
/** Deletes only when nothing else needs the element. Otherwise the reasons go to the output window. */
export async function removeSafely(next: AutomationDoc | Error, what: string) {
  if (next instanceof Error) { bench.say("error", `${what} was not deleted. ${next.message}`); return; }
  const before = plc.doc;
  try {
    const found = await newErrors(next);
    if (plc.doc !== before) return; // the document changed while the service was asked
    if (found.length) { bench.say("error", `${what} was not deleted, because it is still in use`); found.forEach((d) => plc.tell(d)); return; }
    plc.edit(next);
    bench.say("info", `${what} deleted. Undo brings it back`);
  } catch (e) { plc.complain(e); }
}
