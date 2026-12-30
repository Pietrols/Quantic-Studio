import type { ReactNode } from "react";
import { setPreferences, usePreferences } from "../preferences";

type Edge = "left" | "right" | "bottom";
const LIMITS: Record<Edge, [number, number]> = { left: [150, 480], right: [110, 320], bottom: [70, 520] };
export function Splitter({ edge, label }: { edge: Edge; label: string }) {
  const { preferences } = usePreferences(), [low, high] = LIMITS[edge], size = preferences[edge];
  const put = (v: number) => setPreferences({ [edge]: Math.min(Math.max(Math.round(v), low), high) });
  return <div className={`splitter ${edge}`} role="separator" tabIndex={0} aria-label={label} aria-orientation={edge === "bottom" ? "horizontal" : "vertical"} aria-valuenow={size} aria-valuemin={low} aria-valuemax={high}
    onKeyDown={(e) => {
      const grow = { left: "ArrowRight", right: "ArrowLeft", bottom: "ArrowUp" }[edge], shrink = { left: "ArrowLeft", right: "ArrowRight", bottom: "ArrowDown" }[edge];
      if (e.key === grow) put(size + 10); else if (e.key === shrink) put(size - 10); else return;
      e.preventDefault();
    }}
    onPointerDown={(e) => {
      const node = e.currentTarget, from = edge === "bottom" ? e.clientY : e.clientX;
      node.setPointerCapture(e.pointerId);
      node.onpointermove = (m) => put(size + (edge === "left" ? m.clientX - from : from - (edge === "bottom" ? m.clientY : m.clientX)));
      node.onpointerup = () => { node.onpointermove = null; node.onpointerup = null; };
    }} />;
}
export function Layout({ left, right, bottom, children }: { left: ReactNode; right: ReactNode; bottom: ReactNode; children: ReactNode }) {
  const { preferences: p } = usePreferences(), showRight = p.showRight && right !== null;
  return (
    <div className="layout" style={{ gridTemplateColumns: `${p.showLeft ? `${p.left}px 5px` : "0 0"} minmax(0,1fr) ${showRight ? `5px ${p.right}px` : "0 0"}`, gridTemplateRows: `minmax(0,1fr) ${p.showBottom ? `5px ${p.bottom}px` : "0 0"}` }}>
      {p.showLeft && <><nav className="left" aria-label="Project tree">{left}</nav><Splitter edge="left" label="Width of the project tree" /></>}
      <main className="centre">{children}</main>
      {showRight && <><Splitter edge="right" label="Width of the drawing tools" /><aside className="right" aria-label="Drawing tools">{right}</aside></>}
      {p.showBottom && <><Splitter edge="bottom" label="Height of the output window" /><div className="bottom">{bottom}</div></>}
    </div>
  );
}
