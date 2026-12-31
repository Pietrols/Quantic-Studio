import { useEffect } from "react";
import { describe, useBench } from "../store";
import { Canvas } from "./Canvas";
import { CircuitDialogs } from "./Dialogs";
import { Instruments } from "./Instruments";
import { Results } from "./Results";
import { Tabs } from "../dialogs/Modal";
import { circ, useCircuits } from "./store";
import "./circuits.css";

export function Circuits() {
  const { state: { project, saved } } = useBench(), { state, doc } = useCircuits(), c = circ.circuit, problems = circ.problems, old = state.checking || state.checked !== doc;
  useEffect(() => { if (project) { circ.enter(project); void circ.loadKinds(); } }, [project]);
  useEffect(() => { if (project) circ.check(); }, [project, doc]);
  // The readings beside the instruments come from the newest run that has any.
  const metered = !!c?.model.systems.some((s) => s.elements.some((e) => circ.isMeter(e.type))), runs = state.runs[circ.id];
  useEffect(() => { if (project && (metered || state.page === "instruments")) void circ.refreshRuns(circ.id); }, [project, circ.id, metered, saved?.circuits]);
  useEffect(() => { if (metered && runs?.length && state.meters?.circuit !== circ.id) void circ.loadMeters(runs); }, [runs, metered]);
  const some = !!state.selected.length, open = (kind: "new" | "import" | "parameters" | "solver" | "rename" | "remove") => () => circ.set({ dialog: { kind } });
  return <div className="circuits" key={project}>
    <div className="bar circuit-bar">
      {doc.circuits.length > 0 && <label>Circuit <select aria-label="Circuit" value={circ.id} onChange={(e) => circ.choose(e.target.value)}>{doc.circuits.map((x) => <option key={x.model.model_id} value={x.model.model_id}>{x.model.name}</option>)}</select></label>}
      <button onClick={open("new")}>New circuit</button><button onClick={open("import")}>From file</button>
      {c && <><span className="gap" /><button onClick={open("parameters")}>Parameters</button><button onClick={open("solver")}>Settings of the run</button><span className="gap" />
        {state.page === "sheet" && <><button disabled={!doc.circuits.length} onClick={() => circ.set({ dialog: { kind: "connect", from: null } })}>Draw a line</button><button disabled={!doc.circuits.length} onClick={() => circ.set({ dialog: { kind: "bus" } })}>Bus</button><button onClick={() => circ.set({ dialog: { kind: "sheet" } })}>New sheet</button><span className="gap" /><button disabled={!some} onClick={() => circ.turn("rotate")}>Turn</button><button disabled={!some} onClick={() => circ.turn("mirror")}>Mirror</button><button disabled={!some && !state.wires.length} onClick={() => circ.remove()}>Delete</button><span className="gap" /></>}
        <button className="primary" disabled={!!state.running} onClick={() => void circ.run()}>Run</button>{metered && state.page === "sheet" && <button disabled={!!state.running} title="Reads the instruments with capacitors charged and coils at rest" onClick={() => void circ.run("operating_point")}>Measure at rest</button>}{state.running && <span className="running"><progress max={100} value={state.running.done} aria-label="Simulated time" /> {state.running.state === "queued" ? "waiting" : `${state.running.done} %`}<button disabled={state.running.cancelling} onClick={() => void circ.cancel()}>{state.running.cancelling ? "Stopping" : "Cancel"}</button></span>}</>}
    </div>
    {c && <Tabs label="Pages of the circuit" value={state.page} onChange={(page) => circ.set({ page })} tabs={[["sheet", "Drawing"], ["results", "Signals"], ["instruments", "Instruments"]]} />}
    {c && state.page === "sheet" && (circ.path.length > 0 || c.model.systems.length > 1) && <nav className="sheets" aria-label="Sheets"><button aria-current={!circ.path.length} onClick={() => circ.open([])}>First sheet</button>{circ.path.map((p, k) => <span key={k}> / <button aria-current={k === circ.path.length - 1} onClick={() => circ.open(circ.path.slice(0, k + 1))}>{p}</button></span>)}<span className="note">{circ.path.length ? "U goes one sheet up" : "Double click or O opens the sheet of a block"}</span></nav>}
    {c && state.page === "results" ? <Results /> : c && state.page === "instruments" ? <Instruments /> : c ? <><Canvas />
      <section className="circuit-problems" aria-label="Problems of the circuit"><h2>{old ? "Checking" : circ.verdict}</h2>
        {problems.length > 0 && <ul>{problems.map((p, k) => <li key={`${k}${p.message}`}>{p.severity !== "error" && "Warning: "}<button className="link" onClick={() => circ.goTo(p)}>{describe(p).replace(new RegExp(`^${c.model.root_system}/`), "")}</button></li>)}</ul>}</section></>
      : <div className="empty"><p>A circuit is a drawing that can be simulated: a control loop first, and electric circuits later.</p><button className="primary" onClick={open("new")}>New circuit</button></div>}
    <p className="hidden" role="status" aria-live="polite">{state.said}</p>
    <CircuitDialogs /></div>;
}
