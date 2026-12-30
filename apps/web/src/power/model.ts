/** Network v1 helpers. Classes, fields, units and required data all come from the contract schema. */
import { powerNetworkV1Schema } from "@quantic/contracts";

// Rows are edited generically from the schema and always validated by the API, so they stay loosely typed here.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any> & { id: string; name: string };
export type Network = Record<string, any> & { types: Record<string, Row[]>; scenarios: Row[]; grids: Row[] };
export type Side = "from" | "to" | "hv" | "lv" | "tv" | "bus";
export type Field = {
  key: string;
  kind: "number" | "integer" | "string" | "boolean" | "enum" | "terminal" | "grid" | "triple";
  options: string[];
  required: boolean;
  unit: string;
  label: string;
};
export type ElementClass = { key: string; def: string; label: string; short: string; sides: Side[]; type?: string };

export const CLASSES: ElementClass[] = [
  { key: "terminals", def: "terminal", label: "Terminals", short: "Terminal", sides: [] },
  { key: "lines", def: "line", label: "Lines and cables", short: "Line", sides: ["from", "to"], type: "line" },
  { key: "transformers_2w", def: "transformer_2w", label: "Two-winding transformers", short: "Transformer", sides: ["hv", "lv"], type: "transformer_2w" },
  { key: "transformers_3w", def: "transformer_3w", label: "Three-winding transformers", short: "3W transformer", sides: ["hv", "lv", "tv"], type: "transformer_3w" },
  { key: "switches", def: "switch", label: "Switches and couplers", short: "Switch", sides: ["from", "to"] },
  { key: "series_reactors", def: "series_reactor", label: "Series reactors", short: "Reactor", sides: ["from", "to"] },
  { key: "external_grids", def: "external_grid", label: "External grids", short: "External grid", sides: ["bus"] },
  { key: "synchronous_machines", def: "synchronous_machine", label: "Synchronous machines", short: "Generator", sides: ["bus"], type: "synchronous_machine" },
  { key: "static_generators", def: "static_generator", label: "Static generators", short: "Static generator", sides: ["bus"] },
  { key: "loads", def: "load", label: "Loads", short: "Load", sides: ["bus"], type: "load" },
  { key: "asynchronous_machines", def: "asynchronous_machine", label: "Asynchronous machines", short: "Motor", sides: ["bus"], type: "asynchronous_machine" },
  { key: "shunts", def: "shunt", label: "Shunts", short: "Shunt", sides: ["bus"] },
  { key: "earthing_transformers", def: "earthing_transformer", label: "Earthing transformers", short: "Earthing transformer", sides: ["bus"] },
];
export const TYPE_CLASSES: ElementClass[] = [
  ["line", "Line types"], ["cable", "Cable types"], ["transformer_2w", "Two-winding transformer types"],
  ["transformer_3w", "Three-winding transformer types"], ["synchronous_machine", "Synchronous machine types"],
  ["asynchronous_machine", "Asynchronous machine types"], ["load", "Load types"],
].map(([key, label]) => ({ key: `types.${key}`, def: `${key}_type`, label: label!, short: label!.replace(/s$/, ""), sides: [] }));
export const ALL_CLASSES = [...CLASSES, ...TYPE_CLASSES];
export const classOf = (key: string) => ALL_CLASSES.find((c) => c.key === key)!;

/** Operating data a scenario may override, as in the contract (docs/contracts/network-v1.md). */
export const OPERATING: Record<string, string[]> = {
  switches: ["closed"], terminals: [], lines: [], series_reactors: [], loads: ["p_mw", "q_mvar"],
  synchronous_machines: ["p_mw", "q_mvar", "v_setpoint_pu", "va_setpoint_degree"], asynchronous_machines: ["p_mw", "q_mvar"],
  static_generators: ["p_mw", "q_mvar", "v_setpoint_pu"], external_grids: ["p_mw", "q_mvar", "v_setpoint_pu", "va_setpoint_degree"],
  transformers_2w: ["tap_position"], transformers_3w: ["tap_position"], shunts: ["p_mw", "q_mvar", "steps_on"], earthing_transformers: [],
};

const SUFFIX: [string, string][] = [
  ["_ohm_per_km", "ohm/km"], ["_us_per_km", "uS/km"], ["_mvar", "Mvar"], ["_mva", "MVA"], ["_mw", "MW"], ["_kw", "kW"], ["_kv", "kV"],
  ["_ka", "kA"], ["_km", "km"], ["_ohm", "ohm"], ["_percent", "%"], ["_degree", "deg"], ["_celsius", "degC"], ["_hz", "Hz"], ["_pu", "pu"], ["_s", "s"],
];
/** Entry units offered beside the stored unit; the factor converts an entry to the stored unit. */
export const UNITS: Record<string, Record<string, number>> = {
  MVA: { MVA: 1, kVA: 1e-3 }, MW: { MW: 1, kW: 1e-3 }, Mvar: { Mvar: 1, kvar: 1e-3 }, kV: { kV: 1, V: 1e-3 }, kA: { kA: 1, A: 1e-3 },
  km: { km: 1, m: 1e-3 }, kW: { kW: 1, W: 1e-3 },
};
const NAMES: Record<string, string> = {
  id: "ID", name: "Name", out_of_service: "Out of service", grid_id: "Grid", nominal_kv: "Nominal voltage", sn_mva: "Rated power", uk_percent: "Short-circuit voltage uk",
  pcu_kw: "Copper losses Pcu", vn_hv_kv: "Rated voltage HV", vn_lv_kv: "Rated voltage LV", vn_tv_kv: "Rated voltage TV", vector_group: "Vector group", p_mw: "Active power P",
  q_mvar: "Reactive power Q", v_setpoint_pu: "Voltage setpoint", va_setpoint_degree: "Angle setpoint", q_min_mvar: "Qmin", q_max_mvar: "Qmax", length_km: "Length", parallel: "Parallel circuits",
  max_current_ka: "Rated current", p_zip: "P shares Z / I / P", q_zip: "Q shares Z / I / P", v_min_pu: "Lowest voltage", v_max_pu: "Highest voltage", closed: "Closed", model: "Data source",
  steps_max: "Steps in the bank", steps_on: "Steps switched on", lower_pu: "Lower voltage limit", upper_pu: "Upper voltage limit", deadband_pu: "Width of the band",
  controlled_terminal: "Controlled terminal", type_id: "Type", r_pu: "Resistance r", x_pu: "Reactance x", b_pu: "Susceptance b", r_ohm_per_km: "Resistance r'", x_ohm_per_km: "Reactance x'",
  b_us_per_km: "Susceptance b'", r0_ohm_per_km: "Zero-sequence r0'", x0_ohm_per_km: "Zero-sequence x0'", b0_us_per_km: "Zero-sequence b0'", r0_pu: "Zero-sequence r0", x0_pu: "Zero-sequence x0",
  b0_pu: "Zero-sequence b0", uk0_percent: "Zero-sequence voltage uk0", ur0_percent: "Resistive part ur0", x0_magnetising_pu: "Zero-sequence magnetising x0m", x2_pu: "Negative-sequence x2",
  impedance_tolerance_percent: "Impedance tolerance", rated_making_ka: "Rated making current, peak", rated_breaking_ka: "Rated breaking current", rated_short_time_ka: "Rated short-time current",
  rated_short_time_s: "Duration of the short-time current", power_station_unit: "Unit transformer of a generator", power_station_transformer_id: "Unit transformer (ID)", oltc: "Taps change under load",
  voltage_control_range_percent: "Lasting voltage above rated", operating_temperature_celsius: "Conductor temperature in operation", end_temperature_celsius: "Conductor temperature after a fault",
  xdss_pu: "Subtransient xd''", rdss_ohm: "Subtransient Rd''", locked_rotor_current_ratio: "Locked-rotor current I / Ir", locked_rotor_rx: "Locked-rotor R/X", pole_pairs: "Pole pairs",
  max_fault_current_pu: "Largest fault current I / Ir", s_sc_max_mva: "Fault level Sk max", s_sc_min_mva: "Fault level Sk min", rx_max: "R/X max", rx_min: "R/X min", x2x1_max: "X2/X1 max", x2x1_min: "X2/X1 min",
  x0x1_max: "X0/X1 max", x0x1_min: "X0/X1 min", r0x0_max: "R0/X0 max", r0x0_min: "R0/X0 min", r0_ohm: "Zero-sequence R0", x0_ohm: "Zero-sequence X0", from: "From", to: "To", hv: "HV side", lv: "LV side", tv: "TV side", bus: "Terminal",
};
const schema = powerNetworkV1Schema as unknown as { $defs: Record<string, { properties: Record<string, any>; required?: string[] }> };

export const unitOf = (key: string) => SUFFIX.find(([end]) => key.endsWith(end))?.[1] ?? "";
export function labelOf(key: string) {
  if (NAMES[key]) return NAMES[key]!;
  const bare = key.replace(SUFFIX.find(([end]) => key.endsWith(end))?.[0] ?? /$^/, "").replaceAll("_", " ");
  return bare.charAt(0).toUpperCase() + bare.slice(1);
}
/** Star points, each a small group of its own in the element dialog. */
export const NEUTRALS: Record<string, string> = { neutral: "Star point", neutral_hv: "Star point HV", neutral_lv: "Star point LV", neutral_tv: "Star point TV" };
export const neutralsOf = (def: string) => Object.keys(NEUTRALS).filter((k) => k in schema.$defs[def]!.properties);
const HIDDEN = new Set(["overrides", "description", "tap_controller", "shunt_controller", "type_kind", "type_id", ...Object.keys(NEUTRALS)]);

export function fieldsOf(def: string): Field[] {
  const { properties, required = [] } = schema.$defs[def]!;
  return Object.entries(properties).filter(([key]) => !HIDDEN.has(key)).map(([key, spec]) => {
    const base = { key, options: (spec.enum ?? []) as string[], required: required.includes(key), unit: unitOf(key), label: def === "load" && key === "model" ? "Load model" : def === "shunt" && /^[pq]_/.test(key) ? `${labelOf(key)} per step` : labelOf(key) };
    const kind: Field["kind"] = spec.$ref ? "terminal" : key === "controlled_terminal" ? "terminal" : key === "grid_id" ? "grid"
      : spec.enum ? "enum" : spec.type === "array" ? "triple" : spec.type;
    return { ...base, kind };
  });
}
export const overrideKeys = (def: string) => Object.keys(schema.$defs[def]!.properties.overrides?.properties ?? {});
/** Automatic voltage control of an element, stored as one object. start gives the values of a new controller. */
export const CONTROLLERS: Record<string, { legend: string; text: string; start: (row: Row) => Record<string, unknown> }> = {
  tap_controller: { legend: "Automatic tap changer", text: "This transformer has a voltage controller", start: (row) => ({ enabled: true, controlled_terminal: row.lv?.terminal, v_setpoint_pu: 1, mode: "stepped" }) },
  shunt_controller: { legend: "Automatic switching", text: "This bank has a voltage controller", start: (row) => ({ enabled: true, controlled_terminal: row.bus?.terminal, lower_pu: 0.98, upper_pu: 1.02 }) },
};
export const controllerOf = (def: string) => Object.keys(CONTROLLERS).find((k) => k in schema.$defs[def]!.properties);

const LOAD_FLOW = /^(control|p_mw|q_mvar|v_|va_|controlled|q_min|q_max|p_min|p_max|tap_|steps_|closed|p_zip|q_zip|p_exp|q_exp|initial)/;
const SHORT_CIRCUIT = /^(xdss|rdss|cos_phi|end_temp|power_station|oltc|voltage_control|s_sc|rx_|locked|pole|rated_efficiency|rated_making|rated_breaking|rated_short|max_fault|x2|[rxb]0|uk0|ur0|neutral)/;
export const pageOf = (key: string): "basic" | "loadflow" | "shortcircuit" =>
  SHORT_CIRCUIT.test(key) ? "shortcircuit" : LOAD_FLOW.test(key) ? "loadflow" : "basic";

export const rowsOf = (network: Network, key: string): Row[] =>
  key.startsWith("types.") ? (network.types[key.slice(6)] ?? []) : ((network[key] as Row[]) ?? []);
/** An edited network is stored in the latest contract version; 1.1.0 only added optional fields. */
export const NETWORK_VERSION = "1.1.0";
export function withRows(network: Network, key: string, rows: Row[]): Network {
  const next = { ...network, schema_version: NETWORK_VERSION };
  return key.startsWith("types.") ? { ...next, types: { ...network.types, [key.slice(6)]: rows } } : { ...next, [key]: rows };
}
const indexes = new WeakMap<Network, Map<string, { key: string; row: Row }>>();
/** Networks are never changed in place, so one index per network value stays right. */
export function find(network: Network, id: string): { key: string; row: Row } | null {
  let index = indexes.get(network);
  if (!index) {
    index = new Map();
    for (const { key } of ALL_CLASSES) for (const row of rowsOf(network, key)) if (!index.has(row.id)) index.set(row.id, { key, row });
    indexes.set(network, index);
  }
  return index.get(id) ?? null;
}
export function putRow(network: Network, key: string, row: Row): Network {
  const rows = rowsOf(network, key);
  return withRows(network, key, rows.some((r) => r.id === row.id) ? rows.map((r) => (r.id === row.id ? row : r)) : [...rows, row]);
}
export function allIds(network: Network) {
  return new Set([...ALL_CLASSES.flatMap(({ key }) => rowsOf(network, key)), ...network.scenarios, ...network.grids].map((r) => r.id));
}
export function freshId(taken: Set<string>, stem: string) {
  let n = 1;
  while (taken.has(`${stem}-${n}`)) n += 1;
  return `${stem}-${n}`;
}
export const terminalsOf = (key: string, row: Row): { side: Side; terminal: string }[] =>
  classOf(key).sides.map((side) => ({ side, terminal: row[side]?.terminal as string }));

/** Remove elements; terminals take their connected elements and every scenario override along. */
export function removeElements(network: Network, ids: Set<string>): { network: Network; removed: Set<string> } {
  const removed = new Set(ids);
  for (const { key } of CLASSES)
    for (const row of rowsOf(network, key)) if (terminalsOf(key, row).some((c) => ids.has(c.terminal))) removed.add(row.id);
  let next = network;
  for (const { key } of ALL_CLASSES) if (rowsOf(network, key).some((r) => removed.has(r.id))) next = withRows(next, key, rowsOf(network, key).filter((r) => !removed.has(r.id)));
  const scenarios = network.scenarios.map((s) => ({ ...s, overrides: s.overrides.filter((o: { element_id: string }) => !removed.has(o.element_id)) }));
  return { network: { ...next, scenarios }, removed };
}

/** Elements that use a type, exactly as the contract resolves them. */
export function whereUsed(network: Network, typeKey: string, id: string): { key: string; row: Row }[] {
  const kind = typeKey.slice(6);
  return CLASSES.filter((c) => c.type).flatMap((c) =>
    rowsOf(network, c.key).filter((r) => r.type_id === id && (r.type_kind ?? c.type) === kind).map((row) => ({ key: c.key, row })));
}

export function scenarioValue(network: Network, scenarioId: string | null, id: string, field: string): { value: unknown; from: "base" | "scenario" } {
  const fields = network.scenarios.find((s) => s.id === scenarioId)?.overrides.find((o: { element_id: string }) => o.element_id === id)?.fields;
  if (fields && field in fields) return { value: fields[field], from: "scenario" };
  return { value: find(network, id)?.row[field], from: "base" };
}
export function setOverride(network: Network, scenarioId: string, id: string, field: string, value: unknown): Network {
  const scenarios = network.scenarios.map((s) => {
    if (s.id !== scenarioId) return s;
    const kept = s.overrides.filter((o: { element_id: string }) => o.element_id !== id);
    const fields = { ...s.overrides.find((o: { element_id: string }) => o.element_id === id)?.fields };
    if (value === undefined) delete fields[field];
    else fields[field] = value;
    return { ...s, overrides: Object.keys(fields).length ? [...kept, { element_id: id, fields }] : kept };
  });
  return { ...network, scenarios };
}

/** Text to a stored value. undefined means empty; an Error carries the message for the field. */
export function parseField(field: Pick<Field, "kind" | "options">, text: string): unknown | Error {
  const value = text.trim();
  if (value === "") return undefined;
  if (field.kind === "number" || field.kind === "integer") {
    if (!/^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(value)) return new Error("Enter a number with a decimal point");
    const number = Number(value);
    return field.kind === "integer" && !Number.isInteger(number) ? new Error("Enter a whole number") : number;
  }
  if (field.kind === "boolean") return /^(true|yes|1)$/i.test(value) ? true : /^(false|no|0)$/i.test(value) ? false : new Error("Enter true or false");
  if (field.kind === "enum" && !field.options.includes(value)) return new Error(`Choose one of ${field.options.join(", ")}`);
  if (field.kind === "triple") {
    const parts = value.split(/[;\s]+/).map(Number);
    return parts.length === 3 && parts.every(Number.isFinite) ? parts : new Error("Enter three numbers separated by semicolons");
  }
  return value;
}
