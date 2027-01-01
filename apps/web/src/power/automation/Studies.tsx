/** Studies of the PLC part and the result that is open. */
import { api } from "../api";
import { walker } from "./debugger";
import { Actions } from "./Fields";
import { places, runText, without, type Study } from "./model";
import { newStudy } from "./Dialogs";
import { Problems } from "./Programs";
import { Result } from "./Result";
import { outcome, plc, usePlc } from "./store";

export function Studies() {
  const { doc, state } = usePlc(), { running, runs, shown } = state, some = places(doc.model).some((p) => p.resource.program_instances.length);
  const copy = (s: Study) => plc.edit({ studies: [...doc.studies, { ...s, id: newStudy(doc).id, name: `${s.name}, copy` }] });
  return <div className="scroll page"><h2>Studies</h2>
    {!some && <p className="message">A study runs programs in simulated time. First <button className="link" onClick={() => plc.set({ tab: "controllers" })}>let a program run in a controller</button>.</p>}
    {doc.studies.length > 0 && <div className="scroll"><table className="studies"><thead><tr><th>Name</th><th>What runs</th><th>Simulated time</th><th>Events</th><th>State</th><th /></tr></thead><tbody>{doc.studies.map((s) => {
      const last = runs[s.id]?.[0], mine = running?.study === s.id, e = last?.envelope;
      return <tr key={s.id} className={shown?.study === s.id ? "selected" : ""} onDoubleClick={() => plc.open({ kind: "study", id: s.id })}><td>{s.name}</td><td>{runText(doc.model, s) ?? <span className="stale">missing</span>}</td><td className="number">{s.duration_ms} ms</td><td className="number">{s.events.length}</td>
        <td>{mine ? <span role="status">running {running!.done} %</span> : !e ? "not run" : <>{outcome(e)}{e.lifecycle === "completed" && !plc.fresh(s.id, e.run_id) && <span className="stale">, inputs changed</span>}</>}</td>
        <Actions>{mine ? <button onClick={() => void api.cancel(plc.project, running!.id).catch((x) => plc.complain(x))}>Stop</button> : <button className="primary" aria-label={`Run ${s.name}`} disabled={!!running} onClick={() => void plc.run(s.id)}>Run</button>}<button aria-label={`Result of ${s.name}`} disabled={!last} onClick={() => void plc.show(s.id, e!.run_id)}>Result</button><button aria-label={`Debug ${s.name}`} disabled={s.kind === "resource"} title={s.kind === "resource" ? "The debugger walks through one task. Make a study of the task that you want to see" : "Walk through this study step by step"} onClick={() => void walker.start(s.id)}>Debug</button><button aria-label={`Edit ${s.name}`} onClick={() => plc.open({ kind: "study", id: s.id })}>Edit</button><button aria-label={`Copy ${s.name}`} onClick={() => copy(s)}>Copy</button><button aria-label={`Delete ${s.name}`} onClick={() => plc.edit({ studies: without(doc.studies, s.id) })}>Delete</button></Actions></tr>; })}</tbody></table></div>}
    <button disabled={!some} className={doc.studies.length ? "" : "primary"} onClick={() => plc.open({ kind: "study" })}>New study</button>
    {state.problems.length > 0 && <Problems rows={state.problems} />}
    {shown && <Result key={shown.run.envelope.run_id} study={doc.studies.find((s) => s.id === shown.study)} name={shown.study} run={shown.run} />}</div>;
}
