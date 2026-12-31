import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open } from "./helpers";

const example = resolve(import.meta.dirname, "../../../../examples/circuit/servo-position-loop.json");
const cells = async (page: Page, signal: string) => (await page.locator(".readings tbody tr").filter({ has: page.getByRole("rowheader", { name: signal, exact: true }) }).first().locator("td").allTextContents()).slice(1);
const number = (text: string) => Number(text.split(" ")[0]);

test("runs a circuit, reads it with the keyboard, and compares two runs", async ({ page }) => {
  await open(page, "circuit_run");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "From file" }).click();
  await page.getByLabel("File", { exact: true }).last().setInputFiles(example);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator("[data-block]")).toHaveCount(8); await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.keyboard.press("F10");
  const plot = page.getByRole("application", { name: /^Signals of Servo/ });
  await expect(plot).toBeVisible();
  await expect(page.getByRole("region", { name: /^Run of/ })).toContainText("run completed");
  await expect(page.locator('[data-curve="position"]')).toHaveAttribute("d", /L/);
  // The run ends before the angle is quite at rest, so the user says where it goes to.
  await page.getByLabel("Value that position goes to").fill("1"); await page.keyboard.press("Enter");
  // Overshoot of the second-order system, from its damping: 29.4 %.
  const zeta = (0.6 + 9 * 0.15) / (2 * Math.sqrt(9 * 0.8)), wanted = 100 * Math.exp((-Math.PI * zeta) / Math.sqrt(1 - zeta * zeta));
  await expect.poll(async () => number((await cells(page, "position"))[6] ?? "0")).toBeCloseTo(wanted, 1);
  const before = await cells(page, "position");
  // Two axes, cursors and zoom with keys alone.
  await page.getByLabel("Axis of speed").focus(); await page.keyboard.press("ArrowDown");
  await expect(page.locator("[data-axis]")).toHaveCount(2);
  await plot.focus();
  await page.keyboard.press("ArrowLeft"); await page.keyboard.press("Shift+ArrowRight"); await page.keyboard.press("Shift+ArrowRight");
  await expect(page.locator('[data-cursor="A"]')).toBeVisible(); await expect(page.locator('[data-cursor="B"]')).toBeVisible();
  await expect(page.getByLabel("Time of cursor A in seconds")).toHaveValue("1.96"); await expect(page.getByLabel("Time of cursor B in seconds")).toHaveValue("2.08");
  await expect(page.locator(".scope-tools")).toContainText("B - A = 120 ms");
  await page.screenshot({ path: "test-results/scope.png" });
  await page.keyboard.press("+"); await page.keyboard.press("+");
  await expect(plot).toHaveAccessibleName(/from 1\.\d+ to 2\.\d+ s/);
  // Zooming changes the picture and no reading, until the part on the screen is asked for.
  expect((await cells(page, "position")).slice(3)).toEqual(before);
  await page.getByLabel("Read only the part on the screen").check();
  await expect.poll(async () => (await cells(page, "position")).slice(3).join()).not.toBe(before.join());
  await page.getByLabel("Read only the part on the screen").uncheck();
  await plot.focus(); await page.keyboard.press("Home");
  // Another gain: the old run says that it is old, and stands beside the new one.
  await page.getByRole("button", { name: "Parameters", exact: true }).click();
  await page.getByLabel("Value of parameter Kh").fill("0.05");
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
  await expect(page.getByRole("region", { name: /^Run of/ })).toContainText("Inputs changed since this run");
  await page.getByRole("button", { name: "Values (CSV)" }).click();
  await expect(page.getByRole("alert")).toContainText("older inputs");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.keyboard.press("F10");
  await expect(page.getByLabel("Run", { exact: true }).locator("option")).toHaveCount(2);
  await expect(page.getByRole("region", { name: /^Run of/ })).not.toContainText("Inputs changed");
  await page.getByLabel("Beside it").selectOption({ index: 1 });
  await expect(page.locator('[data-curve="2 position"]')).toHaveAttribute("d", /L/);
  await expect(page.locator(".differences")).toContainText("parameter Kh");
  await expect(page.locator(".differences")).toContainText("0.15 s");
  await page.screenshot({ path: "test-results/scope-two.png", fullPage: true });
  const take = async (name: string) => { const [d] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name }).click()]); return readFileSync(await d.path()); };
  const csv = (await take("Values (CSV)")).toString();
  expect(csv.split("\n")[0]).toContain("position"); expect(csv.split("\n").length).toBeGreaterThan(30);
  const svg = (await take("Picture (SVG)")).toString();
  expect(svg).toContain("<svg"); expect(svg).not.toContain("var(--");
  expect((await take("Picture (PNG)")).subarray(1, 4).toString()).toBe("PNG");
  await page.getByRole("button", { name: "Calculate again and compare" }).click();
  await expect(page.getByRole("status").filter({ hasText: "every number is the same" })).toBeVisible();
});

test("a cancelled run is never shown as a result", async ({ page }) => {
  await open(page, "circuit_run");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "Settings of the run" }).click();
  await page.getByLabel("Method").selectOption("rk4"); await page.getByLabel("Step *").fill("1e-7");
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
  await page.locator(".circuit-bar").getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("progressbar", { name: "Simulated time" })).toBeVisible();
  await expect(page.locator(".circuit-bar")).toContainText("%");
  await page.locator(".circuit-bar").getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("log")).toContainText("cancelled");
  await expect(page.getByRole("progressbar", { name: "Simulated time" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Signals" }).click();
  await expect(page.getByLabel("Run", { exact: true })).toContainText("cancelled");
  // What opens is the newest finished run, and it says that it is old.
  await expect(page.getByRole("region", { name: /^Run of/ })).toContainText("Inputs changed since this run");
});
