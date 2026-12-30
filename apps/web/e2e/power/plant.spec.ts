import { expect, test, type Page } from "@playwright/test";
import { open, save, status, stored } from "./helpers";

const choose = async (page: Page, study: string) => {
  await page.getByRole("menuitem", { name: "Calculation" }).or(page.getByRole("button", { name: "Calculation" })).first().click();
  await page.getByText(study, { exact: true }).first().click();
};

test("motor starting: fill the nameplate, run, read the dip and the charts, export", async ({ page }) => {
  await open(page, "power_plant_studies");
  await choose(page, "Motor starting");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Execute" })).toBeDisabled();
  for (const [name, value] of [["Rated speed", "1482"], ["Starting torque", "70"], ["Breakdown torque", "220"], ["Inertia", "900"], ["Load torque at standstill", "10"], ["Load torque at rated", "85"], ["Lowest voltage allowed", "0.95"]] as const)
    await dialog.getByLabel(new RegExp(`^${name}`)).fill(value);
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 30000 });
  await expect(page.getByText("started", { exact: true })).toBeVisible();
  await expect(page.getByRole("table", { name: "Limits exceeded" })).toContainText("pumps");
  await expect(page.getByRole("img", { name: /^Speed/ })).toBeVisible();
  const [report] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Report PDF" }).click()]);
  expect(report.suggestedFilename()).toMatch(/\.pdf$/);
  expect(stored("power_plant_studies", "studies.json").commands.some((c: any) => c.study === "motor_starting")).toBe(true);
});

test("arc flash: a device clears the arc, and the result says that the method is superseded", async ({ page }) => {
  await open(page, "power_plant_studies");
  await choose(page, "Arc flash");
  const dialog = page.getByRole("dialog"), devices = dialog.getByRole("group", { name: "Overcurrent devices" }), places = dialog.getByRole("group", { name: "Places" });
  await devices.getByRole("button", { name: "Add" }).click();
  await devices.getByLabel(/^Measures the current of/).selectOption("T1");
  await devices.getByLabel(/^Side/).selectOption("lv");
  await devices.getByLabel(/^Curve/).selectOption("iec_standard_inverse");
  for (const [name, value] of [["Setting", "1400"], ["Time setting", "0.25"], ["Breaker", "0.06"]] as const) await devices.getByLabel(new RegExp(`^${name}`)).fill(value);
  await places.getByRole("button", { name: "Add" }).click();
  await places.getByLabel(/^Terminal/).selectOption("main-A");
  await places.getByLabel(/^Equipment/).selectOption("switchgear");
  await places.getByLabel(/^Earthing/).selectOption("unearthed_or_resistance");
  await places.getByLabel(/^Gap/).fill("152");
  await places.getByLabel(/^Working distance/).fill("910");
  await expect(dialog.getByRole("status")).toContainText("choose either a device or a fixed time");
  await places.getByLabel(/^Cleared by/).selectOption("device-1");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("solved, limits not assessed", { timeout: 30000 });
  await expect(page.getByText(/replaced in 2018/).first()).toBeVisible();
  const cells = page.getByRole("table", { name: "Incident energy" }).getByRole("row", { name: /^main-A/ }).getByRole("cell");
  expect(Number(await cells.nth(6).textContent())).toBeGreaterThan(40);
  await save(page);
});
