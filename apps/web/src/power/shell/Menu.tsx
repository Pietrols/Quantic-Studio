import { useEffect, useRef, useState } from "react";

export type Item = { label: string; keys?: string; run: () => void; disabled?: boolean; checked?: boolean } | "line";
export function MenuBar({ menus }: { menus: [string, Item[]][] }) {
  const [open, setOpen] = useState<number | null>(null), bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open === null) return;
    const away = (e: Event) => { if (!bar.current?.contains(e.target as Node)) setOpen(null); };
    document.addEventListener("pointerdown", away);
    bar.current?.querySelector<HTMLElement>("[role=menu] button:not(:disabled)")?.focus();
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  const key = (e: React.KeyboardEvent) => {
    if (open === null) return;
    const items = [...bar.current!.querySelectorAll<HTMLElement>("[role=menu] button:not(:disabled)")], at = items.indexOf(document.activeElement as HTMLElement);
    if (e.key === "ArrowDown") items[(at + 1) % items.length]?.focus();
    else if (e.key === "ArrowUp") items[(at - 1 + items.length) % items.length]?.focus();
    else if (e.key === "ArrowRight") setOpen((open + 1) % menus.length);
    else if (e.key === "ArrowLeft") setOpen((open - 1 + menus.length) % menus.length);
    else if (e.key === "Escape") { (bar.current!.children[open]!.firstElementChild as HTMLElement).focus(); setOpen(null); }
    else return;
    e.preventDefault();
    e.stopPropagation();
  };
  return (
    <div ref={bar} role="menubar" aria-label="Main menu" className="menubar" onKeyDown={key}>{menus.map(([name, items], k) => (
      <div key={name}><button role="menuitem" aria-haspopup="menu" aria-expanded={open === k} onClick={() => setOpen(open === k ? null : k)} onPointerEnter={() => open !== null && setOpen(k)}>{name}</button>
        {open === k && <div role="menu" aria-label={name}>{items.map((item, j) => item === "line" ? <hr key={j} /> : (
          <button key={j} role={item.checked === undefined ? "menuitem" : "menuitemcheckbox"} aria-checked={item.checked} disabled={item.disabled} onClick={() => { setOpen(null); item.run(); }}><span>{item.checked ? "* " : ""}{item.label}</span><kbd>{item.keys}</kbd></button>))}</div>}</div>))}</div>
  );
}
