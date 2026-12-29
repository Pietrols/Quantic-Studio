/** The four plant studies. Fields, choices and help come from the command contracts; this file adds names and a safe start. */
import { arcFlashCommandV1Schema, harmonicCommandV1Schema, motorStartingCommandV1Schema, protectionCommandV1Schema } from "@quantic/contracts";
import { rowsOf, type Network, type Row } from "../model";
import type { PlantStudy } from "../store";

export type Spec = Record<string, any>;
export const PLANT: [PlantStudy, string][] = [["motor_starting", "Motor starting"], ["harmonic", "Harmonics"], ["protection", "Protection coordination"], ["arc_flash", "Arc flash"]];
export const SCHEMAS: Record<PlantStudy, Spec> = { motor_starting: motorStartingCommandV1Schema, harmonic: harmonicCommandV1Schema, protection: protectionCommandV1Schema, arc_flash: arcFlashCommandV1Schema };

export const NOTES: Record<PlantStudy, string> = {
  motor_starting: "One motor runs up while the rest of the plant keeps running. Take the values from the motor and load data sheets; empty fields have no safe default.",
  harmonic: "Distorting loads inject harmonic currents. The frequency scan shows where capacitors and the network resonate.",
  protection: "Overcurrent devices and the pairs that must grade. Fault currents come from the network, without load current.",
  arc_flash: "The 2002 equations were replaced in 2018. Use the result to compare options, not to choose protective clothing or to print warning labels.",
};
const LABELS: Record<string, string> = {
  motor_id: "Motor", starter: "Starter", autotransformer_tap_percent: "Autotransformer tap (%)", reactor_ohm: "Starting reactor (ohm)", changeover_speed_percent: "Changeover speed (%)",
  rated_speed_rpm: "Rated speed (rpm)", locked_rotor_torque_percent: "Starting torque (% of rated)", breakdown_torque_percent: "Breakdown torque (% of rated)", inertia_kgm2: "Inertia of motor and load (kg m2)",
  load_breakaway_percent: "Load torque at standstill (%)", load_torque_percent: "Load torque at rated speed (%)", load_exponent: "Load exponent", min_voltage_pu: "Lowest voltage allowed (pu)",
  sources: "Distorting loads", load_id: "Load", spectrum: "Spectrum: order, percent, angle", grid_level: "Grid fault level", load_model: "Damping by other loads", scan_terminal_ids: "Frequency scan at", scan_from: "Scan from order", scan_to: "Scan to order",
  scan_step: "Scan step", thd_limit_percent: "Largest distortion allowed (%)", case: "Fault level", voltage_pu: "Voltage before the fault (pu)", devices: "Overcurrent devices", pairs: "Pairs to grade", margin_s: "Needed margin (s)",
  id: "ID", name: "Name", element_id: "Measures the current of", side: "Side", curve: "Curve", pickup_a: "Setting (A)", time_setting: "Time setting", instantaneous_a: "Instantaneous (A)", breaker_s: "Breaker (s)",
  primary_id: "Primary", backup_id: "Backup", fault_terminal_id: "Fault at", method: "Method", locations: "Places", terminal_id: "Terminal", equipment: "Equipment", earthing: "Earthing", gap_mm: "Gap (mm)", working_distance_mm: "Working distance (mm)",
  device_id: "Cleared by", clearing_s: "or fixed time (s)", boundary_j_cm2: "Energy at the boundary (J/cm2)", limit_j_cm2: "Largest energy allowed (J/cm2)",
};
const CHOICES: Record<string, string> = {
  max: "Maximum", min: "Minimum", direct: "Direct on line", star_delta: "Star-delta", autotransformer: "Autotransformer", series_reactor: "Series reactor", parallel: "R and X in parallel", none: "None",
  ieee1584_2002: "IEEE 1584, 2002 (superseded)", lee: "Lee", switchgear: "Switchgear", mcc_panel: "MCC or panel", cable: "Cable box", open_air: "Open air", earthed: "Solidly earthed", unearthed_or_resistance: "Unearthed or through resistance",
  iec_standard_inverse: "IEC standard inverse", iec_very_inverse: "IEC very inverse", iec_extremely_inverse: "IEC extremely inverse", iec_long_time: "IEC long time", ieee_moderately_inverse: "IEEE moderately inverse",
  ieee_very_inverse: "IEEE very inverse", ieee_extremely_inverse: "IEEE extremely inverse", definite_time: "Definite time",
};
export const label = (key: string) => LABELS[key] ?? key.replaceAll("_", " ");
export const choice = (value: string) => CHOICES[value] ?? value;

/** The schema of a value that may also be null. */
export const inner = (spec: Spec): Spec => ({ ...(spec.anyOf?.find((s: Spec) => s.type !== "null") ?? spec), ...(spec.description ? { description: spec.description } : {}) });
export const optional = (spec: Spec) => !!spec.anyOf?.some((s: Spec) => s.type === "null");

/** Settings that only belong to one starter, as the contract asks. */
const ONLY: Record<string, (c: Row) => boolean> = {
  autotransformer_tap_percent: (c) => c.starter === "autotransformer", reactor_ohm: (c) => c.starter === "series_reactor", changeover_speed_percent: (c) => c.starter !== "direct",
};
export const applies = (key: string, command: Row) => ONLY[key]?.(command) ?? true;

export function newCommand(study: PlantStudy, id: string, network: Network): Row {
  const base = { schema_version: "1.0.0", study, id } as unknown as Row, fault = { case: "max", voltage_pu: 1 };
  if (study === "motor_starting") return { ...base, motor_id: rowsOf(network, "asynchronous_machines")[0]?.id, starter: "direct", load_exponent: 2, min_voltage_pu: null };
  if (study === "harmonic") return { ...base, sources: [], grid_level: "max", load_model: "parallel", scan_terminal_ids: [], scan_from: 1, scan_to: 25, scan_step: 0.1, thd_limit_percent: null };
  if (study === "protection") return { ...base, ...fault, devices: [], pairs: [], margin_s: undefined };
  return { ...base, ...fault, method: "ieee1584_2002", devices: [], locations: [], boundary_j_cm2: 5, limit_j_cm2: null };
}
export const newRow = (spec: Spec, taken: string[]): Record<string, unknown> => {
  let n = 1;
  while (taken.includes(`device-${n}`)) n += 1;
  return Object.fromEntries(Object.entries(spec.properties as Record<string, Spec>).map(([k, s]) => [k, k === "id" ? `device-${n}` : k === "name" ? `Device ${n}` : optional(s) ? null : undefined]));
};

const SIDES: Record<string, string[]> = { lines: ["from", "to"], series_reactors: ["from", "to"], transformers_2w: ["hv", "lv"], transformers_3w: ["hv", "lv", "tv"], external_grids: ["bus"], synchronous_machines: ["bus"], asynchronous_machines: ["bus"], static_generators: ["bus"] };
/** What a name field may point at. null: no list, so the field is plain text. */
export function targets(key: string, network: Network, command: Row, row?: Record<string, unknown>): [string, string][] | null {
  const list = (kind: string) => rowsOf(network, kind).map((r) => [r.id, r.name] as [string, string]);
  if (key === "motor_id") return list("asynchronous_machines");
  if (key === "load_id") return list("loads");
  if (key === "element_id") return Object.keys(SIDES).flatMap(list);
  if (key === "side") return (SIDES[Object.keys(SIDES).find((k) => rowsOf(network, k).some((r) => r.id === row?.element_id)) ?? ""] ?? []).map((s) => [s, s === "bus" ? "terminal" : s.toUpperCase()]);
  if (/terminal_id/.test(key)) return rowsOf(network, "terminals").map((t) => [t.id, `${t.name} (${t.nominal_kv} kV)`]);
  if (["primary_id", "backup_id", "device_id"].includes(key)) return ((command.devices ?? []) as Row[]).map((d) => [d.id, d.name || d.id]);
  return null;
}

/** Text form of a spectrum: 5, 20, 180; 7, 14, 0 */
export const spectrumText = (rows: any[] | undefined) => (rows ?? []).map((r) => `${r.order}, ${r.percent}, ${r.angle_degree}`).join("; ");
export function parseSpectrum(text: string): unknown[] | null {
  const rows = text.split(";").map((part) => part.trim()).filter(Boolean).map((part) => part.split(",").map((n) => (n.trim() === "" ? NaN : Number(n))));
  if (!rows.length || rows.some((r) => r.length < 2 || r.length > 3 || r.some((n) => !Number.isFinite(n)) || !Number.isInteger(r[0]))) return null;
  return rows.map(([order, percent, angle_degree = 0]) => ({ order, percent, angle_degree }));
}

/** First problem of one value against its schema, in words. */
export function problem(key: string, spec: Spec, value: unknown): string {
  const s = inner(spec);
  if (value === null && optional(spec)) return "";
  if (value === undefined || value === "" || value === null) return "Needed";
  if (key === "spectrum") return (value as any[]).some((r) => r.order < 2) ? "Orders start at 2" : (value as any[]).some((r) => r.order % 3 === 0) ? "Multiples of 3 flow in zero sequence and are not solved" : "";
  if (s.type === "number" || s.type === "integer") {
    if (typeof value !== "number" || !Number.isFinite(value)) return "Enter a number";
    if (s.exclusiveMinimum !== undefined && value <= s.exclusiveMinimum) return `Above ${s.exclusiveMinimum}`;
    if (s.minimum !== undefined && value < s.minimum) return `At least ${s.minimum}`;
    if (s.maximum !== undefined && value > s.maximum) return `At most ${s.maximum}`;
    if (s.exclusiveMaximum !== undefined && value >= s.exclusiveMaximum) return `Below ${s.exclusiveMaximum}`;
  }
  return "";
}
/** Rules between fields that a single field cannot show. */
export function conflicts(command: Row): string[] {
  const found: string[] = [], ids = ((command.devices ?? []) as Row[]).map((d) => d.id);
  if (new Set(ids).size < ids.length) found.push("Two devices have the same ID");
  for (const d of (command.devices ?? []) as Row[]) if (d.instantaneous_a != null && d.instantaneous_a < d.pickup_a) found.push(`${d.name || d.id}: the instantaneous element is below the setting`);
  for (const p of (command.pairs ?? []) as Row[]) if (p.primary_id && p.primary_id === p.backup_id) found.push("A device cannot back itself up");
  for (const l of (command.locations ?? []) as Row[]) if ((l.device_id == null) === (l.clearing_s == null)) found.push(`${l.terminal_id ?? "A place"}: choose either a device or a fixed time`);
  if (command.study === "harmonic" && !command.sources.length && !command.scan_terminal_ids.length) found.push("Add a distorting load, or choose a terminal for the scan");
  if (command.study === "harmonic" && command.scan_from >= command.scan_to) found.push("The scan must end above its start");
  if (command.study === "protection" && !command.devices.length) found.push("Add at least one device");
  if (command.study === "arc_flash" && !command.locations.length) found.push("Add at least one place");
  return found;
}
