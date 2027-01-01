/** The page of the first PV and PLC workspaces after the first power workbench was removed (WP-3.59). */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, configure, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../src/App";

// The first page of a file is drawn cold. On a busy machine that takes longer than the library's one second; what is expected stays the same.
configure({ asyncUtilTimeout: 15_000 });
vi.setConfig({ testTimeout: 30_000 });

const read = (path: string) => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../examples", path), "utf8"));
const network = read("motorstart/network.json");
const models = [
  { model_id: "supply", model_type: "power.network", file: "network.json", data: network },
  { model_id: "tank", model_type: "other.model", file: "tank.json", data: { level: 3 } },
];
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const query = new URLSearchParams(url.split("?")[1] ?? "");
    if (url === "/health") return new Response(JSON.stringify({ report_formats: ["markdown"] }));
    if (url === "/api/projects") return new Response(JSON.stringify({ projects: ["demo"] }));
    if (url.startsWith("/api/project?")) return new Response(JSON.stringify({ name: "Demo", models, studies: [], assets: [], diagnostics: [] }));
    if (url.startsWith("/api/model?")) return new Response(JSON.stringify({ ...models.find((m) => m.model_id === query.get("model_id")), etag: "e", diagnostics: [] }));
    throw new Error("Unexpected " + url);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("says where an old power model opens now, and which file to take", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: "This power model opens in the power workbench" });
  const text = document.querySelector(".foreign-model p")!.textContent!;
  expect(text).toContain("network.json");
  expect(text).toContain("project folder demo");
  expect(document.querySelector(".foreign-model a")!.getAttribute("href")).toBe("/");
  expect(JSON.parse(document.querySelector(".foreign-model pre")!.textContent!)).toEqual(network); // nothing of it is hidden
});
it("offers no way to edit, save or run a power model here", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: /opens in the power workbench/ });
  for (const name of ["Run study", "Save model", "+ Add element"]) expect(screen.queryByRole("button", { name })).toBeNull();
});
it("shows a model without an editor as it is stored", async () => {
  render(<App />);
  await userEvent.setup().click(await screen.findByRole("button", { name: /tank/ }));
  await screen.findByRole("heading", { name: "Stored model" });
  expect(document.querySelector(".foreign-model pre")!.textContent).toContain('"level": 3');
});
it("names the errors of the service", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ diagnostics: [{ code: "ROOT_MISSING", message: "No project root" }] }), { status: 500 })));
  render(<App />);
  await screen.findByText("ROOT_MISSING");
  screen.getByText("Start the local API to open a project");
});
