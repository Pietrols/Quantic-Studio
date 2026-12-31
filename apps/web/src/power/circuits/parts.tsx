/** Circuit parts on the sheet: where their terminals are, how they look in IEC and ANSI style, and their names on paper. Drawn here, centred on zero. */
import type { ReactNode } from "react";
import type { Element, Port } from "./model";

export type Style = "iec" | "ansi";
type Pin = [x: number, y: number, dx: number, dy: number];
type Look = { w: number; h: number; pins: Record<string, Pin>; art: (style: Style) => ReactNode; upright?: boolean };
const side = (w = 30): Record<string, Pin> => ({ p: [-w, 0, -1, 0], n: [w, 0, 1, 0] });
const post = (h = 30): Record<string, Pin> => ({ p: [0, -h, 0, -1], n: [0, h, 0, 1] });
const letter = (t: string, y = 4, x = 0) => <text className="face" x={x} y={y} textAnchor="middle">{t}</text>;
const leads = <path d="M-30 0H-20M20 0H30" />, stubs = <path d="M0-30V-15M0 15V30" />;
const flat = (art: (s: Style) => ReactNode, more: Record<string, Pin> = {}): Look => ({ w: 60, h: 20, pins: { ...side(), ...more }, art });
const tall = (art: (s: Style) => ReactNode, more: Record<string, Pin> = {}): Look => ({ w: 40, h: 60, pins: { ...post(), ...more }, art, upright: true });
const round = (inner: ReactNode) => () => <>{stubs}<circle r="15" />{inner}</>;
const signs = <path d="M-3-9H3M0-12V-6M-3 9H3" />;
const diode = (extra: ReactNode) => () => <><path d="M-30 0H-8M8 0H30M8-9V9" /><path className="solid" d="M-8-9L8 0L-8 9Z" />{extra}</>;
const arrows = <path d="M0-12L8-20M8-20H3M8-20V-15M8-10L16-18M16-18H11M16-18V-13" />;
const diamond = (inner: ReactNode) => () => <><path d="M20-30V-15L35 0L20 15V30M20-15L5 0L20 15M-30-10H-8M-30 10H-8" /><circle cx="-6" cy="-10" r="2" /><circle cx="-6" cy="10" r="2" /><g transform="translate(20 0)">{inner}</g></>;
const DIAMOND: Record<string, Pin> = { p: [20, -30, 0, -1], n: [20, 30, 0, 1], cp: [-30, -10, -1, 0], cn: [-30, 10, -1, 0] };
const upward = <path d="M0 8V-8M0-8L-4-2M0-8L4-2" />;
const TWO: Record<string, Pin> = { p1: [-30, -20, -1, 0], n1: [-30, 20, -1, 0], p2: [30, -20, 1, 0], n2: [30, 20, 1, 0] };
const coils = <path d="M-30-20H-10M-30 20H-10M30-20H10M30 20H10M-10-20a7 6.7 0 0 1 0 13.4a7 6.7 0 0 1 0 13.4a7 6.7 0 0 1 0 13.2M10-20a7 6.7 0 0 0 0 13.4a7 6.7 0 0 0 0 13.4a7 6.7 0 0 0 0 13.2" />;
const machine = (t: string, pins: Record<string, Pin>, wires: string): Look => ({ w: 60, h: 60, pins: { ...pins, shaft: [30, 0, 1, 0] }, upright: true, art: () => <><path d={wires} /><path d="M18 0H30" strokeWidth="3.4" /><circle r="18" />{letter(t)}</> });
const PHASES: Record<string, Pin> = { a: [-30, -20, -1, 0], b: [-30, 0, -1, 0], c: [-30, 20, -1, 0] };
const shaft = (inner: ReactNode): Look => ({ w: 60, h: 40, pins: { shaft: [-30, 0, -1, 0] }, art: () => <><path d="M-30 0H-14" strokeWidth="3.4" />{inner}</> });
const amplifier: Look = { w: 60, h: 40, pins: { n: [-30, -10, -1, 0], p: [-30, 10, -1, 0], out: [30, 0, 1, 0] }, art: () => <><path d="M-30-10H-22M-30 10H-22M22 0H30" /><path className="body" d="M-22-22L22 0L-22 22Z" /><path d="M-18-10H-11M-18 10H-11M-14.5 6.5V13.5" /></> };

/** Parts with a symbol of their own. Every other element is a box with named terminals. */
export const LOOKS: Record<string, Look> = {
  resistor: flat((s) => (s === "iec" ? <>{leads}<rect className="body" x="-20" y="-7" width="40" height="14" /></> : <path d="M-30 0H-20L-16.7-8L-10 8L-3.3-8L3.3 8L10-8L16.7 8L20 0H30" />)),
  capacitor: flat(() => <path d="M-30 0H-4M4 0H30M-4-11V11M4-11V11" />),
  inductor: flat(() => <path d="M-30 0H-20a5 6 0 0 1 10 0a5 6 0 0 1 10 0a5 6 0 0 1 10 0a5 6 0 0 1 10 0H30" />),
  ammeter: flat(() => <>{leads}<circle r="13" />{letter("A")}<path d="M-20 0H-13M13 0H20" /></>),
  voltmeter: tall(round(letter("V"))),
  signal_generator: tall(round(<path d="M-9 0C-6-9-3-9 0 0S6 9 9 0" />)),
  power_meter: { w: 60, h: 60, pins: { p: [-30, 0, -1, 0], n: [30, 0, 1, 0], vp: [0, -30, 0, -1], vn: [0, 30, 0, 1] }, upright: true, art: () => <><path d="M-30 0H-15M15 0H30M0-30V-15M0 15V30" /><circle r="15" />{letter("W")}</> },
  diode: flat(diode(null)), ideal_diode: flat(diode(null)), zener: flat(diode(<path d="M8-9H3M8 9H13" />)), led: { ...flat(diode(arrows)), h: 40 },
  ideal_switch: { w: 60, h: 40, pins: { ...side(), gate: [0, -20, 0, -1] }, art: () => <><path d="M-30 0H-12L11-10M12 0H30M0-20V-6" /><circle cx="-12" cy="0" r="2" /><circle cx="12" cy="0" r="2" /></> },
  thyristor: { w: 60, h: 40, pins: { ...side(), gate: [0, -20, 0, -1] }, art: () => <>{diode(null)()}<path d="M0-20V-14L8-6" /></> },
  transistor_switch: { w: 60, h: 40, pins: { ...side(), gate: [0, -20, 0, -1] }, art: () => <path d="M-30 0H-12L-6-8M30 0H12L6-8M-9-8H9M-9-12H9M0-20V-12M12 0L12 12H4M-12 0V12H-4M4 7V17L-4 12ZM-4 7V17" /> },
  push_button: { ...flat(() => <><path d="M-30 0H-12M12 0H30M-14-9H14M0-9V-16M-5-16H5" /><circle cx="-12" cy="0" r="2" /><circle cx="12" cy="0" r="2" /></>), h: 40 },
  voltage_source: tall(round(signs)), current_source: tall(round(upward)),
  controlled_voltage: tall(() => <><path d="M0-30V-15L15 0L0 15V30M0-15L-15 0L0 15M-30 0H-15" />{signs}</>, { u: [-30, 0, -1, 0] }), controlled_current: tall(() => <><path d="M0-30V-15L15 0L0 15V30M0-15L-15 0L0 15M-30 0H-15" />{upward}</>, { u: [-30, 0, -1, 0] }),
  voltage_sensor: tall(() => <>{stubs}<circle r="15" />{letter("V")}<path d="M15 0H30" /></>, { out: [30, 0, 1, 0] }), current_sensor: { w: 60, h: 40, pins: { ...side(), out: [0, -20, 0, -1] }, art: () => <>{leads}<circle r="13" />{letter("A")}<path d="M-20 0H-13M13 0H20M0-13V-20" /></> },
  temperature_sensor: tall(() => <>{stubs}<circle r="15" />{letter("T")}<path d="M-30 0H-15" /></>, { temperature: [-30, 0, -1, 0] }),
  vcvs: { w: 70, h: 60, pins: DIAMOND, art: diamond(signs), upright: true }, ccvs: { w: 70, h: 60, pins: DIAMOND, art: diamond(signs), upright: true }, vccs: { w: 70, h: 60, pins: DIAMOND, art: diamond(upward), upright: true }, cccs: { w: 70, h: 60, pins: DIAMOND, art: diamond(upward), upright: true },
  coupled_inductors: { w: 60, h: 60, pins: TWO, art: () => <>{coils}<circle className="solid" cx="-14" cy="-25" r="1.5" /><circle className="solid" cx="14" cy="-25" r="1.5" /></>, upright: true },
  ideal_transformer: { w: 60, h: 60, pins: TWO, art: () => <>{coils}<path d="M-1.5-20V20M1.5-20V20" /><circle className="solid" cx="-14" cy="-25" r="1.5" /><circle className="solid" cx="14" cy="-25" r="1.5" /></>, upright: true },
  ground: { w: 20, h: 20, pins: { t: [0, -10, 0, -1] }, art: () => <path d="M0-10V0M-10 0H10M-6 4H6M-2 8H2" /> },
  bjt: { w: 40, h: 60, pins: { b: [-20, 0, -1, 0], c: [10, -30, 0, -1], e: [10, 30, 0, 1] }, art: () => <path d="M-20 0H-6M-6-13V13M-6-6L10-17V-30M-6 6L10 17V30" />, upright: true },
  mosfet: { w: 40, h: 60, pins: { g: [-20, 10, -1, 0], d: [10, -30, 0, -1], s: [10, 30, 0, 1], b: [20, 0, 1, 0] }, art: () => <path d="M-20 10H-8V-12M-3-15V-7M-3-4V4M-3 7V15M-3-11H10V-30M-3 11H10V30M-3 0H20" />, upright: true },
  opamp: amplifier, ideal_opamp: amplifier,
  dc_machine: machine("M", post(), "M0-30V-18M0 18V30"), dc_machine_wound: machine("M", { ...post(), fp: [-30, -10, -1, 0], fn: [-30, 10, -1, 0] }, "M0-30V-18M0 18V30M-30-10H-15M-30 10H-15"),
  induction_machine: machine("M~", PHASES, "M-30-20H-11L-9-15M-30 0H-18M-30 20H-11L-9 15"), pm_machine: machine("PM", PHASES, "M-30-20H-11L-9-15M-30 0H-18M-30 20H-11L-9 15"),
  inertia: shaft(<><rect className="body" x="-14" y="-16" width="28" height="32" />{letter("J")}</>), friction: shaft(<path d="M-14-10V10M-14 10H14M-10 10l-4 6M-2 10l-4 6M6 10l-4 6M14 10l-4 6M-14-10H4V4" />), load_torque: shaft(<path d="M-14-12A16 16 0 1 1-14 12M-14 12L-6 11M-14 12L-12 4" />), fan_load: shaft(<><circle r="14" /><path d="M0 0C-4-6-3-11 0-12S4-6 0 0C7 0 11 3 10 6S4 5 0 0C-3 6-8 8-10 6S-7 0 0 0" /></>),
  gearbox: { w: 60, h: 40, pins: { fast: [-30, 0, -1, 0], slow: [30, 0, 1, 0] }, art: () => <><path d="M-30 0H-8M8 0H30" strokeWidth="3.4" /><rect x="-10" y="-7" width="9" height="14" /><rect x="1" y="-16" width="9" height="32" /></> },
  elastic_shaft: { w: 60, h: 20, pins: { one: [-30, 0, -1, 0], two: [30, 0, 1, 0] }, art: () => <path d="M-30 0H-18L-14-7L-7 7L0-7L7 7L14-7L18 0H30" /> },
  speed_sensor: { w: 60, h: 40, pins: { shaft: [-30, 0, -1, 0], out: [30, 0, 1, 0] }, art: () => <><path d="M-30 0H-14" strokeWidth="3.4" /><circle r="14" />{letter("n")}<path d="M14 0H30" /></> }, angle_sensor: { w: 60, h: 40, pins: { shaft: [-30, 0, -1, 0], out: [30, 0, 1, 0] }, art: () => <><path d="M-30 0H-14" strokeWidth="3.4" /><circle r="14" />{letter("\u03d5")}<path d="M14 0H30" /></> },
  controlled_torque: { w: 60, h: 40, pins: { u: [-30, 0, -1, 0], shaft: [30, 0, 1, 0] }, art: () => <><path d="M14 0H30" strokeWidth="3.4" /><circle r="14" />{letter("T")}<path d="M-30 0H-14" /></> },
  logic_clock: { w: 60, h: 20, pins: { out: [30, 0, 1, 0] }, art: () => <><rect className="body" x="-30" y="-10" width="50" height="20" /><path d="M20 0H30M-22 5H-16V-5H-8V5H0V-5H8V5H14" /></> },
  logic_probe: { w: 40, h: 20, pins: { in: [-20, 0, -1, 0] }, art: () => <><path d="M-20 0H-10" /><circle r="10" /><path d="M-7-7L7 7M7-7L-7 7" /></> },
  pull_up: { w: 20, h: 40, pins: { out: [0, 20, 0, 1] }, art: (s) => <><path d="M0-20V-14M0 12V20M-6-20H6" />{s === "iec" ? <rect className="body" x="-5" y="-14" width="10" height="26" /> : <path d="M0-14L-6-11L6-6L-6-1L6 4L-6 9L0 12" />}</> },
  pull_down: { w: 20, h: 40, pins: { out: [0, -20, 0, -1] }, art: (s) => <><path d="M0 20V14M0-12V-20M-6 20H6" />{s === "iec" ? <rect className="body" x="-5" y="-12" width="10" height="26" /> : <path d="M0-12L-6-9L6-4L-6 1L6 6L-6 11L0 14" />}</> },
  connector: { w: 20, h: 20, pins: { t: [10, 0, 1, 0] }, art: () => <><circle r="4" className="solid" /><path d="M4 0H10" /></> },
};
const GATES: Record<string, [sign: string, bubble: boolean, shape: "and" | "or" | "xor" | "one"]> = { and_gate: ["&", false, "and"], nand_gate: ["&", true, "and"], or_gate: ["\u22651", false, "or"], nor_gate: ["\u22651", true, "or"], xor_gate: ["=1", false, "xor"], xnor_gate: ["=1", true, "xor"], not_gate: ["1", true, "one"], buffer: ["1", false, "one"] };
export const isGate = (type: string) => type in GATES;
/** A gate for any number of inputs. IEC: a box with the sign of the rule. ANSI: a shape of its own. */
export function gateArt(type: string, inputs: number, h: number, style: Style): ReactNode {
  const [sign, bubble, shape] = GATES[type]!, end = bubble ? 14 : 20, rows = Array.from({ length: inputs }, (_, k) => (k - (inputs - 1) / 2) * 20), top = -h / 2 + 2, low = h / 2 - 2;
  const wires = rows.map((y) => `M-30 ${y}H${style === "ansi" && (shape === "or" || shape === "xor") ? -16 : -20}`).join("") + "M20 0H30", ring = bubble && <circle cx="17" cy="0" r="3" />;
  if (style === "iec") return <><path d={wires} /><rect className="body" x="-20" y={top} width={end + 20} height={h - 4} />{letter(sign, top + 14, (end - 20) / 2)}{ring}</>;
  const outline = shape === "one" ? `M-20 ${top}L${end} 0L-20 ${low}Z` : shape === "and" ? `M-20 ${top}H${end - 17}A17 ${h / 2 - 2} 0 0 1 ${end - 17} ${low}H-20Z` : `M-20 ${top}Q${end - 14} ${top} ${end} 0Q${end - 14} ${low} -20 ${low}Q-11 0 -20 ${top}Z`;
  return <><path d={wires} /><path className="body" d={outline} />{shape === "xor" && <path d={`M-25 ${top}Q-16 0 -25 ${low}`} />}{ring}</>;
}
/** Terminals of a box: what drives or gives a signal on the right, the rest on the left; terminals of one kind are shared out. */
export function boxSides(ports: Port[]): [Port[], Port[]] {
  const right = ports.filter((p) => p.kind === "output" || p.way === "out"), left = ports.filter((p) => !right.includes(p));
  if (right.length || left.length < 3) return [left, right];
  const half = Math.ceil(left.length / 2);
  return [left.slice(0, half), left.slice(half)];
}
const REFERENCE: Record<string, string> = {
  resistor: "R", capacitor: "C", inductor: "L", coupled_inductors: "T", ideal_transformer: "T", voltage_source: "V", current_source: "I", vcvs: "E", vccs: "G", ccvs: "H", cccs: "F", diode: "D", zener: "D", led: "D", ideal_diode: "D", bjt: "Q", mosfet: "Q", thyristor: "Q", transistor_switch: "Q",
  ideal_switch: "S", push_button: "S", logic_button: "S", opamp: "U", ideal_opamp: "U", ground: "GND", signal_generator: "GEN", power_meter: "PM", oscilloscope: "OSC", bode_plotter: "BP", ammeter: "AM", voltmeter: "VM", dc_machine: "M", dc_machine_wound: "M", induction_machine: "M", pm_machine: "M", stepper: "M", servo: "M", connector: "X",
};
/** The letter before the number of a part: R1, C1, U1. Signal blocks keep the name of their type. */
export const referenceOf = (type: string, group: string): string | null => REFERENCE[type] ?? (["Logic", "Virtual parts", "Microcontroller", "Between logic and circuit"].includes(group) ? "U" : null);
/** Marks of a part that follow from a field: the arrow of a transistor. */
export function arrowOf(e: Element): ReactNode {
  const p = e.parameters?.polarity;
  if (e.type === "bjt") return p === "pnp" ? <path className="solid" d="M-2 9L6 8L3 14Z" /> : <path className="solid" d="M8 15.5L0 15L4 9Z" />;
  if (e.type === "mosfet") return p === "p" ? <path className="solid" d="M10 0L3-4V4Z" /> : <path className="solid" d="M-3 0L4-4V4Z" />;
  return null;
}
export type { Look };
