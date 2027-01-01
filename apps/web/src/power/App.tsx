import { useEffect } from "react";
import { Automation, TABS as PLC_TABS } from "./automation/Automation";
import { plc, usePlc } from "./automation/store";
import { Circuits } from "./circuits/Circuits";
import { Library } from "./circuits/Library";
import { circ, useCircuits } from "./circuits/store";
import { DataManager } from "./datamanager/DataManager";
import { Diagram } from "./diagram/Diagram";
import { Icon } from "./diagram/symbols";
import { CLASSES, TYPE_CLASSES, find, rowsOf } from "./model";
import { Output } from "./output/Output";
import { DEFAULTS, setPreferences, usePreferences } from "./preferences";
import { PLANT } from "./plant/commands";
import { Results } from "./results/Results";
import { Dialogs } from "./shell/Dialogs";
import { MenuBar, type Item } from "./shell/Menu";
import { Layout } from "./shell/Panels";
import { PlanTools } from "./solar/Plan";
import { Solar } from "./solar/Solar";
import { solar, useSolar } from "./solar/store";
import { bench, outcome, useBench } from "./store";

const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.matches("input:not([type=checkbox]):not([type=radio]), textarea, select") || !!target.closest("dialog"));

export function App() {
  const { state, dirty, stale } = useBench(), { preferences: p } = usePreferences();
  useSolar();
  usePlc();
  useCircuits();
  const { doc, project, view, tool, selection, running, shown, problems } = state;
  useEffect(() => { void bench.start(); }, []);
  useEffect(() => { if (project) { plc.enter(project); circ.enter(project); } }, [project]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const command = e.ctrlKey || e.metaKey, name = e.key.toLowerCase();
      if (command && name === "s") { e.preventDefault(); void bench.save(); return; }
      if (e.key === "F10") { e.preventDefault(); if (bench.state.view === "circuits") { if (!circ.state.dialog) void circ.run(); } else if (!bench.state.dialog) void bench.run("load_flow"); return; }
      if (typing(e.target)) return;
      if (command && name === "z") { e.preventDefault(); if (e.shiftKey) bench.redo(); else bench.undo(); }
      else if (command && name === "y") { e.preventDefault(); bench.redo(); }
      else if (command && name === "c" && bench.state.view === "diagram") bench.copy();
      else if (command && name === "c" && bench.state.view === "circuits") circ.copy();
      else if (command && name === "v" && bench.state.view === "diagram") bench.paste();
      else if (command && name === "v" && bench.state.view === "circuits") circ.paste();
      else if (e.key === "/" && bench.state.view === "circuits") { e.preventDefault(); document.getElementById("circuit-search")?.focus(); }
      else if (e.key === "Delete" && bench.state.view !== "solar" && bench.state.view !== "automation" && bench.state.view !== "circuits") bench.askDelete();
      else if (e.key === "F2" && bench.state.view !== "circuits" && bench.state.selection.length === 1) { e.preventDefault(); bench.edit(bench.state.selection[0]!); }
      else if (e.key === "Escape") bench.set({ tool: null, picked: [] });
    };
    const leave = (e: BeforeUnloadEvent) => { if (bench.dirty) e.preventDefault(); };
    window.addEventListener("keydown", key);
    window.addEventListener("beforeunload", leave);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("beforeunload", leave); };
  }, []);
  const chosen = doc && selection.length === 1 ? find(doc.network, selection[0]!) : null, active = bench.activeCase;
  const open = (kind: "cases" | "scenarios" | "loadflow" | "contingency" | "shortcircuit" | "boxes" | "shortcuts" | "newproject" | "import") => () => bench.set({ dialog: { kind } });
  const toggle = chosen?.key === "switches" ? { label: bench.effective(chosen.row.id, "closed").value ? "Open switch" : "Close switch", run: () => bench.operate(chosen.row.id, "closed", !bench.effective(chosen.row.id, "closed").value) } : null;
  const service = chosen && !chosen.key.startsWith("types.") ? { label: bench.effective(chosen.row.id, "out_of_service").value ? "Put in service" : "Take out of service", run: () => bench.operate(chosen.row.id, "out_of_service", !bench.effective(chosen.row.id, "out_of_service").value) } : null;
  const none = !doc, menus: [string, Item[]][] = [
    ["File", [{ label: "New project", run: () => bench.guard(open("newproject")) }, { label: "Import network", run: () => bench.guard(open("import")) }, { label: "Save", keys: "Ctrl+S", disabled: none || !dirty, run: () => void bench.save() }, { label: "Reload from disk", disabled: none, run: () => bench.guard(() => void bench.load(project!)) }]],
    ["Edit", [{ label: "Undo", keys: "Ctrl+Z", disabled: !state.past.length, run: () => bench.undo() }, { label: "Redo", keys: "Ctrl+Y", disabled: !state.future.length, run: () => bench.redo() }, "line", { label: "Copy", keys: "Ctrl+C", disabled: !selection.length, run: () => bench.copy() }, { label: "Paste", keys: "Ctrl+V", disabled: none, run: () => bench.paste() }, { label: "Delete", keys: "Del", disabled: !selection.length, run: () => bench.askDelete() }, { label: "Open element", keys: "F2", disabled: !chosen, run: () => bench.edit(selection[0]!) }, "line", { label: "Draw missing elements", disabled: none || !bench.missing.length, run: () => bench.drawMissing() }]],
    ["Calculation", [{ label: "Load flow", keys: "F10", disabled: none || !!running, run: () => void bench.run("load_flow") }, { label: "Load flow options", disabled: none, run: open("loadflow") }, "line", { label: "Contingency analysis", disabled: none || !!running, run: () => void bench.run("contingency") }, { label: "Contingency options", disabled: none, run: open("contingency") }, "line", { label: "Short circuit", disabled: none || !!running, run: () => void bench.run("short_circuit") }, { label: "Short circuit options", disabled: none, run: open("shortcircuit") }, "line", ...PLANT.map(([study, label]) => ({ label, disabled: none, run: () => bench.set({ dialog: { kind: "plant", study } }) })), "line", { label: "Check network data", disabled: none, run: () => { problems.forEach((d) => bench.say("error", `${d.element_ref?.element_id} (${d.element_ref?.field}): ${d.message}`, d.element_ref?.element_id ?? null)); bench.say("info", problems.length ? `${problems.length} data errors` : "The network data are complete"); } }]],
    ["Data", [{ label: "Study cases", disabled: none, run: open("cases") }, { label: "Operating scenarios", disabled: none, run: open("scenarios") }, { label: "Data Manager", disabled: none, run: () => bench.set({ view: "data" }) }, { label: "Shipped equipment types", disabled: none, run: () => bench.set({ dialog: { kind: "library" } }) }]],
    ["Solar", [["place", "Site and weather"], ["equipment", "Equipment"], ["plan", "Plan"], ["conditions", "Conditions"], ["operation", "Operation"], ["studies", "Studies and results"]].map(([tab, label]) => ({ label: label!, disabled: none, run: () => { solar.set({ tab: tab as "plan" }); bench.set({ view: "solar" }); } }))],
    ["PLC", [...PLC_TABS.map(([tab, label]) => ({ label: label.slice(2), disabled: none, run: () => { plc.set({ tab }); bench.set({ view: "automation" }); } })), "line" as const, { label: "Import a PLC model", disabled: none, run: () => { bench.set({ view: "automation" }); plc.open({ kind: "import" }); } }, { label: "Everything as JSON", disabled: none, run: () => { bench.set({ view: "automation" }); plc.open({ kind: "model" }); } }]],
    ["Circuits", [{ label: "New circuit", disabled: none, run: () => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind: "new" } }); } }, { label: "Add a circuit from a file", disabled: none, run: () => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind: "import" } }); } }, "line" as const,
      ...([["rename", "Rename circuit"], ["parameters", "Parameters of the circuit"], ["solver", "Settings of the run"]] as const).map(([kind, label]) => ({ label, disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind } }); } })), { label: "Copy circuit", disabled: none || !circ.circuit, run: () => circ.duplicate() }, { label: "Delete circuit", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind: "remove" } }); } }, "line" as const,
      { label: "Join as a bus", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ page: "sheet", dialog: { kind: "bus" } }); } }, { label: "New sheet", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ page: "sheet", dialog: { kind: "sheet" } }); } }, { label: "Number the parts anew", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.renumber(); } }, { label: "List of parts", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind: "bill" } }); } }, "line" as const,
      { label: "Check circuit", disabled: none || !circ.circuit, run: () => circ.tellProblems() }, { label: "Run circuit", keys: view === "circuits" ? "F10" : "", disabled: none || !circ.circuit || !!circ.state.running, run: () => { bench.set({ view: "circuits" }); void circ.run(); } }, ...([["operating_point", "Measure at rest"], ["ac", "Measure over the frequency"]] as const).map(([study, label]) => ({ label, disabled: none || !circ.circuit || !!circ.state.running, run: () => { bench.set({ view: "circuits" }); void circ.run(study); } })), { label: "Instruments", disabled: none || !circ.circuit, run: () => { bench.set({ view: "circuits" }); circ.set({ page: "instruments" }); } }]],
    ["Output", [{ label: "Results", disabled: none, run: () => bench.set({ view: "results" }) }, { label: "Result boxes", run: open("boxes") }]],
    ["Window", [{ label: "Project tree", checked: p.showLeft, run: () => setPreferences({ showLeft: !p.showLeft }) }, { label: "Drawing tools", checked: p.showRight, run: () => setPreferences({ showRight: !p.showRight }) }, { label: "Output window", checked: p.showBottom, run: () => setPreferences({ showBottom: !p.showBottom }) }, "line", { label: "Restore default layout", run: () => setPreferences(DEFAULTS) }, "line", { label: "PLC and first PV workspaces", run: () => window.location.assign("/classic.html") }]],
    ["Help", [{ label: "Keyboard shortcuts", run: open("shortcuts") }]],
  ];
  const tree = doc && <>
    <h2>{project}</h2>
    <details open><summary>Network model</summary><ul>{CLASSES.map((c) => <li key={c.key}><button className={view === "data" && state.dataClass === c.key ? "current" : ""} onClick={() => bench.set({ view: "data", dataClass: c.key })}><Icon kind={c.key} />{c.label}<span className="count">{rowsOf(doc.network, c.key).length}</span></button></li>)}</ul></details>
    <details open><summary>Diagrams</summary><ul>{doc.diagrams.diagrams.map((d) => <li key={d.id}><button className={view === "diagram" && state.diagramId === d.id ? "current" : ""} onClick={() => bench.set({ view: "diagram", diagramId: d.id })}>{d.name}</button></li>)}<li><button onClick={() => bench.addDiagram()}>+ New diagram</button></li></ul></details>
    <details open><summary>Solar</summary><ul>{doc.solar.designs.map((d) => <li key={d.id}><button className={view === "solar" && solar.state.tab === "plan" && solar.design?.id === d.id ? "current" : ""} onClick={() => { solar.set({ tab: "plan", designId: d.id }); bench.set({ view: "solar" }); }}>{d.name}</button></li>)}<li><button className={view === "solar" && solar.state.tab !== "plan" ? "current" : ""} onClick={() => { solar.set({ tab: doc.solar.studies.length ? "studies" : "place" }); bench.set({ view: "solar" }); }}>{doc.solar.studies.length ? "Studies and results" : "New solar plant"}</button></li></ul></details>
    <details open><summary>PLC</summary><ul>{doc.automation.model.controllers.map((c) => <li key={c.id}><button className={view === "automation" && plc.state.tab === "controllers" && plc.state.controller?.id === c.id ? "current" : ""} onClick={() => { plc.set({ tab: "controllers", controller: { id: c.id, tick: (plc.state.controller?.tick ?? 0) + 1 } }); bench.set({ view: "automation" }); }}>{c.name}</button></li>)}{doc.automation.model.program_units.map((u) => <li key={u.id}><button className={view === "automation" && plc.state.tab === "programs" && plc.unit?.id === u.id ? "current" : ""} onClick={() => { plc.set({ tab: "programs", unitId: u.id }); bench.set({ view: "automation" }); }}>{u.name}</button></li>)}<li><button className={view === "automation" && plc.state.tab === "studies" ? "current" : ""} onClick={() => { bench.set({ view: "automation" }); if (doc.automation.model.controllers.length) plc.set({ tab: "studies" }); else { plc.set({ tab: "controllers" }); plc.open({ kind: "controller" }); } }}>{doc.automation.model.controllers.length ? "Studies and results" : "New controller"}</button></li></ul></details>
    <details open><summary>Circuits</summary><ul>{circ.doc.circuits.map(({ model: m }) => <li key={m.model_id}><button className={view === "circuits" && circ.id === m.model_id ? "current" : ""} onClick={() => circ.choose(m.model_id)}>{m.name}</button></li>)}<li><button onClick={() => { bench.set({ view: "circuits" }); circ.set({ dialog: { kind: "new" } }); }}>New circuit</button></li></ul></details>
    <details open><summary>Library</summary><ul><li><button onClick={() => bench.set({ dialog: { kind: "library" } })}>Shipped types</button></li>{TYPE_CLASSES.map((c) => <li key={c.key}><button className={view === "data" && state.dataClass === c.key ? "current" : ""} onClick={() => bench.set({ view: "data", dataClass: c.key })}>{c.label}<span className="count">{rowsOf(doc.network, c.key).length}</span></button></li>)}</ul></details>
    <details><summary>Operating scenarios</summary><ul>{doc.network.scenarios.map((s) => <li key={s.id}><button className={bench.scenarioId === s.id ? "current" : ""} onClick={open("scenarios")}>{s.name}</button></li>)}<li><button onClick={open("scenarios")}>Manage</button></li></ul></details>
    <details><summary>Study cases</summary><ul>{doc.studies.cases.map((c) => <li key={c.id}><button className={state.caseId === c.id ? "current" : ""} onClick={() => bench.activateCase(c.id)}>{c.name}</button></li>)}<li><button onClick={open("cases")}>Manage</button></li></ul></details>
  </>;
  const result = !shown ? "no result shown" : stale ? "result stale" : outcome(shown.envelope);
  return (
    <div className="workbench">
      <header><MenuBar menus={menus} />
        <div className="toolbar" role="toolbar" aria-label="Main toolbar">
          <label>Project <select aria-label="Project" value={project ?? ""} onChange={(e) => bench.open(e.target.value)}><option value="" disabled>Choose</option>{state.projects.map((n) => <option key={n}>{n}</option>)}</select></label>
          <button disabled={none || !dirty || state.saving} onClick={() => void bench.save()}>{state.saving ? "Saving" : "Save"}</button><button disabled={!state.past.length} onClick={() => bench.undo()}>Undo</button><button disabled={!state.future.length} onClick={() => bench.redo()}>Redo</button>
          <span className="gap" /><label>Study case <select aria-label="Study case" disabled={none} value={state.caseId} onChange={(e) => bench.activateCase(e.target.value)}>{doc?.studies.cases.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
          <label>Scenario <select aria-label="Scenario" disabled={none} value={active?.scenario_id ?? ""} onChange={(e) => bench.setScenario(e.target.value || null)}><option value="">Base data</option>{doc?.network.scenarios.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
          <span className="gap" /><button className="primary" disabled={none || !!running} onClick={() => void bench.run("load_flow")}>Load flow</button><button disabled={none} aria-label="Load flow options" onClick={open("loadflow")}>Options</button><button disabled={none || !!running} onClick={() => void bench.run("contingency")}>Contingency</button><button disabled={none || !!running} onClick={open("shortcircuit")}>Short circuit</button>
        </div>
        {!state.online && <p className="offline" role="alert">The local service does not answer. Your edits are kept in this window. <button onClick={() => void bench.start().then(() => bench.check(0))}>Try again</button></p>}
      </header>
      <Layout left={tree} bottom={<Output />} right={view === "automation" ? null : view === "circuits" ? circ.state.page !== "sheet" ? null : <Library /> : view === "solar" ? solar.state.tab === "plan" ? <PlanTools /> : null : <div className="tools"><button aria-pressed={!tool} onClick={() => bench.set({ tool: null, picked: [] })}>Select</button>{CLASSES.map((c) => <button key={c.key} aria-pressed={tool === c.key} disabled={none || (!!c.sides.length && !doc.network.terminals.length)} onClick={() => bench.set({ tool: tool === c.key ? null : c.key, picked: [], view: "diagram" })}><Icon kind={c.key} />{c.short}</button>)}
        <h3>Protection</h3>{([["relay", "Relay"], ["zone", "Differential zone"], ["fault", "Fault"]] as const).map(([key, text]) => <button key={key} aria-pressed={tool === key} disabled={none || !doc.network.terminals.length} onClick={() => bench.set({ tool: tool === key ? null : key, picked: [], view: "diagram" })}><Icon kind={key} />{text}</button>)}</div>}>
        {doc && <div className="tabrow"><div role="tablist" aria-label="Views" className="tabs">
          {doc.diagrams.diagrams.map((d) => <button key={d.id} role="tab" aria-selected={view === "diagram" && state.diagramId === d.id} onClick={() => bench.set({ view: "diagram", diagramId: d.id })}>{d.name}</button>)}
          <button role="tab" aria-selected={view === "data"} onClick={() => bench.set({ view: "data" })}>Data Manager</button><button role="tab" aria-selected={view === "results"} onClick={() => bench.set({ view: "results" })}>Results</button><button role="tab" aria-selected={view === "solar"} onClick={() => bench.set({ view: "solar" })}>Solar</button><button role="tab" aria-selected={view === "automation"} onClick={() => bench.set({ view: "automation" })}>PLC</button><button role="tab" aria-selected={view === "circuits"} onClick={() => bench.set({ view: "circuits" })}>Circuits</button></div>
          {/* Beside the tabs, where the row is there anyway: choosing an element must not move the page. */}
          {view !== "solar" && view !== "automation" && view !== "circuits" && <div className="context">{toggle && <button onClick={toggle.run}>{toggle.label}</button>}{service && <button onClick={service.run}>{service.label}</button>}</div>}</div>}
        {!doc ? <div className="empty"><p>{state.projects.length ? "Choose a project in the toolbar." : "No power projects in the project root yet."}</p><button className="primary" onClick={open("newproject")}>New project</button><p><a href="/classic.html">PLC and first PV workspaces</a></p></div>
          : view === "diagram" && bench.diagram ? <Diagram key={state.diagramId} /> : view === "data" ? <DataManager /> : view === "solar" ? <Solar /> : view === "automation" ? <Automation /> : view === "circuits" ? <Circuits /> : <Results />}
      </Layout>
      <footer className="status" aria-label="Status bar"><span>{active ? `Case: ${active.name}` : "No case"}</span><span>Scenario: {bench.scenarioId ?? "base data"}</span><span>{view === "circuits" ? (circ.state.selected.length ? `Selected: ${circ.state.selected.slice(0, 3).join(", ")}${circ.state.selected.length > 3 ? ` and ${circ.state.selected.length - 3} more` : ""}` : "Nothing selected") : selection.length ? `Selected: ${selection.slice(0, 3).join(", ")}${selection.length > 3 ? ` and ${selection.length - 3} more` : ""}` : "Nothing selected"}</span>
        <span>{problems.length ? `Data: ${problems.length} error${problems.length > 1 ? "s" : ""}` : "Data complete"}</span><span>{dirty ? "Unsaved changes" : "Saved"}</span><span className={stale ? "stale" : ""}>{running ? `${running.command} ${running.state}` : `Result: ${result}`}</span></footer>
      <Dialogs />
    </div>
  );
}
