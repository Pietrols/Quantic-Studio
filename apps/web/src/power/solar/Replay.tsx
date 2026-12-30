/** An archive of a run, from here or from somebody else: does this program find the same result? */
import { useState } from "react";
import { ApiError } from "../api";
import { number } from "./model";
import { solar, useSolar } from "./store";

const text = (file: File) => new Promise<string>((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).replace(/^[^,]*,/, "")); r.onerror = () => reject(r.error); r.readAsDataURL(file); });

export function Replay() {
  const { state } = useSolar(), [answer, setAnswer] = useState<{ name: string; result: Record<string, any> } | null>(null), [error, setError] = useState("");
  const check = async (file: File) => {
    setAnswer(null); setError("");
    try {
      const found = await solar.replay(await text(file));
      if (!found) return;
      if (found.result) setAnswer({ name: file.name, result: found.result }); else setError(found.envelope.diagnostics.map((d) => d.message).join(". ") || `The check ended as ${found.envelope.lifecycle}`);
    } catch (e) { if (e instanceof ApiError) setError(e.message); else throw e; }
  };
  const r = answer?.result;
  return <details className="series-box"><summary><h3>Check an archive</h3></summary>
    <p className="note">Calculates an archived run again from its own inputs and compares every number. Your project stays as it is.</p>
    <p><label>Archive (ZIP) <input type="file" accept=".zip" disabled={!!state.running} onChange={(e) => { const f = e.target.files?.[0]; if (f) void check(f); e.target.value = ""; }} /></label></p>
    {state.running?.study === "" && <p role="status">{state.running.text} {state.running.done} %</p>}{error && <p className="error" role="alert">{error}</p>}
    {r && <div role="region" aria-label="Answer of the check"><p><b>{r.same ? "The same result." : "Not the same result."}</b> {answer.name}, run {r.run_id}: {number(r.archived_energy_kwh)} kWh in the archive, {number(r.energy_kwh)} kWh now.{r.archived_version !== r.version ? ` The archive was made with version ${r.archived_version}, this is ${r.version}.` : ""}</p>
      {!r.same && <><p className="message">{number(r.count)} values differ. Either the result does not belong to these inputs, or another version of the program made it.</p><div className="scroll shelf"><table><thead><tr><th>Value</th><th>In the archive</th><th>Now</th></tr></thead><tbody>{r.differences.map((d: any) => <tr key={d.path}><th scope="row">{d.path}</th><td>{String(d.archived)}</td><td>{String(d.now)}</td></tr>)}</tbody></table></div></>}</div>}
  </details>;
}
