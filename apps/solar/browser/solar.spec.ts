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
