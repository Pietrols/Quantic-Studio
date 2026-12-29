import { expect, test } from "@playwright/test";
import { ok, open, status, symbol } from "./helpers";

test("capacitor bank: edit the steps, let the study switch them, take the result over into a scenario", async ({ page }) => {
  await open(page, "power_controls");
  const dialog = page.getByRole("dialog");
  await page.getByLabel("Scenario", { exact: true }).selectOption({ index: 1 });
  await symbol(page, "pfc").dblclick();
  await dialog.getByRole("tab", { name: /Load Flow/ }).click();
  await dialog.getByLabel(/^Steps switched on/).fill("0");
  await dialog.getByLabel(/^Lower voltage limit/).fill("0.998");
  await ok(page);
  await page.getByRole("button", { name: "Options" }).click();
  await dialog.getByLabel("Automatic tap adjustment").selectOption("continuous");
  await dialog.getByLabel("Automatic shunt adjustment").check();
  await dialog.getByRole("button", { name: /Execute/ }).click();
  await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
  await page.getByRole("tab", { name: "Results" }).click();
  await expect(page.getByRole("table", { name: "Control state" })).toContainText(/pfc[1-6] steps on/);
  await page.getByRole("button", { name: "Update model" }).click();
  await expect(dialog).toContainText("steps_on");
  await dialog.getByRole("button", { name: "Write into scenario" }).click();
  await expect(page.getByRole("log")).toContainText(/Wrote \d solved values? into scenario/);
});
