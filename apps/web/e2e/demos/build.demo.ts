import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { ok, save, status, symbol } from "../power/helpers";

type Cell = string | number | boolean;
type Element = Record<string, Cell> & { id: string };
type Film = { title: string; frequency_hz: number; rows: Record<string, Element[]>; expected: Record<string, [number, number]> };

const films = resolve(import.meta.dirname, "../../.demos");
const LABELS: Record<string, string> = {
  id: "ID", nominal_kv: "Nominal voltage", length_km: "Length", r_pu: "Resistance r", x_pu: "Reactance x", b_pu: "Susceptance b", sn_mva: "Rated power", vn_hv_kv: "Rated voltage HV", vn_lv_kv: "Rated voltage LV",
  p_mw: "Active power P", q_mvar: "Reactive power Q", v_setpoint_pu: "Voltage setpoint", va_setpoint_degree: "Angle setpoint", vn_kv: "Rated voltage",
};
const PAGE = (key: string) => (/^(control|p_mw|q_mvar|v_|va_)/.test(key) ? "Load Flow" : "Basic Data");
/** Column and row of each busbar, in the order of the network. */
const PLACES: Record<string, [number, number][]> = {
  case9: [[1, 4], [0, 0], [2, 0], [1, 3], [2, 2], [2, 1], [1, 1], [0, 1], [0, 2]],
  "private-grainger-9-5": [[0, 0], [2, 0], [0, 2], [2, 2]],
  "private-glover-6-9": [[0, 0], [1, 3], [2, 0], [2, 2], [0, 2]],
};

class Captions {
  private readonly start = Date.now();
  private readonly lines: { at: number; text: string }[] = [];
  constructor(private readonly page: Page) {}
  /** Shows the step on the page and remembers it for the caption track. */
  async say(text: string, hold = 1200) {
    this.lines.push({ at: Date.now() - this.start, text });
    await this.page.evaluate((words) => {
      const bar = document.querySelector<HTMLElement>("#demo-caption") ?? document.body.appendChild(Object.assign(document.createElement("div"), { id: "demo-caption" }));
      bar.setAttribute("aria-hidden", "true");
      bar.style.cssText = "position:fixed;left:50%;bottom:34px;transform:translateX(-50%);z-index:9999;padding:9px 18px;border-radius:8px;background:#201d1af0;color:#fff;font:600 17px/1.35 system-ui;pointer-events:none;max-width:70vw;text-align:center";
      bar.textContent = words;
    }, text);
    await this.page.waitForTimeout(hold);
  }
  track() {
    const clock = (ms: number) => new Date(ms).toISOString().slice(11, 23), end = Date.now() - this.start;
    return `WEBVTT\n\n${this.lines.map((line, k) => `${clock(line.at)} --> ${clock(this.lines[k + 1]?.at ?? end)}\n${line.text}\n`).join("\n")}`;
  }
}

const names = existsSync(films) ? readdirSync(films).filter((file) => file.endsWith(".json")).map((file) => file.slice(0, -5)) : [];
for (const name of names)
  test(`demo ${name}`, async ({ page }) => {
    const film = JSON.parse(readFileSync(resolve(films, `${name}.json`), "utf8")) as Film, captions = new Captions(page), project = `demo_${name.replaceAll("-", "_")}`;
    const tools = page.getByRole("complementary", { name: "Drawing tools" }), canvas = page.locator(".canvas svg").first(), dialog = page.getByRole("dialog");
    const fill = async (row: Element, skip: string[]) => {
      for (const [key, value] of Object.entries(row)) {
        if (skip.includes(key) || !(key in LABELS || key === "model" || key === "control")) continue;
        const tab = dialog.getByRole("tab", { name: PAGE(key) });
        if ((await tab.count()) && (await tab.getAttribute("aria-selected")) !== "true") await tab.click();
        if (key === "model") await dialog.getByLabel(/^(Data source|Load model)/).selectOption(String(value));
        else if (key === "control") await dialog.getByLabel(/^Control/).first().selectOption(String(value));
        else await dialog.getByLabel(new RegExp(`^${LABELS[key]}(?!')`)).first().fill(String(value));
      }
      await ok(page);
    };
    await page.goto("/power.html");
    await captions.say(`${film.title}. We start from an empty project.`, 2500);
    await page.getByRole("menuitem", { name: "File" }).click();
    await page.getByRole("menuitem", { name: "New project" }).click();
    await page.getByLabel("Name", { exact: true }).fill(project);
    await page.getByLabel(/^Grid frequency/).selectOption(String(film.frequency_hz));
    await page.getByRole("button", { name: "Create" }).click();
    await expect(page.getByRole("navigation").getByRole("heading", { name: project })).toBeVisible();

    for (let k = 0; k < 2; k += 1) await page.getByRole("button", { name: "Zoom out" }).click();
    await captions.say("Busbars first. Each one needs a name and its nominal voltage.");
    const buses = film.rows.terminals!, box = (await canvas.boundingBox())!, places = PLACES[name]!;
    const across = (box.width - 260) / Math.max(...places.map(([x]) => x)), down = (box.height - 130) / Math.max(...places.map(([, y]) => y));
    for (const [k, row] of buses.entries()) {
      await tools.getByRole("button", { name: "Terminal" }).click();
      await canvas.click({ position: { x: 90 + places[k]![0] * across, y: 65 + places[k]![1] * down } });
      await fill({ id: row.id, nominal_kv: row.nominal_kv! }, []);
    }
    const connect = async (kind: string, button: string, sides: string[], words: string) => {
      const rows = film.rows[kind] ?? [];
      if (!rows.length) return;
      await captions.say(words);
      for (const row of rows) {
        await tools.getByRole("button", { name: button, exact: true }).click();
        for (const side of sides) await symbol(page, String(row[side])).click();
        await fill(row, sides);
      }
    };
    await connect("lines", "Line", ["from", "to"], "Lines: click both ends, then enter resistance, reactance and charging per unit.");
    await connect("transformers_2w", "Transformer", ["hv", "lv"], "Transformers: high side, low side, rating and impedance.");
    await connect("external_grids", "External grid", ["bus"], "The external grid holds voltage and angle, and balances the power.");
    await connect("synchronous_machines", "Generator", ["bus"], "Generators hold their power and their voltage.");
    await connect("loads", "Load", ["bus"], "Loads with constant power.");

    await page.getByRole("button", { name: "Fit" }).click();
    await captions.say("F10 runs the load flow: Newton-Raphson from a flat start.");
    await page.keyboard.press("F10");
    await expect(status(page)).toContainText("Result: converged", { timeout: 30000 });
    await captions.say("Converged. Voltage, angle and power are on the drawing.", 3000);
    // The boxes on the drawing carry the reference values too, to their three decimals.
    const drawn = (await page.locator(".canvas .result").allTextContents()).flatMap((text) => /u ([\d.]+) pu/.exec(text)?.[1] ?? []).sort();
    expect(drawn.map(Number)).toHaveLength(buses.length);
    Object.values(film.expected).map(([value]) => value).sort((a, b) => a - b).forEach((value, k) => expect(Math.abs(Number(drawn[k]) - value)).toBeLessThanOrEqual(0.0011));
    await page.getByRole("tab", { name: "Results" }).click();
    await page.getByRole("tab", { name: "Terminals" }).click();
    await captions.say("The film checks every voltage against the reference while you watch.", 1800);
    for (const [id, [value, half]] of Object.entries(film.expected)) {
      const cells = await page.getByRole("row", { name: new RegExp(`^${id}\\b`) }).getByRole("cell").allInnerTexts();
      const nearest = Math.min(...cells.map((text) => Math.abs(Number(text) - value)).filter(Number.isFinite));
      expect(nearest, `voltage of ${id}`).toBeLessThanOrEqual(half + 5e-5); // the grid shows four decimals
    }
    await captions.say(`All ${Object.keys(film.expected).length} voltages agree with the reference.`, 2500);
    await save(page);
    await captions.say("Saved. The project is a folder of readable files.", 2000);
    writeFileSync(resolve(films, `${name}.vtt`), captions.track());
    const video = page.video()!;
    await page.close();
    await video.saveAs(resolve(films, `${name}.webm`));
  });
