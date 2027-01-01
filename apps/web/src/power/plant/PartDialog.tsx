/** One relay or one fault of the protection study, opened from the drawing. */
import { useState } from "react";
import { Modal } from "../dialogs/Modal";
import { classOf, find, freshId, rowsOf, type Row } from "../model";
import { bench, useBench } from "../store";
import { storeCommand } from "../studycase/StudyDialogs";
import { inner, newCommand, problem, relayConflicts, SCHEMAS, type Spec } from "./commands";
import { Direction, directionProblems } from "./Direction";
import { Distance, distanceProblems } from "./Distance";
import { Input } from "./PlantDialog";

export type Part = { kind: "relay" | "fault" | "zone"; row: Record<string, unknown>; isNew: boolean };
const LIST = { relay: "devices", fault: "faults", zone: "differentials" } as const, WORD = { relay: "Relay", fault: "Fault", zone: "Differential zone" } as const;
const ABOUT = { relay: "It measures at one end of the element and opens the breaker there.", fault: "The study works out which relay trips first, second and third.", zone: "It adds up the currents at all ends. What does not come out again flows into a fault inside, and then every end opens. Choose the slopes for the errors of your current transformers and the range of the tap changer." };
const CURRENT = ["curve", "pickup_a", "time_setting", "instantaneous_a", "points", "clearing_points"], DRAWN = ["points", "clearing_points"];
/** The fields that belong to the chosen kind of curve. Only the instantaneous element and the slow edge may stay empty. */
const curveFields = (properties: Record<string, Spec>, curve: unknown) => CURRENT.filter((k) => k in properties && (k === "curve" || DRAWN.includes(k) === (curve === "points"))).map((k) => [k, ["instantaneous_a", "clearing_points"].includes(k) ? properties[k] : inner(properties[k]!)] as [string, Spec]);
/** Another kind of curve asks for other numbers; the old ones must not stay behind unseen. */
const withCurve = (stage: Record<string, unknown>, curve: unknown) => { const drawn = curve === "points", was = stage.curve === "points"; const { points, clearing_points, ...rest } = stage;
  return drawn === was ? { ...stage, curve } : drawn ? { ...rest, curve, pickup_a: null, time_setting: null, instantaneous_a: null, points: undefined, clearing_points: null } : { ...rest, curve, pickup_a: undefined, time_setting: undefined, instantaneous_a: null }; };
const specOf = (kind: Part["kind"]) => SCHEMAS.protection.properties[LIST[kind]].items as Spec;
const taken = () => new Set<string>(bench.state.doc!.studies.commands.map((c) => c.id));

/** The protection command of the active study case, or a new one that still needs its margin. */
export const protection = (): Row => (bench.command("protection") as Row | undefined) ?? newCommand("protection", freshId(taken(), "protection"), bench.state.doc!.network);
const number = (rows: Row[], word: string) => { let n = 1; while (rows.some((r) => r.id === `${word}-${n}`)) n += 1; return n; };

export function newRelay(element_id: string, side: string | undefined): Part {
  const n = number(protection().devices, "device"), at = find(bench.state.doc!.network, element_id)?.row.name ?? element_id;
  return { kind: "relay", isNew: true, row: { id: `device-${n}`, name: `Relay ${at}${side && side !== "bus" ? ` ${side.toUpperCase()}` : ""}`, element_id, side, curve: undefined, pickup_a: undefined, time_setting: undefined, instantaneous_a: null, breaker_s: undefined, earth: null, distance: null } };
}
export function newZone(element_id: string): Part {
  const n = number(protection().differentials ?? [], "zone"), at = find(bench.state.doc!.network, element_id)?.row.name ?? element_id;
  return { kind: "zone", isNew: true, row: { id: `zone-${n}`, name: `Differential ${at}`, element_id, pickup_a: undefined, slope_1_percent: undefined, corner_a: undefined, slope_2_percent: undefined, time_s: undefined, breaker_s: undefined } };
}
export function newFault(element_id: string, line: boolean, side?: string): Part {
  const n = number(protection().faults ?? [], "fault"), at = find(bench.state.doc!.network, element_id)?.row.name ?? element_id;
  return { kind: "fault", isNew: true, row: { id: `fault-${n}`, name: `Fault at ${at}`, element_id, position_percent: line ? 50 : null, ...(side ? { side } : {}), fault_type: "three_phase", fault_r_ohm: 0 } };
}

export function PartDialog({ part }: { part: Part }) {
  const { state } = useBench(), network = state.doc!.network, [command, setCommand] = useState(protection), [row, setRow] = useState(part.row);
  const spec = specOf(part.kind), fields = Object.entries(spec.properties as Record<string, Spec>), earth = row.earth as Record<string, unknown> | null | undefined;
  const asksMargin = bench.command("protection") === undefined, margin = SCHEMAS.protection.properties.margin_s as Spec;
  const line = rowsOf(network, "lines").some((l) => l.id === row.element_id), others = (command[LIST[part.kind]] ?? []) as Row[], winding = ["transformers_2w", "transformers_3w"].some((kind) => rowsOf(network, kind).some((t) => t.id === row.element_id));
  const shown = fields.filter(([k, s]) => k !== "id" && (part.kind !== "relay" || !CURRENT.includes(k)) && inner(s).type !== "object" && (k !== "position_percent" || line) && (part.kind !== "fault" || k !== "side" || winding))
    .map(([k, s]) => [k, part.kind === "fault" && ["position_percent", "side"].includes(k) ? inner(s) : s] as [string, Spec]); // where they are asked for, they are needed
  // Without the element its fields are null, with it only the instantaneous setting may be empty.
  const over = part.kind === "relay" && row.curve !== null, current = part.kind === "relay" ? curveFields(spec.properties, row.curve) : [];
  const earthFields = spec.properties.earth ? curveFields(inner(spec.properties.earth).properties, earth?.curve) : [], earthWay = spec.properties.earth && inner(spec.properties.earth).properties.direction;
  const wrong = [
    ...shown.map(([k, s]) => problem(k, s, row[k])), ...(over ? current.map(([k, s]) => problem(k, s, row[k])) : []), ...distanceProblems(spec.properties.distance, row.distance), ...(over ? directionProblems(spec.properties.direction, row.direction) : []), ...(earth ? directionProblems(earthWay, earth.direction) : []), ...(earth ? earthFields.map(([k, s]) => problem(k, s, earth[k])) : []), asksMargin ? problem("margin_s", margin, command.margin_s) : "",
  ].filter(Boolean), clash = part.kind === "relay" ? relayConflicts(row as Row).map((text) => text[0]!.toUpperCase() + text.slice(1)) : [];
  const close = () => bench.set({ dialog: null });
  const store = (rows: Row[]) => {
    const next = { ...command, [LIST[part.kind]]: rows };
    // A pair needs both of its relays, so it goes with the one that is deleted.
    if (part.kind === "relay") next.pairs = (next.pairs as Row[]).filter((p) => [p.primary_id, p.backup_id].every((id) => rows.some((r) => r.id === id)));
    storeCommand(next);
  };
  const accept = (run: boolean) => {
    const { side, ...rest } = row, clean = (part.kind === "fault" ? { ...rest, position_percent: line ? row.position_percent : null, ...(winding ? { side } : {}) } : row) as Row;
    store(part.isNew ? [...others, clean] : others.map((r) => (r.id === clean.id ? clean : r)));
    if (part.kind === "fault") bench.set({ faultId: clean.id });
    if (run) void bench.run("protection");
  };
  const last = part.kind !== "fault" && command.devices.length + (command.differentials ?? []).length === 1, bad = wrong.length > 0 || clash.length > 0;
  return (
    <Modal title={`${WORD[part.kind]} ${row.name || ""}`} onClose={close} actions={<>
      {!part.isNew && <button disabled={last} title={last ? "The study needs at least one relay or differential zone" : undefined} onClick={() => store(others.filter((r) => r.id !== row.id))}>Delete</button>}
      <button onClick={close}>Cancel</button><button disabled={bad} onClick={() => accept(false)}>OK</button>
      {part.kind === "fault" && <button className="primary" disabled={bad || !!state.running} onClick={() => accept(true)}>Execute</button>}</>}>
      <p className="note">{ABOUT[part.kind]}</p>
      <div className="grid">{shown.map(([k, s]) => <Input key={k} name={k} spec={s} value={row[k]} network={network} command={command} row={row}
        onChange={(v) => setRow((r) => ({ ...r, [k]: v, ...(k === "element_id" ? (part.kind === "fault" ? { position_percent: rowsOf(network, "lines").some((l) => l.id === v) ? r.position_percent ?? 50 : null } : { side: undefined }) : {}) }))} />)}</div>
      {part.kind === "relay" && <fieldset><legend>Overcurrent</legend>
        <label className="check"><input type="checkbox" checked={over} onChange={(e) => setRow((r) => ({ ...r, curve: e.target.checked ? undefined : null, pickup_a: e.target.checked ? undefined : null, time_setting: e.target.checked ? undefined : null, instantaneous_a: null, points: null, clearing_points: null, direction: null }))} /> Phase element, measures the largest phase current</label>
        {over && <div className="grid">{current.map(([k, s]) => <Input key={k} name={k} spec={s} value={row[k]} network={network} command={command} row={row} onChange={(v) => setRow((r) => (k === "curve" ? withCurve(r, v) : { ...r, [k]: v }))} />)}</div>}
        {over && <Direction spec={spec.properties.direction} value={row.direction} what="phase" network={network} command={command} onChange={(direction) => setRow((r) => ({ ...r, direction }))} />}</fieldset>}
      {part.kind === "relay" && <fieldset><legend>Earth fault</legend>
        <label className="check"><input type="checkbox" checked={!!earth} onChange={(e) => setRow((r) => ({ ...r, earth: e.target.checked ? { curve: r.curve === "points" ? undefined : r.curve ?? undefined, pickup_a: undefined, time_setting: undefined, instantaneous_a: null } : null }))} /> Earth element, measures the residual current 3 I0</label>
        {earth && <div className="grid">{earthFields.map(([k, s]) => <Input key={k} name={k} shown="earth" spec={s} value={earth[k]} network={network} command={command} row={row} onChange={(v) => setRow((r) => ({ ...r, earth: k === "curve" ? withCurve(r.earth as Record<string, unknown>, v) : { ...(r.earth as object), [k]: v } }))} />)}</div>}
        {earth && <Direction spec={earthWay} value={earth.direction} what="earth" network={network} command={command} onChange={(direction) => setRow((r) => ({ ...r, earth: { ...(r.earth as object), direction } }))} />}</fieldset>}
      {part.kind === "relay" && <Distance spec={spec.properties.distance} value={row.distance} network={network} command={command} row={row as Row} onChange={(distance) => setRow((r) => ({ ...r, distance }))} />}
      {asksMargin && <div className="grid"><Input name="margin_s" spec={margin} value={command.margin_s} network={network} command={command} onChange={(v) => setCommand((c) => ({ ...c, margin_s: v }))} /></div>}
      {bad && <p className="note" role="status">{clash.length ? clash.join(". ") : "Fields marked * still need a value."}</p>}
    </Modal>
  );
}
/** Can a relay measure the current of this kind of element? */
export const takesRelay = (kind: string) => classOf(kind).sides.length > 0 && !["loads", "shunts", "earthing_transformers"].includes(kind);
