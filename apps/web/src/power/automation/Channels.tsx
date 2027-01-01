/** Input and output cards: their channels, what an analog channel does to its raw number, and what it did in a run. */
import { plc } from "./store";
import { Actions, Check, Parsed, Pick, Real, Text, Whole, having } from "./Fields";
import { versioned } from "./ladder";
import { PARTS, baseOf, duration, freshId, freshName, putIn, removeChannels, type AutomationDoc, type Channel, type Controller, type IoModule, type Limits as ChannelLimits, type Scaling, type Tag } from "./model";
import { RowDialog, removeSafely } from "./RowDialog";

const ANSWERS: [ChannelLimits["answer"], string][] = [["last", "the last good value"], ["low", "the low end of the scaling"], ["high", "the high end of the scaling"], ["value", "a value of your own"]];
export const REASONS: Record<string, string> = { GOOD: "good", NO_VALUE: "no value yet", STALE: "stale", UNDER: "below the lower limit", OVER: "above the upper limit", RANGE: "does not fit the tag" };
const num = (v: number) => String(Number(v.toPrecision(7)));
/** The settings of a channel in words. What is missing was not given, so nothing is checked for it. */
export function settingsText(p: Partial<Channel>): string {
  const g = p.limits, s = p.scaling;
  return [s && `${num(s.raw_low)} to ${num(s.raw_high)} is ${num(s.low)} to ${num(s.high)}${s.unit ? ` ${s.unit}` : ""}`,
    g && `bad ${[g.under !== undefined && `below ${num(g.under)}`, g.over !== undefined && `above ${num(g.over)}`].filter(Boolean).join(" or ")}, then ${g.answer === "value" ? num(g.value ?? 0) : ANSWERS.find(([a]) => a === g.answer)![1]}`,
    p.filter_ms && `filter ${p.filter_ms} ms`, p.deadband && `deadband ${num(p.deadband)}`, p.stale_after_ms && `stale after ${p.stale_after_ms} ms`].filter(Boolean).join("; ");
}
const withCards = (controller: string, change: (c: Controller) => Controller): AutomationDoc => ({ ...plc.doc, model: versioned({ ...plc.doc.model, controllers: plc.doc.model.controllers.map((c) => (c.id === controller ? change(c) : c)) }) });
const tagsOf = (c: Controller): Tag[] => c.resources.flatMap((r) => r.tags);

export function Cards({ controller: c }: { controller: Controller }) {
  const name = (id: string | null | undefined) => tagsOf(c).find((t) => t.id === id)?.name ?? "";
  return <><h3>Input and output cards</h3>{c.io_modules.map((m) => <div key={m.id}><div className="bar"><b>{m.name}</b><button aria-label={`Edit card ${m.name}`} onClick={() => plc.open({ kind: "module", id: m.id, parent: c.id })}>Edit</button><button aria-label={`Delete card ${m.name}`} onClick={() => void removeSafely(removeChannels({ ...plc.doc, model: { ...plc.doc.model, controllers: plc.doc.model.controllers.map((x) => (x.id === c.id ? { ...x, io_modules: x.io_modules.filter((y) => y.id !== m.id) } : x)) } }, m.channels.map((x) => x.id)), m.name)}>Delete</button></div>
    {m.channels.length > 0 && <div className="scroll"><table aria-label={`Channels of ${m.name}`}><thead><tr><th>Name</th><th>Kind</th><th>Tag</th><th>What it does</th><th>Good value in</th><th /></tr></thead><tbody>{m.channels.map((x) => <tr key={x.id} onDoubleClick={() => plc.open({ kind: "channel", id: x.id, parent: m.id })}><td>{x.name}</td><td>{x.signal} {x.direction}</td><td>{name(x.tag_id)}</td><td>{settingsText(x) || (x.signal === "analog" ? "passes the raw number on" : "")}</td><td>{name(x.quality_tag_id)}</td>
      <Actions><button aria-label={`Edit channel ${x.name}`} onClick={() => plc.open({ kind: "channel", id: x.id, parent: m.id })}>Edit</button><button aria-label={`Delete channel ${x.name}`} onClick={() => void removeSafely(removeChannels({ ...plc.doc, model: { ...plc.doc.model, controllers: plc.doc.model.controllers.map((y) => ({ ...y, io_modules: y.io_modules.map((z) => ({ ...z, channels: z.channels.filter((w) => w.id !== x.id) })) })) } }, [x.id]), x.name)}>Delete</button></Actions></tr>)}</tbody></table></div>}
    <button onClick={() => plc.open({ kind: "channel", parent: m.id })} aria-label={`New channel in ${m.name}`}>New channel</button></div>)}
    <p><button onClick={() => plc.open({ kind: "module", parent: c.id })}>New card</button></p></>;
}
export function ModuleDialog({ row, parent }: { row: IoModule | undefined; parent: string }) {
  const m = plc.doc.model, c = m.controllers.find((x) => x.id === parent)!;
  return <RowDialog title={row ? `Card: ${row.name}` : "New card"} isNew={!row} initial={row ?? ({ id: freshId(m, "card"), name: freshName(c.io_modules.map((x) => x.name), "Card "), channels: [] } as IoModule)} draft={(r) => withCards(parent, (x) => ({ ...x, io_modules: putIn(x.io_modules, r) }))}>{(r, set, error) =>
    <><Text live label="Name" value={r.name} error={error("name")} onChange={(name) => set({ ...r, name: name! })} /><p className="note">A card holds channels. Each channel connects one wire with one tag. No card of a real maker is meant.</p></>}</RowDialog>;
}
export function ChannelDialog({ row, parent }: { row: Channel | undefined; parent: string }) {
  const m = plc.doc.model, c = m.controllers.find((x) => x.io_modules.some((y) => y.id === parent))!, card = c.io_modules.find((y) => y.id === parent)!, tags = tagsOf(c), base = (t: Tag | undefined) => (t ? baseOf(t.type, m) : undefined);
  const fits = (x: Channel, t: Tag) => { const b = base(t); return x.signal === "digital" ? b === "BOOL" : typeof b === "string" && !["BOOL", "TIME", "STRING"].includes(b); };
  const start = (): Channel => ({ id: freshId(m, "channel"), name: freshName(c.io_modules.flatMap((x) => x.channels.map((y) => y.name)), "AI"), direction: "input", signal: "analog", tag_id: null });
  /** Parts that a channel of this kind cannot have go away with the change of the kind. */
  const turn = (x: Channel, next: Partial<Channel>): Channel => { const y = { ...x, ...next }, gone = PARTS.filter((p) => y.signal === "digital" || (y.direction === "output" && p !== "scaling")); for (const p of gone) delete y[p]; if (y.tag_id && !fits(y, tags.find((t) => t.id === y.tag_id)!)) y.tag_id = null; return y; };
  const unit = (x: Channel, s: Scaling): Scaling => having(s, "unit", tags.find((t) => t.id === x.tag_id)?.unit);
  return <RowDialog title={row ? `Channel: ${row.name}` : "New channel"} isNew={!row} initial={row ?? start()} draft={(x) => withCards(c.id, (y) => ({ ...y, io_modules: y.io_modules.map((z) => (z.id === card.id ? { ...z, channels: putIn(z.channels, x) } : z)) }))}>{(x, set, error) => {
    const s = x.scaling, g = x.limits, tag = tags.find((t) => t.id === x.tag_id), real = ["REAL", "LREAL"].includes(String(base(tag)));
    const line = (key: "raw_low" | "raw_high" | "low" | "high", label: string, hint?: string) => <Real live label={label} unit={key.startsWith("raw") ? "raw" : (tag?.unit ?? "")} value={s![key]} error={error(`scaling.${key}`)} {...(hint ? { hint } : {})} onChange={(v) => set({ ...x, scaling: { ...s!, [key]: v! } })} />;
    return <><Text live label="Name" value={x.name} error={error("name")} hint="For example the tag number on the drawing, LT101" onChange={(name) => set({ ...x, name: name! })} />
      <Pick label="Signal" value={x.signal} options={[["analog", "analog: a number"], ["digital", "digital: on or off"]]} onChange={(signal) => set(turn(x, { signal }))} /><Pick label="Direction" value={x.direction} options={[["input", "input: from the plant"], ["output", "output: to the plant"]]} onChange={(direction) => set(turn(x, { direction }))} />
      <Pick label="Tag" empty="none" value={x.tag_id ?? ""} error={error("tag_id")} options={tags.filter((t) => fits(x, t)).map((t) => [t.id, t.unit ? `${t.name} (${t.unit})` : t.name])} onChange={(id) => { const next = { ...x, tag_id: id || null }; set(next.scaling ? { ...next, scaling: unit(next, next.scaling) } : next); }} />
      {x.signal === "analog" && <fieldset><legend>Scaling</legend><Check label="Turn the raw number into engineering units" value={!!s} {...(real || s ? {} : { hint: "The tag must be REAL or LREAL, because a scaled value has decimals" })} onChange={(on) => set(on ? { ...x, scaling: unit(x, { raw_low: 0, raw_high: 100, low: 0, high: 100 }) } : having(x, "scaling", undefined))} />
        {s && <><div className="pairs">{line("raw_low", "Raw value 1")}{line("low", "Value 1")}{line("raw_high", "Raw value 2")}{line("high", "Value 2")}</div><small>Two points of a straight line, from the data sheets of your card and your transmitter. The line may fall, and it goes on beyond the points.{error("scaling", "scaling.unit") && <b className="error"> Error: {error("scaling", "scaling.unit")}</b>}</small></>}</fieldset>}
      {x.signal === "analog" && x.direction === "input" && <><fieldset><legend>Bad values</legend><Real live optional label="Bad below" unit="raw" value={g?.under} error={error("limits", "limits.under")} onChange={(v) => set(limit(x, { under: v }))} /><Real live optional label="Bad above" unit="raw" value={g?.over} error={error("limits.over")} onChange={(v) => set(limit(x, { over: v }))} />
          {g && <Pick label="The tag then gets" value={g.answer} error={error("limits.answer")} options={ANSWERS.filter(([a]) => s || (a !== "low" && a !== "high"))} onChange={(answer) => set({ ...x, limits: having({ ...g, answer: answer as ChannelLimits["answer"] }, "value", undefined) as ChannelLimits })} />}
          {g?.answer === "value" && <Real live label="Value" unit={tag?.unit ?? ""} value={g.value} error={error("limits.value")} onChange={(v) => set({ ...x, limits: { ...g, value: v! } })} />}
          <Parsed<number> live optional label="Stale after" unit="ms" value={x.stale_after_ms} show={(v) => (v === undefined ? "" : String(v))} parse={duration} error={error("stale_after_ms")} hint="Bad when no new value arrived for this long" onChange={(v) => set(having(x, "stale_after_ms", v))} />
          <Pick label="Good value in" empty="none" value={x.quality_tag_id ?? ""} error={error("quality_tag_id")} hint="A BOOL tag that is TRUE while the value is good. A program should look at it before it trusts the value" options={tags.filter((t) => base(t) === "BOOL").map((t) => [t.id, t.name])} onChange={(id) => set(having(x, "quality_tag_id", id || undefined))} />
          <small>An empty box is not checked. Where a wire break begins depends on your card, so nothing is filled in for you.</small></fieldset>
        <fieldset><legend>Calming</legend><Whole live optional label="Filter" unit="ms" min={1} max={3600000} value={x.filter_ms} error={error("filter_ms")} hint="Time constant. After this time 63 % of a step have arrived" onChange={(v) => set(having(x, "filter_ms", v))} /><Real live optional label="Deadband" unit={tag?.unit ?? ""} value={x.deadband} error={error("deadband")} hint="A smaller change is not passed on" onChange={(v) => set(having(x, "deadband", v))} /></fieldset></>}</>; }}</RowDialog>;
}
/** Limits without any side are no limits. */
function limit(x: Channel, side: { under?: number | undefined; over?: number | undefined }): Channel {
  const [key, value] = Object.entries(side)[0]! as ["under" | "over", number | undefined], { [key]: _, ...rest } = x.limits ?? { answer: "last" as const }, next = (value === undefined ? rest : { ...rest, [key]: value }) as ChannelLimits;
  return having(x, "limits", next.under === undefined && next.over === undefined ? undefined : next);
}

/** What the channels did in a run. */
export function ChannelResults({ rows }: { rows: Record<string, any>[] }) {
  const value = (v: unknown, unit: string | null) => (v === null || v === undefined ? "none" : `${typeof v === "number" ? num(v) : v}${unit ? ` ${unit}` : ""}`);
  return <><h3>Channels</h3><div className="scroll"><table aria-label="Channels of the run"><thead><tr><th>Channel</th><th>Tag</th><th>Settings</th><th>Last raw value</th><th>Last value</th><th>Quality at the end</th><th>Bad in all</th><th>First bad at</th><th>Last arrived at</th></tr></thead><tbody>{rows.map((c) => <tr key={c.id}><td>{c.label} ({c.direction})</td><td>{c.tag}</td><td>{settingsText(c.parts)}</td><td className="number">{value(c.raw, null)}</td><td className="number">{value(c.value, c.unit)}</td>
    {c.direction === "input" ? <><td className={c.quality === "GOOD" ? "" : "stale"}>{REASONS[c.quality] ?? c.quality}</td><td className={c.bad_ms ? "number stale" : "number"} title={Object.entries(c.reasons).map(([k, v]) => `${REASONS[k]}: ${v} ms`).join(", ")}>{c.bad_ms} ms</td><td className="number">{c.first_bad_ms === null ? "never" : `${c.first_bad_ms} ms`}</td><td className="number">{c.updated_ms === null ? "never" : `${c.updated_ms} ms`}</td></> : <td colSpan={4} />}</tr>)}</tbody></table></div></>;
}
