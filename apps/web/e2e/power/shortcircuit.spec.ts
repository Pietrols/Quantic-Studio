import { expect, test } from "@playwright/test";
import { ok, open, save, status, stored, symbol } from "./helpers";

test("earth fault: missing star point is named, repaired in its dialog, solved, read and exported", async ({ page }) => {
  await open(page, "power_fault");
  const dialog = page.getByRole("dialog");
  await symbol(page, "NEC-A").focus();
  await page.keyboard.press("Enter");
  await dialog.getByRole("tab", { name: /Short Circuit/ }).click();
  await dialog.getByLabel(/^Star point resistance/).fill("10");
  await ok(page);
  await symbol(page, "T3").dblclick();
  await dialog.getByRole("tab", { name: /Short Circuit/ }).click();
  await dialog.getByLabel("Star point LV earthing").selectOption("");
  await ok(page);
  const execute = async () => {
    await page.getByRole("button", { name: "Short circuit", exact: true }).click();
    await dialog.getByLabel("Fault type").selectOption("phase_to_earth");
    await dialog.getByRole("button", { name: "Execute" }).click();
  };
  await execute();
  const message = page.getByRole("log").getByRole("button", { name: /T3: Missing neutral_lv/ });
  await expect(message).toBeVisible({ timeout: 30000 });
  await message.dblclick();
  await dialog.getByRole("tab", { name: /Short Circuit/ }).click();
  await dialog.getByLabel("Star point LV earthing").selectOption("solid");
  await ok(page);
  await execute();
  await expect(status(page)).toContainText("Result: solved", { timeout: 30000 });
  await expect(page.locator(".canvas .result").first()).toBeVisible();
  await symbol(page, "main-A").click({ position: { x: 5, y: 9 } });
  await page.getByRole("tab", { name: "Results" }).click();
  // 10 and 20 ohm earth both halves of the board: just under 11 / sqrt(3) x (1/10 + 1/20) = 0.953 kA.
  const row = page.getByRole("table", { name: "Fault currents" }).getByRole("row", { name: /^main-A/ });
  const current = Number((await row.getByRole("cell").nth(2).textContent())!);
  expect(current).toBeGreaterThan(0.88);
  expect(current).toBeLessThan(0.953);
  await expect(page.getByRole("table", { name: /Contributions into the fault/ })).toContainText("NEC-A");
  // The healthy phases rise towards the phase-to-phase voltage while the earthed one goes to zero.
  const volts = page.getByRole("table", { name: /voltages during the fault/ }).getByRole("row", { name: /^main-A/ }).getByRole("cell");
  expect(Number(await volts.nth(1).textContent())).toBe(0);
  expect(Number(await volts.nth(2).textContent())).toBeGreaterThan(1.5);
  const [report] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Report PDF" }).click()]);
  expect(report.suggestedFilename()).toMatch(/\.pdf$/);
  await save(page);
  expect(stored("power_fault", "network.json").earthing_transformers[0].neutral).toEqual({ earthing: "impedance", r_ohm: 10, x_ohm: 0 });
});
