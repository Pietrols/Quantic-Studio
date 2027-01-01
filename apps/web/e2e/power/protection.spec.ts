import { expect, test, type Page } from "@playwright/test";
import { open, status, stored, symbol } from "./helpers";

const project = "power_plant_studies";
const relay = (page: Page, name: string) => page.getByRole("button", { name: new RegExp(`^Relay ${name}`) });
/** Pick the tool, click the element near one of its ends, fill the settings. */
async function place(page: Page, element: string, side: string, settings: { name: string; amps: string; time: string; earth?: [string, string] }) {
  await page.getByRole("complementary", { name: "Drawing tools" }).getByRole("button", { name: "Relay", exact: true }).click();
  const symbolOf = symbol(page, element).locator(".hit"), box = (await symbolOf.boundingBox())!;
  // The side follows from where the element is clicked: the upper end of these symbols is the side of the supply.
  await page.mouse.click(box.x + box.width / 2, side === "lv" ? box.y + box.height - 2 : box.y + 2);
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel(/^Side/)).toHaveValue(side);
  await dialog.getByLabel(/^Name/).fill(settings.name);
  await dialog.getByLabel(/^Curve/).first().selectOption("iec_standard_inverse");
  await dialog.getByLabel(/^Setting \(A\)( \*)?$/).first().fill(settings.amps);
  await dialog.getByLabel(/^Time setting/).first().fill(settings.time);
  await dialog.getByLabel(/^Breaker/).fill("0.06");
  if (settings.earth) {
    await dialog.getByRole("checkbox", { name: /Earth element/ }).check();
    await dialog.getByLabel("Setting (A), earth").fill(settings.earth[0]);
    await dialog.getByLabel("Time setting, earth").fill(settings.earth[1]);
  }
  const margin = dialog.getByLabel(/^Needed margin/);
  if (await margin.count()) await margin.fill("0.3");
  await dialog.getByRole("button", { name: "OK" }).click();
  await expect(dialog).toHaveCount(0);
}

test("relays and a fault on the drawing: the wrong order is seen, corrected, and seen again", async ({ page }) => {
  await open(page, project);
  await place(page, "F1", "from", { name: "R F1", amps: "400", time: "0.2", earth: ["20", "0.1"] });
  await place(page, "F2", "from", { name: "R F2", amps: "400", time: "0.2" });
  await place(page, "T1", "lv", { name: "R T1", amps: "1400", time: "0.05" }); // the incomer is far too fast
  await place(page, "T2", "lv", { name: "R T2", amps: "1400", time: "0.3" });

  await page.getByRole("button", { name: "Fault", exact: true }).click();
  await symbol(page, "mill").locator(".hit").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel(/^Position/)).toHaveCount(0); // a busbar has no position along it
  await dialog.getByLabel(/^Name/).fill("Mill");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 30000 });
  await expect(page.getByRole("tab", { name: "Single-line diagram" })).toHaveAttribute("aria-selected", "true"); // the answer is on the drawing
  await expect(relay(page, "R T1")).toHaveAccessibleName(/trips 1st.*breaker open, not the nearest/);
  await expect(page.locator(".legend")).toContainText("Mill: a relay farther away opens as well");

  await relay(page, "R T1").dblclick();
  await dialog.getByLabel(/^Time setting/).first().fill("0.4");
  await dialog.getByRole("button", { name: "OK" }).click();
  await expect(page.locator(".legend")).toContainText("Results are stale");
  await expect(relay(page, "R T1")).toHaveAccessibleName("Relay R T1");
  await page.getByRole("button", { name: "Fault Mill" }).dblclick();
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits met", { timeout: 30000 });
  await expect(relay(page, "R F1")).toHaveAccessibleName(/trips 1st/);
  await expect(relay(page, "R T1")).toHaveAccessibleName(/trips 2nd/);
  await expect(page.locator(".legend")).toContainText("Mill: only the nearest relays open. Cleared after");

  // The same answer in the tables, and the same relays in the study's own dialog.
  await page.getByRole("tab", { name: "Results" }).click();
  await expect(page.getByRole("table", { name: "Order of tripping" })).toContainText("R F1");
  const saved = stored(project, "studies.json").commands.find((c: any) => c.study === "protection");
  expect(saved.devices.map((d: any) => [d.name, d.element_id, d.side])).toEqual([["R F1", "F1", "from"], ["R F2", "F2", "from"], ["R T1", "T1", "lv"], ["R T2", "T2", "lv"]]);
  expect(saved.devices[0].earth).toEqual({ curve: "iec_standard_inverse", pickup_a: 20, time_setting: 0.1, instantaneous_a: null });
  expect(saved.faults).toMatchObject([{ element_id: "mill", position_percent: null, fault_type: "three_phase" }]);
});

test("a fault along a line, by keyboard and with two faults to choose from", async ({ page }) => {
  await open(page, project);
  await page.getByRole("button", { name: "Fault", exact: true }).click();
  await symbol(page, "F1").focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/^Name/).fill("Cable F1");
  await dialog.getByLabel(/^Position/).fill("100");
  await dialog.getByLabel(/^Position/).blur();
  await expect(dialog.getByText("Below 100")).toBeVisible();
  await dialog.getByLabel(/^Position/).fill("40");
  await dialog.getByLabel(/^Fault type/).selectOption("phase_to_earth");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(page.locator(".legend")).toContainText("Cable F1", { timeout: 30000 });
  // The earth element of F1 acts at once. The far end is still fed over F2, where only the phase element is left to see the earth fault, seconds later.
  await expect(relay(page, "R F1")).toHaveAccessibleName(/trips 1st after 0\.\d+ s/);
  await expect(relay(page, "R F2")).toHaveAccessibleName(/trips 1st after 3\.\d+ s/);
  await expect(page.locator(".legend")).toContainText("Cable F1: only the nearest relays open. Cleared after 3.");
  await page.getByRole("button", { name: "Fault Mill" }).click();
  await expect(page.locator(".legend")).toContainText("Mill: only the nearest relays open");
});

test("a distance relay from the data of its line: zone 1, zone 2 and the R-X diagram", async ({ page }) => {
  await open(page, project);
  const dialog = page.getByRole("dialog");
  await relay(page, "R F1").dblclick();
  await dialog.getByRole("checkbox", { name: /^Phase element/ }).uncheck();
  await dialog.getByRole("checkbox", { name: /^Earth element/ }).uncheck();
  await expect(dialog.getByRole("status")).toContainText("The relay has no element");
  await dialog.getByRole("checkbox", { name: /^Distance element/ }).check();
  await dialog.getByRole("button", { name: "Fill from the line" }).click();
  await dialog.getByLabel("Time (s), zone 1").fill("0");
  await dialog.getByLabel("Time (s), zone 2").fill("0.4");
  await dialog.getByRole("button", { name: "OK" }).click();
  await page.getByRole("button", { name: "Fault Cable F1" }).dblclick();
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(relay(page, "R F1")).toHaveAccessibleName(/trips 1st after 0\.000 s in zone 1, breaker open/, { timeout: 30000 });

  await page.getByRole("button", { name: "Fault Cable F1" }).dblclick();
  await dialog.getByLabel(/^Position/).fill("95"); // beyond 80 % of the cable
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(relay(page, "R F1")).toHaveAccessibleName(/after 0\.400 s in zone 2/, { timeout: 30000 });
  await page.getByRole("tab", { name: "Results" }).click();
  const measured = page.getByRole("table", { name: "What the distance relays measure" }).getByRole("row", { name: /^Cable F1/ });
  await expect(measured).toContainText("a-earth");
  await expect(measured).toContainText("forward");
  await expect(page.getByRole("img", { name: /^R-X diagram of R F1.*Zone 1, Zone 2, Line F1, .*Cable F1/ })).toBeVisible();
  const saved = stored(project, "studies.json").commands.find((c: any) => c.study === "protection").devices[0];
  expect([saved.curve, saved.pickup_a, saved.earth]).toEqual([null, null, null]);
  expect(saved.distance.zones.map((z: any) => [z.direction, z.time_s])).toEqual([["forward", 0], ["forward", 0.4]]);
});

test("a differential zone trips for the fault inside and not for the one outside; direction keeps the healthy cable", async ({ page }) => {
  await open(page, project);
  const dialog = page.getByRole("dialog"), tools = page.getByRole("complementary", { name: "Drawing tools" }), end = (side: string) => page.getByRole("button", { name: new RegExp(`^Zone T1 diff at T1 ${side}`) });
  await tools.getByRole("button", { name: "Differential zone", exact: true }).click();
  await symbol(page, "T1").locator(".hit").click();
  for (const [label, value] of [[/^Name/, "T1 diff"], [/^Smallest difference/, "40"], [/^First slope/, "30"], [/^Second slope from bias/, "350"], [/^Second slope \(%\)/, "100"], [/^Time \(s\)/, "0.03"], [/^Breaker/, "0.06"]] as const) await dialog.getByLabel(label).fill(value);
  await dialog.getByRole("button", { name: "OK" }).click();
  await expect(end("HV")).toBeVisible(); await expect(end("LV")).toBeVisible();

  await tools.getByRole("button", { name: "Fault", exact: true }).click();
  const box = (await symbol(page, "T1").locator(".hit").boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height - 2); // the LV end
  await expect(dialog.getByLabel(/^Side/)).toHaveValue("lv");
  await dialog.getByLabel(/^Name/).fill("In T1");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(end("HV")).toHaveAccessibleName(/trips 1st after 0\.030 s, breaker open$/, { timeout: 30000 });
  await expect(end("LV")).toHaveAccessibleName(/trips 1st after 0\.030 s, breaker open$/);
  await page.getByRole("button", { name: "Fault Mill" }).click();
  await expect(end("HV")).toHaveAccessibleName(/does not trip$/);

  // The far end of the healthy cable F2 sees a fault on F1 as well. Without direction it opens too.
  const far = { name: "R F2 far", amps: "400", time: "0.05" };
  await tools.getByRole("button", { name: "Relay", exact: true }).click();
  const cable = (await symbol(page, "F2").locator(".hit").boundingBox())!;
  await page.mouse.click(cable.x + cable.width / 2, cable.y + cable.height - 2);
  await expect(dialog.getByLabel(/^Side/)).toHaveValue("to");
  await dialog.getByLabel(/^Name/).fill(far.name); await dialog.getByLabel(/^Curve/).selectOption("iec_standard_inverse");
  await dialog.getByLabel(/^Setting \(A\)/).fill(far.amps); await dialog.getByLabel(/^Time setting/).fill(far.time); await dialog.getByLabel(/^Breaker/).fill("0.06");
  await dialog.getByRole("button", { name: "OK" }).click();
  await page.getByRole("button", { name: "Fault Cable F1" }).dblclick();
  await dialog.getByLabel(/^Fault type/).selectOption("three_phase");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(relay(page, "R F2 far")).toHaveAccessibleName(/trips 1st/, { timeout: 30000 });
  await relay(page, "R F2 far").dblclick();
  await dialog.getByRole("checkbox", { name: "Acts in one direction only, phase" }).check();
  await dialog.getByLabel("Characteristic angle (degree), phase direction").fill("45");
  await dialog.getByRole("button", { name: "OK" }).click();
  await page.getByRole("button", { name: "Fault Cable F1" }).dblclick();
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(relay(page, "R F2 far")).not.toHaveAccessibleName(/trips 1st/, { timeout: 30000 });
  await expect(relay(page, "R F2 far")).toHaveAccessibleName(/trips|does not trip/);

  await page.getByRole("tab", { name: "Results" }).click();
  await expect(page.getByRole("table", { name: "What the differential zones measure" })).toContainText("T1 diff");
});

test("a fuse typed from a data sheet saves the cable, and the start of a motor has to pass it", async ({ page }) => {
  await open(page, project);
  const dialog = page.getByRole("dialog"), protection = async () => { await page.getByRole("menuitem", { name: "Calculation" }).or(page.getByRole("button", { name: "Calculation" })).first().click(); await page.getByRole("menuitem", { name: /^Protection coordination/ }).click(); };
  await page.getByRole("complementary", { name: "Drawing tools" }).getByRole("button", { name: "Relay", exact: true }).click();
  const box = (await symbol(page, "T3").locator(".hit").boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + 2);
  await dialog.getByLabel(/^Name/).fill("Fuse T3");
  await dialog.getByLabel(/^Curve/).selectOption("points");
  await dialog.getByLabel(/^Points/).fill("150, 1000; 400, 2; 1500, 0.02");
  await dialog.getByLabel(/^Slow edge/).fill("180, 1000; 400, 4; 1500, 0.05");
  await dialog.getByLabel(/^Breaker/).fill("0");
  if (await dialog.getByLabel(/^Needed margin/).count()) await dialog.getByLabel(/^Needed margin/).fill("0.3"); // only the first relay of a project asks for it
  await dialog.getByRole("button", { name: "OK" }).click();
  await page.getByRole("button", { name: "Fault", exact: true }).click();
  await symbol(page, "lv-mcc").locator(".hit").click();
  await dialog.getByLabel(/^Name/).fill("LV board");
  await dialog.getByRole("button", { name: "OK" }).click();

  await protection();
  await dialog.getByRole("group", { name: "Thermal limits" }).getByRole("button", { name: "Add" }).click();
  await dialog.getByLabel("Element, Thermal limits 1").selectOption("T3"); await dialog.getByLabel("Side, Thermal limits 1").selectOption("hv");
  await dialog.getByLabel("Carries (kA), Thermal limits 1").fill("1.5"); await dialog.getByLabel("for (s), Thermal limits 1").fill("2");
  await dialog.getByRole("group", { name: "Currents that must pass" }).getByRole("button", { name: "Add" }).click();
  await dialog.getByLabel("Name, Currents that must pass 1").fill("Inrush"); await dialog.getByLabel("Flows through, Currents that must pass 1").selectOption("T3");
  await dialog.getByLabel("Side, Currents that must pass 1").selectOption("hv"); await dialog.getByLabel(/^This current for this long/).fill("1000, 0.1");
  await dialog.getByRole("button", { name: "Execute" }).click();
  await expect(status(page)).toContainText("limits exceeded", { timeout: 30000 });
  await page.getByRole("button", { name: "Fault LV board" }).click();
  await expect(relay(page, "Fuse T3")).toHaveAccessibleName(/trips 1st after 0\.\d+ s, breaker open$/);

  await page.getByRole("tab", { name: "Results" }).click();
  const passing = page.getByRole("table", { name: "Currents that must pass" });
  await expect(passing).toContainText("Inrush"); await expect(passing.getByRole("row", { name: /Inrush/ })).toContainText("no"); // 1000 A for 0.1 s melts this fuse
  await expect(page.getByRole("table", { name: "Heat until the fault is cleared" }).getByRole("row", { name: /LV board/ })).toContainText("yes");
  await expect(page.getByRole("img", { name: /^Time-current curves\..*Fuse T3, Fuse T3, cleared.*Inrush/ })).toBeVisible();

  await page.getByRole("tab", { name: "Single-line diagram" }).click();
  await relay(page, "Fuse T3").dblclick(); // a larger fuse
  await dialog.getByLabel(/^Points/).fill("200, 1000; 600, 2; 2500, 0.02"); await dialog.getByLabel(/^Slow edge/).fill("240, 1000; 600, 4; 2500, 0.05");
  await dialog.getByRole("button", { name: "OK" }).click();
  await protection();
  await dialog.getByRole("button", { name: "Execute" }).click();
  await page.getByRole("tab", { name: "Results" }).click();
  await expect(passing.getByRole("row", { name: /Inrush/ })).toContainText("yes", { timeout: 30000 });
});
