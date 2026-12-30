/** The solar document in the browser: types, starting values and the geometry of the plan. The contract is contracts/pv/solar.schema.json. */
export type XY = [number, number];
export type Item = { id: string; name: string } & Record<string, any>;
export type Segment = Item & { polygon: XY[]; module_id: string; racking: "fixed" | "flush" | "east_west" | "tracker"; tilt_deg: number; azimuth_deg: number; removed?: string[] };
export type Keepout = Item & { polygon: XY[]; height_m: number };
export type Zone = Item & { segment_ids: string[]; inverter_id: string };
export type Design = Item & { segments: Segment[]; keepouts: Keepout[]; zones: Zone[]; meter_at: XY | null; terminal_id: string | null; ground?: [number, number, number][] };
export type Sketch = { unit_m: number; unit_known: boolean; shapes: { layer: string; closed: boolean; points: XY[] }[]; skipped: Record<string, number> };
export type Study = Item & { design_id: string; conditions_id: string; weather_id: string; operation_id: string | null };
export type Site = { name: string; latitude_deg: number; longitude_deg: number; altitude_m: number; time_zone: string; albedo: number[]; horizon: XY[]; design_temperatures: { cold_cell_c: number; hot_cell_c: number }; underlay: { picture_id: string; width_m: number; at: XY; turn_deg: number } | null };
export type SolarDoc = { schema_version: string; site: Site; modules: Item[]; inverters: Item[]; designs: Design[]; conditions: Item[]; operations: Item[]; studies: Study[] };
export type SolarFile = { id: string; kind: "weather" | "profile" | "picture" | "unreadable"; name: string; source: string } & Record<string, any>;
export type Drawing = {
  module_columns: string[]; modules: [string, number, number, number, number, number, number, number, number][]; removed_by_shade: string[]; idle: number[];
  strings: { zone: string; inverter: number; input: number; combiner: number; modules: number[]; cable_m: number }[];
  inverters: { zone: string; inverter_id: string; at: XY; strings: number[]; cable_m: number }[]; combiners: { at: XY; inverter: number; strings: number[]; cable_m: number }[];
  zones: Record<string, any>[]; dc_kw: number; module_count: number;
};

const year = <T,>(v: T) => Array.from({ length: 12 }, () => v);
export const EMPTY_SOLAR: SolarDoc = {
  schema_version: "1.0.0", site: { name: "Site", latitude_deg: 0, longitude_deg: 0, altitude_m: 0, time_zone: "UTC", albedo: year(0.2), horizon: [], design_temperatures: { cold_cell_c: 0, hot_cell_c: 70 }, underlay: null },
  modules: [], inverters: [], designs: [], conditions: [], operations: [], studies: [],
};
export const placed = (site: Site) => site.latitude_deg !== 0 || site.longitude_deg !== 0;

/** Usual starting values. The screen tells the user to replace them with values for the place. */
export const newConditions = (id: string, name: string): Item => ({
  id, name, sky_model: "perez", glass: { model: "fresnel" }, soiling_percent: year(3), heat: { absorption: 0.9, u_constant: 29, u_wind: 0 }, module_quality_loss_percent: 0, first_light_loss_percent: 2, yearly_loss_percent: 0.5, year: 1,
  spread: { light_spread_percent: 3, temperature_spread_k: 4, tolerance_percent: [0, 0], seed: 1 }, rear: null,
  delivery: { transformer: null, own_use_kw: 0, own_use_night_kw: 0, unavailable_percent: 1, grid_limit_kw: null },
});
export const newOperation = (id: string, name: string): Item => ({
  id, name, demand: { kind: "day", weekday_kw: Array(24).fill(50), weekend_kw: null, month_factor: year(1), critical_percent: 0 }, grid: { import_limit_kw: null, export_limit_kw: null, outages: [] }, battery: null, generator: null, tariff: null, money: null, uncertainty: null,
});
export const BATTERY = { capacity_kwh: 200, charge_kw: 100, discharge_kw: 100, charge_efficiency_percent: 96, discharge_efficiency_percent: 96, lowest_percent: 10, reserve_percent: 30, first_percent: 50, coupling: "ac", use: "own_use", peak_kw: 0, discharge_hours: [], grid_charge_hours: [], forms_island: true, yearly_fade_percent: 2 };
export const GENERATOR = { p_kw: 100, lowest_load_percent: 30, fuel_idle_l_per_h: 3, fuel_l_per_kwh: 0.25, fuel_price: 0, with_grid: false };
export const TARIFF = { currency: "USD", import_rate: 0, periods: [], export_credit: 0, demand_charge: 0, fixed_monthly: 0 };
export const MONEY = { capital: 0, yearly_maintenance: 0, replacements: [], years: 25, discount_percent: 10, tariff_growth_percent: 0, cost_growth_percent: 0 };
const cable = (mm2: number, material = "copper") => ({ material, mm2 });

export function newDesign(id: string, name: string): Design {
  return { id, name, segments: [], keepouts: [], zones: [], meter_at: null, terminal_id: null };
}
export function newSegment(id: string, polygon: XY[], module_id: string, latitude: number): Segment {
  // Modules look to the equator. The tilt is a starting value near the latitude, but not flat, so that rain can clean the glass.
  return { id, name: id, polygon, module_id, racking: "fixed", tilt_deg: Math.max(10, Math.min(35, Math.round(Math.abs(latitude)))), azimuth_deg: latitude < 0 ? 0 : 180, orientation: "portrait", frame: { up: 2, wide: 1 }, module_gap_m: 0.02, frame_gap_m: 0.02,
    row_spacing: { mode: "shade_free", from_h: 9, to_h: 15 }, setback_m: 1, alignment: "left", base_height_m: 0.5, shift_row_m: 0, max_modules: null, removed: [], tracker: null };
}
export function newZone(id: string, segment_ids: string[], inverter_id: string): Zone {
  return { id, name: id, segment_ids, inverter_id, inverter_count: null, dc_ac_ratio: 1.2, modules_per_string: null, strategy: "along", combiner_strings: null, string_cable: cable(6), main_cable: cable(35), ac_cable: cable(70), inverter_at: null };
}
/** A racking brings the fields that it needs, with values that can be built. */
export function withRacking(s: Segment, racking: Segment["racking"], module?: Item): Segment {
  const long = module?.length_m ?? 2.3, short = module?.width_m ?? 1.13;
  if (racking === "tracker") return { ...s, racking, tilt_deg: 0, azimuth_deg: 90, frame: { up: 1, wide: 1 }, base_height_m: Math.max(1.5, s.base_height_m), row_spacing: { mode: "pitch", pitch_m: Math.round(long * 2.4 * 10) / 10 }, tracker: { largest_angle_deg: 55, backtrack: true } };
  const next = { ...s, racking, tracker: null, tilt_deg: s.tilt_deg || 10 };
  if (racking === "flush") return { ...next, frame: { up: 1, wide: 1 }, row_spacing: { mode: "pitch", gap_m: 0.02, pitch_m: long + 0.02 } };
  if (racking === "east_west") return { ...next, tilt_deg: 10, azimuth_deg: 90, orientation: "landscape", frame: { up: 1, wide: 1 }, row_spacing: { mode: "pitch", pitch_m: Math.ceil((2 * short + 0.5) * 10) / 10, ridge_gap_m: 0.02 } };
  return { ...next, row_spacing: s.row_spacing.from_h !== undefined ? { ...s.row_spacing, mode: "shade_free" } : { mode: "shade_free", from_h: 9, to_h: 15 } };
}

export const fresh = (rows: { id: string }[], stem: string) => {
  const taken = new Set(rows.map((r) => r.id));
  let n = 1;
  while (taken.has(`${stem}-${n}`)) n += 1;
  return `${stem}-${n}`;
};
export const identifier = (name: string) => name.trim().replace(/[^A-Za-z0-9_.-]+/g, "-").replace(/^[-_.]+|[-_.]+$/g, "").slice(0, 60) || "item";

/** Value at a path like "battery.capacity_kwh", and a copy with a new value there. */
export const at = (value: any, path: string) => path.split(".").reduce((v, k) => v?.[k], value);
export function put<T>(value: T, path: string, next: unknown): T {
  const [first, ...rest] = path.split("."), copy: any = Array.isArray(value) ? [...value] : { ...(value as any) };
  copy[first!] = rest.length ? put(copy[first!] ?? {}, rest.join("."), next) : next;
  return copy;
}

/** Everything that decides the result of a study, as in the hash of the service: other designs, names of studies and the picture do not count. */
export function inputKey(doc: SolarDoc, id: string): string | null {
  const study = doc.studies.find((s) => s.id === id), pick = (rows: Item[], name: string | null) => rows.find((r) => r.id === name) ?? null;
  const design = study && (pick(doc.designs, study.design_id) as Design | null), conditions = study && pick(doc.conditions, study.conditions_id);
  if (!design || !conditions) return null;
  const { name: _name, terminal_id: _terminal, id: _id, ...drawn } = design;
  return JSON.stringify([{ ...doc.site, underlay: null }, drawn, doc.modules.filter((m) => design.segments.some((s) => s.module_id === m.id)), doc.inverters.filter((i) => design.zones.some((z) => z.inverter_id === i.id)), conditions, pick(doc.operations, study.operation_id), study.weather_id]);
}

/** What the curve of a module is made of. An imported curve does not fit any more when one of these is changed by hand. */
const CURVE = ["technology", "p_mpp_w", "v_mpp_v", "i_mpp_a", "v_oc_v", "i_sc_a", "gamma_pmpp_percent_per_k", "beta_voc_percent_per_k", "alpha_isc_percent_per_k", "weak_light_efficiency_percent", "cells.in_series"];
export function withOwnCurve(before: Item, after: Item): Item {
  if (!after.diode || CURVE.every((path) => at(before, path) === at(after, path))) return after;
  const { diode: _imported, ...rest } = after;
  return rest as Item;
}

// The plan ------------------------------------------------------------------
export const area = (p: XY[]) => Math.abs(p.reduce((sum, [x, y], k) => { const [u, v] = p[(k + 1) % p.length]!; return sum + x * v - u * y; }, 0)) / 2;
export const distance = (a: XY, b: XY) => Math.hypot(a[0] - b[0], a[1] - b[1]);
export function inside([x, y]: XY, p: XY[]) {
  let hit = false;
  for (let k = 0, j = p.length - 1; k < p.length; j = k++) {
    const [ax, ay] = p[k]!, [bx, by] = p[j]!;
    if (ay > y !== by > y && x < ax + ((bx - ax) * (y - ay)) / (by - ay)) hit = !hit;
  }
  return hit;
}
/** With Shift the next side runs in steps of 15 degrees, counted from the side before it. */
export function aligned(from: XY, to: XY, before?: XY): XY {
  const base = before ? Math.atan2(from[1] - before[1], from[0] - before[0]) : 0, step = Math.PI / 12;
  const angle = base + Math.round((Math.atan2(to[1] - from[1], to[0] - from[0]) - base) / step) * step, long = distance(from, to);
  return [from[0] + long * Math.cos(angle), from[1] + long * Math.sin(angle)];
}
/** Survey coordinates can lie millions of metres away. The first drawing, and any that is too far, moves to the start of the plan as a whole. */
export function onPlan(shapes: XY[][], others: boolean): XY[][] {
  const all = shapes.flat(), [x, y] = bounds(all), far = all.some((p) => Math.abs(p[0]) > 9e4 || Math.abs(p[1]) > 9e4);
  return others && !far ? shapes.map((s) => s.map(tidy)) : shapes.map((s) => s.map(([a, b]) => tidy([a - x, b - y])));
}
/** A table of east, north, height; a first line with words is skipped. Gives back the points or what is wrong. */
export function heights(text: string): [number, number, number][] | string {
  const rows = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).map((l) => l.split(/[;,\t]|\s+/).map((c) => c.trim()).filter(Boolean)), first = rows[0]?.some((c) => !Number.isFinite(Number(c))) ? 1 : 0, points = rows.slice(first).map((r) => r.slice(0, 3).map(Number));
  const bad = points.findIndex((p) => p.length < 3 || p.some((v) => !Number.isFinite(v) || Math.abs(v) > 1e5));
  if (!points.length) return "The table has no points. Each line needs east, north and height in metres";
  if (bad >= 0) return `Line ${bad + first + 1} is not east, north, height in metres of the plan (at most 100 km from its start)`;
  return points.length > 5000 ? `The table has ${points.length} points. Thin it out to at most 5000` : (points as [number, number, number][]);
}
export const tidy = (p: XY): XY => [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
/** [left, low, right, high]. Point by point, because a drawing can hold more corners than a function takes arguments. */
export function bounds(points: XY[]): [number, number, number, number] {
  let [left, low, right, high] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of points) { left = Math.min(left, x); low = Math.min(low, y); right = Math.max(right, x); high = Math.max(high, y); }
  return [left, low, right, high];
}
export function frameOf(design: Design | undefined, site: Site): { x: number; y: number; w: number; h: number } {
  const points = design ? [...design.segments, ...design.keepouts].flatMap((s) => s.polygon) : [];
  if (design?.meter_at) points.push(design.meter_at);
  if (!points.length) {
    const u = site.underlay;
    return u ? { x: u.at[0], y: u.at[1], w: u.width_m, h: u.width_m } : { x: -10, y: -10, w: 120, h: 80 };
  }
  const [x, y, right, high] = bounds(points), w = right - x, h = high - y, edge = Math.max(w, h, 5) * 0.08;
  return { x: x - edge, y: y - edge, w: w + 2 * edge, h: h + 2 * edge };
}
/** One path for many modules: thousands of rectangles stay fast when they are not thousands of elements. */
export function outline(rows: Drawing["modules"][number][]) {
  return rows.map(([, x, y, ax, ay, ux, uy]) => `M${x} ${-y}l${ax} ${-ay}l${ux} ${-uy}l${-ax} ${ay}z`).join("");
}
export const moduleAt = (drawing: Drawing, [x, y]: XY) => drawing.modules.findIndex(([, mx, my, ax, ay, ux, uy]) => {
  const dx = x - mx, dy = y - my, det = ax * uy - ay * ux, u = (dx * uy - dy * ux) / det, v = (ax * dy - ay * dx) / det;
  return u >= 0 && u <= 1 && v >= 0 && v <= 1;
});

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
export const compass = (azimuth: number) => COMPASS[Math.round((((azimuth % 360) + 360) % 360) / 45) % 8]!;
export const number = (v: number | null | undefined, digits = 0) => (v === null || v === undefined || !Number.isFinite(v) ? "-" : (Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v).toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits }));
