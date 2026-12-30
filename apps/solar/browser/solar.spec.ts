import { test, expect } from "@playwright/test";
test("solar design, clone, stale results, reports and transfer", async ({
  page,
}, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("http://127.0.0.1:8766/");
  const click = (id: string) => page.locator("#" + id).click();
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  await click("preview");
  await expect(status).toContainText("Checked");
  await click("run");
  await expect(status).toContainText("Study complete");
  await expect(page.locator("#ledger")).toContainText("Out");
  await page.screenshot({ path: info.outputPath("solar.png") });
  await click("clone");
  const tilt = page.getByLabel("Tilt °");
  await tilt.fill("35");
  await tilt.blur();
  await click("run");
  await expect(status).toContainText("Study complete");
  await expect(page.locator("#compare")).toContainText("design2");
  await expect(page.locator("#compare")).not.toContainText("Stale");
  await tilt.fill("40");
  await tilt.blur();
  await expect(page.locator("#compare")).toContainText("Stale");
  await click("undo");
  await expect(tilt).toHaveValue("35");
  await page.getByText("Power handoff preview").click();
  await page.locator("#terminal").fill("t3");
  await page.locator("#revision").fill("test");
  await click("handoff");
  await expect(page.locator("#transfer")).toContainText("preview_only");
  const pdf = page.waitForEvent("download");
  await page.getByText("PDF", { exact: true }).click();
  expect((await pdf).suggestedFilename()).toBe("solar.pdf");
  const saved = page.waitForEvent("download");
  await click("save");
  const path = info.outputPath("project.json");
  await (await saved).saveAs(path);
  await click("example");
  await expect(status).toContainText("Synthetic");
  await page.locator("#open").setInputFiles(path);
  await expect(status).toContainText("Opened 2");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(errors).toEqual([]);
});

test("empty layout, explicit inputs, invalid string and recovery", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:8766/");
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  const data = await page.locator("#series").inputValue();
  await page.locator("#new").click();
  await expect(status).toContainText("Add strings");
  await page.locator("#series").fill(data);
  await page.locator("#series").blur();
  await page.locator("#add").click();
  const modules = page.getByLabel("Modules", { exact: true });
  await modules.fill("14");
  await modules.blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Cold Voc");
  await modules.fill("10");
  await modules.blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await page.getByText("Energy by stage", { exact: false }).click();
  await expect(page.locator(".bars")).toContainText("Conversion");
});

test("optional studies run, persist and export battery state", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:8766/");
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  for (const name of [
    "Shading & trackers",
    "Battery dispatch",
    "Tariff & costs",
  ]) {
    await page.getByText(name, { exact: true }).click();
    await page.getByLabel("Enable " + name).check();
  }
  await page.getByLabel("Tracking", { exact: true }).check();
  await page.getByLabel("Backup", { exact: true }).check();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await page.getByText("Storage · kWh").click();
  await expect(page.getByText("Opening", { exact: true })).toBeVisible();
  await page.getByText("Bill", { exact: true }).click();
  await expect(page.getByText("ZMW", { exact: true })).toBeVisible();
  const job = page.waitForEvent("download");
  await page.getByText("CSV", { exact: true }).click();
  const { readFile } = await import("node:fs/promises");
  expect(await readFile(await (await job).path(), "utf8")).toContain(
    "closing_kwh",
  );
  await page.getByLabel("Enable Battery dispatch").uncheck();
  await page.getByText("Standalone & pumping", { exact: true }).click();
  await page.getByLabel("Enable Standalone & pumping").check();
  await page.getByLabel("Pump and tank").check();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await page.getByText("Standalone comparison", { exact: true }).click();
  await expect(page.getByText("Pumped m3", { exact: true })).toBeVisible();
});

test("polygon layout, automatic placement and sun path", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(err.message));
  await page.goto("http://127.0.0.1:8766/");
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  await page.getByText("Polygon geometry and row placement").click();
  await page.locator("#boundary").fill("0,0\n30,0\n30,14\n0,14");
  await page.locator("#apply-polygons").click();
  await expect(page.locator("#site polygon")).toHaveCount(1);
  // Strict interior means rows on the setback remain inside the site polygon.
  await page.locator("#fill-count").fill("3");
  await page.locator("#fill-layout").click();
  await expect(status).toContainText("Placed 2 strings of 3");
  await expect(page.locator("#wiring")).toContainText("F1");
  await page.getByText("Shading & trackers", { exact: true }).click();
  await page.getByLabel("Enable Shading & trackers").check();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await page.getByText("Sun path and shading · current page").click();
  await expect(
    page.getByRole("img", {
      name: "Solar elevation against azimuth",
      exact: false,
    }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("tabulated IV can be entered and rejects out-of-grid conditions", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:8766/");
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  await page.getByText("Module I-V curves", { exact: true }).click();
  await page.getByLabel("Enable Module I-V curves").check();
  const panel = page.locator("#setup-iv");
  await panel
    .getByLabel("Source", { exact: true })
    .fill("Fictional curve grid");
  await panel.getByLabel("Voltages v", { exact: true }).fill("0,40,50");
  const curves = panel.getByLabel("Irradiance, cell temperature, currents (A)");
  await curves.fill("1,0,8,8,0\n1,90,8,8,0\n1500,0,8,8,0\n1500,90,8,8,0");
  await curves.blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await curves.fill("1,0,8,8,0\n1,90,8,8,0\n2,0,8,8,0\n2,90,8,8,0");
  await curves.blur();
  await page.locator("#run").click();
  await expect(status).toContainText("outside supplied curve grid");
});


test("keyboard project action and accessible result structure", async ({ page }) => {
  await page.goto("http://127.0.0.1:8766/");
  await expect(page.locator("#status")).toContainText("Synthetic");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Solar design");
  const open = page.getByRole("button", { name: "Open project" });
  await open.focus();
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  await chooser;
  const run = page.getByRole("button", { name: "Run study", exact: false });
  await run.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#status")).toContainText("Study complete");
  await expect(page.locator("#ledger thead th[scope=col]").first()).toBeVisible();
  await expect(page.locator("#ledger tbody tr").first()).toBeVisible();
  await expect(page.locator("#page")).toHaveAttribute("role", "status");
});

test("a result says what it leaves out, and closer rows give less", async ({ page }) => {
  await page.goto("http://127.0.0.1:8766/");
  const status = page.locator("#status");
  await expect(status).toContainText("Synthetic");
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  const notices = page.locator("#summary .notices");
  await expect(notices).toContainText("Shading of one row by the next is not included");
  await page.getByText("Shading & trackers", { exact: true }).click();
  await page.getByLabel("Enable Shading & trackers").check();
  await page.getByLabel("Pitch m", { exact: true }).fill("8");
  await page.getByLabel("Pitch m", { exact: true }).blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await expect(notices).toContainText("stand 5 m apart, but the row pitch for shading is 8 m");
  await expect(notices).not.toContainText("is not included");
  // An emptied design temperature is allowed, and then named.
  await page.getByText("Equipment & losses", { exact: true }).click();
  await page.getByLabel("Cold design cell °C", { exact: true }).fill("");
  await page.getByLabel("Cold design cell °C", { exact: true }).blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Study complete");
  await expect(notices).toContainText("The cold voltages carry no temperature");
  // The same weather, ten hours early: light before sunrise.
  const series = page.locator("#series");
  const text = await series.inputValue();
  await series.fill(text.replaceAll("2024-02-29T1", "2024-02-29T0"));
  await series.blur();
  await page.locator("#run").click();
  await expect(status).toContainText("Impossible weather");
});
