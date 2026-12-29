import { useState } from "react";
import { CLASSES, OPERATING, classOf, fieldsOf, find, freshId, labelOf, parseField, rowsOf, setOverride, unitOf, type Field, type Row } from "../model";
import { Modal, Tabs } from "../dialogs/Modal";
import { bench, studyOf, useBench } from "../store";

const close = () => bench.set({ dialog: null });
const Done = () => <button className="primary" onClick={close}>Close</button>;

export function CasesDialog() {
  const { state } = useBench(), { studies, network } = state.doc!;
  const change = (id: string, part: Partial<Row>) => bench.setStudies({ ...studies, cases: studies.cases.map((c) => (c.id === id ? { ...c, ...part } : c)) });
  const add = (from: Row) => {
    const taken = new Set([...studies.cases, ...studies.commands].map((c) => c.id)), id = freshId(taken, "case");
    // Every case owns its commands, so changing the method in one case leaves the others alone.
    const commands = from.command_ids.map((name: string) => { const copy = structuredClone(studies.commands.find((c) => c.id === name)!); copy.id = `${id}-${studyOf(copy).replace("_", "-")}`; return copy; });
    bench.setStudies({ ...studies, cases: [...studies.cases, { ...structuredClone(from), id, name: `${from.name} copy`, command_ids: commands.map((c: Row) => c.id) }], commands: [...studies.commands, ...commands] });
  };
  return (
    <Modal wide title="Study cases" onClose={close} actions={<Done />}>
      <p className="note">A study case chooses the grids, the operating scenario and the study settings. The equipment data stay the same in all of them.</p>
      <table><thead><tr><th>Active</th><th>Name</th><th>Scenario</th><th>Grids</th><th></th></tr></thead><tbody>{studies.cases.map((c) => (
        <tr key={c.id}><td><input type="radio" name="case" aria-label={`Activate ${c.name}`} checked={c.id === state.caseId} onChange={() => bench.activateCase(c.id)} /></td>
          <td><input aria-label={`Name of ${c.id}`} value={c.name} onChange={(e) => e.target.value && change(c.id, { name: e.target.value })} /></td>
          <td><select aria-label={`Scenario of ${c.id}`} value={c.scenario_id ?? ""} onChange={(e) => change(c.id, { scenario_id: e.target.value || null })}><option value="">Base data</option>{network.scenarios.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></td>
          <td>{network.grids.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={c.grid_ids.includes(g.id)} disabled={c.grid_ids.length === 1 && c.grid_ids[0] === g.id} onChange={(e) => change(c.id, { grid_ids: e.target.checked ? [...c.grid_ids, g.id] : c.grid_ids.filter((x: string) => x !== g.id) })} /> {g.name}</label>)}</td>
          <td><button onClick={() => add(c)}>Copy</button> <button disabled={studies.cases.length === 1 || c.id === state.caseId} onClick={() => bench.setStudies({ ...studies, cases: studies.cases.filter((x) => x.id !== c.id) })}>Delete</button></td></tr>))}</tbody></table>
    </Modal>
  );
}

export function ScenariosDialog() {
  const { state } = useBench(), { network, studies } = state.doc!;
  const [chosen, setChosen] = useState(bench.scenarioId ?? network.scenarios[0]?.id ?? ""), [element, setElement] = useState(""), [field, setField] = useState(""), [text, setText] = useState("");
  const scenario = network.scenarios.find((s) => s.id === chosen);
  const add = (from?: Row) => {
    const id = freshId(new Set(network.scenarios.map((s) => s.id)), "scenario");
    bench.commit({ network: { ...network, scenarios: [...network.scenarios, { ...structuredClone(from ?? { overrides: [] }), id, name: from ? `${from.name} copy` : `Scenario ${network.scenarios.length + 1}` } as Row] } });
    setChosen(id);
  };
  const remove = () => {
    bench.commit({ network: { ...network, scenarios: network.scenarios.filter((s) => s.id !== chosen) }, studies: { ...studies, cases: studies.cases.map((c) => (c.scenario_id === chosen ? { ...c, scenario_id: null } : c)) } });
    setChosen("");
  };
  const found = element ? find(network, element) : null, options = found ? [...OPERATING[found.key]!, "out_of_service"] : [];
  const spec: Field | undefined = found ? fieldsOf(classOf(found.key).def).find((f) => f.key === field) : undefined;
  const value = spec ? parseField(spec, text) : undefined;
  const lines = [...new Set(network.scenarios.flatMap((s) => s.overrides.flatMap((o: any) => Object.keys(o.fields).map((f) => `${o.element_id}|${f}`))))].sort();
  return (
    <Modal wide title="Operating scenarios" onClose={close} actions={<Done />}>
      <p className="note">A scenario stores only what differs from the base data. Each column shows the value in use and marks where it comes from.</p>
      <div className="bar"><label>Scenario <select value={chosen} onChange={(e) => setChosen(e.target.value)}><option value="">Choose</option>{network.scenarios.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <button onClick={() => add()}>New</button><button disabled={!scenario} onClick={() => add(scenario)}>Copy</button><button disabled={!scenario} onClick={remove}>Delete</button>
        {scenario && <label>Name <input value={scenario.name} onChange={(e) => e.target.value && bench.commit({ network: { ...network, scenarios: network.scenarios.map((s) => (s.id === chosen ? { ...s, name: e.target.value } : s)) } })} /></label>}</div>
      {scenario && <fieldset><legend>Change in {scenario.name}</legend><div className="bar">
        <label>Element <select value={element} onChange={(e) => { setElement(e.target.value); setField(""); setText(""); }}><option value="">Choose</option>{CLASSES.map((c) => <optgroup key={c.key} label={c.label}>{rowsOf(network, c.key).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</optgroup>)}</select></label>
        <label>Field <select value={field} disabled={!found} onChange={(e) => { setField(e.target.value); setText(""); }}><option value="">Choose</option>{options.map((f) => <option key={f} value={f}>{labelOf(f)}{unitOf(f) ? ` (${unitOf(f)})` : ""}</option>)}</select></label>
        {spec?.kind === "boolean" ? <label>Value <select value={text} onChange={(e) => setText(e.target.value)}><option value="">Choose</option><option value="true">{field === "closed" ? "closed" : "yes"}</option><option value="false">{field === "closed" ? "open" : "no"}</option></select></label> : <label>Value <input value={text} disabled={!spec} onChange={(e) => setText(e.target.value)} /></label>}
        <button disabled={!spec || value === undefined || value instanceof Error} onClick={() => { bench.commit({ network: setOverride(network, chosen, element, field, value) }); setText(""); }}>Set</button>
        {value instanceof Error && <span className="error" role="alert">Error: {value.message}</span>}</div></fieldset>}
      {lines.length > 0 && <table><caption>Comparison</caption><thead><tr><th>Element</th><th>Field</th><th>Base data</th>{network.scenarios.map((s) => <th key={s.id}>{s.name}</th>)}</tr></thead><tbody>{lines.map((line) => {
        const [id, f] = line.split("|") as [string, string];
        return <tr key={line}><td>{id}</td><td>{labelOf(f)}</td><td>{String(find(network, id)?.row[f] ?? "not set")}</td>{network.scenarios.map((s) => {
          const own = s.overrides.find((o: any) => o.element_id === id)?.fields;
          return <td key={s.id}>{own && f in own ? <><b>{String(own[f])}</b> (scenario) <button className="plain" aria-label={`Remove ${f} of ${id} from ${s.name}`} onClick={() => bench.commit({ network: setOverride(network, s.id, id, f, undefined) })}>x</button></> : <span className="note">{String(find(network, id)?.row[f] ?? "not set")} (base)</span>}</td>;
        })}</tr>;
      })}</tbody></table>}
    </Modal>
  );
}

type Option = { key: string; label: string; help: string; kind: "number" | "integer" | "bool" | "choice"; options?: [string, string][]; nullable?: boolean; fallback?: number };
/** Defaults and their sources are those of the load flow command contract. */
export const OPTIONS: Record<"basic" | "advanced" | "iteration", Option[]> = {
  basic: [
    { key: "consider_q_limits", label: "Consider reactive power limits", kind: "bool", help: "A machine at Qmin or Qmax stops holding its voltage." },
    { key: "automatic_tap_adjustment", label: "Automatic tap adjustment", kind: "choice", options: [["off", "Off"], ["stepped", "Stepped"], ["continuous", "Exact, then the nearest step"]], help: "For transformers with a tap controller. Stepped moves one step at a time into the band. Exact calculates the position for the setpoint and rounds it. A regulator without steps is always exact." },
    { key: "automatic_shunt_adjustment", label: "Automatic shunt adjustment", kind: "bool", help: "Switches one step of a capacitor or reactor bank at a time, once the transformers are at rest." },
    { key: "load_voltage_dependency", label: "Consider voltage dependency of loads", kind: "bool", help: "Off treats every load as constant power." },
  ],
  advanced: [
    { key: "initialization", label: "Initialisation", kind: "choice", options: [["flat_start", "Flat start"], ["from_previous", "From previous result (not built yet)"]], help: "Flat start uses 1 pu, setpoints and transformer phase shifts." },
    { key: "distributed_slack", label: "Active power balancing", kind: "choice", options: [["none", "By the reference source"], ["by_generation", "Shared by generation"], ["by_load", "Shared by load"]], help: "Sharing needs a Newton-Raphson method." },
    { key: "nr_max_voltage_step_pu", label: "Largest Newton-Raphson voltage step (pu)", kind: "number", nullable: true, help: "Empty means no cap, the contract default." },
    { key: "fd_angle_cap_rad", label: "Fast-decoupled angle cap (rad)", kind: "number", fallback: 0.4, help: "Default 0.4. Source: plan WP-3.5, step 3." },
    { key: "fd_voltage_cap_pu", label: "Fast-decoupled voltage cap (pu)", kind: "number", fallback: 0.3, help: "Default 0.3. Source: plan WP-3.5, step 3." },
  ],
  iteration: [
    { key: "tolerance_mva", label: "Largest power mismatch (MVA)", kind: "number", fallback: 0.001, help: "Default 0.001 MW/Mvar, the documented ETAP criterion (plan WP-3.5, step 3)." },
    { key: "max_iterations_inner", label: "Solver iterations", kind: "integer", fallback: 25, help: "Default 25. Gauss-Seidel needs far more, 2000 when left empty." },
    { key: "max_iterations_outer", label: "Control iterations", kind: "integer", fallback: 20, help: "Default 20. Counts reactive limit, tap and bank actions." },
    { key: "gs_acceleration", label: "Gauss-Seidel acceleration", kind: "number", fallback: 1.47, help: "Default 1.47, between 0 and 2. Source: plan WP-3.5, step 3." },
  ],
};
const METHOD_NAMES: Record<string, string> = { ac_newton_raphson: "AC, Newton-Raphson", ac_newton_raphson_current: "AC, Newton-Raphson (current equations)", ac_gauss_seidel: "AC, Gauss-Seidel", ac_fast_decoupled_xb: "AC, fast-decoupled XB", ac_fast_decoupled_bx: "AC, fast-decoupled BX", dc: "DC, linear" };
export const newLoadFlow = (id: string): Row => ({ schema_version: "1.0.0", id, method: "ac_newton_raphson", initialization: "flat_start", tolerance_mva: 0.001, consider_q_limits: true, automatic_tap_adjustment: "off", automatic_shunt_adjustment: false, load_voltage_dependency: true, distributed_slack: "none" }) as unknown as Row;

export function storeCommand(command: Record<string, any>) {
  const { studies } = bench.state.doc!, active = bench.activeCase!;
  const known = studies.commands.some((c) => c.id === command.id);
  bench.setStudies({ ...studies, commands: known ? studies.commands.map((c) => (c.id === command.id ? command : c)) : [...studies.commands, command],
    cases: studies.cases.map((c) => (c.id === active.id && !c.command_ids.includes(command.id) ? { ...c, command_ids: [...c.command_ids, command.id] } : c)) }, { dialog: null });
}

export function LoadFlowDialog() {
  const { state } = useBench(), [draft, setDraft] = useState<Record<string, any>>(() => bench.command("load_flow") ?? newLoadFlow(freshId(new Set(state.doc!.studies.commands.map((c) => c.id)), "load-flow")));
  const [page, setPage] = useState<"basic" | "advanced" | "iteration">("basic"), [errors, setErrors] = useState<Record<string, string>>({});
  const put = (o: Option, text: string | boolean) => {
    if (typeof text === "boolean" || o.kind === "choice") { setDraft({ ...draft, [o.key]: text }); return; }
    const value = parseField({ kind: o.kind as "number", options: [] }, text), bad = value instanceof Error ? value.message : typeof value === "number" && value <= 0 ? "Enter a value above zero" : "";
    setErrors(({ [o.key]: _, ...rest }) => (bad ? { ...rest, [o.key]: bad } : rest));
    if (bad) return;
    const { [o.key]: _, ...rest } = draft;
    setDraft(value === undefined ? (o.nullable ? { ...rest, [o.key]: null } : rest) : { ...rest, [o.key]: value });
  };
  const method = state.methods.find((m) => m.method === draft.method), bad = Object.keys(errors).length > 0;
  const accept = (run: boolean) => { storeCommand(draft); if (run) void bench.run("load_flow"); };
  return (
    <Modal title="Load flow calculation" onClose={close} actions={<><button onClick={close}>Cancel</button><button disabled={bad} onClick={() => accept(false)}>OK</button><button className="primary" disabled={bad || !!state.running} onClick={() => accept(true)}>Execute</button></>}>
      <Tabs label="Load flow pages" value={page} onChange={setPage} tabs={[["basic", "Basic Options"], ["advanced", "Advanced Options"], ["iteration", "Iteration Control"]]} />
      <div role="tabpanel" className="page">
        {page === "basic" && <div className="option"><label htmlFor="method">Calculation method</label><select id="method" value={draft.method} onChange={(e) => setDraft({ ...draft, method: e.target.value })}>{state.methods.map((m) => <option key={m.method} value={m.method}>{METHOD_NAMES[m.method]}{m.engine ? "" : " (not built yet)"}</option>)}</select><small>{method?.engine ? `Solved by ${method.engine}.` : method?.reason}</small></div>}
        {OPTIONS[page].map((o) => <div className="option" key={o.key}>
          {o.kind === "bool" ? <label className="check"><input type="checkbox" checked={draft[o.key] === true} onChange={(e) => put(o, e.target.checked)} /> {o.label}</label> : <><label htmlFor={o.key}>{o.label}</label>
            {o.kind === "choice" ? <select id={o.key} value={draft[o.key]} onChange={(e) => put(o, e.target.value)}>{o.options!.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
              : <input id={o.key} inputMode="decimal" defaultValue={draft[o.key] ?? ""} placeholder={o.fallback === undefined ? "no cap" : String(o.fallback)} aria-invalid={!!errors[o.key]} onChange={(e) => put(o, e.target.value)} />}</>}
          <small>{errors[o.key] ? `Error: ${errors[o.key]}` : o.help}</small></div>)}
      </div>
    </Modal>
  );
}

const OUTAGES: [string, string][] = [["lines", "Lines and cables"], ["transformers_2w", "Two-winding transformers"], ["transformers_3w", "Three-winding transformers"], ["series_reactors", "Series reactors"], ["synchronous_machines", "Synchronous machines"], ["static_generators", "Static generators"]];
export function ContingencyDialog() {
  const { state } = useBench(), flow = bench.command("load_flow");
  const [draft, setDraft] = useState<Record<string, any>>(() => bench.command("contingency") ?? { schema_version: "1.0.0", id: freshId(new Set(state.doc!.studies.commands.map((c) => c.id)), "contingency"), load_flow: flow, n_minus_1: ["lines", "transformers_2w"], groups: [], monitored_element_ids: null, limits: { loading_percent: 100, v_min_pu: 0.95, v_max_pu: 1.05 }, screening: "full_ac" });
  const [text, setText] = useState<Record<string, string>>({ loading_percent: String(draft.limits.loading_percent), v_min_pu: String(draft.limits.v_min_pu), v_max_pu: String(draft.limits.v_max_pu), ac_count: String(draft.ac_count ?? 10) });
  const [groups, setGroups] = useState<string>(draft.groups.map((g: any) => `${g.id}: ${g.element_ids.join(", ")}`).join("\n"));
  const numbers = Object.fromEntries(Object.entries(text).map(([k, v]) => [k, parseField({ kind: k === "ac_count" ? "integer" : "number", options: [] }, v)]));
  const parsed = groups.split("\n").filter((l) => l.trim()).map((l) => { const [id, ids] = l.split(":"); return { id: id!.trim(), element_ids: (ids ?? "").split(",").map((x) => x.trim()).filter(Boolean) }; });
  const unknown = parsed.flatMap((g) => g.element_ids).filter((id) => !find(state.doc!.network, id));
  const problem = !flow ? "Set up the load flow first; every outage is solved with it." : Object.values(numbers).some((v) => typeof v !== "number" || v <= 0) ? "Limits need numbers above zero." : parsed.some((g) => !g.id || !g.element_ids.length) ? "Write each group as name: element, element" : unknown.length ? `Unknown element ${unknown.join(", ")}` : !draft.n_minus_1.length && !parsed.length ? "Choose at least one outage." : "";
  const accept = (run: boolean) => {
    const { ac_count: _, ...rest } = draft, { ac_count, ...limits } = numbers;
    storeCommand({ ...rest, load_flow: flow, groups: parsed, limits, ...(draft.screening === "dc_screen_then_ac" ? { ac_count } : {}) });
    if (run) void bench.run("contingency");
  };
  return (
    <Modal title="Contingency analysis" onClose={close} actions={<><button onClick={close}>Cancel</button><button disabled={!!problem} onClick={() => accept(false)}>OK</button><button className="primary" disabled={!!problem || !!state.running} onClick={() => accept(true)}>Execute</button></>}>
      <fieldset><legend>N-1: take out one at a time</legend>{OUTAGES.map(([k, t]) => <label key={k} className="check"><input type="checkbox" checked={draft.n_minus_1.includes(k)} onChange={(e) => setDraft({ ...draft, n_minus_1: e.target.checked ? [...draft.n_minus_1, k] : draft.n_minus_1.filter((x: string) => x !== k) })} /> {t} ({rowsOf(state.doc!.network, k).length})</label>)}</fieldset>
      <div className="option"><label htmlFor="groups">Outage groups, one per line</label><textarea id="groups" rows={3} value={groups} placeholder="both-feeders: F1, F2" onChange={(e) => setGroups(e.target.value)} /><small>Elements of one group are lost together.</small></div>
      <fieldset><legend>Limits</legend>{([["loading_percent", "Loading (%)"], ["v_min_pu", "Lowest voltage (pu)"], ["v_max_pu", "Highest voltage (pu)"]] as const).map(([k, t]) => <label key={k}>{t} <input inputMode="decimal" size={6} value={text[k]} onChange={(e) => setText({ ...text, [k]: e.target.value })} /></label>)}<small>Limits stored on a terminal take priority.</small></fieldset>
      <div className="option"><label htmlFor="screening">Method</label><select id="screening" value={draft.screening} onChange={(e) => setDraft({ ...draft, screening: e.target.value })}><option value="full_ac">Full AC for every outage</option><option value="dc_screen_then_ac">Rank with DC, then AC for the worst</option></select>
        {draft.screening === "dc_screen_then_ac" && <label>AC solutions <input inputMode="numeric" size={5} value={text.ac_count} onChange={(e) => setText({ ...text, ac_count: e.target.value })} /></label>}<small>Uses the load flow settings of this study case{flow ? ` (${METHOD_NAMES[flow.method]})` : ""}. Outages not solved with AC are listed as not evaluated.</small></div>
      {problem && <p className="error" role="alert">Error: {problem}</p>}
    </Modal>
  );
}
