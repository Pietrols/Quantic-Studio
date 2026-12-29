/** Recorded demos (WP-3.58): the same servers as the browser tests, but slow, filmed and with captions. */
import { execFileSync } from "node:child_process";
import { readdirSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

const repo = resolve(import.meta.dirname, "../.."), films = resolve(import.meta.dirname, ".demos");
// Every process of the runner loads this file; only the first one prepares the data.
if (!process.env.TEST_WORKER_INDEX) {
  rmSync(films, { recursive: true, force: true });
  const projects = resolve(import.meta.dirname, ".e2e-projects");
  for (const old of readdirSync(projects).filter((name) => name.startsWith("demo_"))) rmSync(resolve(projects, old), { recursive: true, force: true });
  execFileSync("uv", ["run", "python", "apps/web/e2e/demos/prepare.py", films], { cwd: repo, stdio: "inherit" });
}
const size = { width: 1440, height: 900 };
export default defineConfig({
  ...base,
  testDir: "e2e/demos",
  testMatch: /\.demo\.ts$/,
  outputDir: resolve(films, "raw"),
  timeout: 600000,
  use: { ...base.use, viewport: size, actionTimeout: 15000, video: { mode: "on", size }, launchOptions: { slowMo: Number(process.env.DEMO_SLOW_MS ?? 90) } },
});
