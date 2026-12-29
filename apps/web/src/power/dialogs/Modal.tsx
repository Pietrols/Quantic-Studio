import { useEffect, useRef, type ReactNode } from "react";

export function Modal({ title, onClose, children, actions, wide }: { title: string; onClose: () => void; children: ReactNode; actions: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!, opener = document.activeElement as HTMLElement | null;
    if (!node.open) node.showModal();
    // Whoever works with the keyboard goes on where they were, instead of at the top of the page.
    return () => { node.close(); setTimeout(() => { if (opener?.isConnected && document.activeElement === document.body) opener.focus(); }); };
  }, []);
  return (
    <dialog ref={ref} className={wide ? "wide" : ""} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <header><h2>{title}</h2><button className="plain" aria-label="Close" onClick={onClose}>x</button></header>
      <div className="body">{children}</div>
      <footer>{actions}</footer>
    </dialog>
  );
}
export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: [T, string][]; value: T; onChange: (tab: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="tabs">
      {tabs.map(([key, text], k) => (
        <button key={key} role="tab" aria-selected={value === key} tabIndex={value === key ? 0 : -1} onClick={() => onChange(key)}
          onKeyDown={(e) => {
            const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
            if (!step) return;
            onChange(tabs[(k + step + tabs.length) % tabs.length]![0]);
            (e.currentTarget.parentElement!.children[(k + step + tabs.length) % tabs.length] as HTMLElement).focus();
          }}>{text}</button>
      ))}
    </div>
  );
}
