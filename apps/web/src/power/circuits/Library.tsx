/** The blocks of the engine's catalogue: search, then Enter or a click places the block, or drag it to the sheet. */
import { useState } from "react";
import { LIBRARY_DRAG } from "./Canvas";
import { LibraryIcon } from "./Symbol";
import { search } from "./model";
import type { Style } from "./parts";
import { circ, useCircuits } from "./store";

/** Elements that only mean something on a sheet inside another one. */
const INNER = new Set(["inport", "outport", "connector", "enable", "trigger"]);
export function Library() {
  const { state } = useCircuits(), [text, setText] = useState(""), found = search(state.kinds.filter((k) => k.type !== "subsystem" && (circ.path.length > 0 || !INNER.has(k.type))), text), groups = [...new Set(found.map((k) => k.group))];
  const step = (e: React.KeyboardEvent) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!by) return;
    const rows = [...e.currentTarget.querySelectorAll<HTMLElement>("input, button[data-type]")], at = rows.indexOf(document.activeElement as HTMLElement);
    e.preventDefault();
    rows[Math.min(Math.max(at + by, 0), rows.length - 1)]?.focus();
  };
  return <div className="library" onKeyDown={step}>
    <label>Find a block<input id="circuit-search" type="search" value={text} disabled={!circ.circuit} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && found[0]) { e.preventDefault(); circ.add(found[0].type, circ.nextPlace()); } if (e.key === "Escape") setText(""); }} /></label>
    <label>Symbols<select value={state.style} onChange={(e) => circ.style(e.target.value as Style)}><option value="iec">IEC</option><option value="ansi">ANSI</option></select></label>
    {!state.kinds.length && <p className="note">Reading the catalogue</p>}
    {state.kinds.length > 0 && !found.length && <p className="note">No block has these words</p>}
    {groups.map((g) => <section key={g} aria-label={g}><h3>{g}</h3>{found.filter((k) => k.group === g).map((k) => <button key={k.type} data-type={k.type} aria-pressed={state.placing === k.type} disabled={!circ.circuit} title={[k.equation, "Click, then click on the sheet. Enter places it at once"].filter(Boolean).join("\n")} draggable onDragStart={(e) => { e.dataTransfer.setData(LIBRARY_DRAG, k.type); e.dataTransfer.effectAllowed = "copy"; }}
      onClick={(e) => { if (e.detail === 0) circ.add(k.type, circ.nextPlace()); else circ.set({ placing: state.placing === k.type ? null : k.type }); }}><LibraryIcon type={k.type} title={k.title} ports={k.ports} style={state.style} />{k.title}</button>)}</section>)}
  </div>;
}
