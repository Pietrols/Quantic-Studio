/** The face of a block: outline and a small picture or the value that matters most. Drawn here, centred on zero. */
import type { ReactNode } from "react";
import { faceText, isBox, polynomial, portNames, shapeOf, turned, type Point } from "./geometry";
import { LOOKS, arrowOf, boxSides, gateArt, isGate, type Style } from "./parts";
import { valueText, type Element, type Port, type Sym } from "./model";

const axes = <path className="faint" d="M-14 10H14M-10 14V-12" />;
const cross = <path className="faint" d="M-14 0H14M0-13V13" />;
const PICTURES: Record<string, ReactNode> = {
  step: <>{axes}<path d="M-13 10H-2V-7H13" /></>,
  ramp: <>{axes}<path d="M-13 10H-6L12-9" /></>,
  sine: <>{cross}<path d="M-13 0C-9-14-4-14 0 0S9 14 13 0" /></>,
  pulse: <>{axes}<path d="M-13 10H-9V-6H-3V10H3V-6H9V10H13" /></>,
  clock: <><circle r="11" /><path d="M0-7V0L5 3" /></>,
  noise: <>{cross}<path d="M-13 2L-10-6L-7 7L-4-3L-1 9L2-9L5 3L8-5L11 6L13-1" /></>,
  time_table: <>{axes}<path d="M-13 6L-6-4L1 2L12-8" /><path className="solid" d="M-8-6h4v4h-4zM-1 0h4v4h-4z" /></>,
  scope: <><rect x="-13" y="-11" width="26" height="22" rx="2" /><path d="M-10 4C-7-9-4-9-1 1S6 6 10-4" /></>,
  saturation: <>{cross}<path d="M-13 8H-6L6-8H13" /></>,
  dead_zone: <>{cross}<path d="M-13 9L-5 0H5L13-9" /></>,
  relay: <>{cross}<path d="M-13 8H5V-8M13-8H-5V8" /></>,
  sign: <>{cross}<path d="M-13 8H0V-8H13" /></>,
  absolute: <>{axes}<path d="M-12-8L0 10L12-8" /></>,
  rate_limiter: <>{axes}<path d="M-13 10H-8L6-7H13" /><path className="faint" d="M-8 10V-7H6" /></>,
  zero_order_hold: <>{axes}<path d="M-13 7H-6V1H0V-6H6V-1H13" /></>,
  lookup_table: <>{axes}<path d="M-12 8C-4 8-4-6 12-8" /></>,
  lookup_table_2d: <path d="M-12-10H12V10H-12ZM-12-3H12M-12 4H12M-4-10V10M4-10V10" />,
  switch: <path d="M-14-10H-5L9-1M-14 10H-5M9 0H14" />,
  friction_mass: <><rect x="-9" y="-9" width="18" height="13" /><path d="M-14 4H14M-12 9l4-5M-5 9l4-5M2 9l4-5M9 9l4-5" /></>,
  terminator: <path d="M-10 0H0M0-8V8M4-5V5M8-2V2" />,
  enable: <path d="M-13 8H-6V-7H6V8H13" />,
  trigger: <path d="M-12 8H0V-8H12M-4 0L0-6L4 0" />,
  selector: <path d="M-14-8H-4M-14 0H14M-14 8H-4" />,
};
const word = (text: string, more = {}) => <text className="face" textAnchor="middle" y="4" {...more}>{text}</text>;
const fraction = (top: string, bottom: string, w: number) => <><text className="face" textAnchor="middle" y="-5">{top}</text><path d={`M${-w / 2 + 6} 0H${w / 2 - 6}`} /><text className="face" textAnchor="middle" y="13">{bottom}</text></>;
const cut = (text: string, w: number) => { const most = Math.floor((w - 8) / 6.2); return text.length > most ? `${text.slice(0, most - 2)}..` : text; };

const turnText = (s: Pick<Sym, "rotation" | "mirrored">) => `${s.rotation ? `rotate(${s.rotation})` : ""}${s.mirrored ? " scale(-1 1)" : ""}` || undefined;
export function Face(props: { element: Element; ports: Port[]; sym: Pick<Sym, "rotation" | "mirrored">; title: string; style: Style }) {
  const { element: e, ports, sym, title, style } = props;
  // Letters inside a symbol stay upright: the style sheet turns them back by this.
  const back = { "--back": `${sym.mirrored ? "scale(-1, 1) " : ""}rotate(${-(sym.rotation ?? 0)}deg)` } as React.CSSProperties;
  if (LOOKS[e.type]) return <g className="part" style={back} transform={turnText(sym)}>{LOOKS[e.type]!.art(style)}{arrowOf(e)}</g>;
  if (isGate(e.type)) return <g className="part" style={back} transform={turnText(sym)}>{gateArt(e.type, ports.length - 1, shapeOf(e, ports, title).h, style)}</g>;
  return <Box {...props} />;
}
function Box({ element: e, ports, sym, title }: { element: Element; ports: Port[]; sym: Pick<Sym, "rotation" | "mirrored">; title: string; style: Style }) {
  const { w, h, round } = shapeOf(e, ports, title), upright = (sym.rotation ?? 0) % 180 !== 0, W = upright ? h : w, H = upright ? w : h, p = e.parameters ?? {}, ins = ports.filter((x) => x.kind !== "output");
  const put = (x: number, y: number): Point => turned({ x, y }, sym), corner = (x: number, y: number) => { const q = put(x, y); return `${q.x} ${q.y}`; };
  const outline = round ? <circle className="body" r={w / 2} /> : e.type === "gain" ? <path className="body" d={`M${corner(-w / 2, -h / 2)}L${corner(w / 2, 0)}L${corner(-w / 2, h / 2)}Z`} />
    : e.type === "mux" ? <rect className="body solid" x={-Math.min(W, H === h ? 6 : W) / 2} y={-(H === h ? H : 6) / 2} width={H === h ? 6 : W} height={H === h ? H : 6} />
    : e.type === "terminator" ? null : <rect className="body" x={-W / 2} y={-H / 2} width={W} height={H} rx={e.type === "inport" || e.type === "outport" ? 10 : 0} />;
  const signs = e.type === "sum" ? valueText(p.signs ?? "++") : e.type === "product" && valueText(p.operations ?? "**").includes("/") ? valueText(p.operations).replaceAll("*", "\u00d7").replaceAll("/", "\u00f7") : "";
  const marks = signs && ins.map((port, k) => {
    const at = round ? (k === 1 ? put(6, h / 2 - 7) : k === 2 ? put(6, -h / 2 + 7) : put(-w / 2 + 8, 0)) : put(-w / 2 + 9, (k - (ins.length - 1) / 2) * 20);
    return <text key={port.id} className="mark" x={at.x} y={at.y + 4} textAnchor="middle">{signs[k] === "-" ? "\u2212" : signs[k]}</text>;
  });
  const names = portNames(e, ports), box = isBox(e, ports), [left_, right_] = box ? boxSides(ports) : [[], []];
  const labels = [...names].map(([id, text]) => {
    if (box) {
      const out = right_.some((p) => p.id === id), list = out ? right_ : left_, k = list.findIndex((p) => p.id === id), rows = Math.round((h - 20) / 20), at = put((out ? 1 : -1) * (w / 2 - 5), (k - (rows - 1) / 2) * 20 + 10);
      return <text key={id} className="port-name" x={at.x} y={at.y + 3} textAnchor={upright ? "middle" : at.x < 0 ? "start" : "end"}>{text}</text>;
    }
    const port = ports.find((x) => x.id === id)!, side = ports.filter((x) => (x.kind === "output") === (port.kind === "output")), out = port.kind === "output", at = put((out ? 1 : -1) * (w / 2 - 5), (side.indexOf(port) - (side.length - 1) / 2) * 20), left = at.x < 0;
    return <text key={id} className="port-name" x={at.x} y={at.y + 3} textAnchor={upright ? "middle" : left ? "start" : "end"}>{text}</text>;
  });
  const text = cut(faceText(e, title), Math.max(W, upright ? H : 0)), lean = upright && text.length * 6.5 > W ? { transform: "rotate(-90)" } : undefined;
  const inside = e.type === "transfer_function" || e.type === "discrete_transfer_function" ? fraction(cut(polynomial(p.numerator, e.type === "transfer_function" ? "s" : "z", "1"), w), cut(polynomial(p.denominator, e.type === "transfer_function" ? "s" : "z", e.type === "transfer_function" ? "D(s)" : "D(z)"), w), w)
    : e.type === "integrator" ? fraction("1", "s", 34) : e.type === "discrete_integrator" ? fraction("T", "z - 1", 46) : e.type === "unit_delay" ? fraction("1", "z", 34)
    : e.type === "product" ? !signs && word("\u00d7", { className: "face big" }) : e.type === "inport" || e.type === "outport" ? word(cut(e.id, 44)) : box ? word(cut(e.type !== "subsystem" ? title : e.name && e.name !== e.id ? e.name : e.system !== e.id ? e.system ?? "" : "", W), { y: -H / 2 + 14, className: "face small" }) : PICTURES[e.type] ?? (text && word(text, e.type === "gain" ? { x: put(-w / 8, 0).x, ...lean } : lean));
  return <>{outline}<g transform={lean && /transfer_function$/.test(e.type) ? "rotate(-90)" : undefined}>{inside}</g>{marks}{labels}</>;
}
/** The same picture for the library. */
export function LibraryIcon({ type, title, ports, style }: { type: string; title: string; ports: Port[]; style: Style }) {
  const e: Element = { id: type, type, parameters: {} }, { w } = shapeOf(e, ports, title), wide = 66;
  // A face that is wider than the picture is shown by the first letters of its name.
  if (w > 60) return <svg className="icon circuit-icon" viewBox="-33 -33 66 66" aria-hidden="true"><rect className="body" x="-30" y="-20" width="60" height="40" />{word(title.split(/[\s-]+/).filter((s) => s.length > 2).slice(0, 3).map((s) => s[0]!.toUpperCase()).join(""), { className: "face big", y: 7 })}</svg>;
  return <svg className="icon circuit-icon" viewBox={`${-wide / 2} ${-wide / 2} ${wide} ${wide}`} aria-hidden="true"><Face element={e} ports={ports} sym={{}} title={title} style={style} /></svg>;
}
