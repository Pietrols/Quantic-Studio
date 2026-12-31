import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open, projects, save } from "./helpers";

const repo = resolve(import.meta.dirname, "../../../..");
const position = (page: Page) => page.locator(".readings tbody tr").filter({ has: page.getByRole("rowheader", { name: "position", exact: true }) }).first().locator("td");

/** WP-6.09: an empty sheet, a drawing, a run, readings against paper and pencil, the record, and the same numbers in the terminal. */
test("a control loop from the empty sheet to a record that the terminal repeats", async ({ page }) => {
  const k = page.keyboard, J = 0.5, B = 0.4, K = 8, Kh = 0.2;
  await open(page, "servo_slice");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "New circuit" }).last().click();
  await k.type("My servo"); await k.press("Enter");
  await page.getByRole("button", { name: "Parameters", exact: true }).click();
  for (const [name, value, unit] of [["J", J, "kg*m**2"], ["B", B, "N*m*s"], ["K", K, ""], ["Kh", Kh, "s"]] as const) {
    await page.getByRole("button", { name: "Add a parameter" }).click();
    await expect(page.getByRole("dialog").locator("tbody tr").last().locator("input").first()).toBeFocused();
    await k.type(name); await k.press("Tab"); await k.type(String(value)); await k.press("Tab"); await k.type(unit);
  }
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
  await page.getByRole("button", { name: "Settings of the run" }).click(); await page.getByLabel("Stop *").fill("5"); await k.press("Enter");
  const put = async (words: string, name: string, fields: Record<string, string>) => {
    await page.getByLabel("Find a block").fill(words); await k.press("Enter"); await expect(page.locator(".block.selected")).toBeFocused(); await k.press("Enter");
    for (const [label, value] of Object.entries(fields)) await page.getByRole("dialog").getByLabel(label, { exact: true }).fill(value);
    await page.getByRole("dialog").getByLabel("Name").fill(name); await k.press("Enter"); await expect(page.locator(`[data-block="${name}"]`)).toBeFocused();
  };
  await put("step", "wanted", { Time: "0" }); await put("sum", "error", { Signs: "+--" }); await put("gain", "controller", { Gain: "K" }); await put("transfer function", "motor", { Numerator: "[1]", Denominator: "[J B]" });
  await put("integrator", "angle", {}); await put("scope", "position", { Label: "position" }); await put("gain", "tachometer", { Gain: "Kh" });
  for (const [from, to] of [["wanted", "error/in1"], ["error", "controller/in"], ["controller", "motor/in"], ["motor", "angle/in"], ["motor", "tachometer/in"], ["angle", "position/in"], ["angle", "error/in2"], ["tachometer", "error/in3"]] as const) {
    await page.locator(`[data-block="${from}"]`).focus(); await k.press("c"); await page.getByLabel("To input").selectOption(to); await k.press("Enter"); await expect(page.locator(`[data-wire="${to}"]`)).toHaveCount(1);
  }
  await expect(page.getByRole("region", { name: "Problems of the circuit" })).toContainText("Complete");
  await k.press("F10"); // saves by itself
  await expect(page.locator('[data-curve="position"]')).toHaveAttribute("d", /L/);
  await page.getByLabel("Value that position goes to").fill("1"); await k.press("Enter");
  // Paper and pencil.
  const wn = Math.sqrt(K / J), zeta = (B + K * Kh) / (2 * Math.sqrt(K * J)), wd = wn * Math.sqrt(1 - zeta * zeta), overshoot = 100 * Math.exp((-Math.PI * zeta) / Math.sqrt(1 - zeta * zeta)), peak = Math.PI / wd;
  await expect.poll(async () => Number.parseFloat((await position(page).nth(7).textContent()) ?? "0")).toBeCloseTo(overshoot, 1);
  const [, , , , , , , over, top] = await position(page).allTextContents(), seconds = Number.parseFloat(top!) * (top!.endsWith("ms") ? 1e-3 : 1);
  expect(Math.abs(seconds / peak - 1)).toBeLessThan(2e-3);
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Report (PDF)" }).click()]);
  expect(readFileSync(await file.path()).subarray(0, 4).toString()).toBe("%PDF");
  const [text] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Report (Markdown)" }).click()]), report = readFileSync(await text.path(), "utf8");
  // Closed and opened again: the drawing, the run and its numbers are there, and a new calculation gives the same.
  await save(page);
  await page.goto("/?project=servo_slice"); await page.getByRole("tab", { name: "Circuits" }).click();
  await expect(page.locator("[data-wire]")).toHaveCount(8);
  await page.getByRole("tab", { name: "Signals" }).click();
  await expect(page.getByRole("region", { name: "Run of My servo" })).toContainText("run completed");
  await expect(page.getByRole("region", { name: "Run of My servo" })).not.toContainText("Inputs changed");
  await page.getByRole("button", { name: "Calculate again and compare" }).click();
  await expect(page.getByRole("status").filter({ hasText: "every number is the same" })).toBeVisible();
  // The terminal on the folder that the browser saved.
  const out = mkdtempSync(join(tmpdir(), "servo-")), printed = execFileSync("uv", ["run", "--no-sync", "qe", "circuit", "run", resolve(projects, "servo_slice"), "--goal", "position=1", "--out", out], { cwd: repo, encoding: "utf8" });
  expect(printed).toContain(`overshoot ${Number.parseFloat(over!).toPrecision(5).slice(0, 5)}`);
  const plain = (s: string) => s.replace(/^Engine .*$/m, "");
  expect(plain(readFileSync(join(out, "report.md"), "utf8"))).toBe(plain(report));
});
