/** Single-line symbols in IEC 60617 style, drawn here, 44 units high and centred on zero. */
import type { ReactNode } from "react";

const letter = (text: string) => <text className="glyph" y="5" textAnchor="middle">{text}</text>;
const stubs = <path d="M0-22V-14M0 14V22" />;
export const SYMBOLS: Record<string, ReactNode> = {
  terminals: <path d="M-20 0H20" strokeWidth="4" />,
  relay: <><circle r="13" /><path d="M-5-6V6M0-5L6 0L0 5" /></>,
  zone: <><rect x="-12" y="-12" width="24" height="24" /><path d="M0-6L6 6H-6Z" /></>,
  fault: <path d="M4-18L-7 2H4L-4 18" />,
  lines: <path d="M0-22V22M-5-3L5 3M-5 1L5 7" />,
  transformers_2w: <><circle cy="-6" r="10" /><circle cy="7" r="10" /><path d="M0-22V-16M0 17V22" /></>,
  transformers_3w: <><circle cy="-8" r="9" /><circle cx="-7" cy="5" r="9" /><circle cx="7" cy="5" r="9" /><path d="M0-22V-17M-7 14V22M7 14V22" /></>,
  switches: <><rect x="-8" y="-8" width="16" height="16" /><path d="M0-22V-8M0 8V22" /></>,
  series_reactors: <><path d="M0-22V-12A12 12 0 1 1-12 0H0V22" /></>,
  external_grids: <><rect x="-14" y="-14" width="28" height="28" /><path d="M-14-14L14 14M14-14L-14 14" />{stubs}</>,
  synchronous_machines: <><circle r="14" />{letter("G")}{stubs}</>,
  static_generators: <><rect x="-14" y="-14" width="28" height="28" /><path d="M-14 14L14-14M-9-7H-2M3 8q3-5 5 0t5 0" />{stubs}</>,
  asynchronous_machines: <><circle r="14" />{letter("M")}{stubs}</>,
  loads: <path d="M0-22V2M-9 2H9L0 18Z" />,
  earthing_transformers: <><path d="M0-22V-12M0 4V11M-9 11H9M-6 15H6M-3 19H3" /><path d="M-7-12H7L-7 4H7" /></>,
  shunts: <path d="M0-22V-4M-11-4H11M-11 3H11M0 3V14M-8 14H8M-5 18H5" />,
};
export function Icon({ kind }: { kind: string }) {
  return <svg className="icon" viewBox="-24 -24 48 48" aria-hidden="true">{SYMBOLS[kind]}</svg>;
}
