import { test, expect } from "@playwright/test";
import {readFileSync} from "node:fs";
import {resolve} from "node:path";
test("plc scan runs through the real API and preserves inputs", async ({page}) => {
 const folder=resolve(import.meta.dirname, "../../.e2e-projects/phase2_plc");
 const manifest=JSON.parse(readFileSync(resolve(folder,"manifest.json"),"utf8"));
 const before = manifest.models.map((model: {file: string}) => readFileSync(resolve(folder,model.file)));
 await page.goto("/");
 await page.getByLabel("Project", {exact: true}).selectOption("phase2_plc");
 await expect(page.getByRole("heading",{name: "PLC process workspace"})).toBeVisible();
 await page.getByRole("button",{name: "Run suite study",exact: true}).click();
 await expect(page.getByLabel("Suite result")).toBeVisible();
 await expect(page.getByRole("button", {name: "Download suite results"})).toBeVisible();
 manifest.models.forEach((model: {file: string}, i: number) => expect(readFileSync(resolve(folder,model.file))).toEqual(before[i]));
});
