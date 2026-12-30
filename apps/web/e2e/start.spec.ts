import { expect, test } from "@playwright/test";

test("the power workbench is the start page, and every other workspace is one step away", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("menubar", { name: "Main menu" })).toBeVisible();
  await page.getByRole("menuitem", { name: "Window" }).click();
  await page.getByRole("menuitem", { name: "Solar PV and PLC workspaces" }).click();
  await expect(page).toHaveURL(/classic\.html$/);
  await page.getByLabel("Project", { exact: true }).selectOption("phase2_pv");
  await expect(page.getByRole("heading", { name: "Solar PV workspace" })).toBeVisible();
  await page.getByRole("link", { name: "Power workbench" }).click();
  await expect(page.getByRole("menubar", { name: "Main menu" })).toBeVisible();
  // Old bookmarks still work.
  await page.goto("/power.html");
  await expect(page).toHaveURL("http://127.0.0.1:5173/");
  await expect(page.getByRole("menubar", { name: "Main menu" })).toBeVisible();
});

test("unsaved work is not lost on the way to another workspace", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Project", { exact: true }).selectOption("power_other");
  await page.getByRole("button", { name: "+ New diagram" }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  page.once("dialog", (dialog) => void dialog.dismiss());
  await page.getByRole("menuitem", { name: "Window" }).click();
  await page.getByRole("menuitem", { name: "Solar PV and PLC workspaces" }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  await expect(page).not.toHaveURL(/classic/);
});
