import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const open = async (page: Page, project: string, tab: string) => {
  await page.goto(`/?project=${project}`);
  await page.getByRole("tab", { name: "Solar", exact: true }).click();
  await page.getByRole("tab", { name: tab }).click();
};
const fill = async (page: Page, label: string, value: string) => { const box = page.getByLabel(label, { exact: true }); await box.fill(value); await box.press("Enter"); };
const errors = (page: Page) => { const seen: string[] = []; page.on("pageerror", (e) => seen.push(e.message)); return seen; };

test("a new plant from an empty project to a result", async ({ page }) => {
  const seen = errors(page);
  await page.goto("/?project=solar_mine");
  await page.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "New project" }).click();
  await page.getByLabel("Name", { exact: true }).fill("solar_new");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByLabel("Project", { exact: true })).toHaveValue("solar_new");
  await page.getByRole("tab", { name: "Solar", exact: true }).click();
  await expect(page.getByText("Enter the place first")).toBeVisible();
  await fill(page, "Latitude", "-12.8"); await fill(page, "Longitude", "28.2"); await fill(page, "Height above the sea", "1200");
  await page.getByLabel("Time zone").fill("Africa/Lusaka"); await page.getByLabel("Time zone").blur();
  await expect(page.getByText("Enter the place first")).toHaveCount(0);
  await page.getByText("Enter the months").click();
  const months = page.getByRole("group", { name: /Light on level ground/ });
  await months.getByLabel("Jan").fill("175"); await months.getByLabel("Jan").press("Enter");
  await months.getByRole("button", { name: "Use the first for all" }).click();
  await page.getByRole("button", { name: "Make the weather" }).click();
  await expect(page.getByRole("cell", { name: "2,100 kWh/m2" })).toBeVisible();
  await page.getByRole("button", { name: "Check against the sun" }).click();
  await expect(page.getByText(/twelve average days\. Clipping/)).toBeVisible();

  await page.getByRole("tab", { name: "2 Equipment" }).click();
  await page.getByLabel("Search modules").fill("canadian 320"); await page.getByLabel("Search modules").press("Enter");
  await page.getByRole("button", { name: "Add", exact: true }).first().click();
  await expect(page.getByText("Six cells across and three diodes are assumed")).toBeVisible();
  await page.getByLabel("Search inverters").fill("fronius symo 24"); await page.getByLabel("Search inverters").press("Enter");
  await page.locator("section").filter({ has: page.getByLabel("Search inverters") }).last().getByRole("button", { name: "Add", exact: true }).first().click();

  await page.getByRole("tab", { name: "3 Plan" }).click();
  await page.getByRole("button", { name: "New design" }).click();
  await page.getByRole("button", { name: "Draw area" }).click();
  const plan = page.getByRole("application", { name: /Site plan/ }), box = (await plan.boundingBox())!;
  const at = (x: number, y: number) => [box.x + box.width * x, box.y + box.height * y] as const;
  for (const [x, y] of [[0.2, 0.8], [0.8, 0.8], [0.8, 0.3], [0.2, 0.3]] as const) await page.mouse.click(...at(x, y));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Area area-1" })).toBeVisible();
  await expect(page.locator(".facts").first()).toContainText(/Strings\s*\d+ on \d+ inverter/);

  await page.getByRole("tab", { name: "4 Conditions" }).click();
  await expect(page.getByLabel("Model of the sky")).toHaveValue("perez");
  await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await page.getByRole("button", { name: "New study" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByText("energy in a year")).toBeVisible();
  await expect(page.getByRole("cell", { name: "current", exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("tab", { name: "Solar", exact: true }).click(); await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await expect(page.getByRole("cell", { name: "current", exact: true })).toBeVisible();
  expect(seen).toEqual([]);
});

test("compare two designs, export them and send the sun into the load flow", async ({ page }) => {
  const seen = errors(page);
  await open(page, "solar_mine", "6 Studies and results");
  const row = (name: string) => page.getByRole("row").filter({ has: page.getByLabel(`Name of ${name}`) });
  for (const name of ["Rows on the ground", "Trackers"]) {
    await row(name).getByRole("button", { name: "Run", exact: true }).click();
    await expect(row(name).getByRole("cell", { name: "current", exact: true })).toBeVisible();
  }
  const text = async (name: string) => Number((await row(name).getByRole("cell", { name: /kWh\/kWp/ }).innerText()).replace(/[^0-9]/g, ""));
  expect(await text("Trackers")).toBeGreaterThan(1.05 * (await text("Rows on the ground")));
  await row("Rows on the ground").getByRole("button", { name: "Result" }).click();
  const result = page.getByRole("region", { name: "Result of Rows on the ground" });
  await expect(result.getByText("saved on the bill")).toBeVisible();
  for (const [button, start] of [["Report (PDF)", "%PDF"], ["Hours (CSV)", "start_utc,"], ["Layout (DXF)", "0\nSECTION"], ["Single-line diagram (SVG)", "<svg"]] as const) {
    const [file] = await Promise.all([page.waitForEvent("download"), result.getByRole("button", { name: button }).click()]);
    expect(readFileSync((await file.path())!).subarray(0, start.length).toString()).toBe(start);
  }
  await result.getByRole("button", { name: "Use in the load flow" }).click();
  const dialog = page.getByRole("dialog", { name: "Use in the load flow" });
  await expect(dialog.getByLabel("Terminal")).toHaveValue("lv");
  await expect(dialog.getByText(/kW from the plant .sun/)).toBeVisible();
  // While a new preview is on its way the last one cannot be used.
  const use = dialog.getByRole("button", { name: "Put into the network" });
  await page.route("**/solar/to-network", async (route) => { await new Promise((r) => setTimeout(r, 1500)); await route.continue(); });
  await dialog.getByLabel("Moment").selectOption("highest_import");
  await expect(use).toBeDisabled(); await expect(use).toBeEnabled();
  await dialog.getByLabel("Moment").selectOption("highest_sun");
  await expect(use).toBeDisabled(); await expect(use).toBeEnabled();
  await page.unroute("**/solar/to-network");
  await use.click();
  await page.getByRole("button", { name: "Load flow", exact: true }).click();
  await expect(page.getByLabel("Status bar")).toContainText("limits");
  await page.getByRole("tab", { name: "Data Manager" }).click();
  await page.getByRole("button", { name: /^Static generators/ }).click();
  await expect(page.getByRole("gridcell", { name: "solar-ground" }).first()).toBeVisible();
  // The network changed, not the solar plant: its result is still current after saving.
  await page.getByRole("tab", { name: "Solar", exact: true }).click(); await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await expect(row("Rows on the ground").getByRole("cell", { name: "current", exact: true })).toBeVisible();
  // A change of the inputs shows on the result at once, still after saving, and goes away when it is undone.
  await row("Rows on the ground").getByRole("button", { name: "Result" }).click();
  await expect(result.getByText("Inputs changed since this run")).toHaveCount(0);
  // The transfer reads the stored network. So it waits as long as the network on screen is another one, here after an undo of the generator.
  const transfer = result.getByRole("button", { name: "Use in the load flow" });
  await expect(transfer).toBeEnabled();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(result.getByText("Inputs changed since this run")).toHaveCount(0);
  await expect(transfer).toBeDisabled();
  await page.getByRole("button", { name: "Redo" }).click();
  await expect(transfer).toBeEnabled();
  await page.getByRole("tab", { name: "4 Conditions" }).click();
  await fill(page, "Loss each year", "0.7");
  await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await expect(result.getByText("Inputs changed since this run")).toBeVisible();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
  await expect(result.getByText("Inputs changed since this run")).toBeVisible();
  await expect(row("Rows on the ground").getByRole("cell", { name: "inputs changed" })).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(result.getByText("Inputs changed since this run")).toHaveCount(0);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await result.getByText(/How it was calculated/).click();
  await expect(result.getByText("DNI = (GHI - DHI) / sin(h)")).toBeVisible();
  // The plan shows where the shadows fall.
  await page.getByRole("tab", { name: "3 Plan" }).click();
  await page.getByLabel("Colour by").selectOption("light");
  await expect(page.getByText("over 10 %")).toBeVisible();
  expect(seen).toEqual([]);
});

test("edit the plan with the mouse and by numbers, and undo it", async ({ page }) => {
  const seen = errors(page);
  await open(page, "solar_edit", "3 Plan");
  const modules = page.locator(".facts dd").first();
  await expect(modules).toContainText("870");
  await page.getByRole("button", { name: /^Field/ }).click();
  await fill(page, "Tilt", "30");
  await expect(modules).not.toContainText("870");
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(modules).toContainText("870");
  await page.getByLabel("Racking").selectOption("east_west");
  await expect(modules).not.toContainText("870");
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(modules).toContainText("870");
  // A value that cannot be built is refused by name, and the plan says so.
  await page.getByLabel("Row distance by").selectOption("pitch");
  await fill(page, "Row to row", "2");
  await expect(page.locator(".notices .error")).toContainText("field: Rows 4.42 m deep do not fit into a pitch of 2.00 m");
  await page.getByRole("button", { name: "Undo" }).click(); await page.getByRole("button", { name: "Undo" }).click();
  await expect(modules).toContainText("870");
  // Take one module out with the mouse, bring it back by clicking the gap.
  const plan = page.getByRole("application", { name: /Site plan/ }), box = (await plan.boundingBox())!;
  await page.getByRole("button", { name: "Remove modules" }).click();
  const path = await page.locator(".site .modules path").first().boundingBox();
  await page.mouse.click(path!.x + path!.width / 2, path!.y + 8);
  await expect(modules).toContainText("869");
  await page.mouse.click(path!.x + path!.width / 2, path!.y + 8);
  await expect(modules).toContainText("870");
  await page.getByRole("button", { name: "Select", exact: true }).click();
  // An obstacle by numbers, then by keyboard away again.
  await page.getByText("Add a rectangle by numbers").click();
  await fill(page, "From west", "10"); await fill(page, "From south", "8"); await fill(page, "Width, east", "6"); await fill(page, "Depth, north", "6");
  await page.getByRole("button", { name: "Add as obstacle" }).click();
  await expect(modules).not.toContainText("870");
  await fill(page, "Height", "5");
  await expect(page.locator(".shape-name").filter({ hasText: "5 m high" })).toHaveCount(1);
  await plan.focus(); await page.keyboard.press("Delete");
  await expect(modules).toContainText("870");
  expect(box.width).toBeGreaterThan(300);
  // A drag of the whole area moves it; the modules follow.
  await page.getByRole("button", { name: /^Field/ }).click();
  await page.getByText("Corners", { exact: true }).click();
  const corner = page.getByLabel("Corner 1, east"), before = Number(await corner.inputValue());
  const area = (await page.locator("polygon.area").boundingBox())!;
  await page.mouse.move(area.x + area.width * 0.6, area.y + area.height - 6); await page.mouse.down(); await page.mouse.move(area.x + area.width * 0.6 + 60, area.y + area.height - 6, { steps: 5 }); await page.mouse.up();
  await expect.poll(async () => Number(await corner.inputValue())).toBeGreaterThan(before + 1);
  expect(seen).toEqual([]);
});

test("equipment files and demand", async ({ page }) => {
  await open(page, "solar_edit", "2 Equipment");
  const pan = ["PVObject_=pvModule", "  PVObject_Commercial=pvCommercial", "    Manufacturer=Nobody", "    Model=Paper 500", "    Width=1.134", "    Height=2.094", "  End of PVObject pvCommercial", "  Technol=mtSiMono", "  NCelS=66", "  NCelP=2", "  SubModuleLayout=slTwinHalfCells", "  Isc=13.90", "  Voc=45.6", "  Imp=13.09", "  Vmp=38.2", "  muISC=6.0", "  muVocSpec=-120", "  muPmpReq=-0.34", "End of PVObject pvModule", ""].join("\n");
  await page.getByLabel("PAN file").setInputFiles({ name: "paper.PAN", mimeType: "text/plain", buffer: Buffer.from(pan) });
  await expect(page.getByRole("cell", { name: "Nobody Paper 500" })).toBeVisible();
  await expect(page.getByText("no largest system voltage")).toBeVisible();
  await fill(page, "Power with temperature", "-0.3");
  // Two searches: the answer to the first comes last, and must not take the place of the second.
  let first = true;
  await page.route("**/solar/equipment/modules?**", async (route) => { const slow = first; first = false; if (slow) await new Promise((r) => setTimeout(r, 1500)); await route.continue(); });
  const words = page.getByLabel("Search modules"), shelf = page.locator(".way", { has: words });
  await words.fill("Canadian Solar"); await words.press("Enter");
  await words.fill("SunPower"); await words.press("Enter");
  await expect(shelf.locator("tbody tr").first()).toContainText(/sunpower/i);
  await page.waitForTimeout(2000);
  await expect(shelf.locator("tbody tr").first()).toContainText(/sunpower/i);
  await page.unroute("**/solar/equipment/modules?**");
  await page.getByLabel("PAN file").setInputFiles({ name: "bad.PAN", mimeType: "text/plain", buffer: Buffer.from("nothing here") });
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByRole("tab", { name: "5 Operation" }).click();
  await expect(page.getByRole("group", { name: /^Weekday/ }).getByLabel("08")).toHaveValue("420");
  await fill(page, "Critical part", "200");
  await expect(page.getByRole("alert")).toContainText("At most 100");
  await page.getByLabel("Critical part").press("Escape");
  await page.getByRole("main").getByRole("button", { name: "Copy", exact: true }).click();
  await page.getByLabel("Battery", { exact: true }).uncheck();
  await expect(page.getByLabel("Energy", { exact: true }).first()).toHaveValue("0.09");
  // Every starting value must be one that the service accepts: a new operation with all its parts, new conditions with theirs, each kind of racking.
  await page.getByRole("main").getByRole("button", { name: "New", exact: true }).click();
  for (const part of ["Battery", "Generator", "Tariff", "Money over the years", "How sure the energy is"]) await page.getByLabel(part, { exact: true }).check();
  for (const line of ["Add outage", "Add period with another price", "Add replacement"]) await page.getByRole("button", { name: line }).click();
  await page.getByRole("tab", { name: "4 Conditions" }).click();
  await page.getByRole("main").getByRole("button", { name: "New", exact: true }).click();
  await page.getByLabel("Light on the back of the modules").check();
  await page.getByLabel("Glass").selectOption("ashrae");
  await page.getByRole("tab", { name: "3 Plan" }).click();
  for (const racking of ["flush", "east_west", "tracker", "fixed"]) {
    await page.getByRole("button", { name: /^Field/ }).click();
    await page.getByLabel("Racking").selectOption(racking);
    await expect(page.locator(".facts dd").first()).toContainText(/^[1-9]/);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByLabel("Status bar")).toContainText("Saved");
  }
});

test("find the best row distance and make a design of it", async ({ page }) => {
  await open(page, "solar_series", "6 Studies and results");
  await page.getByText("Find the best value").click();
  await page.getByLabel("Value to change").selectOption("pitch_m");
  await fill(page, "Series from", "4"); await fill(page, "Series to", "8"); await fill(page, "Series step", "2");
  await page.getByRole("button", { name: "Run 3 values" }).click();
  await expect(page.getByText("do not fit into a pitch of 4.00 m")).toBeVisible();
  const row = page.getByRole("row").filter({ has: page.getByRole("rowheader", { name: "8", exact: true }) });
  await expect(row).toContainText(/[0-9]+ highest/);
  // Other inputs make these values old, saved or not. The same inputs make them valid again.
  const take = row.getByRole("button", { name: "Make a design of it" }), operation = page.getByLabel("Operation of Rows on the ground", { exact: true });
  await operation.selectOption({ label: "none" });
  await expect(page.getByText("Old: the inputs of this study have changed")).toBeVisible();
  await expect(take).toBeDisabled();
  await operation.selectOption({ label: "Mill with load shedding" });
  await expect(page.getByText("Old: the inputs of this study have changed")).toHaveCount(0);
  await take.click();
  await expect(page.getByLabel(/^Name of Rows on the ground, row distance 8 m$/)).toBeVisible();
  await page.getByRole("tab", { name: "3 Plan" }).click();
  await page.getByLabel("Design", { exact: true }).selectOption({ label: "Rows on the ground, row distance 8 m" });
  await page.getByRole("button", { name: /^Field/ }).click();
  await expect(page.getByLabel("Row to row")).toHaveValue("8");
});

test("a real site: outlines from CAD, a hill, optimisers, a pump and a meter", async ({ page }) => {
  const seen = errors(page), shape = (layer: string, p: number[][]) => ["0", "LWPOLYLINE", "8", layer, "70", "1", ...p.flatMap(([x, y]) => ["10", String(x! * 1000 + 6e8), "20", String(y! * 1000 + 8.59e9)])];
  const dxf = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES", ...shape("PAD", [[0, 0], [60, 0], [60, 40], [0, 40]]), ...shape("TANK", [[25, 18], [31, 18], [31, 24], [25, 24]]), ...shape("NOTES", [[0, 0], [1, 0], [1, 1]]), "0", "TEXT", "8", "NOTES", "1", "hello", "0", "ENDSEC", "0", "EOF", ""].join("\n");
  await open(page, "solar_site", "3 Plan");
  await page.locator("aside").getByRole("button", { name: "New", exact: true }).click();
  await page.getByText("Outlines from a CAD file").click();
  await page.getByLabel("DXF file").setInputFiles({ name: "yard.dxf", mimeType: "image/vnd.dxf", buffer: Buffer.from(dxf) });
  await expect(page.getByText("yard.dxf: 3 outlines. Not read: 1 TEXT.")).toBeVisible();
  await page.getByLabel("Use of layer PAD").selectOption("area"); await page.getByLabel("Use of layer TANK").selectOption("obstacle");
  await page.getByRole("button", { name: "Add 2 outlines" }).click();
  await expect(page.getByRole("button", { name: /^PAD 1/ })).toContainText("2,400 m2"); await expect(page.getByRole("button", { name: /^TANK 2/ })).toContainText("36 m2");
  await page.getByText("Heights of the ground").click();
  await page.getByLabel(/Table with east, north, height/).setInputFiles({ name: "bad.csv", mimeType: "text/csv", buffer: Buffer.from("east,north,height\n0,0\n") });
  await expect(page.getByRole("alert")).toContainText("Line 2");
  await page.getByLabel(/Table with east, north, height/).setInputFiles({ name: "hill.csv", mimeType: "text/csv", buffer: Buffer.from("east,north,height\n0,0,0\n60,0,6\n60,40,6\n0,40,0\n") });
  await expect(page.getByText("From 0.0 m to 6.0 m.")).toBeVisible();
  await page.getByRole("button", { name: "Set height" }).click();
  await page.getByRole("application", { name: /Site plan/ }).click({ position: { x: 300, y: 300 } });
  await expect(page.getByText("Heights of the ground (5 points)")).toBeVisible();
  await page.getByRole("button", { name: "Remove point 5" }).click();
  await page.getByRole("button", { name: "Select", exact: true }).click();
  await page.getByRole("button", { name: /^PAD 1/ }).click();
  await page.getByLabel("An optimiser on every module").check();
  await expect(page.getByText("must be checked with the tool of their maker")).toBeVisible();

  await page.getByRole("tab", { name: "4 Conditions" }).click();
  await fill(page, "Power factor of the inverters", "0.95"); await page.getByLabel("Reactive power").selectOption("take");
  await page.getByRole("tab", { name: "5 Operation" }).click();
  await page.getByLabel("Pump and water").check();
  await fill(page, "Lift", "50");
  await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await page.getByRole("button", { name: "New study" }).click();
  await page.getByRole("row").last().getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByText(/The pump reaches 45 m and the water must rise 50 m/)).toBeVisible();
  await page.getByRole("tab", { name: "5 Operation" }).click();
  await fill(page, "Lift", "20");
  await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await page.getByRole("row").last().getByRole("button", { name: "Run", exact: true }).click();
  const result = page.getByRole("region", { name: /^Result of Study/ });
  await expect(result.getByRole("heading", { name: "Water" })).toBeVisible({ timeout: 90000 });
  await expect(result.getByRole("rowheader", { name: "Conversion in the optimisers" })).toBeVisible();
  await expect(result.getByRole("row", { name: /^Pumped/ })).toContainText("m3");

  // A meter that reads the same for ten weeks. The weather is no real year, so only months are compared.
  await page.getByRole("tab", { name: "1 Site and weather" }).click();
  const hours = Array.from({ length: 24 * 70 }, (_, k) => `${new Date(Date.UTC(2025, 0, 1, k)).toISOString().slice(0, 16)},20`);
  await page.getByLabel("Demand file").setInputFiles({ name: "meter.csv", mimeType: "text/csv", buffer: Buffer.from(["time,kw", ...hours].join("\n")) });
  await page.locator("section").filter({ hasText: "Add a demand file" }).getByRole("button", { name: "Import" }).click();
  await expect(page.getByRole("cell", { name: "meter", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "6 Studies and results" }).click();
  await page.getByText("Compare with a meter").click();
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  const beside = page.getByRole("region", { name: "Comparison with the meter" });
  await expect(beside).toContainText("only whole months are compared"); await expect(beside.getByRole("row")).toHaveCount(3);
  await expect(beside.getByRole("row", { name: /^2025-02/ })).toContainText("13,440");

  // The run goes into an archive and is calculated again from it.
  const [file] = await Promise.all([page.waitForEvent("download"), result.getByRole("button", { name: "Archive (ZIP)" }).click()]);
  await page.getByText("Check an archive").click();
  await page.getByLabel("Archive (ZIP)", { exact: true }).setInputFiles((await file.path())!);
  await expect(page.getByRole("region", { name: "Answer of the check" })).toContainText("The same result.", { timeout: 90000 });
  await page.getByLabel("Archive (ZIP)", { exact: true }).setInputFiles({ name: "x.zip", mimeType: "application/zip", buffer: Buffer.from("no archive") });
  await expect(page.getByRole("alert")).toContainText("damaged or is no ZIP file");
  expect(seen).toEqual([]);
});
