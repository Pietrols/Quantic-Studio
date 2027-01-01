/** Controllers with their tasks, tags and running programs, and the motor starters wired to the tags. */
import { useEffect, useRef } from "react";
import { bench } from "../store";
import { Cards } from "./Channels";
import { Devices, SignalList } from "./Commissioning";
import { Actions } from "./Fields";
import { followLinks, freshId, freshName, inResource, moveInstance, places, removeTag, typeText, valueText, without, type AutomationDoc, type Instance, type Model, type Place, type Tag } from "./model";
import { removeSafely } from "./RowDialog";
import { plc, usePlc } from "./store";

const withModel = (model: Model): AutomationDoc => ({ ...plc.doc, model });
/** A tag of the same name and type for every input and output that has none yet, in one step of undo. */
export function makeTags(doc: AutomationDoc, place: Place, instance: Instance): { doc: AutomationDoc; made: number } {
  const model = doc.model, unit = model.program_units.find((u) => u.id === instance.unit_id), tags: Tag[] = [], links = [...instance.connections], ids: string[] = [];
  for (const v of unit?.variables.filter((x) => ["input", "output", "in_out"].includes(x.section) && !links.some((c) => c.variable_id === x.id)) ?? []) {
    const names = [...place.resource.tags, ...tags].map((t) => t.name), id = freshId(model, "tag", ids);
    ids.push(id);
    tags.push({ id, name: names.some((n) => n.toUpperCase() === v.name.toUpperCase()) ? freshName(names, `${v.name}_`) : v.name, type: v.type, ...(v.initial !== undefined ? { initial: v.initial } : {}), ...(v.unit ? { unit: v.unit } : {}) });
    links.push({ variable_id: v.id, tag_id: id });
  }
  const next = { ...instance, connections: links };
  return { made: tags.length, doc: { ...doc, studies: followLinks(doc.studies, model, instance, next), model: inResource(model, place.resource.id, (r) => ({ ...r, tags: [...r.tags, ...tags], program_instances: r.program_instances.map((i) => (i.id === instance.id ? next : i)) })) } };
}

export function Controllers() {
  const { doc } = usePlc(), m = doc.model;
  return <div className="scroll page"><h2>Controllers</h2>
    {!m.controllers.length && <div className="ways"><section className="way"><h3>Start new</h3><p>A controller with one task that runs every 100 ms. Then write a program, give it tags and run it in a study.</p><button className="primary" onClick={() => plc.open({ kind: "controller" })}>New controller</button></section>
      <section className="way"><h3>Bring what you have</h3><p>Files of the first PLC workspace, with their study and events, or a model from another project.</p><button onClick={() => plc.open({ kind: "import" })}>Import</button></section></div>}
    {places(m).map((p) => <One key={p.resource.id} place={p} />)}
    {m.controllers.length > 0 && <><p className="bar"><button onClick={() => plc.open({ kind: "controller" })}>New controller</button><button onClick={() => plc.open({ kind: "import" })}>Import</button><button onClick={() => plc.open({ kind: "model" })}>Everything as JSON</button></p>
      <section><h2>Motor starters</h2><p className="note">A contactor with an overload relay that reacts to the outputs of a program, so that a study has something to control.</p>
        {m.processes.length > 0 && <table><thead><tr><th>ID</th><th>Coil</th><th>Contactor feedback</th><th>Overload healthy</th><th /></tr></thead><tbody>{m.processes.map((s) => { const name = (id: string) => places(m).flatMap((p) => p.resource.tags).find((t) => t.id === id)?.name ?? "-"; return <tr key={s.id} onDoubleClick={() => plc.open({ kind: "process", id: s.id })}><td>{s.id}</td><td>{name(s.wiring.coil)}</td><td>{name(s.wiring.contactor_feedback)}</td><td>{name(s.wiring.overload_ok)}</td>
          <Actions><button aria-label={`Edit ${s.id}`} onClick={() => plc.open({ kind: "process", id: s.id })}>Edit</button><button aria-label={`Delete ${s.id}`} onClick={() => void removeSafely({ ...doc, model: { ...m, processes: without(m.processes, s.id) }, studies: doc.studies.map((x) => ({ ...x, events: x.events.filter((e) => e.target_id !== s.id) })) }, s.id)}>Delete</button></Actions></tr>; })}</tbody></table>}
        <button onClick={() => plc.open({ kind: "process" })}>New motor starter</button></section>
      <Devices /></>}
  </div>;
}
function One({ place }: { place: Place }) {
  const { controller: c, resource: r } = place, m = plc.doc.model, parent = r.id;
  const { state: { controller: chosen } } = usePlc(), box = useRef<HTMLElement>(null);
  useEffect(() => { if (chosen?.id === c.id) box.current?.scrollIntoView?.({ block: "start" }); }, [chosen]);
  const unitName = (id: string) => m.program_units.find((u) => u.id === id)?.name ?? "-", users = (tag: Tag) => r.program_instances.flatMap((i) => i.connections.filter((x) => x.tag_id === tag.id).map((x) => `${i.name}.${m.program_units.find((u) => u.id === i.unit_id)?.variables.find((v) => v.id === x.variable_id)?.name ?? "?"}`));
  const buttons = (kind: "task" | "tag" | "instance", id: string, name: string, next: () => AutomationDoc | Error) => <><button aria-label={`Edit ${name}`} onClick={() => plc.open({ kind, id, parent })}>Edit</button><button aria-label={`Delete ${name}`} onClick={() => void removeSafely(next(), name)}>Delete</button></>;
  return <section ref={box} className="controller" aria-label={c.name}><div className="bar"><h2>{c.name}{c.resources.length > 1 ? `, ${r.name}` : ""}</h2><span className="note">{c.profile.profile_id} {c.profile.version}</span><button aria-label={`Edit ${c.name}`} onClick={() => plc.open({ kind: "controller", id: c.id })}>Edit</button><button aria-label={`Delete ${c.name}`} onClick={() => void removeSafely(withModel({ ...m, controllers: without(m.controllers, c.id) }), c.name)}>Delete</button></div>
    <h3>Tasks</h3><table aria-label={`Tasks of ${c.name}`}><thead><tr><th>Name</th><th>Runs</th><th>Priority</th><th>Programs</th><th /></tr></thead><tbody>{r.tasks.map((t) => <tr key={t.id} onDoubleClick={() => plc.open({ kind: "task", id: t.id, parent })}><td>{t.name}</td><td>{t.kind === "cyclic" ? `every ${t.period_ms} ms` : `when ${r.tags.find((x) => x.id === t.trigger_tag_id)?.name ?? "?"} becomes true`}</td><td className="number">{t.priority}</td><td>{r.program_instances.filter((i) => i.task_id === t.id).map((i) => i.name).join(", ")}</td>
      <Actions>{buttons("task", t.id, t.name, () => ({ ...withModel(inResource(m, parent, (x) => ({ ...x, tasks: without(x.tasks, t.id) }))), studies: plc.doc.studies.map((s) => (s.costs ? { ...s, costs: s.costs.filter((x) => x.task_id !== t.id), ...(s.limits ? { limits: s.limits.filter((x) => x.task_id !== t.id) } : {}) } : s)) }))}</Actions></tr>)}</tbody></table><button onClick={() => plc.open({ kind: "task", parent })}>New task</button>
    <h3>Running programs</h3>{r.program_instances.length > 0 && <table aria-label={`Running programs of ${c.name}`}><thead><tr><th>Name</th><th>Program</th><th>Task</th><th title="Programs of a task run one after the other in each scan">Order</th><th>Connected</th><th /></tr></thead><tbody>{r.program_instances.map((i) => { const ports = m.program_units.find((u) => u.id === i.unit_id)?.variables.filter((v) => ["input", "output", "in_out"].includes(v.section)).length ?? 0, group = r.program_instances.filter((x) => x.task_id === i.task_id); return <tr key={i.id} onDoubleClick={() => plc.open({ kind: "instance", id: i.id, parent })}><td>{i.name}</td><td><button className="link" onClick={() => plc.set({ tab: "programs", unitId: i.unit_id })}>{unitName(i.unit_id)}</button></td><td>{r.tasks.find((t) => t.id === i.task_id)?.name ?? "-"}</td><td className="number">{group.indexOf(i) + 1} of {group.length}</td><td>{i.connections.length} of {ports}</td>
      <Actions>{group.length > 1 && ([[-1, "Earlier", "earlier"], [1, "Later", "later"]] as const).map(([by, text, word]) => <button key={by} aria-label={`Run ${i.name} ${word}`} disabled={by < 0 ? group[0] === i : group.at(-1) === i} onClick={() => plc.editModel(inResource(plc.doc.model, parent, (x) => moveInstance(x, i.id, by)))}>{text}</button>)}<button aria-label={`Make tags for ${i.name}`} disabled={i.connections.length >= ports} title="A tag of the same name for every input and output that has none" onClick={() => { const { doc, made } = makeTags(plc.doc, place, i); plc.edit(doc); bench.say("info", `${made} tag${made === 1 ? "" : "s"} made for ${i.name}`); }}>Make tags</button>{buttons("instance", i.id, i.name, () => ({ ...withModel(inResource(m, parent, (x) => ({ ...x, program_instances: without(x.program_instances, i.id) }))), studies: plc.doc.studies.map((s) => ({ ...s, events: s.events.filter((e) => e.target_id !== i.id) })) }))}</Actions></tr>; })}</tbody></table>}
      <button disabled={!m.program_units.some((u) => u.kind === "program") || !r.tasks.length} title={m.program_units.some((u) => u.kind === "program") ? "" : "Write a program first"} onClick={() => plc.open({ kind: "instance", parent })}>Run a program here</button>
    <h3>Tags</h3>{r.tags.length > 0 && <div className="scroll"><table aria-label={`Tags of ${c.name}`}><thead><tr><th>Name</th><th>Type</th><th>Start value</th><th>Unit</th><th>Used by</th><th>Description</th><th /></tr></thead><tbody>{r.tags.map((t) => <tr key={t.id} onDoubleClick={() => plc.open({ kind: "tag", id: t.id, parent })}><td>{t.name}</td><td>{typeText(t.type)}</td><td>{valueText(t.initial)}</td><td>{t.unit}</td><td>{users(t).join(", ")}</td><td>{t.description}</td><Actions>{buttons("tag", t.id, t.name, () => removeTag(plc.doc, t.id))}</Actions></tr>)}</tbody></table></div>}<button onClick={() => plc.open({ kind: "tag", parent })}>New tag</button>
    {c.resources[0] === r && <Cards controller={c} />}
    <SignalList controller={c} resource={r} />
  </section>;
}
