import { useEffect, useRef, useState } from "react";
import { download } from "../datamanager/DataManager";
import { find } from "../model";
import { bench, useBench, type Message } from "../store";

const MARK: Record<Message["severity"], string> = { info: "i", warning: "!", error: "x" };
const line = (m: Message) => `${m.time} ${m.severity.toUpperCase()} ${m.text}`;

export function Output() {
  const { state } = useBench(), { messages, running, doc } = state;
  const [level, setLevel] = useState<"all" | "warning" | "error">("all"), end = useRef<HTMLUListElement>(null);
  useEffect(() => { if (end.current) end.current.scrollTop = end.current.scrollHeight; }, [messages.length]);
  const shown = messages.filter((m) => level === "all" || m.severity === "error" || (level === "warning" && m.severity === "warning"));
  const known = (id: string | null) => !!id && !!doc && !!find(doc.network, id);
  return (
    <section className="output" aria-label="Output window">
      <div className="bar"><h2>Output</h2>
        <label>Show <select value={level} onChange={(e) => setLevel(e.target.value as typeof level)}><option value="all">all messages</option><option value="warning">warnings and errors</option><option value="error">errors</option></select></label>
        <button onClick={() => void navigator.clipboard.writeText(shown.map(line).join("\n"))}>Copy</button><button onClick={() => download("quantic-output.txt", shown.map(line).join("\n") + "\n", "text/plain")}>Export</button><button onClick={() => bench.set({ messages: [] })}>Clear</button>
        {running && <span className="running" role="status">{running.cancelling ? "Cancelling" : running.state === "queued" ? "Waiting for a free worker" : "Running"} {running.command}
          {running.total > 0 && <> <progress max={running.total} value={running.done} aria-label="Study progress" /> {running.done} of {running.total}</>}
          <button disabled={running.cancelling} onClick={() => void bench.cancel()}>Cancel run</button></span>}
      </div>
      <ul ref={end} role="log" aria-label="Messages">{shown.map((m) => (
        <li key={m.id} className={m.severity}><span className="mark" aria-label={m.severity}>{MARK[m.severity]}</span><time>{m.time}</time>
          {m.go ? <button className="link" title="Go to the source" onClick={m.go}>{m.text}</button> : known(m.element) ? <button className="link" title="Select; double-click to open" onClick={() => bench.select([m.element!], true)} onDoubleClick={() => bench.edit(m.element!)}>{m.text}</button> : <span>{m.text}</span>}</li>))}</ul>
    </section>
  );
}
