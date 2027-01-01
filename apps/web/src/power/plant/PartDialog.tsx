/** One relay or one fault of the protection study, opened from the drawing. */
import { useState } from "react";
import { Modal } from "../dialogs/Modal";
import { classOf, find, freshId, rowsOf, type Row } from "../model";
import { bench, useBench } from "../store";
import { storeCommand } from "../studycase/StudyDialogs";
import { inner, newCommand, problem, SCHEMAS, type Spec } from "./commands";
import { Input } from "./PlantDialog";

export type Part = { kind: "relay" | "fault"; row: Record<string, unknown>; isNew: boolean };
const LIST = { relay: "devices", fault: "faults" } as const, WORD = { relay: "Relay", fault: "Fault" } as const;
const specOf = (kind: Part["kind"]) => SCHEMAS.protection.properties[LIST[kind]].items as Spec;
const taken = () => new Set<string>(bench.state.doc!.studies.commands.map((c) => c.id));

/** The protection command of the active study case, or a new one that still needs its margin. */
export const protection = (): Row => (bench.command("protection") as Row | undefined) ?? newCommand("protection", freshId(taken(), "protection"), bench.state.doc!.network);
const number = (rows: Row[], word: string) => { let n = 1; while (rows.some((r) => r.id === `${word}-${n}`)) n += 1; return n; };

export function newRelay(element_id: string, side: string | undefined): Part {
  const n = number(protection().devices, "device"), at = find(bench.state.doc!.network, element_id)?.row.name ?? element_id;
  return { kind: "relay", isNew: true, row: { id: `device-${n}`, name: `Relay ${at}${side && side !== "bus" ? ` ${side.toUpperCase()}` : ""}`, element_id, side, curve: undefined, pickup_a: undefined, time_setting: undefined, instantaneous_a: null, breaker_s: undefined, earth: null } };
}
export function newFault(element_id: string, line: boolean): Part {
  const n = number(protection().faults ?? [], "fault"), at = find(bench.state.doc!.network, element_id)?.row.name ?? element_id;
  return { kind: "fault", isNew: true, row: { id: `fault-${n}`, name: `Fault at ${at}`, element_id, position_percent: line ? 50 : null, fault_type: "three_phase", fault_r_ohm: 0 } };
}

export function PartDialog({ part }: { part: Part }) {
  const { state } = useBench(), network = state.doc!.network, [command, setCommand] = useState(protection), [row, setRow] = useState(part.row);
  const spec = specOf(part.kind), fields = Object.entries(spec.properties as Record<string, Spec>), earth = row.earth as Record<string, unknown> | null | undefined;
  const asksMargin = bench.command("protection") === undefined, margin = SCHEMAS.protection.properties.margin_s as Spec;
  const line = rowsOf(network, "lines").some((l) => l.id === row.element_id), others = (command[LIST[part.kind]] ?? []) as Row[];
  const shown = fields.filter(([k, s]) => k !== "id" && inner(s).type !== "object" && (k !== "position_percent" || line));
  const earthFields = Object.entries((spec.properties.earth ? inner(spec.properties.earth).properties : {}) as Record<string, Spec>);
  const wrong = [
    ...shown.map(([k, s]) => problem(k, s, row[k])), ...(earth ? earthFields.map(([k, s]) => problem(k, s, earth[k])) : []), asksMargin ? problem("margin_s", margin, command.margin_s) : "",
  ].filter(Boolean), clash = [[row, "phase"], [earth, "earth"]].flatMap(([r, word]: any) => (r?.instantaneous_a != null && r.instantaneous_a < r.pickup_a ? [`The instantaneous ${word} element is below its setting`] : []));
  if (line && row.position_percent === null) wrong.push("Needed");
  const close = () => bench.set({ dialog: null });
  const store = (rows: Row[]) => {
    const next = { ...command, [LIST[part.kind]]: rows };
    // A pair needs both of its relays, so it goes with the one that is deleted.
    if (part.kind === "relay") next.pairs = (next.pairs as Row[]).filter((p) => [p.primary_id, p.backup_id].every((id) => rows.some((r) => r.id === id)));
    storeCommand(next);
  };
  const accept = (run: boolean) => {
    const clean = { ...row, ...(part.kind === "fault" && !line ? { position_percent: null } : {}) } as Row;
    store(part.isNew ? [...others, clean] : others.map((r) => (r.id === clean.id ? clean : r)));
    if (part.kind === "fault") bench.set({ faultId: clean.id });
    if (run) void bench.run("protection");
  };
  const last = part.kind === "relay" && others.length === 1, bad = wrong.length > 0 || clash.length > 0;
  return (
    <Modal title={`${WORD[part.kind]} ${row.name || ""}`} onClose={close} actions={<>
      {!part.isNew && <button disabled={last} title={last ? "The study needs at least one relay" : undefined} onClick={() => store(others.filter((r) => r.id !== row.id))}>Delete</button>}
      <button onClick={close}>Cancel</button><button disabled={bad} onClick={() => accept(false)}>OK</button>
      {part.kind === "fault" && <button className="primary" disabled={bad || !!state.running} onClick={() => accept(true)}>Execute</button>}</>}>
      <p className="note">{part.kind === "relay" ? "It measures at one end of the element and opens the breaker there." : "The study works out which relay trips first, second and third."}</p>
      <div className="grid">{shown.map(([k, s]) => <Input key={k} name={k} spec={s} value={row[k]} network={network} command={command} row={row}
        onChange={(v) => setRow((r) => ({ ...r, [k]: v, ...(k === "element_id" ? (part.kind === "fault" ? { position_percent: rowsOf(network, "lines").some((l) => l.id === v) ? r.position_percent ?? 50 : null } : { side: undefined }) : {}) }))} />)}</div>
      {part.kind === "relay" && <fieldset><legend>Earth fault</legend>
        <label className="check"><input type="checkbox" checked={!!earth} onChange={(e) => setRow((r) => ({ ...r, earth: e.target.checked ? { curve: r.curve, pickup_a: undefined, time_setting: undefined, instantaneous_a: null } : null }))} /> Earth element, measures the residual current 3 I0</label>
        {earth && <div className="grid">{earthFields.map(([k, s]) => <Input key={k} name={k} shown="earth" spec={s} value={earth[k]} network={network} command={command} row={row} onChange={(v) => setRow((r) => ({ ...r, earth: { ...(r.earth as object), [k]: v } }))} />)}</div>}</fieldset>}
      {asksMargin && <div className="grid"><Input name="margin_s" spec={margin} value={command.margin_s} network={network} command={command} onChange={(v) => setCommand((c) => ({ ...c, margin_s: v }))} /></div>}
      {bad && <p className="note" role="status">{clash.length ? clash.join(". ") : "Fields marked * still need a value."}</p>}
    </Modal>
  );
}
/** Can a relay measure the current of this kind of element? */
export const takesRelay = (kind: string) => classOf(kind).sides.length > 0 && !["loads", "shunts", "earthing_transformers"].includes(kind);
