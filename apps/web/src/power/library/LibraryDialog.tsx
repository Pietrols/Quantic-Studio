import { useEffect, useMemo, useState } from "react";
import type { Library, LibraryType } from "../api";
import { api } from "../api";
import { Modal } from "../dialogs/Modal";
import { allIds, fieldsOf, freshId, putRow, rowsOf, whereUsed, type Row } from "../model";
import { format } from "../preferences";
import { bench, useBench } from "../store";

const GROUPS: Record<string, string> = { line: "Overhead lines", cable: "Cables", transformer_2w: "Two-winding transformers", transformer_3w: "Three-winding transformers" };
const PAGE = 200;

/** The shipped types. They are read only: a project gets its own copy, so a later version of Quantic never changes a finished study. */
export function LibraryDialog({ group: start }: { group: string | undefined }) {
  const { state } = useBench(), { network } = state.doc!, hertz = [...new Set(network.grids.map((g) => g.frequency_hz as number))];
  const [frequency, setFrequency] = useState(hertz[0] ?? 50), [shelves, setShelves] = useState<Library[] | null>(null), [error, setError] = useState("");
  const [group, setGroup] = useState(start && GROUPS[start] ? start : "cable"), [search, setSearch] = useState(""), [chosen, setChosen] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setShelves(null); setError("");
    api.libraries(frequency).then((found) => live && setShelves(found), (e: Error) => live && setError(e.message));
    return () => { live = false; };
  }, [frequency]);
  const rows = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    return (shelves ?? []).flatMap((shelf) => shelf.types.filter((t) => t.group === group).map((entry) => ({ shelf, entry, key: `${shelf.library_id}/${entry.type.id}` })))
      .filter(({ shelf, entry }) => words.every((w) => `${entry.type.name} ${shelf.name}`.toLowerCase().includes(w)));
  }, [shelves, group, search]);
  const picked = rows.find((r) => r.key === chosen);
  const fields = fieldsOf(`${group}_type`).filter((f) => !["id", "name", "description", "out_of_service"].includes(f.key) && rows.some((r) => r.entry.type[f.key] !== undefined));
  const close = () => bench.set({ dialog: null });
  const add = (entry: LibraryType) => {
    const id = allIds(network).has(entry.type.id) ? freshId(allIds(network), entry.type.id) : entry.type.id;
    bench.commit({ network: putRow(network, `types.${entry.group}`, { ...entry.type, id } as Row) });
    bench.say("info", `Copied ${entry.type.name} into the project library`);
  };
  const same = (entry: LibraryType) => rowsOf(network, `types.${entry.group}`).filter((t) => t.name === entry.type.name);
  return (
    <Modal wide title="Shipped equipment types" onClose={close} actions={<><button onClick={close}>Close</button><button className="primary" disabled={!picked} onClick={() => add(picked!.entry)}>Copy into the project</button></>}>
      <p className="note">Read only. A project gets its own copy, which you can edit. Every type names its source; use the data sheet of the real equipment as soon as you have it.</p>
      <div className="bar"><label>Kind <select value={group} onChange={(e) => { setGroup(e.target.value); setChosen(null); }}>{Object.entries(GROUPS).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
        <label>Search <input value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        {hertz.length > 1 && <label>For the grid with <select value={frequency} onChange={(e) => setFrequency(Number(e.target.value))}>{hertz.map((h) => <option key={h} value={h}>{h} Hz</option>)}</select></label>}
        <span className="note" role="status">{shelves ? `${rows.length} types` : error ? "" : "Loading"}</span></div>
      {error && <p className="error" role="alert">Error: {error}</p>}
      {shelves && <div className="scroll shelf"><table aria-label={GROUPS[group]}><thead><tr><th><span className="hidden">Choose</span></th><th>Name</th>{fields.map((f) => <th key={f.key}>{f.label}{f.unit && <span className="unit"> {f.unit}</span>}</th>)}<th>In the project</th></tr></thead>
        <tbody>{rows.slice(0, PAGE).map(({ entry, key }) => {
          const copies = same(entry), users = copies.flatMap((t) => whereUsed(network, `types.${entry.group}`, t.id));
          return <tr key={key} className={key === chosen ? "selected" : ""} onClick={() => setChosen(key)}><td><input type="radio" name="shipped" aria-label={entry.type.name} checked={key === chosen} onChange={() => setChosen(key)} /></td><td>{entry.type.name}</td>
            {fields.map((f) => { const v = entry.type[f.key]; return <td key={f.key} className={typeof v === "number" ? "number" : ""}>{v === undefined ? "-" : typeof v === "number" ? format(v, 4) : String(v)}</td>; })}
            <td>{copies.length ? `yes, used by ${users.length}` : ""}</td></tr>;
        })}</tbody></table>{!rows.length && <p className="empty">No shipped type of this kind matches.</p>}{rows.length > PAGE && <p className="note">Only the first {PAGE} are shown. Search for a size or a name.</p>}</div>}
      {picked && <p className="note"><b>{picked.entry.type.name}.</b> {picked.shelf.source}. {picked.entry.source}. {picked.entry.note} Licence: {picked.shelf.license}. {picked.shelf.notes.join(" ")}</p>}
    </Modal>
  );
}
