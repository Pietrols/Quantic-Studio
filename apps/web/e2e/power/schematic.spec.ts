import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open, projects, save, stored } from "./helpers";

const repo = resolve(import.meta.dirname, "../../../.."), example = resolve(repo, "examples/circuit_amplifier/circuits.json");
const fingerprint = (path: string) => execFileSync("uv", ["run", "--no-sync", "python", "-c", "import json,sys;from qe_core.simulation import fingerprint;print(fingerprint(json.load(open(sys.argv[1],encoding='utf-8'))['circuits'][0]['model']))", path], { cwd: repo, encoding: "utf8" }).trim();
const block = (page: Page, id: string) => page.locator(`[data-block="${id}"]`);
const sheet = (page: Page) => page.getByRole("group", { name: /^Sheet of/ });
const problems = (page: Page) => page.getByRole("region", { name: "Problems of the circuit" });

/** [what to look for, name, x, y, turned, fields]: a common emitter stage with round values to learn with. */
const PARTS: [string, string, number, number, boolean, Record<string, string>][] = [
  ["voltage source", "V1", -360, 60, false, { Dc: "0", Shape: "sine", Amplitude: "5m", Frequency: "1k" }], ["resistor", "R1", -300, 0, false, { "Resistance *": "600" }], ["capacitor", "C1", -220, 0, false, { "Capacitance *": "10u" }],
  ["resistor", "R2", -150, -80, true, { "Resistance *": "47k" }], ["resistor", "R3", -150, 80, true, { "Resistance *": "10k" }], ["bipolar", "Q1", -70, 0, false, { "Saturation current": "1e-14", "Forward beta": "200" }],
  ["resistor", "R4", -60, -80, true, { "Resistance *": "4k7" }], ["resistor", "R5", -60, 90, true, { "Resistance *": "1k0" }], ["capacitor", "C2", 20, 90, true, { "Capacitance *": "100u" }], ["voltage source", "V2", 120, -20, false, { Dc: "12" }],
  ["ground", "GND1", -360, 130, false, {}], ["ground", "GND2", -150, 130, false, {}], ["ground", "GND3", -60, 140, false, {}], ["ground", "GND4", 20, 140, false, {}], ["ground", "GND5", 120, 40, false, {}],
];
const WIRES: [string, string][] = [
  ["V1/p", "R1/p"], ["R1/n", "C1/p"], ["C1/n", "R2/n"], ["R3/p", "C1/n"], ["Q1/b", "C1/n"], ["R2/p", "R4/p"], ["V2/p", "R4/p"], ["R4/n", "Q1/c"], ["Q1/e", "R5/p"], ["C2/p", "R5/p"], ["V1/n", "GND1/t"], ["R3/n", "GND2/t"], ["R5/n", "GND3/t"], ["C2/n", "GND4/t"], ["V2/n", "GND5/t"],
];
const NAMES: [string, string][] = [["R4/p", "supply"], ["Q1/c", "out"], ["Q1/b", "base"], ["Q1/e", "emitter"]];
const start = async (page: Page, project: string) => {
  await open(page, project);
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "New circuit" }).last().click();
  await page.keyboard.type("Common emitter stage"); await page.keyboard.press("Enter");
  await expect(sheet(page)).toBeVisible();
  await page.getByRole("button", { name: "Settings of the run" }).click(); await page.getByLabel("Stop *").fill("0.01"); await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
};
const fill = async (page: Page, fields: Record<string, string>) => {
  for (const [label, value] of Object.entries(fields)) {
    const box = page.getByRole("dialog").getByLabel(label, { exact: true });
    if ((await box.evaluate((n) => n.tagName)) === "SELECT") await box.selectOption(value); else await box.fill(value);
  }
};

test("draws an amplifier stage with the mouse and finds its operating point", async ({ page }) => {
  await start(page, "schematic_mouse");
  const at = (x: number, y: number) => sheet(page).evaluate((node, p) => { const m = (node as unknown as SVGSVGElement).getScreenCTM()!; return [m.a * p[0]! + m.e, m.d * p[1]! + m.f] as const; }, [x, y] as const);
  for (const [words, name, x, y, turn, fields] of PARTS) {
    await page.getByLabel("Find a block").fill(words);
    await page.getByRole("complementary").locator("button[data-type]").first().click();
    await page.mouse.click(...(await at(x, y)));
    await expect(block(page, name)).toBeVisible();
    if (turn) await page.keyboard.press("r");
    if (Object.keys(fields).length) { await page.keyboard.press("F2"); await fill(page, fields); await page.getByRole("dialog").getByRole("button", { name: "OK" }).click(); await expect(page.getByRole("dialog")).toHaveCount(0); }
  }
  const pin = async (key: string) => { const b = (await page.locator(`[data-port="${key}"] .grip`).boundingBox())!; return [b.x + b.width / 2, b.y + b.height / 2] as const; };
  for (const [a, b] of WIRES) { const p = await pin(a), q = await pin(b); await page.mouse.move(...p); await page.mouse.down(); await page.mouse.move((p[0] + q[0]) / 2 + 3, (p[1] + q[1]) / 2 + 3); await page.mouse.move(...q); await page.mouse.up(); }
  for (const [key, name] of NAMES) { await block(page, key.split("/")[0]!).focus(); await page.keyboard.press("n"); await page.getByLabel("Terminal", { exact: true }).selectOption(key); await page.getByLabel("Name", { exact: true }).fill(name); await page.getByLabel(/Show as labels/).uncheck(); await page.getByRole("dialog").getByRole("button", { name: "OK" }).click(); await expect(page.getByRole("dialog")).toHaveCount(0); }
  await expect(problems(page)).toContainText("Complete: this circuit can run");
  await page.getByRole("button", { name: "Fit" }).click();
  await save(page);
  await page.screenshot({ path: "test-results/schematic.png" });
  if (existsSync(example)) expect(fingerprint(resolve(projects, "schematic_mouse/circuits.json"))).toBe(fingerprint(example));
  // Run: the circuit begins at its point of rest.
  await page.keyboard.press("F10");
  await expect(page.locator('[data-curve="v(out)"]')).toHaveAttribute("d", /L/);
  await page.screenshot({ path: "test-results/schematic-run.png" });
  await page.getByRole("tab", { name: "Drawing" }).click();
  // The list of parts puts equal parts together.
  await page.getByRole("menuitem", { name: "Circuits" }).click(); await page.getByRole("menuitem", { name: "List of parts" }).click();
  await expect(page.getByRole("dialog").locator("tbody tr").filter({ hasText: "4.7 k\u03a9" })).toContainText("R4");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save as CSV" }).click()]);
  expect(readFileSync(await file.path(), "utf8").split("\n")[0]).toBe("Quantity,Names,Part,Value,Tolerance,Name of the type,Further values");
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).last().click();
  await page.getByLabel("Symbols").selectOption("ansi");
  await page.screenshot({ path: "test-results/schematic-ansi.png" });
});

test("draws the same stage with the keyboard alone", async ({ page }) => {
  await start(page, "schematic_keys");
  const k = page.keyboard;
  for (const [words, name, , , turn, fields] of PARTS) {
    await sheet(page).focus(); await k.press("/"); await k.press("Control+a"); await k.type(words); await k.press("Enter");
    await expect(block(page, name)).toBeFocused();
    if (turn) await k.press("r");
    if (Object.keys(fields).length) { await k.press("Enter"); await fill(page, fields); await k.press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); await expect(block(page, name)).toBeFocused(); }
  }
  for (const [a, b] of WIRES) { await block(page, a.split("/")[0]!).focus(); await k.press("c"); await page.getByLabel("From", { exact: true }).selectOption(a); await page.getByLabel("To terminal").selectOption(b); await page.getByLabel("To terminal").press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); }
  for (const [key, name] of NAMES) { await block(page, key.split("/")[0]!).focus(); await k.press("n"); await page.getByLabel("Terminal", { exact: true }).selectOption(key); const box = page.getByLabel("Name", { exact: true }); await box.focus(); await k.type(name); await k.press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); }
  await expect(problems(page)).toContainText("Complete: this circuit can run");
  await save(page);
  await page.screenshot({ path: "test-results/schematic-keys.png" });
  expect(fingerprint(resolve(projects, "schematic_keys/circuits.json"))).toBe(fingerprint(existsSync(example) ? example : resolve(projects, "schematic_mouse/circuits.json")));
  expect(stored("schematic_keys", "circuits.json").circuits[0].diagram.sheets[0].symbols).toHaveLength(PARTS.length);
});

test("draws on a second sheet, joins logic as a bus, numbers anew and undoes across sheets", async ({ page }) => {
  await start(page, "schematic_edit");
  const k = page.keyboard, put = async (words: string, id: string, fields: Record<string, string> = {}) => {
    await page.getByLabel("Find a block").fill(words); await k.press("Enter"); await expect(block(page, id)).toBeFocused();
    if (Object.keys(fields).length) { await k.press("Enter"); await fill(page, fields); await k.press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); }
  };
  const join = async (a: string, b: string) => { await block(page, a.split("/")[0]!).focus(); await k.press("c"); await page.getByLabel("From", { exact: true }).selectOption(a); await page.getByLabel("To terminal").selectOption(b); await k.press("Enter"); await expect(page.getByRole("dialog")).toHaveCount(0); };
  // A low pass on a sheet of its own, with three terminals to the outside.
  await page.getByRole("button", { name: "New sheet" }).click(); await k.type("filter"); await k.press("Enter");
  await expect(block(page, "filter")).toBeFocused(); await k.press("o");
  await expect(page.getByRole("group", { name: "Sheet of Common emitter stage, filter" })).toBeVisible();
  await put("resistor", "R1", { "Resistance *": "1k6" }); await put("capacitor", "C1", { "Capacitance *": "100n" });
  for (const name of ["in", "out", "com"]) { await page.getByLabel("Find a block").fill("terminal of a subsystem"); await k.press("Enter"); await expect(page.locator(".block.selected")).toBeFocused(); await k.press("Enter"); await fill(page, { Name: name }); await k.press("Enter"); await expect(block(page, name)).toBeFocused(); }
  await join("in/t", "R1/p"); await join("R1/n", "C1/p"); await join("out/t", "C1/p"); await join("C1/n", "com/t");
  await k.press("u");
  await expect(page.getByRole("group", { name: "Sheet of Common emitter stage" })).toBeVisible();
  await expect(page.locator('[data-port^="filter/"]')).toHaveCount(3);
  await put("voltage source", "V1", { Dc: "1" }); await put("ground", "GND1");
  await join("V1/p", "filter/in"); await join("V1/n", "GND1/t"); await join("filter/com", "GND1/t");
  await expect(problems(page)).toContainText("Complete: this circuit can run");
  // Eight nets between two parts in one step.
  await put("register", "U1", { Bits: "8" }); await put("register", "U2", { Bits: "8" });
  await expect(page.locator('[data-port^="U2/d"]')).toHaveCount(8);
  await page.getByRole("button", { name: "Bus" }).click();
  await page.getByLabel("Pins of", { exact: true }).selectOption("U1/q"); await page.getByLabel("With pins of").selectOption("U2/d");
  await page.getByRole("button", { name: "Join 8 nets" }).click();
  await expect(page.locator('[data-label="D7"]')).toHaveCount(2);
  await page.getByRole("button", { name: "Fit" }).click();
  await page.screenshot({ path: "test-results/schematic-bus.png" });
  await k.press("Control+z"); await expect(page.locator("[data-label]")).toHaveCount(0);
  await k.press("Control+y"); await expect(page.locator("[data-label]")).toHaveCount(16);
  await page.getByRole("menuitem", { name: "Circuits" }).click(); await page.getByRole("menuitem", { name: "Number the parts anew" }).click();
  await save(page);
  // The contract check of the service accepted every one of these sheets; the engine finds the parts on both.
  const data = stored("schematic_edit", "circuits.json").circuits[0];
  expect(data.model.systems).toHaveLength(2); expect(data.model.systems[1].elements.map((e: { id: string }) => e.id).sort()).toEqual(["C1", "R1", "com", "in", "out"]);
});
