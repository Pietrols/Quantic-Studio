/** Where the relays and faults of the protection study stand on the drawing, and what happened to them. */
import type { ProtectionCommandV1, StudyResultV1 } from "@quantic/contracts";
import { reach, type Point, type Sym, type Wire } from "../diagram/layout";

export type Relay = ProtectionCommandV1["devices"][number];
export type Fault = NonNullable<ProtectionCommandV1["faults"]>[number];
export type Differential = NonNullable<ProtectionCommandV1["differentials"]>[number];
export type Operation = NonNullable<StudyResultV1["relay_operations"]>[number];
export type Trip = Operation["trips"][number];
export type Mark<T> = { row: T; at: Point };

export const RADIUS = 9;
export const ordinal = (n: number) => `${n}${n === 1 ? "st" : n === 2 ? "nd" : n === 3 ? "rd" : "th"}`;
export const VERDICTS: Record<Operation["verdict"], string> = {
  selective: "only the nearest relays open", margin_short: "right order, but the next relay follows too soon", not_selective: "a relay farther away opens as well",
  not_cleared: "the fault is not cleared", no_current: "no current reaches this place",
};
/** One breaker of a differential zone. It stands on the drawing like a relay. */
export type ZoneEnd = { id: string; name: string; element_id: string; side: string; zone: Differential };
export const tripKey = (t: { device_id: string; element_id: string; side: string }) => `${t.device_id}|${t.element_id}|${t.side}`;
/** Which part of a relay acted, as far as its time does not say it. */
export const zoneOf = (trip: Trip) => (trip.stage.startsWith("zone_") ? `zone ${trip.stage.slice(5)}` : "");
export const good = (o: Operation) => o.verdict === "selective";

const length = (a: Point, b: Point) => Math.hypot(b.x - a.x, b.y - a.y);
/** The point a given way along a line of points. */
export function along(points: Point[], way: number): Point {
  for (let n = 1; n < points.length; n += 1) {
    const a = points[n - 1]!, b = points[n]!, part = length(a, b);
    if (way <= part || n === points.length - 1) { const t = part ? Math.min(1, Math.max(0, way / part)) : 0; return { x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y) }; }
    way -= part;
  }
  return points[0] ?? { x: 0, y: 0 };
}
const whole = (points: Point[]) => points.slice(1).reduce((sum, p, n) => sum + length(points[n]!, p), 0);

/** A relay stands on its wire, close to the busbar that its side is connected to. Several at one place stand in a row. */
export function relayMarks<T extends { element_id: string; side: string }>(relays: T[], symbols: Sym[], routes: Map<string, Wire[]>): Mark<T>[] {
  const used = new Map<string, number>();
  return relays.flatMap((row) => symbols.filter((s) => s.element_id === row.element_id).flatMap((sym) => {
    const wire = routes.get(sym.id)?.find((w) => w.side === row.side);
    if (!wire) return [];
    const key = `${sym.id}|${row.side}`, number = used.get(key) ?? 0, back = [...wire.points].reverse(), room = whole(back);
    used.set(key, number + 1);
    return [{ row, at: along(back, Math.min(room / 2, 20) + number * 2 * RADIUS) }];
  }));
}

/** Every breaker of a zone: at the ends of a line or transformer, or of everything that leaves a busbar. */
export function zoneEnds(zones: Differential[], symbols: Sym[], routes: Map<string, Wire[]>): ZoneEnd[] {
  const has = (sym: Sym) => !["loads", "shunts", "earthing_transformers", "asynchronous_machines", "terminals"].includes(sym.symbol);
  return zones.flatMap((zone) => symbols.filter(has).flatMap((sym) => (routes.get(sym.id) ?? []).filter((w) => sym.element_id === zone.element_id || w.to.element_id === zone.element_id)
    .map((w) => ({ id: zone.id, name: zone.name, element_id: sym.element_id, side: w.side as string, zone }))));
}

/** A fault on a line stands on the drawn way from its from end to its to end; one at a busbar where no wire leaves it. */
export function faultMarks(faults: Fault[], symbols: Sym[], routes: Map<string, Wire[]>): Mark<Fault>[] {
  const marks: Mark<Fault>[] = [];
  // Several faults at one place stand side by side, or only the last of them could be clicked.
  for (const mark of placesOf(faults, symbols, routes)) {
    const at = { ...mark.at };
    while (marks.some((m) => Math.abs(m.at.x - at.x) < 20 && Math.abs(m.at.y - at.y) < 24)) at.x += 20;
    marks.push({ row: mark.row, at });
  }
  return marks;
}
function placesOf(faults: Fault[], symbols: Sym[], routes: Map<string, Wire[]>): Mark<Fault>[] {
  return faults.flatMap((row) => symbols.filter((s) => s.element_id === row.element_id).map((sym) => {
    if (row.position_percent !== null) {
      const wires = routes.get(sym.id) ?? [], from = wires.find((w) => w.side === "from"), to = wires.find((w) => w.side === "to");
      const way = [...[...(from?.points ?? [])].reverse(), ...(to?.points ?? [])];
      return { row, at: way.length ? along(way, (whole(way) * row.position_percent) / 100) : { x: sym.x, y: sym.y } };
    }
    if (row.side) { // at the terminals of a winding, close to the symbol of the transformer
      const wire = (routes.get(sym.id) ?? []).find((w) => w.side === row.side);
      return { row, at: wire ? along(wire.points, Math.min(whole(wire.points) / 2, 12)) : { x: sym.x, y: sym.y } };
    }
    const half = reach(sym), ends = [...routes.values()].flat().filter((w) => w.to.id === sym.id).map((w) => w.points[w.points.length - 1]!.x);
    const spots = Array.from({ length: 9 }, (_, n) => sym.x - half + 8 + (n * (2 * half - 16)) / 8), free = (x: number) => Math.min(...ends.map((e) => Math.abs(e - x)), 1e6);
    return { row, at: { x: spots.reduce((best, x) => (free(x) > free(best) + 1e-9 ? x : best)), y: sym.y } };
  }));
}

/** Which end of an element lies next to the place that was clicked. */
export const sideAt = (at: Point, wires: Wire[]): string | undefined =>
  [...wires].sort((a, b) => Math.min(...a.points.map((p) => length(p, at))) - Math.min(...b.points.map((p) => length(p, at))))[0]?.side;
