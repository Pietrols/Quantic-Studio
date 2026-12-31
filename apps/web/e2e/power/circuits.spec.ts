import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { open, save, stored } from "./helpers";

const repo = resolve(import.meta.dirname, "../../../.."), example = resolve(repo, "examples/circuit/servo-position-loop.json");
/** Fingerprint of a model file, calculated by the contract's own rule. */
const fingerprint = (path: string, pick = "") => execFileSync("uv", ["run", "--no-sync", "python", "-c", `import json,sys;from qe_core.simulation import fingerprint;d=json.load(open(sys.argv[1],encoding='utf-8'));print(fingerprint(d${pick}))`, path], { cwd: repo, encoding: "utf8" }).trim();
const drawn = (project: string) => fingerprint(resolve(import.meta.dirname, "../../.e2e-projects", project, "circuits.json"), "['circuits'][0]['model']");
const block = (page: Page, id: string) => page.locator(`[data-block="${id}"]`);
const port = (page: Page, key: string) => page.locator(`[data-port="${key}"]`);
const centre = async (page: Page, key: string) => { const b = (await port(page, key).locator(".grip").boundingBox())!; return [b.x + b.width / 2, b.y + b.height / 2] as const; };
const ok = async (page: Page) => { await page.getByRole("dialog").getByRole("button", { name: "OK" }).click(); await expect(page.getByRole("dialog")).toHaveCount(0); };

test("draws a control loop with the mouse; the saved model is the one of the example", async ({ page }) => {
  await open(page, "circuit_mouse");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "New circuit" }).last().click();
  await page.getByLabel("Name").fill("Servo position loop");
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("button", { name: "Parameters", exact: true }).click();
  for (const [name, value, unit] of [["J", "0.8", "kg*m**2"], ["B", "0.6", "N*m*s"], ["K", "9", ""], ["Kh", "0.15", "s"]]) {
    await page.getByRole("button", { name: "Add a parameter" }).click();
    const row = page.getByRole("dialog").locator("tbody tr").last();
    await row.locator("input").nth(0).fill(name!); await row.locator("input").nth(1).fill(value!); await row.locator("input").nth(2).fill(unit!);
  }
  await ok(page);
  await page.getByRole("button", { name: "Settings of the run" }).click();
  await page.getByLabel("Stop *").fill("4"); await page.getByLabel("Relative tolerance").fill("1e-8"); await page.getByLabel("Absolute tolerance").fill("1e-10");
  await ok(page);
  const sheet = (await page.getByRole("group", { name: "Sheet of Servo position loop" }).boundingBox())!;
  const put = async (words: string, x: number, y: number, name: string, fields: Record<string, string> = {}) => {
    await page.getByLabel("Find a block").fill(words);
    await page.getByRole("complementary").locator("button[data-type]").first().click();
    await page.mouse.click(sheet.x + sheet.width / 2 + x, sheet.y + sheet.height / 2 + y);
    await page.locator(".block.selected").dblclick();
    await page.getByRole("dialog").getByLabel("Name").fill(name);
    for (const [label, value] of Object.entries(fields)) await page.getByRole("dialog").getByLabel(label, { exact: true }).fill(value);
    await ok(page);
    await expect(block(page, name)).toBeVisible();
  };
  await put("step", -400, 0, "reference", { Time: "0", After: "1" });
  await put("sum", -280, 0, "error", { Signs: "+--" });
  await put("gain", -160, 0, "controller", { Gain: "K" });
  await put("transfer function", 0, 0, "motor_and_load", { Numerator: "[1]", Denominator: "[J B]" });
  await put("integrator", 160, 0, "angle");
  await put("gain", 0, 120, "tachometer", { Gain: "Kh" });
  await put("scope", 320, 0, "position", { Label: "position" });
  await put("scope", 320, -120, "speed", { Label: "speed" });
  await expect(page.getByRole("region", { name: "Problems of the circuit" })).toContainText("problems");
  const join = async (a: string, b: string) => { const p = await centre(page, a), q = await centre(page, b); await page.mouse.move(...p); await page.mouse.down(); await page.mouse.move((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 7); await page.mouse.move(...q); await page.mouse.up(); await expect(page.locator(`[data-wire="${b}"]`)).toHaveCount(1); };
  // The tachometer looks to the left, as it does on paper.
  await block(page, "tachometer").click(); await page.getByRole("button", { name: "Mirror" }).click();
  await join("reference/out", "error/in1"); await join("error/out", "controller/in"); await join("controller/out", "motor_and_load/in");
  await join("motor_and_load/out", "angle/in"); await join("motor_and_load/out", "tachometer/in"); await join("motor_and_load/out", "speed/in");
  await join("angle/out", "position/in"); await join("angle/out", "error/in2");
  // A line can also begin at an input.
  await join("tachometer/out", "error/in3");
  await expect(page.getByRole("region", { name: "Problems of the circuit" })).toContainText("Complete: this circuit can run");
  await save(page);
  await page.screenshot({ path: "test-results/circuit-mouse.png" });
  expect(drawn("circuit_mouse")).toBe(fingerprint(example));
  // Moving and turning is no change of the model, and undo brings the drawing back.
  const before = stored("circuit_mouse", "circuits.json");
  const b = (await block(page, "speed").boundingBox())!;
  await page.mouse.move(b.x + b.width / 2, b.y + 15); await page.mouse.down(); await page.mouse.move(b.x + b.width / 2 + 40, b.y - 25, { steps: 4 }); await page.mouse.up();
  await page.keyboard.press("r");
  await save(page);
  const moved = stored("circuit_mouse", "circuits.json");
  expect(moved.circuits[0].model).toEqual(before.circuits[0].model);
  expect(moved.circuits[0].diagram).not.toEqual(before.circuits[0].diagram);
  await page.keyboard.press("Control+z"); await page.keyboard.press("Control+z");
  await save(page);
  expect(stored("circuit_mouse", "circuits.json")).toEqual(before);
  await page.reload();
  await page.getByRole("tab", { name: "Circuits" }).click();
  await expect(block(page, "motor_and_load")).toBeVisible();
});

test("draws the same loop with the keyboard alone", async ({ page }) => {
  await open(page, "circuit_keys");
  const k = page.keyboard;
  await page.getByRole("tab", { name: "Circuits" }).focus();
  await k.press("Enter");
  await page.getByRole("button", { name: "New circuit" }).last().focus();
  await k.press("Enter"); await k.type("Servo position loop"); await k.press("Enter");
  await expect(page.getByRole("group", { name: "Sheet of Servo position loop" })).toBeVisible();
  await page.getByRole("button", { name: "Parameters", exact: true }).focus(); await k.press("Enter");
  for (const [name, value, unit] of [["J", "0.8", "kg*m**2"], ["B", "0.6", "N*m*s"], ["K", "9", ""], ["Kh", "0.15", "s"]]) {
    await page.getByRole("button", { name: "Add a parameter" }).focus(); await k.press("Enter");
    await expect(page.getByRole("dialog").locator("tbody tr").last().locator("input").first()).toBeFocused();
    await k.type(name!); await k.press("Tab"); await k.type(value!); await k.press("Tab"); await k.type(unit!);
  }
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).focus(); await k.press("Enter");
  await page.getByRole("button", { name: "Settings of the run" }).focus(); await k.press("Enter");
  await expect(page.getByLabel("Stop *")).toBeFocused();
  await k.press("Control+a"); await k.type("4"); await k.press("Tab"); await k.type("1e-8"); await k.press("Tab"); await k.type("1e-10"); await k.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const put = async (words: string, name: string, type: () => Promise<void>) => {
    await page.getByRole("group", { name: "Sheet of Servo position loop" }).focus();
    await k.press("/"); await k.press("Control+a"); await k.type(words); await k.press("Enter");
    const made = page.locator(".block.selected");
    await expect(made).toBeFocused(); await k.press("Enter");
    await type();
    await page.getByRole("dialog").getByLabel("Name").focus(); await k.press("Control+a"); await k.type(name); await k.press("Enter");
    await expect(block(page, name)).toBeFocused();
  };
  const first = (text: string) => async () => { await k.press("Control+a"); await k.type(text); };
  await put("step", "reference", async () => { await k.type("0"); await k.press("Tab"); await k.press("Tab"); await k.type("1"); });
  await put("sum", "error", first("+--"));
  await put("gain", "controller", first("K"));
  await put("transfer function", "motor_and_load", async () => { await k.type("[1]"); await k.press("Tab"); await k.type("[J B]"); });
  await put("integrator", "angle", async () => undefined);
  await put("gain", "tachometer", first("Kh"));
  await k.press("m"); for (let n = 0; n < 3; n += 1) await k.press("Shift+ArrowDown"); for (let n = 0; n < 5; n += 1) await k.press("Shift+ArrowLeft");
  await put("scope", "position", first("position"));
  await put("scope", "speed", first("speed"));
  for (let n = 0; n < 2; n += 1) await k.press("Shift+ArrowUp");
  const join = async (from: string, to: string) => {
    await block(page, from).focus(); await k.press("c");
    await expect(page.getByLabel("To input")).toBeFocused();
    await page.getByLabel("To input").selectOption(to); await k.press("Enter");
    await expect(page.locator(`[data-wire="${to}"]`)).toHaveCount(1);
  };
  for (const [a, b] of [["reference", "error/in1"], ["error", "controller/in"], ["controller", "motor_and_load/in"], ["motor_and_load", "angle/in"], ["motor_and_load", "tachometer/in"], ["motor_and_load", "speed/in"], ["angle", "position/in"], ["angle", "error/in2"], ["tachometer", "error/in3"]]) await join(a!, b!);
  await expect(page.getByRole("region", { name: "Problems of the circuit" })).toContainText("Complete: this circuit can run");
  await save(page);
  await page.screenshot({ path: "test-results/circuit-keys.png" });
  expect(drawn("circuit_keys")).toBe(fingerprint(example));
});

test("reads a model without a drawing, takes a block dragged from the library, and leads from a problem to its field", async ({ page }) => {
  await open(page, "circuit_edit");
  await page.getByRole("tab", { name: "Circuits" }).click();
  await page.getByRole("button", { name: "From file" }).click();
  await page.getByLabel("File", { exact: true }).last().setInputFiles(example);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator("[data-block]")).toHaveCount(8);
  await expect(page.locator("[data-wire]")).toHaveCount(9);
  await page.screenshot({ path: "test-results/circuit-file.png" });
  await page.getByLabel("Find a block").fill("relay");
  await page.locator('button[data-type="relay"]').dragTo(page.getByRole("group", { name: /^Sheet of/ }), { targetPosition: { x: 300, y: 60 } });
  await expect(block(page, "relay")).toBeVisible();
  const problems = page.getByRole("region", { name: "Problems of the circuit" });
  await expect(problems).toContainText("1 problem");
  await block(page, "relay").dblclick();
  await page.getByLabel("On point").fill("2*nothing");
  await ok(page);
  await expect(problems).toContainText("nothing");
  await page.screenshot({ path: "test-results/circuit-problem.png" });
  await problems.getByRole("button", { name: /nothing/ }).click();
  await expect(page.getByLabel("On point")).toBeFocused();
  await expect(page.getByRole("dialog")).toContainText("Error:");
  await page.getByRole("button", { name: "Cancel" }).click();
  // An unfinished circuit can be saved; a new block can be taken away with undo.
  await save(page);
  await page.getByRole("button", { name: "Undo" }).click(); await page.getByRole("button", { name: "Undo" }).click();
  await expect(problems).toContainText("Complete: this circuit can run");
  // A sum asked for fewer inputs names its lines before they go.
  await block(page, "error").dblclick();
  await page.getByLabel("Signs").fill("+-"); await page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
  await expect(page.getByRole("alert")).toContainText("line to in3 of error");
  await page.getByRole("button", { name: "Delete these lines" }).click();
  await expect(page.locator("[data-wire]")).toHaveCount(8);
});
