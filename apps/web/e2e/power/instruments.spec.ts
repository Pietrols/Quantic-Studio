import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open, projects, save } from "./helpers";

const repo = resolve(import.meta.dirname, "../../../..");
const block = (page: Page, id: string) => page.locator(`[data-block="${id}"]`);
const sheet = (page: Page) => page.getByRole("group", { name: /^Sheet of/ });
const card = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

test("draws a divider with keys alone, and the meter changes what it measures", async ({ page }) => {
  await open(page, "instruments_keys");
  const k = page.keyboard;
  await page.getByRole("tab", { name: "Circuits" }).focus(); await k.press("Enter");
  await page.getByRole("button", { name: "New circuit" }).last().focus(); await k.press("Enter");
  await k.type("Divider with a meter"); await k.press("Enter");
  await expect(sheet(page)).toBeVisible();
  const put = async (words: string, id: string, fields: Record<string, string> = {}) => {
    await sheet(page).focus(); await k.press("/"); await k.press("Control+a"); await k.type(words); await k.press("Enter"); await expect(block(page, id)).toBeFocused();
    if (Object.keys(fields).length) { await k.press("Enter"); for (const [label, value] of Object.entries(fields)) await page.getByRole("dialog").getByLabel(label, { exact: true }).fill(value); await k.press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); }
  };
  await put("voltage source", "V1", { Dc: "12" }); await put("resistor", "R1", { "Resistance *": "10M" }); await put("resistor", "R2", { "Resistance *": "10M" }); await put("voltmeter", "VM1"); await put("ground", "GND1");
  for (const [a, b] of [["V1/p", "R1/p"], ["R1/n", "R2/p"], ["VM1/p", "R2/p"], ["V1/n", "GND1/t"], ["R2/n", "GND1/t"], ["VM1/n", "GND1/t"]] as const) {
    await block(page, a.split("/")[0]!).focus(); await k.press("c"); await page.getByLabel("From", { exact: true }).selectOption(a); await page.getByLabel("To terminal").selectOption(b); await page.getByLabel("To terminal").press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0);
  }
  await expect(page.getByRole("region", { name: "Problems of the circuit" })).toContainText("Complete: this circuit can run");
  const measure = async () => { await page.getByRole("button", { name: "Measure at rest" }).focus(); await k.press("Enter"); };
  await measure();
  // 10 Mohm of the meter beside 10 Mohm: a third of 12 V.
  await expect(block(page, "VM1")).toHaveAttribute("aria-label", "Voltmeter VM1, reads 4 V");
  await block(page, "VM1").focus(); await k.press("Enter");
  await page.getByRole("dialog").getByLabel("Loading", { exact: true }).selectOption("false"); await page.getByRole("dialog").getByLabel("Loading", { exact: true }).press("Enter");
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).press("Enter");
  // The old reading stays, and says that it is old.
  await expect(block(page, "VM1")).toHaveAttribute("aria-label", "Voltmeter VM1, read before the circuit changed: 4 V");
  await expect(block(page, "VM1")).toContainText("before the change");
  await measure();
  await expect(block(page, "VM1")).toHaveAttribute("aria-label", "Voltmeter VM1, reads 6 V");
  await page.screenshot({ path: "test-results/instruments-sheet.png" });
  await page.getByRole("tab", { name: "Instruments" }).focus(); await k.press("Enter");
  await expect(card(page, "Voltmeter VM1")).toContainText("6 V");
  await page.getByLabel("Readings of").selectOption({ index: 1 });
  await expect(card(page, "Voltmeter VM1")).toContainText("Older inputs"); await expect(card(page, "Voltmeter VM1")).toContainText("4 V");
  await save(page);
});

test("reads all instruments of the example as the terminal does", async ({ page }) => {
  await open(page, "circuit_filter");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await expect(block(page, "BP1")).toBeVisible();
  await page.screenshot({ path: "test-results/instruments-example.png" });
  await page.getByRole("tab", { name: "Instruments" }).click();
  await page.getByRole("button", { name: "Measure over a run" }).click();
  await expect(card(page, "Power meter PM1")).toContainText("Power factor");
  const values = async () => (await page.locator(".instruments td").allInnerTexts()).map((t) => t.trim());
  const terminal = (study: string) => JSON.parse(execFileSync("uv", ["run", "--no-sync", "python", "-c", "import json,sys,tempfile;from qe_circuit.project import run_circuit;m=json.load(open(sys.argv[1],encoding='utf-8'))['circuits'][0]['model'];r=run_circuit(m,tempfile.mkdtemp(),study=sys.argv[2]);print(json.dumps([x['text'] for i in r['values']['instruments'] for x in i['rows']]))", resolve(projects, "circuit_filter/circuits.json"), study], { cwd: repo, encoding: "utf8" })) as string[];
  expect(await values()).toEqual(terminal("transient"));
  await page.screenshot({ path: "test-results/instruments-page.png", fullPage: true });
  await page.getByRole("button", { name: "Measure over the frequency" }).click();
  await expect(card(page, "Bode plotter BP1")).toContainText("Upper corner frequency");
  expect(await values()).toEqual(terminal("ac"));
  const plot = page.getByRole("application", { name: /Bode diagram of BP1/ });
  await plot.focus(); await page.keyboard.press("c");
  await expect(plot).toHaveAttribute("aria-label", /-3\.19 dB, -45\.0 degrees/);
  await page.getByLabel("Frequency of the cursor of BP1").fill("16k"); await page.keyboard.press("Enter");
  await expect(plot).toHaveAttribute("aria-label", /At 16 kHz: -20\.2\d dB/);
  await page.screenshot({ path: "test-results/instruments-bode.png" });
  await page.getByRole("tab", { name: "Drawing" }).click();
  await expect(block(page, "BP1")).toContainText("1.6045 kHz at -3 dB");
  await page.screenshot({ path: "test-results/instruments-readings.png" });
});
