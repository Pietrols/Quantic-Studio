import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { ok, open, projects, save, status, stored, symbol } from "./helpers";

test("UI-09: every region is present, panels resize, persist and restore", async ({ page }) => {
  await open(page, "power_plant");
  for (const region of [page.getByRole("menubar"), page.getByRole("toolbar", { name: "Main toolbar" }), page.getByRole("navigation", { name: "Project tree" }), page.getByRole("tablist", { name: "Views" }), page.getByRole("complementary", { name: "Drawing tools" }), page.getByRole("region", { name: "Output window" }), status(page)]) await expect(region).toBeVisible();
  const splitter = page.getByRole("separator", { name: "Width of the project tree" }), first = Number(await splitter.getAttribute("aria-valuenow"));
  const box = (await splitter.boundingBox())!;
  await page.mouse.move(box.x + 2, box.y + 100);
  await page.mouse.down();
  await page.mouse.move(box.x + 62, box.y + 100, { steps: 4 });
  await page.mouse.up();
  await expect(splitter).toHaveAttribute("aria-valuenow", String(first + 60));
  await page.reload();
  await expect(splitter).toHaveAttribute("aria-valuenow", String(first + 60));
  await page.getByRole("menuitem", { name: "Window" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Drawing tools" }).click();
  await expect(page.getByRole("complementary", { name: "Drawing tools" })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "Window" }).click();
  await page.getByRole("menuitem", { name: "Restore default layout" }).click();
  await expect(page.getByRole("complementary", { name: "Drawing tools" })).toBeVisible();
  await expect(splitter).toHaveAttribute("aria-valuenow", String(first));
  await expect(status(page)).toContainText("Saved");
});

test("UI-01, UI-02, UI-10: draw a radial feeder from nothing, solve it, reopen it", async ({ page }) => {
  await page.goto("/power.html");
  await page.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "New project" }).click();
  await page.getByLabel("Name", { exact: true }).fill("power_new");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("navigation").getByRole("heading", { name: "power_new" })).toBeVisible();
  const tools = page.getByRole("complementary", { name: "Drawing tools" }), canvas = page.locator(".canvas svg").first(), dialog = page.getByRole("dialog");
  for (const [k, id] of ["B1", "B2", "B3"].entries()) {
    await tools.getByRole("button", { name: "Terminal" }).click();
    await canvas.click({ position: { x: 350, y: 110 + k * 170 } });
    await dialog.getByLabel(/^ID/).fill(id);
    await dialog.getByLabel(/^Name/).fill(id);
    await dialog.getByLabel(/^Nominal voltage/).fill("11");
    await ok(page);
  }
  for (const [id, from, to] of [["L1", "B1", "B2"], ["L2", "B2", "B3"]] as const) {
    await tools.getByRole("button", { name: "Line" }).click();
    await symbol(page, from).click();
    await symbol(page, to).click();
    await dialog.getByLabel(/^ID/).fill(id);
    await dialog.getByLabel(/^Name/).fill(id);
    // An incomplete element cannot be accepted, and the message sits on the field.
    await dialog.getByLabel(/^Data source/).selectOption("direct");
    await dialog.getByRole("button", { name: "OK" }).click();
    await expect(dialog.getByLabel(/^Length/)).toHaveAttribute("aria-invalid", "true");
    await dialog.getByLabel(/^Length/).fill("2");
    await dialog.getByLabel(/^Resistance r'/).fill("0.2");
    await dialog.getByLabel(/^Reactance x'/).fill("0.35");
    await dialog.getByLabel(/^Susceptance b'/).fill("0");
    await ok(page);
  }
  await tools.getByRole("button", { name: "External grid" }).click();
  await symbol(page, "B1").click();
  await dialog.getByLabel(/^ID/).fill("utility");
  await dialog.getByRole("tab", { name: /Load Flow/ }).click();
  await dialog.getByLabel(/^Control/).selectOption("slack");
  await dialog.getByLabel(/^Voltage setpoint/).fill("1");
  await dialog.getByLabel(/^Angle setpoint/).fill("0");
  await ok(page);
  await tools.getByRole("button", { name: "Load", exact: true }).click();
  await symbol(page, "B3").click();
  await dialog.getByLabel(/^ID/).fill("load");
  await dialog.getByLabel(/^Load model/).selectOption("constant_power");
  await dialog.getByRole("tab", { name: /Load Flow/ }).click();
  await dialog.getByLabel(/^Active power P/).fill("2");
  await dialog.getByLabel(/^Reactive power Q/).fill("1");
  await ok(page);
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
  // Independent check: two-bus quadratic for 4 km of 0.2 + j0.35 ohm/km feeding 2 + j1 MVA at 11 kV.
  const [r, x, p, q, e] = [0.8, 1.4, 2, 1, 11], b = e * e - 2 * (r * p + x * q), v = Math.sqrt((b + Math.sqrt(b * b - 4 * (r * r + x * x) * (p * p + q * q))) / 2) / e;
  await page.getByRole("tab", { name: "Results" }).click();
  await page.getByRole("tab", { name: "Terminals" }).click();
  await expect(page.getByRole("row", { name: /^B3/ })).toContainText(v.toFixed(4));
  await save(page);
  const before = [stored("power_new", "network.json"), stored("power_new", "diagrams.json")];
  await page.reload();
  await page.getByLabel("Project", { exact: true }).selectOption("power_new");
  await expect(symbol(page, "L2")).toBeVisible();
  // Moving a symbol changes the drawing only.
  await symbol(page, "load").focus();
  await page.keyboard.press("ArrowRight");
  await expect(status(page)).toContainText("Unsaved changes");
  await save(page);
  expect(stored("power_new", "network.json")).toEqual(before[0]);
  expect(stored("power_new", "diagrams.json")).not.toEqual(before[1]);
  await page.keyboard.press("Control+z");
  await save(page);
  expect(stored("power_new", "diagrams.json")).toEqual(before[1]);
});

test("a transformer edited by form and by JSON gives the same file; errors land on the field", async ({ page }) => {
  await open(page, "power_edit");
  const dialog = page.getByRole("dialog"), edit = async () => { await symbol(page, "T3").dblclick(); await expect(dialog).toBeVisible(); };
  const original = stored("power_edit", "network.json");
  await edit();
  await dialog.getByRole("tab", { name: "Load Flow" }).click();
  await dialog.getByLabel(/^Tap position/).fill("1");
  await ok(page);
  await save(page);
  const byForm = stored("power_edit", "network.json");
  expect(byForm).not.toEqual(original);
  await page.keyboard.press("Control+z");
  await save(page);
  expect(stored("power_edit", "network.json")).toEqual(original);
  await edit();
  await dialog.getByRole("tab", { name: "JSON" }).click();
  const text = dialog.getByLabel("The same element as stored"), row = JSON.parse(await text.inputValue());
  await text.fill(JSON.stringify({ ...row, tap_position: 1 }));
  await ok(page);
  await save(page);
  expect(stored("power_edit", "network.json")).toEqual(byForm);
  await symbol(page, "F1").dblclick();
  await dialog.getByLabel(/^Length/).fill("-1");
  await expect(dialog.getByLabel(/^Length/)).toHaveAttribute("aria-invalid", "true");
  await dialog.getByRole("button", { name: "OK" }).click();
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(status(page)).toContainText("Saved");
});

test("UI-03: paste twenty loads in the Data Manager, then sort, filter, undo", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const network = stored("power_paste", "network.json");
  network.loads = Array.from({ length: 20 }, (_, k) => ({ id: `L${k + 1}`, name: `L${k + 1}`, bus: { terminal: "mill" }, model: "constant_power", p_mw: 0.1, q_mvar: 0 }));
  writeFileSync(resolve(projects, "power_paste", "network.json"), JSON.stringify(network));
  await open(page, "power_paste");
  await page.getByRole("navigation").getByRole("button", { name: /^Loads/ }).click();
  await page.evaluate(() => navigator.clipboard.writeText(Array.from({ length: 20 }, (_, k) => `${(k + 1) / 10},${(k + 1) / 100}`).join("\n")));
  await page.locator('[data-row="L1"] [data-field="p_mw"]').click();
  await page.keyboard.press("Control+v");
  await save(page);
  const saved = stored("power_paste", "network.json").loads;
  expect(saved.map((l: { p_mw: number; q_mvar: number }) => [l.p_mw, l.q_mvar])).toEqual(Array.from({ length: 20 }, (_, k) => [(k + 1) / 10, (k + 1) / 100]));
  await page.getByRole("columnheader", { name: /^Active power P/ }).getByRole("button").click();
  await page.getByRole("columnheader", { name: /^Active power P/ }).getByRole("button").click();
  await expect(page.locator("tbody tr").first()).toHaveAttribute("data-row", "L20");
  await page.locator('[data-row="L20"] [data-field="p_mw"]').dblclick();
  await page.getByLabel("Active power P of L20").fill("1.95");
  await page.keyboard.press("Enter");
  await expect(page.locator('[data-row="L20"] [data-field="p_mw"]')).toHaveText("1.95");
  await page.keyboard.press("Control+z");
  await expect(page.locator('[data-row="L20"] [data-field="p_mw"]')).toHaveText("2");
  await page.getByLabel("Filter").fill("L1");
  await expect(page.locator("tbody tr")).toHaveCount(11);
  // Cross-selection in both directions.
  await page.locator('[data-row="L12"] [data-field="name"]').click();
  await page.getByRole("tab", { name: "Single-line diagram" }).click();
  await expect(symbol(page, "L12")).toHaveAttribute("aria-pressed", "true");
  await symbol(page, "mill").click({ position: { x: 5, y: 9 } });
  await page.getByRole("navigation").getByRole("button", { name: /^Terminals/ }).click();
  await expect(page.locator('[data-row="mill"]')).toHaveClass("selected");
});

test("UI-05, UI-06, UI-07, UI-12: scenario, run, stale result, comparison and export", async ({ page }) => {
  await open(page, "power_plant");
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
  await page.getByRole("menuitem", { name: "Data", exact: true }).click();
  await page.getByRole("menuitem", { name: "Operating scenarios" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "New" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("F1 out");
  await dialog.getByRole("button", { name: "Close", exact: true }).last().click();
  await page.getByLabel("Scenario", { exact: true }).selectOption({ label: "F1 out" });
  await expect(status(page)).toContainText("result stale");
  await symbol(page, "F1").click();
  await page.getByRole("button", { name: "Take out of service" }).click();
  await expect(symbol(page, "F1")).toHaveAccessibleName(/out of service/);
  // The stale result is offered only after an explicit choice.
  await page.getByRole("tab", { name: "Results" }).click();
  let asked = "";
  page.once("dialog", (d) => { asked = d.message(); void d.dismiss(); });
  await page.getByRole("button", { name: "Report text" }).click();
  expect(asked).toContain("historical");
  await page.keyboard.press("F10");
  await expect(status(page)).not.toContainText("stale", { timeout: 30000 });
  await expect(status(page)).toContainText("Result: converged");
  await page.getByRole("tab", { name: "Branches" }).click();
  await expect(page.getByRole("row", { name: /^F2/ }).first()).toBeVisible();
  await expect(page.getByRole("row", { name: /^F1/ })).toHaveCount(0);
  await page.getByRole("tab", { name: "Compare" }).click();
  await page.getByLabel("Compare with").selectOption({ index: 1 });
  await expect(page.getByText(/Other run: base data/)).toBeVisible();
  for (const [button, ending] of [["Report text", /\.md$/], ["Report PDF", /\.pdf$/]] as const) {
    const [report] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: button }).click()]);
    expect(report.suggestedFilename()).toMatch(ending);
    const bytes = readFileSync(await report.path());
    if (button === "Report PDF") expect(bytes.subarray(0, 5).toString()).toBe("%PDF-");
    else expect(bytes.toString()).toContain("Result state at export: current");
  }
  await save(page);
  const network = stored("power_plant", "network.json");
  expect(network.lines.find((l: { id: string }) => l.id === "F1").out_of_service ?? false).toBe(false);
  expect(JSON.stringify(network.scenarios.at(-1))).toContain('"out_of_service":true');
});

test("UI-06, UI-08: a run that does not converge names the terminal and opens it", async ({ page }) => {
  await open(page, "power_overload");
  await page.getByRole("navigation").getByRole("button", { name: /^Loads/ }).click();
  const cell = page.locator('[data-row="mcc"] [data-field="p_mw"]');
  await cell.dblclick();
  await page.getByLabel("Active power P of mcc").fill("60");
  await page.keyboard.press("Enter");
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText(/not converged/i, { timeout: 30000 });
  const message = page.getByRole("log").locator("li.error button.link").first();
  await message.click();
  const id = (await status(page).textContent())!.match(/Selected: ([\w-]+?)(?=Data)/)![1]!;
  await message.dblclick();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("tab", { name: "Single-line diagram" }).click();
  await expect(symbol(page, id)).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".canvas .result")).toHaveCount(0);
  await page.keyboard.press("Control+z");
  await save(page);
});

test("a long contingency study can be cancelled and leaves no result", async ({ page }) => {
  const network = stored("power_other", "network.json"), line = network.lines[0];
  for (let k = 0; k < 400; k += 1) network.lines.push({ ...line, id: `X${k}`, name: `X${k}` });
  writeFileSync(resolve(projects, "power_other", "network.json"), JSON.stringify(network));
  await open(page, "power_other");
  await page.getByRole("button", { name: "Contingency", exact: true }).click();
  await expect(page.getByRole("progressbar")).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(page.getByRole("log")).toContainText(/cancelled/i, { timeout: 15000 });
  await expect(page.getByRole("button", { name: "Contingency", exact: true })).toBeEnabled();
  await expect(status(page)).not.toContainText("converged");
});

test("UI-04, UI-11: unsaved edits survive a project switch, a lost service and a conflict", async ({ page }) => {
  await open(page, "power_edit");
  const project = page.getByLabel("Project", { exact: true }), dialog = page.getByRole("dialog");
  await symbol(page, "F2").focus();
  await page.keyboard.press("ArrowLeft");
  await save(page);
  await page.keyboard.press("ArrowLeft");
  await project.selectOption("power_plant");
  await expect(dialog).toContainText("not saved");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(project).toHaveValue("power_edit");
  await expect(status(page)).toContainText("Unsaved changes");
  await page.route("**/api/**", (route) => route.abort());
  await page.keyboard.press("Control+s");
  await expect(page.getByRole("alert").filter({ hasText: "does not answer" })).toBeVisible();
  await expect(status(page)).toContainText("Unsaved changes");
  await page.unroute("**/api/**");
  const other = { ...stored("power_edit", "diagrams.json") };
  other.diagrams[0].name = "Edited elsewhere";
  writeFileSync(resolve(projects, "power_edit", "diagrams.json"), JSON.stringify(other));
  await page.keyboard.press("Control+s");
  await expect(page.getByRole("dialog", { name: "The project changed on disk" })).toBeVisible();
  expect(stored("power_edit", "diagrams.json").diagrams[0].name).toBe("Edited elsewhere");
  await dialog.getByRole("button", { name: "Load the version on disk" }).click();
  await expect(page.getByRole("tab", { name: "Edited elsewhere" })).toBeVisible();
  await expect(status(page)).toContainText("Saved");
});
