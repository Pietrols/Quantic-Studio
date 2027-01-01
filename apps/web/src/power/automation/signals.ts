/** Where signals come from and go to, what can be held by hand, and what the tasks did at a moment. Only pure functions. */
import type { Force } from "./debugger";
import { places, runsOf, type Controller, type Model, type Override, type Resource, type Runs, type Study, type Tag, type Target } from "./model";

export type SignalRow = { tag: Tag; from: string[]; to: string[]; devices: string[]; remark: string; conflict: boolean };
/** Every tag of a CPU with its sources and its users. A tag without a source gets its value only from a study. */
export function signalList(model: Model, controller: Controller, resource: Resource): SignalRow[] {
  const channels = controller.io_modules.flatMap((m) => m.channels.map((c) => ({ c, name: `${m.name}, ${c.name}` }))), ports = resource.program_instances.flatMap((i) => i.connections.map((x) => ({ i, tag: x.tag_id, v: model.program_units.find((u) => u.id === i.unit_id)?.variables.find((v) => v.id === x.variable_id) })));
  return resource.tags.map((tag) => {
    const of = (section: string) => ports.filter((p) => p.tag === tag.id && p.v?.section === section).map((p) => `${p.i.name}.${p.v!.name}`), programs = of("output");
    const from = [...channels.filter(({ c }) => c.direction === "input" && c.tag_id === tag.id).map(({ name }) => name), ...channels.filter(({ c }) => c.quality_tag_id === tag.id).map(({ name }) => `${name}: quality`), ...programs,
      ...model.processes.flatMap((p) => [...(p.wiring.contactor_feedback === tag.id ? [`${p.id}: contactor closed`] : []), ...(p.wiring.overload_ok === tag.id ? [`${p.id}: overload healthy`] : [])])];
    const to = [...of("input"), ...resource.tasks.filter((t) => t.trigger_tag_id === tag.id).map((t) => `starts task ${t.name}`), ...channels.filter(({ c }) => c.direction === "output" && c.tag_id === tag.id).map(({ name }) => name), ...model.processes.filter((p) => p.wiring.coil === tag.id).map((p) => `${p.id}: coil`)];
    const remark = from.length > 1 ? "several sources, the last one wins" : !from.length && !to.length ? "not used" : !from.length ? "no source: only a study gives it a value" : !to.length ? "nothing uses it" : "";
    return { tag, from, to, devices: model.devices.filter((d) => d.tag_ids.includes(tag.id)).map((d) => d.label), remark, conflict: from.length > 1 };
  });
}

/** Everything that a study of a task or of a CPU can hold at a value: its tags, and inputs and outputs without a tag. */
export function holdable(model: Model, study: Runs): Target[] {
  const found = study.kind === "scan" ? null : runsOf(model, study), rows = new Map<string, Target>();
  if (!found) return [];
  const used = new Set([...found.instances.flatMap((i) => i.connections.map((c) => c.tag_id)), ...(study.kind === "resource" ? found.resource.tasks.flatMap((t) => t.trigger_tag_id ?? []) : [])]);
  for (const t of found.resource.tags) if (used.has(t.id)) rows.set(t.id, { key: t.id, id: t.id, label: t.name, type: t.type });
  for (const i of found.instances) for (const v of model.program_units.find((u) => u.id === i.unit_id)?.variables ?? [])
    if ((v.section === "input" || v.section === "output") && !i.connections.some((c) => c.variable_id === v.id)) rows.set(`${i.id}.${v.id}`, { key: `${i.id}.${v.id}`, id: i.id, port: v.id, label: `${i.name}.${v.name} (no tag)`, type: v.type });
  return [...rows.values()];
}

/** What a session held: from which scan on which overrides acted. */
export type Record = { scan: number; forces: Force[] }[];
const key = (f: { target_id: string; port?: string }) => `${f.target_id}.${f.port ?? ""}`, same = (a: Force[], b: Force[]) => a.length === b.length && a.every((f) => b.some((g) => key(f) === key(g) && JSON.stringify(f.value) === JSON.stringify(g.value)));
/** The record after scans from `scan` on ran with these overrides. */
export function recorded(old: Record, scan: number, forces: Force[]): Record { return same(old.at(-1)?.forces ?? [], forces) ? old : [...old.filter((r) => r.scan < scan), { scan, forces }]; }
export type Held = { name: string; target_id: string; port?: string; value: unknown; from: number; until: number | null };
/** The record as one row for each time that something was held, in the order in which they began. Scans; `until` is the first one without it. */
export function heldRows(record: Record): Held[] {
  const rows: Held[] = [], open = new Map<string, Held>();
  for (const { scan, forces } of record) {
    for (const [k, row] of open) { const f = forces.find((x) => key(x) === k); if (!f || JSON.stringify(f.value) !== JSON.stringify(row.value)) { row.until = scan; open.delete(k); } }
    for (const f of forces) if (!open.has(key(f))) { const row = { ...f, from: scan, until: null }; rows.push(row); open.set(key(f), row); }
  }
  return rows;
}
/** A copy of the study with what the session held. The relay of a motor starter is no tag, so its overrides cannot come along; their names are in `left`. */
export function asStudy(study: Study, record: Record, period: number, relays: Set<string>): { overrides: Override[]; left: string[] } {
  const rows = heldRows(record), mine = rows.filter((r) => !relays.has(r.target_id));
  const own = mine.map((r): Override => ({ target_id: r.target_id, ...(r.port === undefined ? {} : { port: r.port }), value: r.value, from_ms: r.from * period, ...(r.until === null ? {} : { until_ms: r.until * period }) }));
  return { overrides: [...cut(study.overrides ?? [], own), ...own], left: [...new Set(rows.filter((r) => relays.has(r.target_id)).map((r) => r.name))] };
}
/** The overrides that the study had, without the times in which the session held the same place: there the session came first. */
function cut(old: Override[], own: Override[]): Override[] {
  const end = (r: Override) => r.until_ms ?? Infinity;
  return own.reduce((rows, o) => rows.flatMap((r) => key(r) !== key(o) || end(r) <= o.from_ms || r.from_ms >= end(o) ? [r]
    : [...(r.from_ms < o.from_ms ? [{ ...r, until_ms: o.from_ms }] : []), ...(end(o) < end(r) ? [{ ...r, from_ms: end(o) }] : [])]), old);
}

/** [task, release, start, end, executed statements, [[from, to], ..]] of the schedule of a result. */
type Job = [number, number, number | null, number | null, number, [number, number][]];
export type TaskState = { name: string; state: "runs" | "interrupted" | "waits" | "in the queue" | "idle" | "controller off" | "not kept"; since: number | null; queued: number; last: number | null; next: number | null };
/** What each task did at a moment. Of two things at one moment the later one counts, so a run that ends then has ended. */
export function taskStates(r: { [name: string]: any }, time: number): TaskState[] {
  const jobs = r.schedule.rows as Job[], off = [...(r.stops ?? []).map((s: any) => [s.time_ms, s.until_ms]), ...(r.restarts ?? []).map((s: any) => [s.time_ms, s.on_ms ?? Infinity])].find(([a, b]) => a <= time && time < b);
  return (r.tasks as { [name: string]: any }[]).map((t, k) => {
    const mine = jobs.filter((j) => j[0] === k), next = mine.reduce((a, j) => (j[1] > time ? Math.min(a, j[1]) : a), Infinity), last = mine.reduce((a, j) => (j[3] !== null && j[3] <= time ? Math.max(a, j[3]) : a), -Infinity);
    const row = { name: t.name as string, queued: 0, last: last === -Infinity ? null : last, next: next === Infinity ? null : next };
    if (off) return { ...row, state: "controller off", since: off[0] as number };
    if (t.listed_to_ms !== null && time >= t.listed_to_ms) return { ...row, state: "not kept", since: null, last: null, next: null };
    const open = mine.filter((j) => j[1] <= time && (j[3] === null || j[3] > time)), now = open.find((j) => j[2] !== null && j[2] <= time), waiting = open.filter((j) => j !== now);
    if (now) {
      const on = now[5].find(([a, b]) => a <= time && time < b), before = now[5].filter(([, b]) => b <= time).at(-1);
      return { ...row, queued: waiting.length, state: on ? "runs" : "interrupted", since: on ? on[0] : before ? before[1] : now[2] };
    }
    return waiting.length ? { ...row, queued: waiting.length - 1, state: "waits", since: waiting[0]![1] } : { ...row, state: "idle", since: row.last };
  });
}
export const relaysOf = (model: Model) => new Set(model.processes.map((p) => p.id));
export const boolTags = (model: Model) => places(model).flatMap((p) => p.resource.tags.map((t) => ({ tag: t, label: model.controllers.length > 1 ? `${p.controller.name}: ${t.name}` : t.name })));
