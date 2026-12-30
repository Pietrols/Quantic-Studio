import { expect, test } from "@playwright/test";
import { ok, open, save, status, stored, symbol } from "./helpers";

test("a shipped cable type serves three lines; one edit reaches all of them", async ({ page }) => {
  await open(page, "power_library");
  const dialog = page.getByRole("dialog"), lines = (stored("power_library", "network.json").lines as { id: string }[]).slice(0, 3).map((l) => l.id);
  expect(lines).toHaveLength(3);
  await page.getByRole("button", { name: "Shipped types" }).click();
  await dialog.getByLabel("Search").fill("shd-gc 15 4/0");
  await dialog.getByLabel(/SHD-GC 15 kV, 4\/0 AWG/).click();
  await expect(dialog).toContainText("US Bureau of Mines, 1990");
  await dialog.getByRole("button", { name: "Copy into the project" }).click();
  await expect(dialog).toContainText("yes, used by 0");
  await dialog.getByRole("button", { name: "Close", exact: true }).last().click();
  for (const id of lines) {
    await symbol(page, id).dblclick();
    await dialog.getByRole("tab", { name: "JSON" }).click();
    const text = dialog.getByLabel("The same element as stored"), row = JSON.parse(await text.inputValue());
    await text.fill(JSON.stringify({ id: row.id, name: row.name, from: row.from, to: row.to, model: "type", type_kind: "cable", type_id: "shd-gc-15-kv-4-0", length_km: 0.8 }));
    await ok(page);
  }
  await page.keyboard.press("F10");
  await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
  await page.getByRole("navigation").getByRole("button", { name: /^Cable types/ }).click();
  await expect(page.locator('[data-row="shd-gc-15-kv-4-0"]')).toContainText(lines.join(", "));
  await page.locator('[data-row="shd-gc-15-kv-4-0"]').locator('[data-field="id"]').dblclick();
  for (const id of lines) await expect(dialog).toContainText(id);
  await dialog.getByLabel(/^Rated current/).fill("0.3");
  await ok(page);
  // The type is part of the study data of every line that uses it, so the result is out of date at once.
  await expect(status(page)).toContainText(/stale/i);
  await save(page);
  const after = stored("power_library", "network.json");
  expect(after.types.cable.find((t: { id: string }) => t.id === "shd-gc-15-kv-4-0")).toMatchObject({ max_current_ka: 0.3 });
  expect(after.lines.filter((l: { type_id?: string }) => l.type_id === "shd-gc-15-kv-4-0").map((l: { id: string }) => l.id)).toEqual(lines);
});
