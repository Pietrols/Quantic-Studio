import { defineConfig } from "@playwright/test";
import { mkdirSync, cpSync, rmSync } from "node:fs";
import { resolve } from "node:path";
const repo = resolve(import.meta.dirname, "../..");
const projects = resolve(import.meta.dirname, ".e2e-projects");
mkdirSync(projects, { recursive: true });
for (const name of ["multi_domain", "fourteen_bus"])
  cpSync(resolve(repo, "examples", name), resolve(projects, name), {
    recursive: true,
  });
for (const suite of ["pv", "plc"])
  cpSync(resolve(import.meta.dirname, "e2e", suite, "fixture"), resolve(projects, `phase2_${suite}`), {recursive: true});
// The power workbench tests edit their projects, so each run starts from the shipped example.
for (const name of ["power_plant", "power_edit", "power_paste", "power_other", "power_overload", "power_fault", "power_iec", "power_controls", "power_plant_studies", "power_grid_studies", "power_library", "circuit_mouse", "circuit_keys", "circuit_edit", "circuit_run", "servo_slice", "schematic_mouse", "schematic_keys", "schematic_edit", "instruments_keys"]) {
  rmSync(resolve(projects, name), { recursive: true, force: true });
  cpSync(resolve(repo, "examples/power_v1"), resolve(projects, name), { recursive: true, filter: (path) => !/[\\/](out|results)$/.test(path) });
}
rmSync(resolve(projects, "power_station"), { recursive: true, force: true });
cpSync(resolve(repo, "examples/power_station_v1"), resolve(projects, "power_station"), { recursive: true });
rmSync(resolve(projects, "circuit_filter"), { recursive: true, force: true });
cpSync(resolve(repo, "examples/circuit_filter"), resolve(projects, "circuit_filter"), { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
for (const name of ["solar_mine", "solar_edit", "solar_series", "solar_site"]) {
  rmSync(resolve(projects, name), { recursive: true, force: true });
  cpSync(resolve(repo, "examples/solar_mine"), resolve(projects, name), { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
}
for (const name of ["plc_basics", "plc_edit"]) {
  rmSync(resolve(projects, name), { recursive: true, force: true });
  cpSync(resolve(repo, "examples/automation/plc_basics"), resolve(projects, name), { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
}
for (const name of ["plc_new", "plc_import", "solar_new", "power_new", "case-small"]) rmSync(resolve(projects, name), { recursive: true, force: true });
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 120000,
  expect: { timeout: 35000 },
  use: {
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: `uv run qe-api --project-root ${projects}`,
      cwd: repo,
      url: "http://127.0.0.1:8765/health",
      reuseExistingServer: false,
      timeout: 60000,
    },
    {
      command: "pnpm dev",
      cwd: import.meta.dirname,
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 60000,
    },
  ],
});
