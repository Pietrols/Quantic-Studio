import { expect, test, type Page } from "@playwright/test";
import { open, save, status, stored } from "./helpers";

const menu = async (page: Page, bar: string, item: string) => {
  await page.getByRole("menuitem", { name: bar }).or(page.getByRole("button", { name: bar })).first().click();
  await page.getByText(item, { exact: true }).first().click();
};
const fact = (page: Page, name: string) => page.locator("div.fact").filter({ has: page.getByText(name, { exact: true }) }).locator("dd");

test("voltage stability and ANSI duties run from an empty command", async ({ page }) => {
  await open(page, "power_grid_studies");
  await menu(page, "Calculation", "Voltage stability");
  await page.getByRole("dialog").getByLabel(/^Load growth that must be possible/).fill("50");
  await page.getByRole("dialog").getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits met", { timeout: 30000 });
  await expect(fact(page, "Weakest terminal")).toHaveText("lv-mcc");
  await expect(page.getByRole("img", { name: /^Voltage over load/ })).toBeVisible();
  await menu(page, "Calculation", "ANSI fault duties");
  const dialog = page.getByRole("dialog"), breakers = dialog.getByRole("group", { name: "Breakers to check" });
  await breakers.getByRole("button", { name: "Add" }).click();
  await breakers.getByLabel(/^Name/).fill("Incomer A");
  await breakers.getByLabel(/^Terminal/).selectOption("main-A");
  await breakers.getByLabel(/^Interrupting rating/).fill("10");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 30000 });
  await expect(page.getByRole("table", { name: "Limits exceeded" })).toContainText("Incomer A");
  await save(page);
});

test("a single-phase load unbalances the voltage", async ({ page }) => {
  await open(page, "power_grid_studies");
  await menu(page, "Calculation", "Unbalanced load flow");
  const dialog = page.getByRole("dialog"), loads = dialog.getByRole("group", { name: "Loads with unequal phases" });
  await loads.getByRole("button", { name: "Add" }).click();
  await loads.getByLabel(/^Load,/).selectOption("mcc");
  await loads.getByLabel(/^Connection/).selectOption("delta");
  for (const [name, value] of [["Phase a or ab", "100"], ["Phase b or bc", "0"], ["Phase c or ca", "10"]] as const) await loads.getByLabel(new RegExp(`^${name}`)).fill(value);
  await expect(dialog.getByRole("status")).toContainText("110 %, not 100 %");
  await loads.getByLabel(/^Phase c or ca/).fill("0");
  await dialog.getByLabel(/^Largest voltage unbalance allowed/).fill("2");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 30000 });
  await expect(page.getByRole("table", { name: "Limits exceeded" })).toContainText("lv-mcc");
});

test("a power station: the longest fault it survives, and the cheapest dispatch", async ({ page }) => {
  await open(page, "power_station");
  await menu(page, "Calculation", "Transient stability");
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Fault cleared after/).fill("0.4");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 60000 });
  await expect(fact(page, "Outcome")).toHaveText("out of step");
  const critical = Number((await fact(page, "Critical clearing time").textContent())!.split(" ")[0]);
  expect(critical).toBeGreaterThan(0.2);
  expect(critical).toBeLessThan(0.3);
  await menu(page, "Calculation", "Optimal power flow");
  dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits met", { timeout: 30000 });
  await expect(page.getByRole("table", { name: "Limits that hold the result" })).toContainText("largest P");
  await save(page);
});

test("import a MATPOWER case, read the report, run it", async ({ page }) => {
  await page.goto("/power.html");
  await menu(page, "File", "Import network");
  const text = `mpc.baseMVA = 100;
mpc.bus = [1 3 0 0 0 0 1 1 0 110 1 1.1 0.9; 2 1 50 20 0 0 1 1 0 20 1 1.1 0.9];
mpc.gen = [1 50 0 100 -100 1.02 100 1 200 0];
mpc.branch = [1 2 0.01 0.08 0 80 0 0 0.98 0 1];
mpc.gencost = [2 0 0 2 10 0];`;
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("File").setInputFiles({ name: "case small.m", mimeType: "text/plain", buffer: Buffer.from(text.replace("0.08", "abc")) });
  await expect(dialog.getByLabel("Project name")).toHaveValue("case-small");
  await dialog.getByRole("button", { name: "Import" }).click();
  await expect(dialog.getByRole("alert")).toContainText("line 4");
  await dialog.getByLabel("File").setInputFiles({ name: "case small.m", mimeType: "text/plain", buffer: Buffer.from(text) });
  await dialog.getByRole("button", { name: "Import" }).click();
  await expect(page.getByRole("table", { name: "Import report" })).toContainText("Generator costs");
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).first().click();
  await expect(page.locator('[data-element="transformer-1-2-1"]').first()).toBeVisible();
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText("converged", { timeout: 30000 });
  expect(stored("case-small", "network.json").transformers_2w).toHaveLength(1);
});
