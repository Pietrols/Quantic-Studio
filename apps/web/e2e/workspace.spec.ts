import { readFileSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

test("a power model of the first format is shown, imported into the workbench and solved there", async ({ page }) => {
  const folder = resolve(import.meta.dirname, "../.e2e-projects/multi_domain");
  const manifest = JSON.parse(readFileSync(resolve(folder, "manifest.json"), "utf8"));
  const file = resolve(folder, manifest.models.find((m: { model_id: string }) => m.model_id === "plant").file);
  const before = readFileSync(file);
  rmSync(resolve(folder, "../from_first_format"), { recursive: true, force: true }); // left by an earlier run
  await page.goto("/classic.html");
  await page.getByLabel("Project", { exact: true }).selectOption("multi_domain");
  await page.getByLabel("Project models").getByRole("button", { name: /^plant / }).click();
  await expect(page.getByRole("heading", { name: "This power model opens in the power workbench" })).toBeVisible();
  await page.getByRole("link", { name: "power workbench", exact: true }).click();
  await page.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "Import network" }).click();
  const dialog = page.getByRole("dialog", { name: "Import network" });
  await dialog.locator("input[type=file]").setInputFiles(file);
  await dialog.getByLabel("Project name").fill("from_first_format");
  await dialog.getByRole("button", { name: "Import", exact: true }).click();
  await page.getByRole("dialog", { name: "Imported from_first_format" }).getByRole("button", { name: "Close" }).last().click();
  await page.keyboard.press("F10");
  await expect(page.getByText(/load-flow: converged/).first()).toBeVisible();
  expect(readFileSync(file)).toEqual(before);
});
