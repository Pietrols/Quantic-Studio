import { copyFileSync, cpSync, readFileSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const LEGACY = resolve(import.meta.dirname, "../../../../examples/plc/motor_starter");
const open = async (page: Page, project: string, tab?: string) => {
  await page.goto(`/?project=${project}`);
  await page.getByRole("tab", { name: "PLC", exact: true }).click();
  if (tab) await page.getByRole("tab", { name: tab }).click();
};
const create = async (page: Page, name: string) => {
  await page.goto("/?project=plc_basics");
  await page.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "New project" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByLabel("Project", { exact: true })).toHaveValue(name);
  await page.getByRole("tab", { name: "PLC", exact: true }).click();
};
const cell = async (page: Page, label: string, value: string) => { const box = page.getByLabel(label, { exact: true }); await box.fill(value); await box.press("Enter"); };
const ok = async (page: Page) => { await page.getByRole("button", { name: "OK", exact: true }).click(); await expect(page.getByRole("dialog")).toHaveCount(0); };
const shot = (page: Page, name: string) => process.env.SHOTS ? page.screenshot({ path: `${process.env.SHOTS}/${name}.png` }) : null;
const watch = (page: Page) => { const seen: string[] = []; page.on("pageerror", (e) => seen.push(e.message)); return seen; };

test("a program from fields to a result, without any JSON", async ({ page }) => {
  const seen = watch(page);
  await create(page, "plc_new");
  await page.getByRole("button", { name: "New controller" }).first().click();
  await cell(page, "Name", "Pump PLC");
  await ok(page);
  await page.getByRole("tab", { name: "2 Programs" }).click();
  await page.getByRole("button", { name: "New program" }).first().click();
  await cell(page, "Name", "Pump");
  await ok(page);
  await page.getByRole("button", { name: "Add input" }).click(); await page.getByRole("button", { name: "Add input" }).click(); await page.getByRole("button", { name: "Add output" }).click();
  await cell(page, "Name of In1", "Start"); await cell(page, "Name of In2", "Stop"); await cell(page, "Name of Out1", "Run");
  await page.getByLabel("Statements of Pump").fill("Run := (Start OR Run) AND NOT Stop;");
  await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await page.getByRole("button", { name: "Run it in a controller" }).click();
  await ok(page);
  await page.getByRole("button", { name: "Make tags for Pump_1" }).click();
  await expect(page.getByRole("table", { name: "Tags of Pump PLC" }).getByRole("row")).toHaveCount(4);
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await page.getByRole("button", { name: "New study" }).click();
  await cell(page, "Simulated time", "T#1s");
  for (let k = 0; k < 4; k += 1) await page.getByRole("button", { name: "Add event" }).click();
  await shot(page, "1-study-dialog");
  // Start is pressed at 150 ms and released at 250 ms, Stop at 600 ms and 700 ms.
  for (const [k, time, tag, value] of [[1, "150", "Start", "TRUE"], [2, "250", "Start", "FALSE"], [3, "600", "Stop", "TRUE"], [4, "700", "Stop", "FALSE"]] as const) {
    await page.getByLabel(`Time of event ${k}`).fill(time);
    await page.getByLabel(`Target of event ${k}`).selectOption({ label: tag });
    await page.getByLabel(`Value of event ${k}`).selectOption({ label: value });
  }
  await ok(page);
  await page.getByRole("button", { name: "Run Study 1" }).click();
  const result = page.getByRole("region", { name: "Result of Study 1" });
  await expect(result.getByText("the whole time simulated").first()).toBeVisible();
  await result.getByRole("button", { name: "Table of changes" }).click();
  // The scan that starts at 200 ms reads Start, so Run counts from 300 ms; Stop is read at 600 ms and Run falls at 700 ms.
  const rows = result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "Run" });
  await shot(page, "1-table");
  await expect(rows).toHaveText(["300RunoutputTRUE", "700RunoutputFALSE"]);
  await expect(page.getByLabel("Status bar")).toContainText("Saved");
  expect(seen).toEqual([]);
});

test("the example of the first workspace comes in with its study and runs", async ({ page }) => {
  await create(page, "plc_import");
  await page.reload();
  // Straight from the menu, without looking at the PLC part first.
  await page.getByRole("menuitem", { name: "PLC" }).click();
  await page.getByRole("menuitem", { name: "Import a PLC model" }).click();
  await page.getByLabel("Files").setInputFiles(["starter.json", "scan.json", "starter-events.json"].map((n) => resolve(LEGACY, n)));
  await page.getByRole("dialog").getByRole("button", { name: "Import", exact: true }).click();
  await page.getByRole("button", { name: "Run starter-scan" }).click();
  const result = page.getByRole("region", { name: "Result of starter-scan" });
  await expect(result.getByText("4 of 4")).toBeVisible();
  await page.getByLabel("Scan", { exact: true }).fill("3"); await page.getByLabel("Scan", { exact: true }).press("Enter");
  const scan = page.getByRole("region", { name: "Scan 3" });
  await expect(scan.getByRole("table", { name: "Statements" }).getByRole("row").nth(1)).toContainText("(Start OR Coil) AND NOT Stop AND Permissive AND OverloadOk");
  await expect(scan).toContainText("overload_trippedTRUE");
  await result.getByRole("button", { name: "Calculate again and compare" }).click();
  await expect(result.getByText("Calculated again: every value is the same.")).toBeVisible();
  const download = page.waitForEvent("download");
  await result.getByRole("button", { name: "Report (PDF)" }).click();
  expect(readFileSync(await (await download).path()).subarray(0, 5).toString()).toBe("%PDF-");
});

test("an error leads to its line, unsaved work stays, and undo takes back a whole text", async ({ page }) => {
  await page.goto("/?project=plc_edit");
  await page.getByRole("navigation", { name: "Project tree" }).getByRole("button", { name: "TankPump" }).click();
  const text = page.getByLabel("Statements of TankPump"), before = await text.inputValue();
  await text.press("ControlOrMeta+End");
  await text.pressSequentially("Pump := Levl > 5.0;");
  const problem = page.getByRole("region", { name: "Problems" }).getByRole("button", { name: /Levl/ });
  await expect(problem).toBeVisible();
  await shot(page, "3-program-error");
  // Look at other places of the workbench and come back.
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await page.getByRole("tab", { name: "Data Manager" }).click();
  await expect(page.getByLabel("Status bar")).toContainText("Unsaved changes");
  await page.getByRole("tab", { name: "PLC", exact: true }).click();
  // The run is refused, and the message in the output window goes to the line.
  await page.getByRole("button", { name: "Run Tank empties and fills" }).click();
  await page.getByRole("log").getByRole("button", { name: /Levl/ }).click();
  await expect(text).toBeFocused();
  expect(await text.evaluate((t: HTMLTextAreaElement) => t.value.slice(t.selectionStart, t.selectionEnd))).toBe("Levl > 5.0;");
  await expect(text).toHaveValue(`${before}Pump := Levl > 5.0;`);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(text).toHaveValue(before);
  await page.getByRole("button", { name: "Redo" }).click();
  await expect(text).toHaveValue(`${before}Pump := Levl > 5.0;`);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
});

test("a dialog and its JSON are the same element, and a wrong value stays in the dialog", async ({ page }) => {
  await open(page, "plc_edit", "1 Controllers and tags");
  await shot(page, "4-controllers");
  await page.getByRole("button", { name: "Edit HandSwitch" }).click();
  await shot(page, "4-tag");
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("Hand 1");
  await dialog.getByRole("button", { name: "OK", exact: true }).click();
  await expect(dialog.getByText("Letters, digits and underscore")).toBeVisible();
  await dialog.getByLabel("Name", { exact: true }).fill("LevelCounts");
  await dialog.getByRole("button", { name: "OK", exact: true }).click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  await dialog.getByLabel("Name", { exact: true }).fill("HandButton");
  await dialog.getByRole("tab", { name: "JSON" }).click();
  const json = dialog.getByLabel("The same element as stored"), row = JSON.parse(await json.inputValue());
  expect(row).toMatchObject({ name: "HandButton", type: "BOOL" });
  await json.fill(JSON.stringify({ ...row, description: "On the panel" }));
  await dialog.getByRole("tab", { name: "Form" }).click();
  await expect(dialog.getByLabel("Description")).toHaveValue("On the panel");
  await ok(page);
  await expect(page.getByRole("cell", { name: "On the panel" })).toBeVisible();
  // A tag that a motor starter needs is not deleted.
  await page.getByRole("button", { name: "Delete Feedback" }).click();
  await expect(page.getByRole("log")).toContainText("Feedback was not deleted");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByLabel("Status bar")).toContainText("Saved");
  await page.reload();
  await page.getByRole("tab", { name: "PLC", exact: true }).click();
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click();
  await expect(page.getByRole("cell", { name: "HandButton", exact: true })).toBeVisible();
});

test("the chart, the scan and the program belong together", async ({ page }) => {
  await open(page, "plc_basics");
  await page.getByRole("button", { name: "Run Tank empties and fills" }).click();
  const result = page.getByRole("region", { name: "Result of Tank empties and fills" });
  await expect(result.getByText("72 of 72")).toBeVisible();
  await page.getByLabel("Scan", { exact: true }).fill("8"); await page.getByLabel("Scan", { exact: true }).press("Enter");
  const scan = page.getByRole("region", { name: "Scan 8" });
  // 5900 of 20000 counts are 29.5 %, below the lower limit of 30 %.
  await shot(page, "5-result");
  await scan.scrollIntoViewIfNeeded(); await shot(page, "5-scan");
  await expect(scan).toContainText("Level29.5"); await expect(scan).toContainText("PumpTRUE");
  await scan.getByRole("button", { name: "8", exact: true }).first().click();
  const text = page.getByLabel("Statements of TankPump");
  await expect(text).toBeFocused();
  expect(await text.evaluate((t: HTMLTextAreaElement) => t.value.slice(t.selectionStart, t.selectionEnd))).toContain("IF Level < Set.Low");
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await expect(result.getByText("Inputs changed since this run")).toHaveCount(0);
});

test("two programs share a tag: together, in the other order, and with a fault in the second", async ({ page }) => {
  // Earlier journeys changed this copy of the example, so it starts afresh.
  copyFileSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_basics/automation.json"), resolve(import.meta.dirname, "../../.e2e-projects/plc_edit/automation.json"));
  await open(page, "plc_edit", "4 Studies and results");
  await page.getByRole("button", { name: "Run Tank and horn together" }).click();
  const result = page.getByRole("region", { name: "Result of Tank and horn together" });
  await expect(result.getByText("72 of 72")).toBeVisible();
  await expect(result.getByRole("table", { name: "Programs of the run" }).getByRole("row").nth(2)).toContainText("AlarmHorn_1");
  // The alarm rises in scan 21; the horn program reads it in the same scan.
  await page.getByLabel("Scan", { exact: true }).fill("21"); await page.getByLabel("Scan", { exact: true }).press("Enter");
  const horn = page.getByRole("region", { name: "AlarmHorn_1 in scan 21" });
  await expect(page.getByRole("region", { name: "TankPump_1 in scan 21" })).toContainText("LowAlarmTRUE"); await expect(horn).toContainText("LowTRUE"); await expect(horn).toContainText("HornTRUE");
  await shot(page, "6-task-result"); await horn.scrollIntoViewIfNeeded(); await shot(page, "6-task-scan");
  await horn.getByRole("button", { name: "2", exact: true }).click();
  await expect(page.getByLabel("Statements of AlarmHorn")).toBeFocused();
  // The other order: the horn reads the alarm one scan later.
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click();
  await page.getByRole("button", { name: "Run AlarmHorn_1 earlier" }).click();
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await page.getByRole("button", { name: "Run Tank and horn together" }).click();
  await expect(result.getByRole("table", { name: "Programs of the run" }).getByRole("row").nth(1)).toContainText("AlarmHorn_1");
  await result.getByRole("button", { name: "Table of changes" }).click();
  await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "HornOn" })).toHaveText(["2300HornOnoutputTRUE", "2800HornOnoutputFALSE"]);
  // A fault in the horn program leads to its line.
  await page.getByRole("tab", { name: "2 Programs" }).click();
  await page.getByRole("complementary", { name: "Program units" }).getByRole("button", { name: /AlarmHorn/ }).click();
  const text = page.getByLabel("Statements of AlarmHorn"), before = await text.inputValue();
  await cell(page, "Name of NewAlarm", "NewAlarm");
  await page.getByRole("button", { name: "Add internal" }).click(); await cell(page, "Type of Var1", "INT");
  await text.fill(`${before}IF Low THEN Var1 := 1 / Var1; END_IF;`);
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await page.getByRole("button", { name: "Run Tank and horn together" }).click();
  await expect(result.getByRole("heading", { name: /The scan that stopped: scan 22, at 2200 ms, in AlarmHorn_1/ })).toBeVisible();
  await shot(page, "6-task-fault");
  await result.getByRole("button", { name: /Division by zero/ }).first().click();
  await expect(text).toBeFocused();
  expect(await text.evaluate((t: HTMLTextAreaElement) => t.value.slice(t.selectionStart, t.selectionEnd))).toContain("/ Var1");
});

test("a study turns from one program to its task and keeps its events", async ({ page }) => {
  await open(page, "plc_basics", "4 Studies and results");
  await page.getByRole("button", { name: "New study" }).click();
  const dialog = page.getByRole("dialog"), what = dialog.getByLabel("What runs");
  await what.selectOption({ label: "TankPump_1 alone (Tank PLC)" });
  await dialog.getByRole("button", { name: "Add event" }).click();
  await dialog.getByLabel("Target of event 1").selectOption({ label: "HandSwitch" });
  await what.selectOption({ label: "Task Main: its 2 programs together (Tank PLC)" });
  await expect(dialog.getByLabel("Target of event 1")).toHaveValue("tag-tank-hand");
  await shot(page, "6-task-dialog");
  await dialog.getByRole("tab", { name: "JSON" }).click();
  expect(JSON.parse(await dialog.getByLabel("The same element as stored").inputValue())).toMatchObject({ kind: "controller", task_id: "tank-task" });
  await ok(page);
  await expect(page.getByRole("cell", { name: "Main, 2 programs" }).last()).toBeVisible();
});

test("write with completion, stop at a breakpoint, step through two programs, watch, hold an input and correct a line", async ({ page }) => {
  const errors = watch(page);
  copyFileSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_basics/automation.json"), resolve(import.meta.dirname, "../../.e2e-projects/plc_edit/automation.json"));
  await open(page, "plc_edit", "2 Programs");
  const units = page.getByRole("complementary", { name: "Program units" }), session = page.getByRole("complementary", { name: "Debug session" }), where = page.getByRole("status", { name: "Position" });
  await units.getByRole("button", { name: /AlarmHorn/ }).click();
  const horn = page.getByLabel("Statements of AlarmHorn"), before = await horn.inputValue();
  // Completion: a call with its inputs, and an output after a point.
  await horn.press("Control+End"); await horn.pressSequentially("New");
  const offers = page.getByRole("listbox", { name: "Completion" });
  await expect(offers.getByRole("option").first()).toContainText("NewAlarm(CLK := );");
  await shot(page, "7-completion");
  await horn.press("Enter"); await expect(horn).toHaveValue(`${before}NewAlarm(CLK := );`);
  await horn.pressSequentially("Lo"); await horn.press("Tab"); await expect(horn).toHaveValue(`${before}NewAlarm(CLK := Low);`);
  await horn.press("End"); await horn.press("Enter"); await horn.pressSequentially("NewAlarm.");
  await expect(offers.getByRole("option")).toHaveText(["QBOOL"]);
  await horn.press("Escape"); await horn.fill(before);
  // A breakpoint in the second program stops when the alarm is new.
  await page.getByRole("button", { name: "Breakpoint on line 4" }).click();
  await page.getByLabel("Study to walk through").selectOption({ label: "Tank and horn together" });
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(where).toHaveText("Before the first scan. Nothing has run yet");
  await page.getByLabel("Name to watch").fill("LevelLow"); await page.getByLabel("Name to watch").press("Enter");
  await page.getByLabel("Name to watch").fill("TankPump_1.Delay.ET"); await session.getByRole("button", { name: "Watch", exact: true }).click();
  await expect(session.getByRole("table", { name: "Watch" }).getByRole("row").nth(2)).toContainText("TIME");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(where).toHaveText("Breakpoint before line 4 of AlarmHorn, in AlarmHorn_1, scan 0 at 0 ms");
  await page.getByRole("button", { name: "Breakpoint on line 4" }).click();
  // Into the first program of the next scan and into its function.
  await page.getByRole("button", { name: "Next scan" }).click(); await expect(where).toHaveText("Between two scans: 1 of 72 done, 100 ms");
  await page.getByRole("button", { name: "Step into" }).click(); await expect(where).toContainText("Paused before line 1 of TankPump, in TankPump_1, scan 1 at 100 ms");
  await page.getByRole("button", { name: "Step into" }).click(); await expect(where).toContainText("before line 1 of Scale");
  await expect(session.getByRole("table", { name: "Variables of TankPump_1.Scale" })).toContainText("10000");
  await shot(page, "7-step-into");
  // The marked text, the numbers and the text box lie on one another.
  const row = (await page.locator(".st .code-line").last().boundingBox())!, number = (await page.locator(".st .gutter button").last().boundingBox())!, box = (await page.getByLabel("Statements of Scale").boundingBox())!;
  expect(Math.abs(row.y - number.y)).toBeLessThan(1); expect(row.height).toBe(18); expect(row.y - box.y).toBe(6); expect(row.x - box.x).toBe(8);
  await page.getByRole("button", { name: "Step out" }).click(); await expect(where).toContainText("before line 4 of TankPump");
  await page.getByRole("button", { name: "Back" }).click(); await expect(where).toContainText("before line 1 of Scale");
  await page.getByRole("button", { name: "Step out" }).click(); await page.getByRole("button", { name: "Step out" }).click();
  await expect(where).toContainText("before line 2 of AlarmHorn"); await expect(horn).toBeVisible();
  // Hold an input: from the next scan the horn is acknowledged all the time.
  await expect(session.getByRole("button", { name: "Hold HornAck" })).toHaveCount(0); await page.getByRole("button", { name: "Allow overrides" }).click();
  await session.getByRole("button", { name: "Hold HornAck" }).click(); await session.getByLabel("Held value of HornAck").selectOption("true");
  const banner = page.getByRole("status", { name: "Overrides" }); await expect(banner).toContainText("HornAck = TRUE acts from the next scan");
  const tags = session.getByRole("table", { name: "Tags of the session" }), ack = tags.getByRole("row", { name: /HornAck/ });
  await page.getByRole("button", { name: "Next scan" }).click(); await expect(ack.getByRole("cell").nth(1)).toHaveText("FALSE");
  await page.getByRole("button", { name: "Next scan" }).click(); await expect(ack.getByRole("cell").nth(1)).toHaveText("TRUEheld at TRUE"); await expect(banner).toContainText("HornAck = TRUE acts.");
  // Released inside a scan it acts until the scan ends, and the banner says so.
  await page.getByRole("button", { name: "Step into" }).click(); await page.getByRole("button", { name: "Release all" }).click(); await expect(banner).toContainText("HornAck = TRUE is released but still acts until the next scan");
  await shot(page, "7-released"); await page.getByRole("button", { name: "Back" }).click(); await session.getByRole("button", { name: "Hold HornAck" }).click(); await expect(banner).toContainText("HornAck = TRUE acts.");
  await page.getByRole("button", { name: "Continue" }).click(); await expect(where).toHaveText("Finished: 72 of 72 scans, 7200 ms");
  await expect(page.getByRole("img", { name: "Watched values from 0 to 7200 ms" })).toBeVisible();
  await shot(page, "7-held");
  await page.getByRole("button", { name: "Release all" }).click();
  // Another text: the values on the screen belong to the old one, and the session says so.
  await units.getByRole("button", { name: /AlarmHorn/ }).click();
  await horn.fill(`${before}\n`);
  await expect(page.getByText("The program or the study changed after this session began.")).toBeVisible(); await expect(page.getByRole("button", { name: "Step into" })).toBeDisabled();
  await shot(page, "7-old");
  await page.getByRole("button", { name: "Start again" }).click(); await expect(where).toHaveText("Before the first scan. Nothing has run yet");
  await page.getByRole("button", { name: "End session" }).click(); await expect(session).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("four tasks share a CPU: read the schedule, make the slow task the most urgent, and see pulses go missing", async ({ page }) => {
  const seen = watch(page), copy = resolve(import.meta.dirname, "../../.e2e-projects/plc_tasks");
  rmSync(copy, { recursive: true, force: true }); cpSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_tasks"), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
  await open(page, "plc_tasks", "4 Studies and results");
  const run = page.getByRole("button", { name: "Run All tasks with assumed execution times" }), result = page.getByRole("region", { name: "Result of All tasks with assumed execution times" });
  await expect(page.getByRole("button", { name: "Debug All tasks with assumed execution times" })).toBeDisabled();
  await run.click();
  const tasks = result.getByRole("table", { name: "Tasks of the run" });
  await expect(tasks.getByRole("row", { name: /^Slow / })).toContainText("47.68 ms, released at 700 ms");
  await expect(result.getByText("54.5 %")).toBeVisible(); await expect(result.getByText(/PulseCount while task Slow was interrupted, in 7 of its runs/)).toBeVisible();
  await shot(page, "9-tasks");
  // The slow run of 700 ms was interrupted by the event task; its page names its times and its statements.
  await page.getByLabel("Run", { exact: true }).fill("90"); await page.getByLabel("Run", { exact: true }).press("Enter");
  await result.getByRole("button", { name: "Zoom in" }).click(); await result.getByRole("button", { name: "Zoom in" }).click(); await result.getByRole("button", { name: "Zoom in" }).click(); await shot(page, "9-tasks-zoom");
  await result.getByRole("button", { name: "Table of changes" }).click();
  const schedule = result.getByRole("table", { name: "Schedule" }), cord = schedule.getByRole("row").filter({ hasText: "Cord" });
  await expect(cord).toHaveCount(1); await expect(cord).toContainText("733 to 733.2");
  const slow = schedule.getByRole("row").filter({ hasText: "703 to 710, 711 to 720, 721 to 730, 731 to 733, 733.2 to 740, 741 to 747.68" });
  await expect(slow).toHaveCount(1);
  const number = (await slow.getByRole("cell").first().textContent())!;
  await page.getByLabel("Run", { exact: true }).fill(number); await page.getByLabel("Run", { exact: true }).press("Enter");
  await expect(page.getByRole("heading", { name: `Run ${number}: Slow, released at 700 ms, from 703 to 747.68 ms` })).toBeVisible();
  await expect(page.getByRole("region", { name: `MassFlow_1 in run ${number}` })).toContainText("Count15");
  const last = () => result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "PulseCount" }).last();
  await expect(last()).toHaveText("711PulseCountoutput16");
  // The slow task becomes the most urgent one.
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click();
  await page.getByRole("button", { name: "Edit Slow" }).click(); await page.getByLabel("Priority").fill("1"); await ok(page);
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await expect(result.getByText("Inputs changed since this run")).toBeVisible();
  await run.click();
  await expect(tasks.getByRole("row", { name: /^Fast / })).toContainText("41.68 ms"); await expect(result.getByText(/Task Fast still ran when it was released again, 40 times/)).toBeVisible();
  await result.getByRole("button", { name: "Table of changes" }).click(); await expect(last()).toHaveText("671PulseCountoutput9");
  await result.getByRole("button", { name: "Chart", exact: true }).click(); await shot(page, "9-tasks-slow-first");
  // Without its execution time the slow task disturbs nobody.
  await page.getByRole("button", { name: "Edit All tasks with assumed execution times" }).click();
  await expect(page.getByLabel("What runs")).toHaveValue("r|scale-cpu"); await shot(page, "9-tasks-study");
  await page.getByLabel("Microseconds of each run of Slow").fill("0"); await page.getByLabel("Nanoseconds of each statement of Slow").fill("0"); await ok(page);
  await run.click(); await expect(result.getByText("14.02 %")).toBeVisible();
  await result.getByRole("button", { name: "Table of changes" }).click(); await expect(last()).toHaveText("711PulseCountoutput16");
  await result.getByRole("button", { name: "Calculate again and compare" }).click(); await expect(result.getByText("every value is the same")).toBeVisible();
  expect(seen).toEqual([]);
});

test("a second task and an event task are made in the forms", async ({ page }) => {
  copyFileSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_basics/automation.json"), resolve(import.meta.dirname, "../../.e2e-projects/plc_edit/automation.json"));
  await open(page, "plc_edit", "1 Controllers and tags");
  const tank = page.getByRole("region", { name: "Tank PLC" });
  await tank.getByRole("button", { name: "New task" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Alarm"); await page.getByLabel("Runs", { exact: true }).selectOption("event"); await page.getByLabel("Tag", { exact: true }).selectOption({ label: "LevelLow" }); await page.getByLabel("Priority").fill("0"); await ok(page);
  await expect(tank.getByRole("table", { name: "Tasks of Tank PLC" })).toContainText("when LevelLow becomes true");
  await tank.getByRole("button", { name: "Edit AlarmHorn_1" }).click(); await page.getByLabel("Task", { exact: true }).selectOption({ label: "Alarm, on an event" }); await ok(page);
  await page.getByRole("tab", { name: "4 Studies and results" }).click();
  await page.getByRole("button", { name: "Edit Tank and horn together" }).click(); await page.getByLabel("What runs").selectOption({ label: "All tasks of Tank PLC, by their priority" }); await ok(page);
  await page.getByRole("button", { name: "Run Tank and horn together" }).click();
  const result = page.getByRole("region", { name: "Result of Tank and horn together" });
  // The tank program raises the alarm in its run of 2100 ms. The horn task starts at that moment.
  await expect(result.getByRole("table", { name: "Tasks of the run" }).getByRole("row", { name: /^Alarm / })).toContainText("when LevelLow becomes true");
  await result.getByRole("button", { name: "Table of changes" }).click();
  await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "HornOn" })).toHaveText(["2100HornOnoutputTRUE"]);
});

test("a queue keeps pieces, a watchdog stops the controller, and the limits say both", async ({ page }) => {
  const seen = watch(page), copy = resolve(import.meta.dirname, "../../.e2e-projects/plc_limits");
  rmSync(copy, { recursive: true, force: true }); cpSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_limits"), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
  await open(page, "plc_limits", "4 Studies and results");
  const result = page.getByRole("region", { name: /^Result of / }), limits = result.getByRole("table", { name: "Limits of the run" }), row = (name: string) => limits.getByRole("row", { name: new RegExp(`^${name} `) });
  const count = async (text: string) => { await result.getByRole("button", { name: "Table of changes" }).click(); await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "MetalCount" }).last()).toHaveText(text); };
  // Without a queue two of four pieces are lost.
  await page.getByRole("button", { name: "Run Four pieces, no queue" }).click();
  await expect(row("Metal")).toContainText("2, first at 218 ms"); await expect(result.getByRole("heading", { name: "Limits: violated" })).toBeVisible(); await expect(result.getByText("limits violated").first()).toBeVisible();
  await count("241MetalCountoutput2");
  // The form gives the event task a queue.
  await page.getByRole("button", { name: "Edit Four pieces, no queue" }).click();
  await expect(page.getByLabel("Watch the tasks")).toBeChecked(); await expect(page.getByRole("table", { name: "Limits", exact: true })).toContainText("its period, 50 ms");
  await page.getByLabel("Queue of Metal").fill("3"); await shot(page, "10-limits-study"); await ok(page);
  await page.getByRole("button", { name: "Run Four pieces, no queue" }).click();
  await expect(result.getByRole("heading", { name: "The run that stopped: task Main, at 260 ms" })).toBeVisible(); await expect(result.getByText(/Its watchdog stopped the controller at 260 ms/)).toBeVisible();
  await expect(row("Metal")).toContainText("15 ms320"); await shot(page, "10-limits-watchdog");
  await result.getByRole("button", { name: "Table of changes" }).click();
  await expect(result.getByRole("table", { name: "Schedule" }).getByRole("row").filter({ hasText: "Main" }).last()).toContainText("200200not ended200 to 210");
  // More time for the watchdog: every piece counts, and Main is late once.
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click(); await page.getByRole("button", { name: "Edit Main" }).click(); await page.getByLabel("Watchdog").fill("100"); await ok(page);
  await page.getByRole("tab", { name: "4 Studies and results" }).click(); await page.getByRole("button", { name: "Run Four pieces, no queue" }).click();
  await expect(row("Main")).toContainText("1, first at 250 ms"); await expect(row("Main")).toContainText("-30 ms"); await shot(page, "10-limits-late"); await count("270MetalCountoutput4");
  // Without the watch the same study says nothing about limits.
  await page.getByRole("button", { name: "Edit Four pieces, no queue" }).click(); await page.getByLabel("Watch the tasks").uncheck(); await ok(page);
  await page.getByRole("button", { name: "Run Four pieces, no queue" }).click(); await expect(result.getByRole("heading", { name: /^Limits/ })).toHaveCount(0);
  expect(seen).toEqual([]);
});

test("a warm and a cold restart, a motor that starts by itself, and a study that begins with kept values", async ({ page }) => {
  const seen = watch(page), copy = resolve(import.meta.dirname, "../../.e2e-projects/plc_restart");
  rmSync(copy, { recursive: true, force: true }); cpSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_restart"), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
  await open(page, "plc_restart", "4 Studies and results");
  const result = page.getByRole("region", { name: /^Result of / }), restarts = result.getByRole("table", { name: "Restarts of the run" }).getByRole("row").last(), kept = (name: string) => result.getByRole("table", { name: "Kept values" }).getByRole("row", { name: new RegExp(`^${name} `) });
  const run = async (name: string) => { await page.getByRole("button", { name: `Run ${name}` }).click(); await expect(page.getByRole("region", { name: `Result of ${name}` })).toBeVisible(); };
  await run("Power fails, warm restart");
  await expect(restarts).toHaveText("1050 ms1450 mswarmrunning04none"); await expect(kept("PumpStarts")).toContainText("2"); await expect(kept("PumpControl_1.Starts")).toContainText("2");
  await shot(page, "11-restart"); await result.getByRole("img", { name: /Tasks and signals/ }).scrollIntoViewIfNeeded(); await shot(page, "11-restart-chart");
  await run("Cold restart"); await expect(restarts).toHaveText("1050 ms1450 mscoldrunning00none"); await expect(kept("PumpStarts")).toContainText("1");
  // The output that holds the pump is marked as well: now the pump starts by itself.
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: "More about Run", exact: true }).click(); await page.getByLabel("Keeps its value").check(); await ok(page);
  await page.getByRole("tab", { name: "4 Studies and results" }).click(); await run("Power fails, warm restart");
  await expect(restarts).toHaveText("1050 ms1450 mswarmrunning05pump-motor"); await expect(result.getByText(/a machine that starts by itself can hurt people/)).toBeVisible();
  // Another study goes on with what this one kept.
  await result.getByRole("button", { name: "New study that begins with these values" }).click();
  await expect(page.getByRole("dialog")).toContainText("Begins like after a warm restart, with 5 kept values of Power fails, warm restart, until 3000 ms"); await page.getByRole("button", { name: "Add restart" }).click();
  await page.getByLabel("Kind of restart 1").selectOption("cold"); await page.getByLabel("Time of restart 1").fill("T#1s"); await shot(page, "11-restart-study"); await ok(page);
  await run("Power fails, warm restart, continued"); await expect(restarts).toHaveText("1000 ms1000 mscoldrunning00none"); await expect(kept("PumpStarts")).toContainText("0");
  await result.getByRole("button", { name: "Table of changes" }).click(); await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "PumpStarts" })).toHaveText(["100PumpStartsoutput3", "1000PumpStartsoutput0"]);
  expect(seen).toEqual([]);
});

test("a motor starter as rungs, drawn with the keyboard from an empty project, run, and its power seen step by step", async ({ page }) => {
  const seen = watch(page), keys = page.keyboard, element = (rung: number, n: number) => page.getByRole("group", { name: new RegExp(`^Rung ${rung}, element ${n}:`) });
  rmSync(resolve(import.meta.dirname, "../../.e2e-projects/plc_rungs"), { recursive: true, force: true }); await create(page, "plc_rungs");
  await page.getByRole("button", { name: "New controller" }).first().click(); await ok(page);
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: "New program" }).first().click();
  await cell(page, "Name", "Starter"); await page.getByLabel("Language").selectOption("ld"); await ok(page);
  for (const _ of "1234") await page.getByRole("button", { name: "Add input" }).click();
  for (const _ of "12") await page.getByRole("button", { name: "Add output" }).click();
  for (const [from, to] of [["In1", "Start"], ["In2", "Stop"], ["In3", "OverloadOk"], ["In4", "Feedback"], ["Out1", "Run"], ["Out2", "Fault"]] as const) await cell(page, `Name of ${from}`, to);
  await page.getByText(/^Variables \(6\)$/).click(); // closes the table, so that the rungs have room
  await expect(page.getByText(/The operand is not filled in yet/).first()).toBeVisible();
  // Rung 1: start, hold, stop and overload. Only keys from here on.
  await page.getByLabel("Rung 1, element 1, operand").focus();
  await keys.type("Start"); await keys.press("Alt+n"); await keys.type("Stop"); await keys.press("Alt+c"); await keys.type("OverloadOk"); await keys.press("Enter"); await keys.type("Run");
  await keys.press("Home"); await keys.press("ArrowLeft"); await keys.press("Home"); await keys.press("ArrowLeft"); await keys.press("Home"); await keys.press("ArrowLeft"); // back to Start
  await keys.press("Alt+b"); await keys.type("Run"); await keys.press("Tab");
  await expect(element(1, 2)).toHaveAccessibleName("Rung 1, element 2: open contact"); await expect(page.getByLabel("Rung 1, element 2, operand")).toHaveValue("Run");
  // Rung 2: the contactor has to answer in time.
  await keys.press("Alt+r"); await keys.type("Run"); await keys.press("Alt+n"); await keys.type("Feedback"); await keys.press("Tab");
  await page.getByLabel("Add a function block").selectOption({ label: "TON" });
  await expect(page.getByLabel("Rung 2, element 3, function block")).toHaveValue("TON1"); await page.getByLabel("Rung 2, element 3, input PT").fill("T#300ms"); await keys.press("Enter"); await keys.press("Enter"); await keys.type("Fault"); await keys.press("Tab");
  await page.getByRole("button", { name: "Rung 2, element 4, coil. Change to negated coil" }).click(); await page.getByRole("button", { name: "Rung 2, element 4, negated coil. Change to set coil" }).click();
  await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible(); await shot(page, "12-ladder");
  // A second coil with the same target is named, and its message leads to it.
  await keys.press("Alt+r"); await keys.type("Stop"); await keys.press("Enter"); await keys.type("Run"); await keys.press("Tab");
  await page.getByRole("button", { name: /Run is also written at rung 1 element 5/ }).click(); await expect(page.getByLabel("Rung 3, element 2, operand")).toBeFocused();
  await page.getByRole("button", { name: "Delete rung 3" }).click(); await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await keys.press("Control+z"); await expect(page.getByRole("region", { name: "Rung 3" })).toBeVisible(); await keys.press("Control+y"); await expect(page.getByRole("region", { name: "Rung 3" })).toHaveCount(0);

  await page.getByRole("button", { name: "Run it in a controller" }).click(); await ok(page); await page.getByRole("button", { name: "Make tags for Starter_1" }).click();
  await page.getByRole("tab", { name: "4 Studies and results" }).click(); await page.getByRole("button", { name: "New study" }).click(); await cell(page, "Simulated time", "T#1s");
  for (const _ of "123") await page.getByRole("button", { name: "Add event" }).click();
  for (const [k, time, tag, value] of [[1, "0", "OverloadOk", "TRUE"], [2, "150", "Start", "TRUE"], [3, "250", "Start", "FALSE"]] as const) { await page.getByLabel(`Time of event ${k}`).fill(time); await page.getByLabel(`Target of event ${k}`).selectOption({ label: tag }); await page.getByLabel(`Value of event ${k}`).selectOption({ label: value }); }
  await ok(page); await page.getByRole("button", { name: "Run Study 1" }).click();
  const result = page.getByRole("region", { name: "Result of Study 1" }); await expect(result.getByText("the whole time simulated").first()).toBeVisible(); await result.getByRole("button", { name: "Table of changes" }).click();
  // Start counts in the scan at 200 ms. The timer begins there and has run 300 ms in the scan at 500 ms, whose outputs count from 600 ms.
  await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: /Run|Fault/ })).toHaveText([/^300Run.*TRUE$/, /^600Fault.*TRUE$/]);

  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: "Start", exact: true }).click();
  await page.getByRole("button", { name: "Breakpoint on rung 2" }).click();
  const lit = page.locator(".ladder .symbol.lit"), where = page.getByRole("status", { name: "Position" });
  await expect(where).toContainText("Before the first scan"); await expect(lit).toHaveCount(0);
  await page.getByRole("button", { name: "Continue" }).click(); await expect(where).toHaveText("Breakpoint before rung 2, element 1 of Starter, in Starter_1, scan 0 at 0 ms"); await expect(lit).toHaveCount(0);
  await page.getByRole("button", { name: "Continue" }).click(); await page.getByRole("button", { name: "Continue" }).click();
  await expect(where).toHaveText("Breakpoint before rung 2, element 1 of Starter, in Starter_1, scan 2 at 200 ms"); await expect(lit).toHaveCount(4); // Start, Stop, OverloadOk and the coil
  await keys.press("Escape"); await page.getByRole("button", { name: "Step into" }).click(); await expect(where).toContainText("before rung 2, element 2"); await expect(lit).toHaveCount(5); await expect(element(2, 2)).toHaveClass(/next/); await expect(element(1, 2)).toContainText("TRUE"); await shot(page, "12-ladder-power");
  expect(seen).toEqual([]);
});

test("the example with one program in two languages: equal signals, a block drawn in ladder, and its own power inside", async ({ page }) => {
  const seen = watch(page), copy = resolve(import.meta.dirname, "../../.e2e-projects/plc_ladder");
  rmSync(copy, { recursive: true, force: true }); cpSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_ladder"), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
  await open(page, "plc_ladder", "4 Studies and results");
  await page.getByRole("button", { name: "Run One starter in two languages" }).click();
  const result = page.getByRole("region", { name: "Result of One starter in two languages" }); await expect(result.getByText("the whole time simulated").first()).toBeVisible(); await result.getByRole("button", { name: "Table of changes" }).click();
  const times = async (name: string) => (await result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: name }).allInnerTexts()).map((t) => t.replace(name, ""));
  expect(await times("Coil_Ladder")).toEqual(await times("Coil_Text")); expect((await times("Coil_Ladder")).length).toBe(4); expect(await times("Fault_Ladder")).toEqual(await times("Fault_Text"));
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: /^Sump program/ }).click(); await shot(page, "13-ladder-sump");
  await page.getByLabel("Study to walk through").selectOption({ label: "The sump fills and empties" }); await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("status", { name: "Position" })).toContainText("Before the first scan"); // the session shows its first program when it begins
  await page.getByRole("button", { name: /^Flasher function/ }).click(); await page.getByRole("button", { name: "Breakpoint on rung 2" }).click(); await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("status", { name: "Position" })).toContainText("before rung 2, element 1 of Flasher, in Sump_1, scan 0"); await shot(page, "13-ladder-inside");
  await page.getByRole("button", { name: "Step out" }).click(); await expect(page.getByRole("status", { name: "Position" })).toContainText("before rung 4, element 4 of Sump"); await expect(page.getByRole("region", { name: "Rungs of Sump" })).toBeVisible();
  expect(seen).toEqual([]);
});

test("M5.1: one motor starter in two languages from an empty project, proven against a sequence written first, exported, saved and opened again", async ({ page }) => {
  const seen = watch(page), keys = page.keyboard, tab = (name: string) => page.getByRole("tab", { name }).click(), pick = async (label: string, option: string) => page.getByLabel(label, { exact: true }).selectOption({ label: option });
  rmSync(resolve(import.meta.dirname, "../../.e2e-projects/plc_m51"), { recursive: true, force: true }); await create(page, "plc_m51");
  await page.getByRole("button", { name: "New controller" }).first().click(); await ok(page);
  const ports = async () => {
    for (const _ of "1234") await page.getByRole("button", { name: "Add input" }).click();
    for (const _ of "12") await page.getByRole("button", { name: "Add output" }).click();
    for (const [from, to] of [["In1", "Start"], ["In2", "StopOk"], ["In3", "OverloadOk"], ["In4", "Feedback"], ["Out1", "Coil"], ["Out2", "Running"]] as const) await cell(page, `Name of ${from}`, to);
    for (const name of ["StopOk", "OverloadOk"]) await cell(page, `Start value of ${name}`, "TRUE");
  };
  // Ladder.
  await tab("2 Programs"); await page.getByRole("button", { name: "New program" }).first().click(); await cell(page, "Name", "Rungs"); await page.getByLabel("Language").selectOption("ld"); await ok(page); await ports();
  await page.getByLabel("Rung 1, element 1, operand").fill("Start"); await keys.press("Alt+b"); await keys.type("Coil"); await page.getByLabel("Rung 1, element 3, operand").fill("Coil"); await keys.press("Enter");
  // Behind the branch: the last place of the condition is in front of the coil.
  await page.getByLabel("Rung 1, element 3, operand").focus(); await keys.press("Alt+c"); await keys.type("StopOk"); await keys.press("Alt+c"); await keys.type("OverloadOk"); await keys.press("Alt+r"); await keys.type("Feedback"); await keys.press("Enter"); await keys.type("Running"); await keys.press("Tab");
  await expect(page.getByLabel("Rung 1, element 4, operand")).toHaveValue("OverloadOk"); await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await page.getByRole("button", { name: "Run it in a controller" }).click(); await ok(page); await page.getByRole("button", { name: "Make tags for Rungs_1" }).click();
  // Structured Text, with the same buttons.
  await tab("2 Programs"); await page.getByRole("button", { name: "New program" }).first().click(); await cell(page, "Name", "Words"); await ok(page); await ports();
  await page.getByLabel("Statements of Words").fill("Coil := (Start OR Coil) AND StopOk AND OverloadOk;\nRunning := Feedback;"); await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await page.getByRole("button", { name: "Run it in a controller" }).click(); await pick("Tag of Start", "Start"); await pick("Tag of StopOk", "StopOk"); await ok(page); await page.getByRole("button", { name: "Make tags for Words_1" }).click();
  for (const more of ["", "_1"]) { await page.getByRole("button", { name: "New motor starter" }).click(); await pick("Coil", `Coil${more} (PLC 1)`); await pick("Contactor feedback", `Feedback${more} (PLC 1)`); await pick("Overload healthy", `OverloadOk${more} (PLC 1)`); await ok(page); }
  // The sequence: start, trip, relay reset, start, stop.
  await tab("4 Studies and results"); await page.getByRole("button", { name: "New study" }).click(); await cell(page, "Name", "Sequence"); await pick("What runs", "Task Main: its 2 programs together (PLC 1)"); await cell(page, "Simulated time", "T#2s");
  const both = (time: number, port: string, value: string) => ["motor-1", "motor-2"].map((m) => [time, `${m}: ${port}`, value] as const);
  const events = [[150, "Start", "TRUE"], [250, "Start", "FALSE"], ...both(450, "overload trips", "TRUE"), ...both(550, "overload trips", "FALSE"), ...both(750, "overload reset pressed", "TRUE"), ...both(850, "overload reset pressed", "FALSE"), [950, "Start", "TRUE"], [1050, "Start", "FALSE"], [1250, "StopOk", "FALSE"]] as const;
  for (const [k, [time, target, value]] of events.entries()) { await page.getByRole("button", { name: "Add event" }).click(); await page.getByLabel(`Time of event ${k + 1}`, { exact: true }).fill(String(time)); await pick(`Target of event ${k + 1}`, target); await pick(`Value of event ${k + 1}`, value); }
  await ok(page); await page.getByRole("button", { name: "Run Sequence" }).click();
  const result = page.getByRole("region", { name: "Result of Sequence" }); await expect(result.getByText("the whole time simulated").first()).toBeVisible();
  const trace = async () => { const download = page.waitForEvent("download"); await result.getByRole("button", { name: "Commissioning trace (CSV)" }).click(); return readFileSync(await (await download).path(), "utf8"); }, first = await trace();
  // By hand, scans of 100 ms: an input counts in the next scan, an output from its end. The contactor moves with the output, the lamp one scan later.
  const expected = [[0, "FALSE", "FALSE"], [300, "TRUE", "FALSE"], [400, "TRUE", "TRUE"], [700, "FALSE", "FALSE"], [1100, "TRUE", "FALSE"], [1200, "TRUE", "TRUE"], [1400, "FALSE", "TRUE"], [1500, "FALSE", "FALSE"]];
  const [head, ...rows] = first.trim().split("\n").map((l) => l.split(",")), column = (name: string) => rows.map((r) => r[head!.indexOf(name)]), changes = (names: string[]) => rows.map((r, k) => [Number(r[0]), ...names.map((n) => column(n)[k])]).filter((r, k, all) => k === 0 || r.slice(1).join() !== all[k - 1]!.slice(1).join());
  expect(changes(["Coil", "Running"])).toEqual(expected); expect(changes(["Coil_1", "Running_1"])).toEqual(expected);
  await shot(page, "14-motor-starter");
  // Saved, closed and opened again: program, study, result and trace are as they were.
  await page.goto("/?project=plc_basics"); await open(page, "plc_m51", "2 Programs"); await page.getByRole("button", { name: /^Rungs program/ }).click();
  await expect(page.getByLabel("Rung 1, element 2, operand")).toHaveValue("Coil"); await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await tab("4 Studies and results"); await expect(page.getByText("inputs changed")).toHaveCount(0); await page.getByRole("button", { name: "Result of Sequence" }).click(); expect(await trace()).toBe(first);
  await result.getByRole("button", { name: "Calculate again and compare" }).click(); await expect(result.getByText("Calculated again: every value is the same.")).toBeVisible();
  expect(seen).toEqual([]);
});

test("a project of the first workspace says where its PLC program goes", async ({ page }) => {
  await page.goto("/classic.html"); await page.getByLabel("Project", { exact: true }).selectOption("phase2_plc");
  await expect(page.getByText(/PLC programs are edited and run in the power workbench now/)).toContainText("starter.json");
  await page.getByRole("link", { name: "power workbench", exact: true }).click(); await page.getByRole("menuitem", { name: "PLC" }).click(); await expect(page.getByRole("menuitem", { name: "Import a PLC model" })).toBeVisible();
});

test("analog channels: a card with a scaled level, a wire that breaks, and a quality tag that stops the pump", async ({ page }) => {
  const seen = watch(page); rmSync(resolve(import.meta.dirname, "../../.e2e-projects/plc_analog"), { recursive: true, force: true });
  await create(page, "plc_analog"); await page.getByRole("button", { name: "New controller" }).first().click(); await ok(page);
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: "New program" }).first().click(); await cell(page, "Name", "Sump"); await ok(page);
  await page.getByRole("button", { name: "Add input" }).click(); await page.getByRole("button", { name: "Add input" }).click(); await page.getByRole("button", { name: "Add output" }).click();
  await cell(page, "Name of In1", "Level"); await cell(page, "Type of Level", "REAL"); await cell(page, "Name of In2", "LevelOk"); await cell(page, "Name of Out1", "Run");
  await page.getByLabel("Statements of Sump").fill("Run := LevelOk AND Level > 2.0;");
  await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await page.getByRole("button", { name: "Run it in a controller" }).click(); await ok(page); await page.getByRole("button", { name: "Make tags for Sump_1" }).click();

  await page.getByRole("button", { name: "New card" }).click(); await ok(page);
  await page.getByRole("button", { name: "New channel in Card 1" }).click(); await cell(page, "Name", "LT101"); await page.getByLabel("Tag", { exact: true }).selectOption({ label: "Level" });
  await page.getByLabel("Turn the raw number into engineering units").check();
  await cell(page, "Raw value 1", "4000"); await cell(page, "Raw value 2", "20000"); await cell(page, "Value 1", "0"); await cell(page, "Value 2", "4");
  await cell(page, "Bad below", "3000"); await page.getByLabel("Good value in").selectOption({ label: "LevelOk" }); await shot(page, "14-channel-dialog"); await ok(page);
  await expect(page.getByRole("table", { name: "Channels of Card 1" })).toContainText("4000 to 20000 is 0 to 4; bad below 3000, then the last good value"); await shot(page, "14-cards");

  await page.getByRole("tab", { name: "4 Studies and results" }).click(); await page.getByRole("button", { name: "New study" }).click(); await cell(page, "Simulated time", "T#1s");
  await page.getByLabel("What runs").selectOption({ label: "Task Main: its program (PLC 1)" });
  for (const _ of "12") await page.getByRole("button", { name: "Add event" }).click();
  await page.getByLabel("Time of event 1").fill("150"); await page.getByLabel("Target of event 1").selectOption({ label: "LT101: value" }); await page.getByLabel("Value of event 1").fill("3");
  await page.getByLabel("Time of event 2").fill("550"); await page.getByLabel("Target of event 2").selectOption({ label: "LT101: raw value" }); await page.getByLabel("Value of event 2").fill("0");
  await ok(page); await page.getByRole("button", { name: "Run Study 1" }).click();
  const result = page.getByRole("region", { name: "Result of Study 1" }); await expect(result.getByText("the whole time simulated").first()).toBeVisible(); await shot(page, "14-result");
  // 3 m is the raw value 4000 + 16000 * 3 / 4. The scan at 200 ms reads it and the one at 600 ms sees the broken wire; outputs count 100 ms later.
  const row = result.getByRole("table", { name: "Channels of the run" }).getByRole("row").nth(1); await expect(row).toContainText("below the lower limit"); await expect(row).toContainText("600 ms");
  await result.getByRole("button", { name: "Table of changes" }).click();
  const rows = result.getByRole("table", { name: "Changes" }).getByRole("row");
  await expect(rows.filter({ hasText: /^\d+Run/ })).toHaveText([/^300Run.*TRUE$/, /^700Run.*FALSE$/]); await expect(rows.filter({ hasText: "LT101 raw" })).toHaveText([/^150.*16000$/, /^550.*0$/]);
  await expect(rows.filter({ hasText: "LT101 quality" })).toHaveText([/^200.*GOOD$/, /^600.*UNDER$/]);
  // A deleted channel takes its events along.
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click(); await page.getByRole("button", { name: "Delete channel LT101" }).click(); await expect(page.getByRole("table", { name: "Channels of Card 1" })).toHaveCount(0);
  expect(seen).toEqual([]);
});

test("the control library: a PID added to a project, and the level example run and walked through into the block", async ({ page }) => {
  const seen = watch(page); for (const name of ["plc_library", "plc_control"]) rmSync(resolve(import.meta.dirname, `../../.e2e-projects/${name}`), { recursive: true, force: true });
  await create(page, "plc_library"); await page.getByRole("button", { name: "New controller" }).first().click(); await ok(page);
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: "Add from the library" }).first().click(); await shot(page, "15-library"); await page.getByRole("button", { name: "Add PID" }).click();
  await expect(page.getByRole("heading", { name: "PID", exact: true })).toBeVisible(); await expect(page.getByLabel("Statements of PID")).toHaveValue(/^\/\/ PID controller/);
  await page.getByRole("button", { name: "New program" }).first().click(); await cell(page, "Name", "Loop"); await ok(page);
  for (const text of ["Add input", "Add output", "Add internal"]) await page.getByRole("button", { name: text }).click();
  await cell(page, "Name of In1", "Level"); await cell(page, "Type of Level", "REAL"); await cell(page, "Name of Out1", "Valve"); await cell(page, "Type of Valve", "REAL"); await cell(page, "Name of Var1", "Control"); await cell(page, "Type of Control", "PID");
  await page.getByLabel("Statements of Loop").fill("Control(SP := 2.0, PV := Level, K := 10.0, Low := 0.0, High := 100.0);\nValve := Control.Out;");
  await expect(page.getByRole("heading", { name: "No problems" })).toBeVisible();
  await page.getByRole("button", { name: "Run it in a controller" }).click(); await ok(page); await page.getByRole("button", { name: "Make tags for Loop_1" }).click();
  await page.getByRole("tab", { name: "4 Studies and results" }).click(); await page.getByRole("button", { name: "New study" }).click(); await cell(page, "Simulated time", "T#1s"); await ok(page); await page.getByRole("button", { name: "Run Study 1" }).click();
  const first = page.getByRole("region", { name: "Result of Study 1" }); await expect(first.getByText("the whole time simulated").first()).toBeVisible(); await first.getByRole("button", { name: "Table of changes" }).click();
  await expect(first.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: /^\d+Valve/ })).toHaveText([/20$/]); // 10 times the error of 2

  const copy = resolve(import.meta.dirname, "../../.e2e-projects/plc_control");
  cpSync(resolve(import.meta.dirname, "../../../../examples/automation/plc_control"), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) });
  await open(page, "plc_control", "4 Studies and results"); await page.getByRole("button", { name: "Run The supply pressure drops" }).click();
  await expect(page.getByRole("region", { name: "Result of The supply pressure drops" }).getByText("the whole time simulated").first()).toBeVisible(); await shot(page, "15-control");
  await page.getByRole("tab", { name: "2 Programs" }).click(); await page.getByRole("button", { name: /^OneLoop program/ }).click();
  await page.getByLabel("Study to walk through").selectOption({ label: "The supply pressure drops" }); await page.getByRole("button", { name: "Start", exact: true }).click();
  const where = page.getByRole("status", { name: "Position" }); await expect(where).toContainText("Before the first scan");
  await page.getByRole("button", { name: "Step into" }).click(); await page.getByRole("button", { name: "Step over" }).click(); await page.getByRole("button", { name: "Step over" }).click(); await expect(where).toContainText("of OneLoop");
  await page.getByRole("button", { name: "Step into" }).click(); await expect(where).toContainText("of PID, in OneLoop_1"); await shot(page, "15-inside");
  expect(seen).toEqual([]);
});

test("an override is allowed first, held in a session, kept as a study, and named in chart, table and report", async ({ page }) => {
  const seen = watch(page); const fetched = (name: string) => { const copy = resolve(import.meta.dirname, `../../.e2e-projects/${name}`); rmSync(copy, { recursive: true, force: true }); cpSync(resolve(import.meta.dirname, `../../../../examples/automation/${name}`), copy, { recursive: true, filter: (path) => !/[\\/]results$/.test(path) }); };
  fetched("plc_ladder"); fetched("plc_restart"); await open(page, "plc_ladder", "2 Programs"); await page.getByRole("button", { name: /^StarterLadder program/ }).click();
  await page.getByLabel("Study to walk through").selectOption({ label: "One starter in two languages" }); await page.getByRole("button", { name: "Start", exact: true }).click(); await expect(page.getByRole("status", { name: "Position" })).toContainText("Before the first scan");
  const session = page.getByRole("complementary", { name: "Debug session" }); await expect(session.getByRole("button", { name: "Hold Contactor" })).toHaveCount(0);
  // The contactor of the second start does not answer, so both programs raise a fault at 2250 ms. Somebody holds the feedback at TRUE.
  await page.getByRole("button", { name: "Allow overrides" }).click(); await session.getByRole("button", { name: "Hold Contactor" }).click(); await session.getByLabel("Held value of Contactor").selectOption("true");
  await page.getByRole("button", { name: "Next scan" }).click(); await expect(session.getByRole("table", { name: "Overrides so far" })).toContainText("Contactor"); await page.getByRole("button", { name: "Continue" }).click(); await expect(page.getByRole("status", { name: "Position" })).toContainText("Finished"); await shot(page, "16-session");
  await session.getByRole("button", { name: "Keep as a study" }).click(); await expect(page.getByLabel("Target of override 1")).toBeVisible(); await expect(page.getByLabel("Start of override 1")).toHaveValue("0"); await shot(page, "16-study"); await ok(page);
  await page.getByRole("button", { name: "Run One starter in two languages, with overrides" }).click();
  const result = page.getByRole("region", { name: "Result of One starter in two languages, with overrides" }); await expect(result.getByText("the whole time simulated").first()).toBeVisible();
  await expect(result.getByRole("table", { name: "What was held" }).getByRole("row").nth(1)).toContainText("ContactorTRUE0 msthe end"); await expect(result.locator("svg .held")).toHaveCount(1); await shot(page, "16-result");
  await result.getByRole("button", { name: "Table of changes" }).click(); await expect(result.getByRole("table", { name: "Changes" }).getByRole("row").filter({ hasText: "Fault_" })).toHaveCount(0);
  const at = "/api/v1/projects/plc_ladder/automation/studies", studies = (await (await page.request.get("/api/v1/projects/plc_ladder")).json()).documents.automation.data.studies as { id: string; overrides?: unknown[] }[], id = studies.find((s) => s.overrides)!.id, runs = (await (await page.request.get(`${at}/${id}/runs`)).json()).runs as { envelope: { run_id: string } }[];
  const report = await (await page.request.get(`${at}/${id}/runs/${runs[0]!.envelope.run_id}/export?format=markdown`)).text(); expect(report).toContain("## Overrides"); expect(report).toContain("This study holds 1 signal by hand");

  // The task monitor of a whole CPU, and a restart that is added at the chosen moment.
  await open(page, "plc_restart", "4 Studies and results"); await page.getByRole("button", { name: "Run Power fails, warm restart" }).click();
  const cpu = page.getByRole("region", { name: "Result of Power fails, warm restart" }); await expect(cpu.getByText("the whole time simulated").first()).toBeVisible(); const off = Number((await cpu.getByRole("table", { name: "Restarts of the run" }).getByRole("row").nth(1).getByRole("cell").first().innerText()).replace(" ms", ""));
  await cell(page, "Moment", String(off)); await expect(cpu.getByRole("table", { name: "Tasks at the moment" }).getByRole("row").nth(1)).toContainText("controller off"); await cell(page, "Moment", String(off - 1)); await expect(cpu.getByRole("table", { name: "Tasks at the moment" }).getByRole("row").nth(1)).not.toContainText("controller off"); await shot(page, "16-monitor");
  await cpu.getByRole("button", { name: "Hold a signal from here, in a new study" }).click(); await expect(page.getByLabel("Start of override 1")).toHaveValue(String(off - 1)); await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("tab", { name: "1 Controllers and tags" }).click(); await page.getByText(/^Where each signal comes from and goes to/).first().click(); await expect(page.getByRole("table", { name: /^Signal list of/ })).toContainText("pump-motor: coil"); await shot(page, "16-signals");
  expect(seen).toEqual([]);
});
