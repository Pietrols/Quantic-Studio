import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../../src/power/App";
import { autoLayout } from "../../src/power/diagram/layout";
import type { Network } from "../../src/power/model";
import { EMPTY_AUTOMATION } from "../../src/power/automation/model";
import { EMPTY_SOLAR } from "../../src/power/solar/model";
import { bench } from "../../src/power/store";

const root = resolve(import.meta.dirname, "../../../.."), read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const network = read("examples/power_v1/network.json") as Network, studies = read("examples/power_v1/studies.json");
const panel = (w: number, h: number) => {
  Object.defineProperty(SVGElement.prototype, "clientWidth", { configurable: true, get: () => w });
  Object.defineProperty(SVGElement.prototype, "clientHeight", { configurable: true, get: () => h });
};

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [], projects: ["plant"] }), { headers: { "content-type": "application/json" } })));
  const doc = { network, studies, diagrams: { schema_version: "1.0.0", diagrams: [autoLayout(network)] }, solar: EMPTY_SOLAR, automation: EMPTY_AUTOMATION };
  bench.set({ project: "plant", doc, saved: doc, caseId: "normal", diagramId: "main", past: [], future: [], selection: [], dialog: null, shown: null, view: "diagram" });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); for (const key of ["clientWidth", "clientHeight"]) Reflect.deleteProperty(SVGElement.prototype, key); });

describe("the drawing in a small panel", () => {
  it("shows its names at the same size on the screen as in a large one", () => {
    for (const [w, h] of [[950, 470], [1450, 740]] as const) {
      panel(w, h);
      const { container, unmount } = render(<App />), svg = container.querySelector(".canvas svg")!;
      const [, , vw, vh] = svg.getAttribute("viewBox")!.split(" ").map(Number) as [number, number, number, number], scale = Math.min(w / vw, h / vh);
      const sizes = [...svg.querySelectorAll<SVGTextElement>(".symbol .name")].map((t) => (parseFloat(t.style.fontSize) || 11) * scale);
      expect(sizes.length).toBeGreaterThan(15);
      // Most names have their full size of 11 px; a crowded one may be a little smaller, but it can still be read.
      expect(sizes.filter((s) => s >= 10.4).length / sizes.length).toBeGreaterThan(0.9);
      expect(Math.min(...sizes)).toBeGreaterThan(5.9);
      unmount();
    }
  });
});

describe("choosing an element", () => {
  it("adds nothing to the toolbar, so the page keeps its place", () => {
    render(<App />);
    const toolbar = screen.getByRole("toolbar"), before = within(toolbar).getAllByRole("button").length;
    act(() => bench.select([network.lines[0]!.id]));
    expect(screen.getByRole("button", { name: "Take out of service" })).toBeTruthy();
    expect(within(toolbar).getAllByRole("button")).toHaveLength(before);
  });
});
