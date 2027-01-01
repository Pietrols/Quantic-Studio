/** The studies that share one result form. Fields, choices and help come from the command contracts; this file adds names and a safe start. */
import {
  ansiDutyCommandV1Schema, arcFlashCommandV1Schema, batterySizingCommandV1Schema, capacitorPlacementCommandV1Schema, harmonicCommandV1Schema, motorStartingCommandV1Schema, optimalPowerFlowCommandV1Schema, protectionCommandV1Schema,
  transientStabilityCommandV1Schema, unbalancedLoadFlowCommandV1Schema, voltageStabilityCommandV1Schema,
} from "@quantic/contracts";
import { rowsOf, type Network, type Row } from "../model";
import type { PlantStudy } from "../store";

export type Spec = Record<string, any>;
export const PLANT: [PlantStudy, string][] = [["motor_starting", "Motor starting"], ["harmonic", "Harmonics"], ["protection", "Protection coordination"], ["arc_flash", "Arc flash"],
  ["ansi_duty", "ANSI fault duties"], ["voltage_stability", "Voltage stability"], ["unbalanced_load_flow", "Unbalanced load flow"], ["transient_stability", "Transient stability"], ["optimal_power_flow", "Optimal power flow"],
  ["capacitor_placement", "Capacitor placement"], ["battery_sizing", "Battery sizing"]];
export const SCHEMAS: Record<PlantStudy, Spec> = { motor_starting: motorStartingCommandV1Schema, harmonic: harmonicCommandV1Schema, protection: protectionCommandV1Schema, arc_flash: arcFlashCommandV1Schema,
  ansi_duty: ansiDutyCommandV1Schema, voltage_stability: voltageStabilityCommandV1Schema, unbalanced_load_flow: unbalancedLoadFlowCommandV1Schema, transient_stability: transientStabilityCommandV1Schema, optimal_power_flow: optimalPowerFlowCommandV1Schema,
  capacitor_placement: capacitorPlacementCommandV1Schema, battery_sizing: batterySizingCommandV1Schema };

export const NOTES: Record<PlantStudy, string> = {
  motor_starting: "One motor runs up while the rest of the plant keeps running. Take the values from the motor and load data sheets; empty fields have no safe default.",
  harmonic: "Distorting loads inject harmonic currents. The frequency scan shows where capacitors and the network resonate.",
  protection: "Overcurrent devices and the pairs that must grade. Fault currents come from the network, without load current.",
  arc_flash: "The 2002 equations were replaced in 2018. Use the result to compare options, not to choose protective clothing or to print warning labels.",
  ansi_duty: "Fault currents by the E/X method of the ANSI and IEEE breaker standards, in cycles after the fault. For equipment rated to IEC, use the short circuit study.",
  voltage_stability: "The load grows until the network cannot carry more. The curve shows how far away the collapse is, which the voltages alone do not.",
  unbalanced_load_flow: "Single-phase and two-phase loads. Loads that are not listed stay equal in all phases, and so do lines without an impedance matrix of their own.",
  transient_stability: "Do the machines stay in step after a three-phase fault? With machine data alone it covers the first swing. Add rotor circuits, regulators and governors to see damping and later swings.",
  optimal_power_flow: "Finds the cheapest powers and voltages inside all limits. The source that balances the network must be in the list; machines that are not listed keep their schedule.",
  capacitor_placement: "Compares the money saved in losses with the price of the banks, at every load level of a year. Voltages inside the band come before money.",
  battery_sizing: "A station battery for control and protection. It must carry its duty cycle until the last breaker has opened. Take the curve from the data sheet of the cell.",
};
const LABELS: Record<string, string> = {
  motor_id: "Motor", starter: "Starter", autotransformer_tap_percent: "Autotransformer tap (%)", reactor_ohm: "Starting reactor (ohm)", changeover_speed_percent: "Changeover speed (%)",
  rated_speed_rpm: "Rated speed (rpm)", locked_rotor_torque_percent: "Starting torque (% of rated)", breakdown_torque_percent: "Breakdown torque (% of rated)", inertia_kgm2: "Inertia of motor and load (kg m2)",
  load_breakaway_percent: "Load torque at standstill (%)", load_torque_percent: "Load torque at rated speed (%)", load_exponent: "Load exponent", min_voltage_pu: "Lowest voltage allowed (pu)",
  sources: "Distorting loads", load_id: "Load", spectrum: "Spectrum: order, percent, angle", grid_level: "Grid fault level", load_model: "Damping by other loads", scan_terminal_ids: "Frequency scan at", scan_from: "Scan from order", scan_to: "Scan to order",
  scan_step: "Scan step", thd_limit_percent: "Largest distortion allowed (%)", case: "Fault level", voltage_pu: "Voltage before the fault (pu)", devices: "Overcurrent devices", pairs: "Pairs to grade", margin_s: "Needed margin (s)", faults: "Faults", position_percent: "Position on the line (%)", fault_type: "Fault type", earth: "Earth element",
  id: "ID", name: "Name", element_id: "Measures the current of", side: "Side", curve: "Curve", pickup_a: "Setting (A)", time_setting: "Time setting", instantaneous_a: "Instantaneous (A)", breaker_s: "Breaker (s)", line_angle_degree: "Line angle (degree)", k0_magnitude: "k0", k0_degree: "Angle of k0 (degree)", zones: "Zones", direction: "Direction", looks: "Looks", angle_degree: "Characteristic angle (degree)", polarised_by: "Compared with", slope_1_percent: "First slope (%)", corner_a: "Second slope from bias (A)", slope_2_percent: "Second slope (%)", differentials: "Differential zones", withstands: "Thermal limits", must_pass: "Currents that must pass", flows: "Direction", residual_a: "Residual (A)", other_side: "At the far end", inrush_restraint: "Inrush restraint", with_backup: "Also if a first device fails", points: "Points: A, s", clearing_points: "Slow edge: A, s", ka: "Carries (kA)", seconds: "for (s)", reach_ohm: "Reach (ohm, primary)", time_s: "Time (s)",
  primary_id: "Primary", backup_id: "Backup", fault_terminal_id: "Fault at", method: "Method", locations: "Places", terminal_id: "Terminal", equipment: "Equipment", earthing: "Earthing", gap_mm: "Gap (mm)", working_distance_mm: "Working distance (mm)",
  device_id: "Cleared by", clearing_s: "or fixed time (s)", breaker_cycles: "Breaker time above 1 kV (cycles)", motor_classes: "Motor groups", size: "Size class", breakers: "Breakers to check", interrupting_ka: "Interrupting rating (kA)", close_latch_peak_ka: "Close and latch peak (kA)", low_voltage_kind: "Low-voltage type",
  terminal_ids: "Terminals", load_ids: "Loads that grow", generation: "Growth is covered by", consider_q_limits: "Respect reactive limits", margin_percent: "Load growth that must be possible (%)",
  phase_loads: "Loads with unequal phases", untransposed_lines: "Untransposed lines (ohm/km)", line_id: "Line", r_aa_ohm_per_km: "R aa", x_aa_ohm_per_km: "X aa", r_bb_ohm_per_km: "R bb", x_bb_ohm_per_km: "X bb", r_cc_ohm_per_km: "R cc", x_cc_ohm_per_km: "X cc", r_ab_ohm_per_km: "R ab", x_ab_ohm_per_km: "X ab", r_bc_ohm_per_km: "R bc", x_bc_ohm_per_km: "X bc", r_ca_ohm_per_km: "R ca", x_ca_ohm_per_km: "X ca", connection: "Connection", share_a_percent: "Phase a or ab (%)", share_b_percent: "Phase b or bc (%)", share_c_percent: "Phase c or ca (%)", max_unbalance_percent: "Largest voltage unbalance allowed (%)",
  fault_r_ohm: "Fault resistance (ohm)", opened_element_ids: "Opened to clear the fault", machines: "Machine data", machine_id: "Machine", inertia_h_s: "Inertia constant H (s)", xd_transient_pu: "Transient reactance (pu)", damping_pu: "Damping (pu)",
  rotor_circuits: "Rotor circuits", xd_pu: "xd (pu)", xq_pu: "xq (pu)", xl_pu: "Leakage xl (pu)", ra_pu: "Ra (pu)", td0_transient_s: "T'd0 (s)", xd_subtransient_pu: "x''d (pu)", td0_subtransient_s: "T''d0 (s)", xq_transient_pu: "x'q (pu)", tq0_transient_s: "T'q0 (s)",
  xq_subtransient_pu: "x''q (pu)", tq0_subtransient_s: "T''q0 (s)", saturation_1_0: "Saturation S(1.0)", saturation_1_2: "Saturation S(1.2)", regulators: "Voltage regulators", gain: "Gain", measuring_s: "Measuring (s)", lead_s: "Lead (s)", lag_s: "Lag (s)", exciter_s: "Exciter (s)",
  field_min_pu: "Field min (pu)", field_max_pu: "Field ceiling (pu)", stabilisers: "Power system stabilisers", washout_s: "Washout (s)", lead_1_s: "Lead 1 (s)", lag_1_s: "Lag 1 (s)", lead_2_s: "Lead 2 (s)", lag_2_s: "Lag 2 (s)", limit_pu: "Limit (pu)", governors: "Governors and turbines", kind: "Turbine",
  droop_pu: "Droop (pu)", servo_s: "Valve or gate (s)", gate_min_pu: "Gate min (pu)", gate_max_pu: "Gate max (pu)", reheat_s: "Reheat (s)", water_s: "Water starting time (s)", temporary_droop_pu: "Temporary droop (pu)", reset_s: "Reset (s)",
  duration_s: "Simulated time (s)", find_critical_time: "Search the critical clearing time", objective: "Look for", p_min_mw: "P min (MW)", p_max_mw: "P max (MW)", q_min_mvar: "Q min (Mvar)", q_max_mvar: "Q max (Mvar)",
  cost_quadratic: "Cost per MW2 h", cost_linear: "Cost per MWh", v_min_pu: "Lowest voltage (pu)", v_max_pu: "Highest voltage (pu)", loading_percent: "Largest loading (%)",
  places: "Places for a bank", max_steps: "Most steps", step_mvar: "Size of one step (Mvar)", levels: "Load levels of a year", load_percent: "Load (%)", hours: "Hours per year", energy_cost_per_mwh: "Price of energy (per MWh)",
  place_cost: "Price per place", step_cost: "Price per step", years: "Planning period (years)", interest_percent: "Interest (% per year)", loads: "Duty cycle", value: "Size", unit: "Unit", start_min: "Starts after (min)", duration_min: "Lasts (min)", any_time: "At any moment",
  v_max_v: "Highest voltage (V)", v_min_v: "Lowest voltage (V)", charge_v_per_cell: "Charging voltage per cell (V)", cell_ah: "Cell rating (Ah)", curve_end_v: "End voltage of the curve (V per cell)", minutes: "Time (min)", amperes: "Current (A)",
  temperature_factor: "Temperature factor", reserve_factor: "Reserve factor", ageing_factor: "Ageing factor",
  boundary_j_cm2: "Energy at the boundary (J/cm2)", limit_j_cm2: "Largest energy allowed (J/cm2)",
};
const CHOICES: Record<string, string> = {
  max: "Maximum", min: "Minimum", direct: "Direct on line", star_delta: "Star-delta", autotransformer: "Autotransformer", series_reactor: "Series reactor", parallel: "R and X in parallel", none: "None",
  ieee1584_2002: "IEEE 1584, 2002 (superseded)", lee: "Lee", switchgear: "Switchgear", mcc_panel: "MCC or panel", cable: "Cable box", open_air: "Open air", earthed: "Solidly earthed", unearthed_or_resistance: "Unearthed or through resistance",
  iec_standard_inverse: "IEC standard inverse", iec_very_inverse: "IEC very inverse", iec_extremely_inverse: "IEC extremely inverse", iec_long_time: "IEC long time", ieee_moderately_inverse: "IEEE moderately inverse",
  ieee_very_inverse: "IEEE very inverse", ieee_extremely_inverse: "IEEE extremely inverse", definite_time: "Definite time", points: "Points from a data sheet", in: "Into it", out: "Out of it", same_power: "The same power", nothing: "Nothing",
  slack: "The reference source", proportional: "All generators, by schedule", star: "Star", delta: "Delta", cost: "Lowest cost", losses: "Smallest losses", large: "Large", medium: "Medium", small: "Small",
  steam: "Steam", hydro: "Hydro", three_phase: "Three-phase", phase_to_phase: "Phase to phase", phase_to_earth: "Phase to earth", two_phase_to_earth: "Two phases to earth", forward: "Forward", reverse: "Reverse", residual_voltage: "Residual voltage", negative_sequence: "Negative-sequence voltage",
  power: "Power circuit breaker", molded_above_20ka: "Molded case, above 20 kA", molded_10_to_20ka: "Molded case, 10 to 20 kA", molded_below_10ka: "Molded case, below 10 kA",
};
/** Names that mean something else in one study. */
const SPECIAL: Record<string, string> = { "fault.element_id": "Place", "zone.element_id": "Protects", "zone.pickup_a": "Smallest difference (A)", "limit.element_id": "Element", "load.element_id": "Flows through", "load.points": "This current for this long: A, s", "transient_stability.clearing_s": "Fault cleared after (s)", "optimal_power_flow.sources": "Sources to dispatch", "optimal_power_flow.element_id": "Source", "voltage_stability.terminal_ids": "Terminals in the chart", "ansi_duty.terminal_ids": "Faults at", "battery_sizing.curve": "Discharge curve of the cell", "battery_sizing.name": "Load" };
/** Which words fit a row: a fault has a place where a relay has something to measure. */
export const topic = (command: Row, row?: Record<string, unknown>) => (!row ? command.study : "fault_type" in row ? "fault" : "corner_a" in row ? "zone" : "seconds" in row && "ka" in row ? "limit" : "points" in row && !("curve" in row) ? "load" : command.study);
export const label = (key: string, study?: unknown) => SPECIAL[`${study}.${key}`] ?? LABELS[key] ?? key.replaceAll("_", " ");
export const choice = (value: string) => CHOICES[value] ?? value;

/** The schema of a value that may also be null. The dialog says in its own words what an empty field means. */
export const inner = (spec: Spec): Spec => ({ ...(spec.anyOf?.find((s: Spec) => s.type !== "null") ?? spec), ...(spec.description ? { description: spec.description.replace(/,? or null.*$/, "").replace(/; null: .*$/, "") } : {}) });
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
  if (study === "ansi_duty") return { ...base, ...fault, terminal_ids: null, breaker_cycles: 5, motor_classes: [], breakers: [] };
  if (study === "voltage_stability") return { ...base, load_ids: null, generation: "slack", consider_q_limits: true, terminal_ids: null, margin_percent: null };
  if (study === "unbalanced_load_flow") return { ...base, phase_loads: [], max_unbalance_percent: null };
  if (study === "transient_stability") return { ...base, fault_terminal_id: undefined, fault_r_ohm: 0, clearing_s: undefined, opened_element_ids: [], duration_s: 3, find_critical_time: true,
    machines: rowsOf(network, "synchronous_machines").filter((r) => !r.out_of_service).map((r) => ({ machine_id: r.id, inertia_h_s: undefined, xd_transient_pu: undefined, damping_pu: 0 })) };
  if (study === "optimal_power_flow") return { ...base, objective: "cost", v_min_pu: 0.95, v_max_pu: 1.05, loading_percent: 100,
    sources: ["external_grids", "synchronous_machines"].flatMap((kind) => rowsOf(network, kind)).filter((r) => !r.out_of_service).map((r) => ({ element_id: r.id, p_min_mw: r.p_min_mw, p_max_mw: r.p_max_mw, q_min_mvar: r.q_min_mvar, q_max_mvar: r.q_max_mvar, cost_quadratic: 0, cost_linear: undefined })) };
  if (study === "capacitor_placement") return { ...base, places: [], levels: [], v_min_pu: 0.95, v_max_pu: 1.05 };
  if (study === "battery_sizing") return { ...base, loads: [], curve: [] };
  return { ...base, ...fault, method: "ieee1584_2002", devices: [], locations: [], boundary_j_cm2: 5, limit_j_cm2: null };
}
export const newRow = (spec: Spec, taken: string[]): Record<string, unknown> => {
  let n = 1;
  const word = "fault_type" in spec.properties ? "fault" : "corner_a" in spec.properties ? "zone" : "device";
  while (taken.includes(`${word}-${n}`)) n += 1;
  return Object.fromEntries(Object.entries(spec.properties as Record<string, Spec>).map(([k, s]) => [k, k === "id" ? `${word}-${n}` : k === "name" && spec.properties.id ? `${{ fault: "Fault", zone: "Zone", device: "Device" }[word]} ${n}` : s.type === "boolean" ? false : optional(s) ? null : undefined]));
};

const SIDES: Record<string, string[]> = { lines: ["from", "to"], series_reactors: ["from", "to"], transformers_2w: ["hv", "lv"], transformers_3w: ["hv", "lv", "tv"], external_grids: ["bus"], synchronous_machines: ["bus"], asynchronous_machines: ["bus"], static_generators: ["bus"] };
/** What a name field may point at. null: no list, so the field is plain text. */
export function targets(key: string, network: Network, command: Row, row?: Record<string, unknown>): [string, string][] | null {
  const list = (kind: string) => rowsOf(network, kind).map((r) => [r.id, r.name] as [string, string]);
  if (key === "motor_id") return list("asynchronous_machines");
  if (key === "load_id" || key === "load_ids") return list("loads");
  if (key === "line_id") return list("lines");
  if (key === "machine_id") return list("synchronous_machines");
  if (key === "opened_element_ids") return ["lines", "transformers_2w", "transformers_3w", "series_reactors"].flatMap(list);
  if (key === "element_id" && command.study === "optimal_power_flow") return ["external_grids", "synchronous_machines", "static_generators"].flatMap(list);
  if (key === "element_id" && row && ("fault_type" in row || "corner_a" in row)) return [...rowsOf(network, "terminals").map((t) => [t.id, `${t.name} (${t.nominal_kv} kV)`] as [string, string]), ...list("lines").map(([id, name]) => [id, `Line ${name}`] as [string, string]), ...["transformers_2w", "transformers_3w"].flatMap(list).map(([id, name]) => [id, `Transformer ${name}`] as [string, string])];
  if (key === "element_id" && row && "seconds" in row) return ["lines", "transformers_2w", "transformers_3w"].flatMap(list);
  if (key === "element_id") return [...Object.keys(SIDES), ...(command.study === "protection" ? ["switches"] : [])].flatMap(list);
  if (key === "side" && rowsOf(network, "switches").some((r) => r.id === row?.element_id)) return [["from", "FROM"], ["to", "TO"]];
  if (key === "side") return (SIDES[Object.keys(SIDES).find((k) => rowsOf(network, k).some((r) => r.id === row?.element_id)) ?? ""] ?? []).map((s) => [s, s === "bus" ? "terminal" : s.toUpperCase()]);
  if (/terminal_ids?$/.test(key)) return rowsOf(network, "terminals").map((t) => [t.id, `${t.name} (${t.nominal_kv} kV)`]);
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

/** Text form of a curve: 400, 100; 1000, 2; 4000, 0.02 */
export const isPoints = (key: string) => key === "points" || key === "clearing_points";
export const pointsText = (rows: any[] | null | undefined) => (rows ?? []).map((p) => `${p.amperes}, ${p.seconds}`).join("; ");
export function parsePoints(text: string): unknown[] | null {
  const rows = text.split(/[;\n]/).map((part) => part.trim()).filter(Boolean).map((part) => part.split(/[,\t ]+/).filter(Boolean).map(Number));
  return rows.length && rows.every((r) => r.length === 2 && r.every((n) => Number.isFinite(n) && n > 0)) ? rows.map(([amperes, seconds]) => ({ amperes, seconds })) : null;
}
/** First problem of one value against its schema, in words. */
export function problem(key: string, spec: Spec, value: unknown): string {
  const s = inner(spec);
  if (value === null && optional(spec)) return "";
  if (s.type === "boolean") return ""; // an empty box is an answer
  if (value === undefined || value === "" || value === null) return "Needed";
  if (isPoints(key)) {
    const rows = value as { amperes: number; seconds: number }[];
    if (rows.length < (s.minItems ?? 1)) return `At least ${s.minItems} points`;
    return (s.minItems ?? 1) > 1 && rows.some((p, n) => n > 0 && (p.amperes <= rows[n - 1]!.amperes || p.seconds > rows[n - 1]!.seconds)) ? "The current must rise and the time must not" : "";
  }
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
/** What does not fit together in the settings of one relay. */
export function relayConflicts(d: Row): string[] {
  const found: string[] = [], drawn = d.curve === "points", given = [d.curve, ...(drawn ? [d.points ?? null] : [d.pickup_a, d.time_setting])].map((v) => v !== null);
  if (drawn && [d.pickup_a, d.time_setting, d.instantaneous_a].some((v) => v != null)) found.push("the points already say when it acts, so setting, time setting and instantaneous stay empty");
  if (drawn ? given.includes(false) : d.points || d.clearing_points) return [drawn ? "type the points of the curve" : "points need the curve type Points from a data sheet"];
  if (given.some(Boolean) && !given.every(Boolean)) found.push("the overcurrent element needs a curve, a setting and a time setting");
  if (!given.some(Boolean) && d.instantaneous_a != null) found.push("an instantaneous setting needs a curve");
  if (!given.some(Boolean) && !d.earth && !d.distance) found.push("the relay has no element: give it a curve, or an earth or distance element from the drawing");
  if (d.instantaneous_a != null && d.pickup_a != null && d.instantaneous_a < d.pickup_a) found.push("the instantaneous element is below the setting");
  if (d.earth?.instantaneous_a != null && d.earth.instantaneous_a < d.earth.pickup_a) found.push("the instantaneous earth element is below its setting");
  return found;
}
/** Rules between fields that a single field cannot show. */
export function conflicts(command: Row): string[] {
  const found: string[] = [], ids = ((command.devices ?? []) as Row[]).map((d) => d.id);
  if (new Set(ids).size < ids.length) found.push("Two devices have the same ID");
  for (const d of (command.devices ?? []) as Row[]) if (command.study === "protection") found.push(...relayConflicts(d).map((text) => `${d.name || d.id}: ${text}`));
    else if (d.instantaneous_a != null && d.instantaneous_a < d.pickup_a) found.push(`${d.name || d.id}: the instantaneous element is below the setting`);
  for (const f of (command.faults ?? []) as Row[]) {
    // Without the network a rule can only look at what the names of the places say; the service checks the rest.
    if (new Set((command.faults as Row[]).map((x) => x.id)).size < command.faults.length) { found.push("Two faults have the same ID"); break; }
    if (f.position_percent !== null && (f.position_percent <= 0 || f.position_percent >= 100)) found.push(`${f.name || f.id}: the position lies between 0 and 100 %`);
  }
  for (const p of (command.pairs ?? []) as Row[]) if (p.primary_id && p.primary_id === p.backup_id) found.push("A device cannot back itself up");
    else for (const id of [p.primary_id, p.backup_id]) { const d = ((command.devices ?? []) as Row[]).find((x) => x.id === id); if (d && d.curve === null) found.push(`${d.name || d.id} has no overcurrent curve to grade. Place a fault instead`); }
  for (const l of (command.locations ?? []) as Row[]) if ((l.device_id == null) === (l.clearing_s == null)) found.push(`${l.terminal_id ?? "A place"}: choose either a device or a fixed time`);
  if (command.study === "harmonic" && !command.sources.length && !command.scan_terminal_ids.length) found.push("Add a distorting load, or choose a terminal for the scan");
  if (command.study === "harmonic" && command.scan_from >= command.scan_to) found.push("The scan must end above its start");
  if (command.study === "protection" && !command.devices.length && !command.differentials?.length) found.push("Add at least one relay or differential zone");
  for (const z of (command.differentials ?? []) as Row[]) if (z.slope_2_percent < z.slope_1_percent) found.push(`${z.name || z.id}: the second slope is flatter than the first`);
  if (command.study === "arc_flash" && !command.locations.length) found.push("Add at least one place");
  const twice = (rows: any[] | undefined, key: string) => { const names = (rows ?? []).map((r) => r[key]).filter(Boolean); return names.find((n, k) => names.indexOf(n) !== k); };
  for (const [rows, key] of [[command.motor_classes, "motor_id"], [command.phase_loads, "load_id"], [command.machines, "machine_id"], [command.untransposed_lines, "line_id"], [command.places, "terminal_id"], [command.study === "optimal_power_flow" ? command.sources : [], "element_id"]] as [any[] | undefined, string][]) {
    const name = twice(rows, key);
    if (name) found.push(`${name} is in the list twice`);
  }
  for (const [key, what] of [["load_ids", "load"], ["terminal_ids", "terminal"]] as const) if (Array.isArray(command[key]) && !command[key].length) found.push(`Choose at least one ${what}, or take all`);
  if (command.study === "unbalanced_load_flow" && !command.phase_loads.length) found.push("Add at least one load");
  for (const r of (command.phase_loads ?? []) as any[]) {
    const total = r.share_a_percent + r.share_b_percent + r.share_c_percent;
    if (Number.isFinite(total) && Math.abs(total - 100) > 1e-6) found.push(`${r.load_id ?? "A load"}: the shares add up to ${Number(total.toFixed(3))} %, not 100 %`);
  }
  if (command.study === "transient_stability" && !command.machines.length) found.push("The network has no synchronous machine in service");
  if (command.study === "transient_stability") for (const [part, needs, what] of [["rotor_circuits", "machines", "machine data"], ["regulators", "rotor_circuits", "rotor circuits"], ["governors", "rotor_circuits", "rotor circuits"], ["stabilisers", "regulators", "a voltage regulator"]] as const) {
    const there = ((command[needs] ?? []) as Row[]).map((r) => r.machine_id), rows = ((command[part] ?? []) as Row[]).map((r) => r.machine_id);
    for (const name of new Set(rows)) if (name && !there.includes(name)) found.push(`${name} also needs ${what}`);
    if (new Set(rows).size < rows.length) found.push(`${label(part)}: a machine is in the list twice`);
  }
  if (command.study === "transient_stability" && command.clearing_s >= command.duration_s) found.push("The simulated time must be longer than the fault");
  if (command.study === "capacitor_placement") {
    if (!command.places.length) found.push("Add at least one place for a bank");
    if (!command.levels.length) found.push("Add at least one load level");
    const hours = (command.levels as any[]).reduce((sum, r) => sum + (r.hours ?? 0), 0);
    if (hours > 8784) found.push(`The load levels add up to ${hours} hours, more than a year`);
    if (command.v_min_pu >= command.v_max_pu) found.push("The voltage band needs a positive width");
  }
  if (command.study === "battery_sizing") {
    if (!command.loads.length) found.push("Add at least one load");
    if (command.curve.length < 2) found.push("Add at least two points of the cell curve");
    if (command.v_min_v >= command.v_max_v) found.push("The lowest voltage must be below the highest");
  }
  if (command.study === "optimal_power_flow") {
    if (!command.sources.length) found.push("Add the source that balances the network");
    for (const r of command.sources as any[]) if (r.p_min_mw > r.p_max_mw || r.q_min_mvar > r.q_max_mvar) found.push(`${r.element_id ?? "A source"}: a minimum is above its maximum`);
    if (command.v_min_pu >= command.v_max_pu) found.push("The lowest voltage must be below the highest");
    if (command.objective === "cost" && command.sources.every((r: any) => r.cost_linear === 0 && r.cost_quadratic === 0)) found.push("Enter a cost for at least one source, or look for the smallest losses");
  }
  return found;
}
