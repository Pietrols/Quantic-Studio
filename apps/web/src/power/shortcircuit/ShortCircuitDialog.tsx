import { useState } from "react";
import { Modal } from "../dialogs/Modal";
import { freshId, parseField, rowsOf } from "../model";
import { bench, useBench } from "../store";
import { storeCommand } from "../studycase/StudyDialogs";

export const FAULT_TYPES: Record<string, string> = { three_phase: "Three-phase", phase_to_phase: "Phase-to-phase", phase_to_earth: "Phase-to-earth", two_phase_to_earth: "Two-phase-to-earth" };
const NUMBERS = [["voltage_pu", "Voltage before the fault (pu)", "1 is the nominal voltage. A higher value gives a higher current."], ["fault_r_ohm", "Fault resistance (ohm)", "0 is a direct contact."], ["fault_x_ohm", "Fault reactance (ohm)", ""]] as const;

export function ShortCircuitDialog() {
  const { state } = useBench(), { network, studies } = state.doc!;
  const [draft, setDraft] = useState<Record<string, any>>(() => bench.command("short_circuit") ?? { schema_version: "1.0.0", id: freshId(new Set(studies.commands.map((c) => c.id)), "short-circuit"), method: "classical_no_load", fault_type: "three_phase", case: "max", voltage_pu: 1, terminal_ids: null });
  const [text, setText] = useState<Record<string, string>>({ voltage_pu: String(draft.voltage_pu), fault_r_ohm: String(draft.fault_r_ohm ?? 0), fault_x_ohm: String(draft.fault_x_ohm ?? 0) });
  const terminals = rowsOf(network, "terminals"), marked = state.selection.filter((id) => terminals.some((t) => t.id === id));
  const values = Object.fromEntries(Object.entries(text).map(([k, v]) => [k, parseField({ kind: "number", options: [] }, v)]));
  const wrong = (key: string) => (typeof values[key] !== "number" ? "Enter a number" : key === "voltage_pu" && (values[key] as number) <= 0 ? "Enter a value above zero" : key === "fault_r_ohm" && (values[key] as number) < 0 ? "A resistance cannot be negative" : "");
  const places: string[] | null = draft.terminal_ids, bad = NUMBERS.some(([k]) => wrong(k)) || places?.length === 0;
  const accept = (run: boolean) => { storeCommand({ ...draft, ...values }); if (run) void bench.run("short_circuit"); };
  const toggle = (id: string) => setDraft({ ...draft, terminal_ids: places!.includes(id) ? places!.filter((x) => x !== id) : [...places!, id] });
  return (
    <Modal title="Short circuit" onClose={() => bench.set({ dialog: null })} actions={<><button onClick={() => bench.set({ dialog: null })}>Cancel</button><button disabled={bad} onClick={() => accept(false)}>OK</button><button className="primary" disabled={bad || !!state.running} onClick={() => accept(true)}>Execute</button></>}>
      <p className="note">Classical method with sequence networks. This is not an IEC 60909 study: it gives no peak, breaking or thermal current.</p>
      <div className="option"><label htmlFor="fault-type">Fault type</label><select id="fault-type" value={draft.fault_type} onChange={(e) => setDraft({ ...draft, fault_type: e.target.value })}>{Object.entries(FAULT_TYPES).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
        <small>{draft.fault_type.endsWith("earth") ? "Needs the zero-sequence data and star points that the fault can see. A missing value stops the study and is named." : "Star points and zero-sequence data are not needed."}</small></div>
      <div className="option"><label htmlFor="fault-case">Current</label><select id="fault-case" value={draft.case} onChange={(e) => setDraft({ ...draft, case: e.target.value })}><option value="max">Maximum, with motors and converters</option><option value="min">Minimum, without motors and converters</option></select><small>Uses the maximum or minimum fault level of the external grids.</small></div>
      {NUMBERS.map(([k, label, help]) => <div key={k} className="option"><label htmlFor={k}>{label}</label><input id={k} inputMode="decimal" value={text[k]} aria-invalid={!!wrong(k)} onChange={(e) => setText({ ...text, [k]: e.target.value })} /><small>{wrong(k) ? `Error: ${wrong(k)}` : help}</small></div>)}
      <fieldset><legend>Fault places, one at a time</legend>
        <label className="check"><input type="radio" name="places" checked={places === null} onChange={() => setDraft({ ...draft, terminal_ids: null })} /> Every terminal ({terminals.length})</label>
        <label className="check"><input type="radio" name="places" checked={places !== null} onChange={() => setDraft({ ...draft, terminal_ids: marked })} /> Chosen terminals{marked.length && places === null ? ` (${marked.length} selected on the diagram)` : ""}</label>
        {places !== null && <div className="places">{terminals.map((t) => <label key={t.id} className="check"><input type="checkbox" checked={places.includes(t.id)} onChange={() => toggle(t.id)} /> {t.name} ({t.nominal_kv} kV)</label>)}</div>}
        {places?.length === 0 && <small className="error">Error: choose at least one terminal</small>}</fieldset>
    </Modal>
  );
}
