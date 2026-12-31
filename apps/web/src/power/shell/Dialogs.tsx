import { useState } from "react";
import type { Diagnostic } from "../api";
import { ElementDialog } from "../dialogs/ElementDialog";
import { Modal } from "../dialogs/Modal";
import { LibraryDialog } from "../library/LibraryDialog";
import { PlantDialog } from "../plant/PlantDialog";
import { DEFAULTS, SIDE_VARIABLES, TERMINAL_VARIABLES, setPreferences, usePreferences } from "../preferences";
import { bench, useBench } from "../store";
import { ShortCircuitDialog } from "../shortcircuit/ShortCircuitDialog";
import { CasesDialog, ContingencyDialog, LoadFlowDialog, ScenariosDialog } from "../studycase/StudyDialogs";

export const SHORTCUTS: [string, string][] = [["Ctrl+S", "Save"], ["Ctrl+Z", "Undo"], ["Ctrl+Y or Ctrl+Shift+Z", "Redo"], ["Ctrl+C, Ctrl+V", "Copy and paste elements"], ["Delete", "Delete the selection"], ["F2 or Enter", "Open the selected element"], ["F10", "Run the load flow, as in ETAP. In Circuits: run the circuit"], ["Esc", "Leave the drawing tool"], ["Arrow keys", "Move the focused symbol"], ["Shift+click", "Add to the selection"], ["Ctrl+wheel", "Zoom"], ["Alt+drag or middle button", "Pan"], ["/", "Circuits: find a block; Enter places it"], ["C", "Circuits: draw a line from the focused block"], ["N", "Circuits: name the net at a terminal"], ["O, U", "Circuits: open the sheet of a block, one sheet up"], ["R, M", "Circuits: turn or mirror"], ["Shift+arrow keys", "Circuits: move further"], ["Arrow keys, with Shift", "Signals: move cursor A, cursor B"], ["+, -, Page keys, Home", "Signals: zoom, shift, whole run"]];
const close = () => bench.set({ dialog: null });

export function Dialogs() {
  const { state } = useBench(), d = state.dialog;
  if (!d) return null;
  switch (d.kind) {
    case "element": return <ElementDialog key={`${d.key}:${d.row.id}`} kind={d.key} initial={d.row} isNew={d.isNew} at={d.at} />;
    case "cases": return <CasesDialog />;
    case "scenarios": return <ScenariosDialog />;
    case "loadflow": return <LoadFlowDialog />;
    case "contingency": return <ContingencyDialog />;
    case "shortcircuit": return <ShortCircuitDialog />;
    case "library": return <LibraryDialog group={d.group} />;
    case "plant": return <PlantDialog key={d.study} study={d.study} />;
    case "boxes": return <BoxesDialog />;
    case "newproject": return <NewProject />;
    case "import": return <ImportNetwork />;
    case "imported": return <Imported project={d.project} report={d.report} />;
    case "shortcuts": return <Modal title="Keyboard shortcuts" onClose={close} actions={<button className="primary" onClick={close}>Close</button>}><table><tbody>{SHORTCUTS.map(([k, t]) => <tr key={k}><th scope="row"><kbd>{k}</kbd></th><td>{t}</td></tr>)}</tbody></table></Modal>;
    case "delete": return <Modal title="Delete" onClose={close} actions={<><button onClick={close}>Cancel</button><button disabled={!d.symbols.length} onClick={() => bench.deleteSymbols(d.symbols)}>Remove from diagram only</button><button className="primary" onClick={() => bench.deleteElements(d.ids)}>Delete from the network</button></>}>
      <p>{d.ids.join(", ")}</p><p className="note">Removing from the diagram keeps the element, its data and its other symbols. Deleting a terminal from the network also deletes everything connected to it. Undo restores both.</p></Modal>;
    case "unsaved": {
      const go = d.next;
      return <Modal title="Unsaved changes" onClose={close} actions={<><button onClick={close}>Cancel</button><button onClick={() => { close(); go(); }}>Discard changes</button><button className="primary" onClick={() => void bench.save().then((ok) => { if (ok) { close(); go(); } })}>Save</button></>}><p>{state.project} has changes that are not saved.</p></Modal>;
    }
    case "conflict": return <Modal title="The project changed on disk" onClose={close} actions={<><button onClick={close}>Keep editing</button><button onClick={() => { close(); void bench.load(state.project!); }}>Load the version on disk</button><button className="primary" onClick={() => void bench.overwrite(d.which)}>Replace it with my edits</button></>}><p>Another program or window saved {d.which}.json after you opened it. Nothing has been written, and your edits are still here.</p></Modal>;
    case "update": return <Modal title="Update model from result" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!d.diff.length} onClick={() => { bench.commit({ network: d.network }, { dialog: null }); bench.say("info", `Wrote ${d.diff.length} solved value${d.diff.length > 1 ? "s" : ""} into scenario ${bench.scenarioId}. Not saved yet.`); }}>Write into scenario</button></>}>
      {d.diff.length ? <table><thead><tr><th>Element</th><th>Field</th><th>Now</th><th>Solved</th></tr></thead><tbody>{d.diff.map((r) => <tr key={r.element_id + r.field}><td>{r.element_id}</td><td>{r.field}</td><td>{String(r.before ?? "not set")}</td><td>{String(r.after)}</td></tr>)}</tbody></table> : <p>The scenario already has the solved values.</p>}{d.not_stored.length > 0 && <p>Not written: {d.not_stored.join(", ")}. A regulator without steps has no whole tap position to store.</p>}<p className="note">Because the inputs change, this result becomes stale afterwards.</p></Modal>;
  }
}
function BoxesDialog() {
  const { preferences: p } = usePreferences();
  const group = (title: string, key: "terminal" | "side", names: Record<string, [string, string]>) => <fieldset><legend>{title}</legend>{Object.entries(names).map(([k, [n, u]]) => <label key={k} className="check"><input type="checkbox" checked={p[key].includes(k)} onChange={(e) => setPreferences({ [key]: Object.keys(names).filter((x) => (x === k ? e.target.checked : p[key].includes(x))) })} /> {n} ({u})</label>)}</fieldset>;
  return <Modal title="Result boxes" onClose={close} actions={<><button onClick={() => setPreferences({ terminal: DEFAULTS.terminal, side: DEFAULTS.side, decimals: DEFAULTS.decimals })}>Restore defaults</button><button className="primary" onClick={close}>Close</button></>}>
    {group("At terminals", "terminal", TERMINAL_VARIABLES)}{group("At branch ends", "side", SIDE_VARIABLES)}<label>Decimals <input type="number" min={0} max={6} value={p.decimals} onChange={(e) => setPreferences({ decimals: Math.min(6, Math.max(0, Number(e.target.value) || 0)) })} /></label><p className="note">Display only. These settings never change a calculation.</p></Modal>;
}
function NewProject() {
  const [name, setName] = useState(""), [frequency, setFrequency] = useState("50"), [error, setError] = useState("");
  return <Modal title="New project" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!name} onClick={() => bench.create(name, Number(frequency)).catch((e: Error) => setError(e.message))}>Create</button></>}>
    <div className="option"><label htmlFor="project-name">Name</label><input id="project-name" value={name} onChange={(e) => setName(e.target.value)} /><small>Letters, digits, dot, dash and underscore. It becomes a folder in the project root.</small></div>
    <div className="option"><label htmlFor="frequency">Grid frequency</label><select id="frequency" value={frequency} onChange={(e) => setFrequency(e.target.value)}><option value="50">50 Hz</option><option value="60">60 Hz</option></select></div>{error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}
const MEANING: Record<string, string> = { NOT_IMPORTED: "Left out", SIMPLIFIED: "Changed form", ASSUMED: "Assumed", SOLUTION: "Check" };
function ImportNetwork() {
  const [file, setFile] = useState<File | null>(null), [name, setName] = useState(""), [frequency, setFrequency] = useState("50"), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const take = (next: File | null) => { setFile(next); setError(""); if (next) setName(next.name.replace(/\.[^.]*$/, "").replace(/[^A-Za-z0-9._-]+/g, "-")); };
  const go = async () => {
    setBusy(true);
    try { await bench.importFile(name, file!.name, await file!.text(), Number(frequency)); } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  return <Modal title="Import network" onClose={close} actions={<><button onClick={close}>Cancel</button><button className="primary" disabled={!file || !name || busy} onClick={() => void go()}>{busy ? "Importing" : "Import"}</button></>}>
    <div className="option"><label htmlFor="import-file">File</label><input id="import-file" type="file" accept=".m,.raw,.RAW,.dgs,.DGS,.json" onChange={(e) => take(e.target.files?.[0] ?? null)} /><small>A MATPOWER case (.m), PSS/E raw data of version 33 (.raw), a PowerFactory DGS text file (.dgs), or a Quantic network of any version (.json). The file is read, never run.</small></div>
    <div className="option"><label htmlFor="import-name">Project name</label><input id="import-name" value={name} onChange={(e) => setName(e.target.value)} /><small>Letters, digits, dot, dash and underscore. The import always makes a new project.</small></div>
    <div className="option"><label htmlFor="import-frequency">Grid frequency</label><select id="import-frequency" value={frequency} onChange={(e) => setFrequency(e.target.value)}><option value="50">50 Hz</option><option value="60">60 Hz</option></select><small>Used only when the file does not state one.</small></div>
    {error && <p className="error" role="alert">Error: {error}</p>}</Modal>;
}
function Imported({ project, report }: { project: string; report: Diagnostic[] }) {
  return <Modal wide title={`Imported ${project}`} onClose={close} actions={<button className="primary" onClick={close}>Close</button>}>
    <p>Everything that is not listed here was taken over as it is in the file.</p>
    <table aria-label="Import report"><thead><tr><th>Kind</th><th>What</th></tr></thead><tbody>{report.map((d) => <tr key={d.message}><td>{MEANING[d.code] ?? d.code}</td><td>{d.message}</td></tr>)}</tbody></table>
    <p className="note">The same lines are in the output window.</p></Modal>;
}
