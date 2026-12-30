import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Page } from "@playwright/test";

export const projects = resolve(import.meta.dirname, "../../.e2e-projects");
export const stored = (project: string, file: string) => JSON.parse(readFileSync(resolve(projects, project, file), "utf8"));
export const open = async (page: Page, project: string) => {
  await page.goto("/power.html");
  await page.getByLabel("Project", { exact: true }).selectOption(project);
  await expect(page.getByRole("navigation").getByRole("heading", { name: project })).toBeVisible();
  await expect(page.getByRole("contentinfo")).toContainText("Saved");
};
export const save = async (page: Page) => {
  await page.keyboard.press("Control+s");
  await expect(page.getByRole("contentinfo")).toContainText("Saved");
};
export const status = (page: Page) => page.getByRole("contentinfo", { name: "Status bar" });
export const symbol = (page: Page, id: string) => page.locator(`[data-element="${id}"]`);
export const ok = async (page: Page) => {
  await page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
};
