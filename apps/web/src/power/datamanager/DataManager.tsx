import { useEffect, useMemo, useRef, useState } from "react";
import { ALL_CLASSES, classOf, fieldsOf, freshId, allIds, parseField, rowsOf, whereUsed, withRows, type Field, type Row } from "../model";
import { bench, useBench } from "../store";

const LIMIT = 300;
export const cellText = (field: Field, value: unknown) =>
  value === undefined || value === null ? "" : field.kind === "terminal" && typeof value === "object" ? (value as { terminal: string }).terminal : Array.isArray(value) ? value.join("; ") : String(value);

/** Rows and columns from a spreadsheet: tabs win over commas, quotes keep commas inside a cell. */
export function parseBlock(text: string): string[][] {
  const lines = text.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n");
  if (text.includes("\t")) return lines.map((l) => l.split("\t"));
  return lines.map((l) => [...l.matchAll(/(?:^|,)(?:"((?:[^"]|"")*)"|([^,]*))/g)].map((m) => (m[1] !== undefined ? m[1].replaceAll('""', '"') : m[2]!)));
}
/** Put a block of texts into rows from one cell on. Returns the changed rows, or the first problem. */
export function pasteBlock(rows: Row[], order: string[], fields: Field[], startRow: number, startField: number, block: string[][]): { rows: Row[]; changed: number } | string {
  const next = new Map(rows.map((r) => [r.id, r]));
  let changed = 0;
  for (const [i, cells] of block.entries()) {
    const id = order[startRow + i];
    if (!id) return `The block has ${block.length} rows, but only ${order.length - startRow} rows are left in the table`;
    const row = { ...next.get(id)! };
    for (const [j, text] of cells.entries()) {
      const field = fields[startField + j];
      if (!field) return "The block has more columns than the table has left";
      if (field.key === "id") return "The ID column cannot be pasted over";
      const value = parseField(field, text);
      if (value instanceof Error) return `${id}, ${field.label}: ${value.message}`;
      if (value === undefined) delete row[field.key];
      else row[field.key] = field.kind === "terminal" && field.key !== "controlled_terminal" ? { terminal: value } : value;
    }
    next.set(id, row);
    changed += 1;
  }
  return { rows: rows.map((r) => next.get(r.id)!), changed };
}
const csvCell = (text: string) => (/[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text);
export function download(name: string, text: string | Blob, type = "text/csv") {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(typeof text === "string" ? new Blob([text], { type }) : text);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

const SHIPPED = ["types.line", "types.cable", "types.transformer_2w", "types.transformer_3w"];
export function DataManager() {
  const { state } = useBench(), { doc, selection, dataClass, problems } = state, network = doc!.network;
  const fields = useMemo(() => fieldsOf(classOf(dataClass).def), [dataClass]);
  const [sort, setSort] = useState<{ key: string; down: boolean }>({ key: "id", down: false }), [filter, setFilter] = useState("");
  const [cell, setCell] = useState<{ row: number; col: number }>({ row: 0, col: 1 }), [editing, setEditing] = useState<string | null>(null), [all, setAll] = useState(false);
  const [bulk, setBulk] = useState({ key: "", text: "" }), table = useRef<HTMLTableElement>(null);
  useEffect(() => { setSort({ key: "id", down: false }); setFilter(""); setCell({ row: 0, col: 1 }); setEditing(null); setBulk({ key: "", text: "" }); setAll(false); }, [dataClass]);
  const rows = rowsOf(network, dataClass), text = (r: Row, f: Field) => cellText(f, r[f.key]);
  const shown = useMemo(() => {
    const field = fields.find((f) => f.key === sort.key)!, wanted = filter.toLowerCase();
    const list = rows.filter((r) => !wanted || fields.some((f) => text(r, f).toLowerCase().includes(wanted)));
    return list.sort((a, b) => {
      const [x, y] = [a[field.key], b[field.key]];
      const order = typeof x === "number" && typeof y === "number" ? x - y : text(a, field).localeCompare(text(b, field), "en", { numeric: true });
      return sort.down ? -order : order;
    });
  }, [rows, fields, sort, filter]);
  const visible = all ? shown : shown.slice(0, LIMIT), order = shown.map((r) => r.id);
  const wrong = new Set(problems.map((d) => `${d.element_ref?.element_id}|${(d.element_ref?.field ?? "").replace(`${dataClass}.`, "").replace(".terminal", "")}`));
  const write = (startRow: number, startField: number, block: string[][]) => {
    const answer = pasteBlock(rows, order, fields, startRow, startField, block);
    if (typeof answer === "string") { bench.say("error", `Nothing was changed. ${answer}`); return; }
    bench.commit({ network: withRows(network, dataClass, answer.rows) });
    if (answer.changed > 1) bench.say("info", `Updated ${answer.changed} rows of ${classOf(dataClass).label}`);
  };
  const go = (row: number, col: number) => {
    const next = { row: Math.min(Math.max(row, 0), visible.length - 1), col: Math.min(Math.max(col, 0), fields.length - 1) };
    setCell(next);
    requestAnimationFrame(() => table.current?.querySelector<HTMLElement>(`[data-cell="${next.row}:${next.col}"]`)?.focus());
  };
  const finish = (keep: boolean) => {
    if (keep && editing !== null) write(cell.row, cell.col, [[editing]]);
    setEditing(null);
    go(cell.row, cell.col);
  };
  const add = () => {
    if (!dataClass.startsWith("types.")) { bench.begin(dataClass, []); return; }
    const id = freshId(allIds(network), "type");
    bench.set({ dialog: { kind: "element", key: dataClass, row: { id, name: id }, isNew: true } });
  };
  const applyBulk = () => {
    const at = fields.findIndex((f) => f.key === bulk.key), chosen = rows.filter((r) => selection.includes(r.id));
    const answer = pasteBlock(rows, chosen.map((r) => r.id), fields, 0, at, chosen.map(() => [bulk.text]));
    if (typeof answer === "string") bench.say("error", `Nothing was changed. ${answer}`);
    else { bench.commit({ network: withRows(network, dataClass, answer.rows) }); bench.say("info", `Set ${fields[at]!.label} on ${chosen.length} rows`); }
  };
  const chosenIds = new Set(selection), picked = rows.filter((r) => chosenIds.has(r.id)).length;
  return (
    <section className="data" aria-label="Data Manager">
      <div className="bar">
        <h2>{classOf(dataClass).label}</h2><span className="note">{shown.length === rows.length ? `${rows.length} rows` : `${shown.length} of ${rows.length} rows`}</span>
        <label>Filter <input value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
        <button onClick={add}>New</button>{SHIPPED.includes(dataClass) && <button onClick={() => bench.set({ dialog: { kind: "library", group: dataClass.slice(6) } })}>From the shipped types</button>}<button disabled={!picked} onClick={() => bench.askDelete()}>Delete</button>
        <button onClick={() => download(`${dataClass}.csv`, [fields.map((f) => f.key), ...shown.map((r) => fields.map((f) => csvCell(text(r, f))))].map((l) => l.join(",")).join("\n") + "\n")}>Export CSV</button>
        {/* Always present: a bar that appears on the first click would move the rows under the second one. */}
        <span className="bulk"><label>Set <select value={bulk.key} onChange={(e) => setBulk({ key: e.target.value, text: "" })}><option value="">field</option>{fields.filter((f) => f.key !== "id").map((f) => <option key={f.key} value={f.key}>{f.label}{f.unit ? ` (${f.unit})` : ""}</option>)}</select></label>
          <label>to <input value={bulk.text} onChange={(e) => setBulk({ ...bulk, text: e.target.value })} /></label><button disabled={!bulk.key || !picked} onClick={applyBulk}>on selected rows</button></span>
      </div>
      <div className="scroll">
        <table ref={table} role="grid" aria-label={classOf(dataClass).label} onPaste={(e) => { if (editing === null) { e.preventDefault(); write(cell.row, cell.col, parseBlock(e.clipboardData.getData("text/plain"))); } }}>
          <thead><tr><th aria-label="Selected"></th>{fields.map((f) => <th key={f.key} aria-sort={sort.key === f.key ? (sort.down ? "descending" : "ascending") : "none"}><button onClick={() => setSort({ key: f.key, down: sort.key === f.key && !sort.down })}>{f.label}{f.unit ? <span className="unit"> {f.unit}</span> : null}{sort.key === f.key ? (sort.down ? " v" : " ^") : ""}</button></th>)}{dataClass.startsWith("types.") && <th>Used by</th>}</tr></thead>
          <tbody>{visible.map((r, i) => (
            <tr key={r.id} className={selection.includes(r.id) ? "selected" : ""} data-row={r.id}>
              <td><input type="checkbox" aria-label={`Select ${r.id}`} checked={selection.includes(r.id)} onChange={(e) => bench.select(e.target.checked ? [...selection, r.id] : selection.filter((s) => s !== r.id), e.target.checked)} /></td>
              {fields.map((f, j) => {
                const here = cell.row === i && cell.col === j;
                return <td key={f.key} role="gridcell" data-cell={`${i}:${j}`} data-field={f.key} tabIndex={here ? 0 : -1} className={`${wrong.has(`${r.id}|${f.key}`) ? "wrong" : ""}${f.kind === "number" || f.kind === "integer" ? " number" : ""}`}
                  onClick={() => { setCell({ row: i, col: j }); if (!selection.includes(r.id)) bench.select([r.id], true); }} onDoubleClick={() => (f.key === "id" ? bench.edit(r.id) : setEditing(text(r, f)))}
                  onKeyDown={(e) => {
                    if (editing !== null) return;
                    const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
                    if (step) { e.preventDefault(); go(i + step[0]!, j + step[1]!); }
                    else if (e.key === "Enter" || e.key === "F2") { e.preventDefault(); e.stopPropagation(); if (f.key === "id") bench.edit(r.id); else setEditing(text(r, f)); }
                    else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && f.key !== "id") { e.preventDefault(); setEditing(e.key); }
                  }}>
                  {here && editing !== null ? <input autoFocus aria-label={`${f.label} of ${r.id}`} value={editing} onChange={(e) => setEditing(e.target.value)} onBlur={() => editing !== null && finish(true)}
                    onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); }} /> : text(r, f)}
                </td>;
              })}
              {dataClass.startsWith("types.") && <td>{whereUsed(network, dataClass, r.id).map((u) => u.row.id).join(", ") || "not used"}</td>}
            </tr>))}</tbody>
        </table>
        {!rows.length && <p className="empty">{dataClass.startsWith("types.") ? "No types yet. Create one from a data sheet with New, or copy a shipped type with its source." : "None in this network yet."}</p>}
        {visible.length < shown.length && <button onClick={() => setAll(true)}>Show all {shown.length} rows</button>}
      </div>
    </section>
  );
}
export const DATA_CLASSES = ALL_CLASSES;
