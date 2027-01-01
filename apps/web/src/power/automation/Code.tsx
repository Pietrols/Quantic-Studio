/** The text of a program. A plain text box takes the input; the marked text, the line numbers and the values of a session lie behind and beside it. */
import { memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Diagnostic } from "../api";
import { bench } from "../store";
import { walker, type Frame } from "./debugger";
import { cell } from "./Fields";
import { textOf, type Unit } from "./model";
import { byLine, complete, indentAfter, tokens, NO_SYMBOLS, type Offer, type Symbols, type Token } from "./st";
import { plc, usePlc } from "./store";

const LINE = 18, MOST_LINES = 3000; // px, as in the style sheet; a longer text is shown without marks
type Mark = { wrong?: string; column?: number; now?: "here" | "call" | "fault"; beside?: string };
const Line = memo(function Line({ text, row, mark }: { text: string; row: string; mark: string }) {
  const { wrong, column = 1, now, beside } = JSON.parse(mark) as Mark, parts: React.ReactNode[] = [];
  let at = 0;
  for (const [k, t] of (JSON.parse(row) as Token[]).entries()) {
    if (t.start > at) parts.push(text.slice(at, t.start));
    const bad = wrong !== undefined && t.start <= column - 1 && column - 1 < t.end;
    parts.push(<span key={k} className={`${t.kind}${bad ? " bad" : ""}`}>{text.slice(t.start, t.end)}</span>);
    at = t.end;
  }
  return <div className={`code-line${now ? ` ${now}` : ""}`}>{parts}{text.slice(at)}{wrong !== undefined && column > text.length && <span className="bad"> </span>}{beside && <span className="beside">{beside}</span>}{"\n"}</div>;
});
/** Values of one scan as a short text for each line. */
export function besideOf(frame: Frame | undefined): Map<number, string> {
  const lines = new Map<number, string[]>();
  for (const b of frame?.beside ?? []) lines.set(b.line, [...(lines.get(b.line) ?? []), b.name === null ? cell(b.value) : typeof b.value === "object" && b.value !== null ? `${b.name}: ${cell(b.value)}` : `${b.name} = ${cell(b.value)}`]);
  return new Map([...lines].map(([line, texts]) => [line, texts.join(";  ").slice(0, 160)]));
}

export function Code({ unit, problems, symbols = NO_SYMBOLS, onChange }: { unit: Unit; problems: Diagnostic[]; symbols?: Symbols; onChange: (text: string) => void }) {
  const { state: { mark, debug }, doc } = usePlc(), area = useRef<HTMLTextAreaElement>(null), gutter = useRef<HTMLDivElement>(null), paint = useRef<HTMLPreElement>(null), id = useId();
  const text = textOf(unit), lines = useMemo(() => text.split("\n"), [text]), rows = useMemo(() => (lines.length > MOST_LINES ? null : byLine(text, tokens(text, symbols))), [text, symbols]);
  const [offer, setOffer] = useState<{ from: number; offers: Offer[]; at: number; above: boolean; left: number; top: number } | null>(null), caret = useRef<number | null>(null);
  const bad = new Map<number, { message: string; column: number }>();
  for (const d of problems) { const [part, line, column] = (d.element_ref?.field ?? "").split(":"); if (part === "body" && line && !bad.has(Number(line))) bad.set(Number(line), { message: d.message, column: Number(column) || 1 }); }
  const breaks = walker.breaks(unit), live = debug && !walker.old ? debug : null, chosen = live?.now.frames[live.frame], frame = chosen?.unit_id === unit.id ? chosen : live?.now.frames.find((f) => f.unit_id === unit.id);
  const beside = besideOf(frame), here = frame?.span?.[0], top = !!frame && frame === live?.now.frames.at(-1), kind = !here ? undefined : live!.now.status === "fault" && top ? "fault" : top ? "here" : "call";
  const bound = new Map(live?.now.breakpoints.filter((b) => b.unit_id === unit.id).map((b) => [b.line, b.at]));
  useEffect(() => {
    const box = area.current;
    if (!mark || mark.unit !== unit.id || !box) return;
    const before = lines.slice(0, mark.line - 1).reduce((n, l) => n + l.length + 1, 0), line = lines[mark.line - 1] ?? "", from = Math.min(Math.max(mark.column - 1, 0), line.length);
    box.focus();
    box.setSelectionRange(before + from, before + Math.max(line.length, from));
    box.scrollTop = Math.max(0, (mark.line - 5) * LINE);
  }, [mark?.tick]);
  // A session brings its line into view, but leaves the focus on the button that was pressed.
  useEffect(() => {
    const box = area.current;
    if (!box || !here) return;
    const y = (here - 1) * LINE;
    if (y < box.scrollTop + LINE || y > box.scrollTop + box.clientHeight - 3 * LINE) box.scrollTop = Math.max(0, y - box.clientHeight / 3);
  }, [debug?.tick, here]);
  useLayoutEffect(() => { if (caret.current !== null && area.current) { area.current.setSelectionRange(caret.current, caret.current); caret.current = null; } }, [text]);
  const follow = () => { const box = area.current!; if (gutter.current) gutter.current.scrollTop = box.scrollTop; if (paint.current) paint.current.style.transform = `translate(${-box.scrollLeft}px, ${-box.scrollTop}px)`; };
  useLayoutEffect(follow);
  const ask = (value: string, at: number, asked = false) => {
    const found = complete(value, at, { ...unit, body: { language: "st", text: value } }, doc.model, symbols, asked), box = area.current!;
    if (!found) { setOffer(null); return; }
    const start = value.lastIndexOf("\n", found.from - 1) + 1, row = value.slice(0, found.from).split("\n").length - 1, y = row * LINE - box.scrollTop + 6;
    const column = [...value.slice(start, found.from)].reduce((n, c) => (c === "\t" ? n + 4 - (n % 4) : n + 1), 0);
    const above = y + LINE + 170 > box.clientHeight && y > box.clientHeight / 2;
    setOffer({ ...found, at: 0, above, left: column, top: above ? box.clientHeight - y : y + LINE });
  };
  const put = (from: number, to: number, piece: string, at = piece.length) => { caret.current = from + at; setOffer(null); onChange(text.slice(0, from) + piece + text.slice(to)); };
  const take = (o: Offer) => { const box = area.current!; put(offer!.from, box.selectionEnd, o.insert, o.caret); box.focus(); };
  const key = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    const box = e.currentTarget, line = text.slice(0, box.selectionStart).split("\n").length, stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (offer) {
      const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (move) { stop(); setOffer({ ...offer, at: (offer.at + move + offer.offers.length) % offer.offers.length }); return; }
      if ((e.key === "Enter" || e.key === "Tab") && !e.shiftKey) { stop(); take(offer.offers[offer.at]!); return; }
      if (e.key === "Escape") { stop(); setOffer(null); return; }
      if (["ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) setOffer(null);
    }
    if (e.key === " " && e.ctrlKey) { stop(); ask(text, box.selectionStart, true); }
    else if (e.key === "Enter" && !e.ctrlKey && !e.nativeEvent.isComposing) { const indent = indentAfter(text, box.selectionStart); if (indent) { stop(); put(box.selectionStart, box.selectionEnd, `\n${indent}`); } }
    else if (e.key === "F9") { stop(); walker.toggle(unit, line); }
  };
  const width = `${String(lines.length).length + 2}ch`;
  return <div className="st"><div className="gutter" ref={gutter} style={{ minWidth: width }}>{lines.map((_, k) => { const n = k + 1, set = breaks.includes(n), at = bound.get(n), away = set && at !== undefined && at !== n;
      return <button key={k} type="button" tabIndex={-1} aria-label={`Breakpoint on line ${n}`} aria-pressed={set} className={`${bad.has(n) ? "wrong" : ""}${set ? " set" : ""}${away ? " away" : ""}${n === here ? ` ${kind}` : ""}`}
        title={bad.get(n)?.message ?? (away ? (at === null ? "No statement starts here or below, so nothing stops here" : `No statement starts here. The session stops at line ${at}`) : set ? "Remove the breakpoint" : "Set a breakpoint")} onClick={() => walker.toggle(unit, n)}><i aria-hidden="true">{set ? (away ? "○" : "●") : ""}{n === here ? "▶" : ""}</i>{bad.has(n) ? "x " : ""}{n}</button>; })}</div>
    <div className="paper">{rows && <pre className="paint" ref={paint} aria-hidden="true">{lines.map((l, k) => <Line key={k} text={l} row={JSON.stringify(rows[k] ?? [])} mark={JSON.stringify({ wrong: bad.get(k + 1)?.message, column: bad.get(k + 1)?.column, now: k + 1 === here ? kind : undefined, beside: beside.get(k + 1) } satisfies Mark)} />)}</pre>}
      <textarea ref={area} className={rows ? "" : "plain"} aria-label={`Statements of ${unit.name}`} aria-autocomplete="list" aria-controls={offer ? `${id}-list` : undefined} aria-activedescendant={offer ? `${id}-${offer.at}` : undefined} spellCheck={false} autoCapitalize="off" autoCorrect="off" wrap="off" value={text} placeholder={"Statements only, for example\nLamp := Start AND NOT Stop;"}
        onChange={(e) => { const typed = (e.nativeEvent as InputEvent).inputType === "insertText" || (offer !== null && (e.nativeEvent as InputEvent).inputType?.startsWith("delete")); onChange(e.target.value); if (typed) ask(e.target.value, e.target.selectionStart); else setOffer(null); }}
        onKeyDown={key} onMouseDown={() => setOffer(null)} onBlur={() => { setOffer(null); bench.pause(); }} onScroll={() => { follow(); if (offer) setOffer(null); }} />
      {offer && <ul role="listbox" id={`${id}-list`} aria-label="Completion" className="offers" style={{ left: `calc(${offer.left}ch + 8px - ${area.current?.scrollLeft ?? 0}px)`, [offer.above ? "bottom" : "top"]: offer.top }}>{offer.offers.map((o, k) => <li key={o.label + o.detail} id={`${id}-${k}`} role="option" aria-selected={k === offer.at} ref={k === offer.at ? (el) => el?.scrollIntoView?.({ block: "nearest" }) : undefined} onMouseDown={(e) => { e.preventDefault(); take(o); }}><b>{o.label}</b><small>{o.detail}</small></li>)}</ul>}</div></div>;
}
