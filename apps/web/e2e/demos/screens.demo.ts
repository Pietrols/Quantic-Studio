import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open, status, symbol } from "../power/helpers";

// PLAN.md section 7.5: six states at two screen sizes, and the workbench at 200 percent zoom with the keyboard alone.
const shots = resolve(import.meta.dirname, "../../.demos/screens");
mkdirSync(shots, { recursive: true });
/** Nothing may stick out of the window: the page itself never scrolls, only its panels do. */
const fits = async (page: Page) => {
  const size = await page.evaluate(() => ({ wide: document.documentElement.scrollWidth - window.innerWidth, high: document.documentElement.scrollHeight - window.innerHeight }));
  expect(size.wide, "wider than the window").toBeLessThanOrEqual(0);
  expect(size.high, "higher than the window").toBeLessThanOrEqual(0);
  for (const region of [page.getByRole("menubar"), page.getByRole("tablist", { name: "Views" }), status(page)]) await expect(region).toBeInViewport();
};

for (const [width, height, project] of [[1366, 768, "power_plant"], [1920, 1080, "power_edit"]] as const)
  test(`screens ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const shot = async (name: string) => { await fits(page); await page.screenshot({ path: resolve(shots, `${width}x${height}-${name}.png`) }); };
    const dialog = page.getByRole("dialog");
    await open(page, project);
    await page.getByRole("button", { name: "Fit" }).click();
    await shot("1-network");
    await symbol(page, "T1").click();
    await expect(symbol(page, "T1")).toHaveAttribute("aria-pressed", "true");
    await shot("2-selected");
    await symbol(page, "F1").dblclick();
    await dialog.getByLabel(/^Length/).fill("-1");
    await expect(dialog.getByLabel(/^Length/)).toHaveAttribute("aria-invalid", "true");
    await shot("3-validation");
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await page.keyboard.press("F10");
    await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
    await shot("4-results");
    await page.getByRole("navigation").getByRole("button", { name: /^Loads/ }).click();
    await expect(page.locator('[data-row="mcc"]')).toBeVisible();
    await shot("5-grid");
    await page.locator('[data-row="mcc"] [data-field="p_mw"]').dblclick();
    await page.getByLabel("Active power P of mcc").fill("60");
    await page.keyboard.press("Enter");
    await page.keyboard.press("F10");
    await expect(status(page)).toContainText(/not converged/i, { timeout: 30000 });
    await page.getByRole("tab", { name: "Single-line diagram" }).click();
    await shot("6-failed");
  });

test("200 percent zoom, keyboard only", async ({ browser }) => {
  const page = await browser.newPage({ viewport: { width: 960, height: 540 }, deviceScaleFactor: 2, baseURL: "http://127.0.0.1:5173" });
  await open(page, "power_paste");
  await fits(page);
  const focused = () => page.evaluate(() => document.activeElement?.getAttribute("data-element") ?? "");
  await page.locator("body").focus();
  let id = "";
  for (let k = 0; k < 120 && !id; k += 1) { await page.keyboard.press("Tab"); id = await focused(); }
  expect(id, "Tab reaches a symbol of the drawing").toBeTruthy();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.screenshot({ path: resolve(shots, "zoom-200-dialog.png") });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await focused(), "the focus returns to the symbol").toBe(id);
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
  await fits(page);
  await page.screenshot({ path: resolve(shots, "zoom-200-results.png") });
  await page.close();
});
