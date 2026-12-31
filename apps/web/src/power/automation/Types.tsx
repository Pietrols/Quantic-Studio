/** Data types of the project: lists of names, groups of fields and other names for types. */
import { Actions } from "./Fields";
import { typeText, without } from "./model";
import { removeSafely } from "./RowDialog";
import { plc, usePlc } from "./store";

export function Types() {
  const { doc } = usePlc(), m = doc.model;
  return <div className="scroll page"><h2>Data types</h2><p className="note">Your own types, for example a list of operating modes or the limits of a tank in one group. Programs of Structured Text 1.0 can use them.</p>
    {m.data_types.length > 0 && <table><thead><tr><th>Name</th><th>Kind</th><th>Content</th><th /></tr></thead><tbody>{m.data_types.map((t) => <tr key={t.id} onDoubleClick={() => plc.open({ kind: "type", id: t.id })}><td>{t.name}</td><td>{t.kind === "enumeration" ? "list of names" : t.kind === "structure" ? "group of fields" : "other name"}</td><td>{t.kind === "enumeration" ? t.values.join(", ") : t.kind === "structure" ? t.fields.map((f) => `${f.name}: ${typeText(f.type)}`).join(", ") : typeText(t.type)}</td>
      <Actions><button aria-label={`Edit ${t.name}`} onClick={() => plc.open({ kind: "type", id: t.id })}>Edit</button><button aria-label={`Delete ${t.name}`} onClick={() => void removeSafely({ ...doc, model: { ...m, data_types: without(m.data_types, t.id) } }, t.name)}>Delete</button></Actions></tr>)}</tbody></table>}
    <button className={m.data_types.length ? "" : "primary"} onClick={() => plc.open({ kind: "type" })}>New data type</button></div>;
}
