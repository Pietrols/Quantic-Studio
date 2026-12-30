import { useState } from "react";
import { Modal } from "../dialogs/Modal";
import { freshId, parseField, rowsOf } from "../model";
import { bench, useBench } from "../store";
import { storeCommand } from "../studycase/StudyDialogs";

export const FAULT_TYPES: Record<string, string> = { three_phase: "Three-phase", phase_to_phase: "Phase-to-phase", phase_to_earth: "Phase-to-earth", two_phase_to_earth: "Two-phase-to-earth" };
const CLASSIC = [["voltage_pu", "Voltage before the fault (pu)", "1 is the nominal voltage. A higher value gives a higher current."]] as const;
const IEC = [["duration_s", "Duration of the short circuit (s)", "For the thermal equivalent current Ith."]] as const;
const COMMON = [["fault_r_ohm", "Fault resistance (ohm)", "0 is a direct contact."], ["fault_x_ohm", "Fault reactance (ohm)", ""]] as const;

export function ShortCircuitDialog() {
  const { state } = useBench(), { network, studies } = state.doc!;
  const [draft, setDraft] = useState<Record<string, any>>(() => bench.command("short_circuit") ?? { schema_version: "1.0.0", id: freshId(new Set(studies.commands.map((c) => c.id)), "short-circuit"), method: "iec60909", fault_type: "three_phase", case: "max", lv_tolerance_percent: 10, lv_correction_c_max: 1.05, t_min_s: 0.1, duration_s: 1, terminal_ids: null });
  const iec = draft.method === "iec60909", NUMBERS = [...(iec ? IEC : CLASSIC), ...COMMON];
  const [text, setText] = useState<Record<string, string>>({ voltage_pu: String(draft.voltage_pu ?? 1), duration_s: String(draft.duration_s ?? 1), fault_r_ohm: String(draft.fault_r_ohm ?? 0), fault_x_ohm: String(draft.fault_x_ohm ?? 0) });
  const terminals = rowsOf(network, "terminals"), marked = state.selection.filter((id) => terminals.some((t) => t.id === id));
  const values = Object.fromEntries(Object.entries(text).map(([k, v]) => [k, parseField({ kind: "number", options: [] }, v)]));
  const wrong = (key: string) => (typeof values[key] !== "number" ? "Enter a number" : ["voltage_pu", "duration_s"].includes(key) && (values[key] as number) <= 0 ? "Enter a value above zero" : key === "fault_r_ohm" && (values[key] as number) < 0 ? "A resistance cannot be negative" : "");
  const places: string[] | null = draft.terminal_ids, bad = NUMBERS.some(([k]) => wrong(k)) || places?.length === 0;
  const accept = (run: boolean) => {
    // Each method stores its own settings only, as the contract asks.
    const { voltage_pu, duration_s, lv_tolerance_percent = 10, lv_correction_c_max, t_min_s = 0.1, ...rest } = { ...draft, ...values } as Record<string, any>;
    storeCommand(iec ? { ...rest, lv_tolerance_percent, ...(lv_correction_c_max ? { lv_correction_c_max } : {}), t_min_s, duration_s } : { ...rest, voltage_pu }); if (run) void bench.run("short_circuit");
  };
  const toggle = (id: string) => setDraft({ ...draft, terminal_ids: places!.includes(id) ? places!.filter((x) => x !== id) : [...places!, id] });
  return (
    <Modal title="Short circuit" onClose={() => bench.set({ dialog: null })} actions={<><button onClick={() => bench.set({ dialog: null })}>Cancel</button><button disabled={bad} onClick={() => accept(false)}>OK</button><button className="primary" disabled={bad || !!state.running} onClick={() => accept(true)}>Execute</button></>}>
      <div className="option"><label htmlFor="fault-method">Method</label><select id="fault-method" value={draft.method} onChange={(e) => setDraft({ ...draft, method: e.target.value, ...(e.target.value === "iec60909" && !iec ? { lv_correction_c_max: 1.05 } : {}) })}><option value="iec60909">IEC 60909</option><option value="classical_no_load">Classical, no load</option></select>
        <small>{iec ? "Voltage factor c and corrected impedances, with peak, breaking, steady-state and thermal current. Factors come from textbooks; the standard itself was not used." : "Chosen voltage and uncorrected impedances. Gives the initial current only: no peak, breaking or thermal current."}</small></div>
      <div className="option"><label htmlFor="fault-type">Fault type</label><select id="fault-type" value={draft.fault_type} onChange={(e) => setDraft({ ...draft, fault_type: e.target.value })}>{Object.entries(FAULT_TYPES).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
        <small>{draft.fault_type.endsWith("earth") ? "Needs the zero-sequence data and star points that the fault can see. A missing value stops the study and is named." : "Star points and zero-sequence data are not needed."}</small></div>
      <div className="option"><label htmlFor="fault-case">Current</label><select id="fault-case" value={draft.case} onChange={(e) => setDraft({ ...draft, case: e.target.value })}><option value="max">Maximum, with motors and converters</option><option value="min">Minimum, without motors and converters</option></select><small>Uses the maximum or minimum fault level of the external grids.</small></div>
      {iec && <><div className="option"><label htmlFor="tolerance">Low-voltage tolerance</label><select id="tolerance" value={draft.lv_tolerance_percent ?? 10} onChange={(e) => setDraft({ ...draft, lv_tolerance_percent: Number(e.target.value) })}><option value={6}>6 % (c = 1.05)</option><option value={10}>10 % (c = 1.10)</option></select><small>Used up to 1 kV for the maximum current.</small></div>
        <div className="option"><label htmlFor="correction">c in the corrections up to 1 kV</label><select id="correction" value={draft.lv_correction_c_max ?? ""} onChange={(e) => setDraft({ ...draft, lv_correction_c_max: Number(e.target.value) || undefined })}><option value={1.05}>1.05, gives the higher current</option><option value="">As the tolerance above</option></select><small>For the factor KT of a transformer that feeds low voltage. Programs differ here: some use 1.05 whatever the tolerance.</small></div>
        <div className="option"><label htmlFor="t-min">Minimum time delay</label><select id="t-min" value={draft.t_min_s ?? 0.1} onChange={(e) => setDraft({ ...draft, t_min_s: Number(e.target.value) })}><option value={0.02}>0.02 s</option><option value={0.05}>0.05 s</option><option value={0.1}>0.10 s</option><option value={0.25}>0.25 s or longer</option></select><small>From the start of the fault until the first breaker contact opens. It decides the breaking current Ib.</small></div></>}
      {NUMBERS.map(([k, label, help]) => <div key={k} className="option"><label htmlFor={k}>{label}</label><input id={k} inputMode="decimal" value={text[k]} aria-invalid={!!wrong(k)} onChange={(e) => setText({ ...text, [k]: e.target.value })} /><small>{wrong(k) ? `Error: ${wrong(k)}` : help}</small></div>)}
      <fieldset><legend>Fault places, one at a time</legend>
        <label className="check"><input type="radio" name="places" checked={places === null} onChange={() => setDraft({ ...draft, terminal_ids: null })} /> Every terminal ({terminals.length})</label>
        <label className="check"><input type="radio" name="places" checked={places !== null} onChange={() => setDraft({ ...draft, terminal_ids: marked })} /> Chosen terminals{marked.length && places === null ? ` (${marked.length} selected on the diagram)` : ""}</label>
        {places !== null && <div className="places">{terminals.map((t) => <label key={t.id} className="check"><input type="checkbox" checked={places.includes(t.id)} onChange={() => toggle(t.id)} /> {t.name} ({t.nominal_kv} kV)</label>)}</div>}
        {places?.length === 0 && <small className="error">Error: choose at least one terminal</small>}</fieldset>
    </Modal>
  );
}
