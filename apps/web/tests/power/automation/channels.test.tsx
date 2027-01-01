import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../../src/power/api";
import { ChannelResults, settingsText } from "../../../src/power/automation/Channels";
import { Automation } from "../../../src/power/automation/Automation";
import { versioned } from "../../../src/power/automation/ladder";
import { analog, inputKey, removeChannels, targetsOf, type AutomationDoc, type Channel } from "../../../src/power/automation/model";
import { placeOf, plc } from "../../../src/power/automation/store";
import { bench } from "../../../src/power/store";

const level = (): AutomationDoc => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../examples/automation/plc_level/automation.json"), "utf-8"));
const channels = (doc = plc.doc) => doc.model.controllers[0]!.io_modules.flatMap((m) => m.channels), lt101 = (doc = plc.doc) => channels(doc).find((c) => c.id === "lt101")!;
const change = (doc: AutomationDoc, next: (c: Channel) => Channel): AutomationDoc => ({ ...doc, model: { ...doc.model, controllers: doc.model.controllers.map((c) => ({ ...c, io_modules: c.io_modules.map((m) => ({ ...m, channels: m.channels.map((x) => (x.id === "lt101" ? next(x) : x)) })) })) } });
beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
const load = (automation: AutomationDoc) => {
  const all = { network: { grids: [], scenarios: [], terminals: [] }, diagrams: { schema_version: "1.0.0", diagrams: [] }, studies: { schema_version: "1.0.0", cases: [], commands: [] }, solar: {}, automation } as never;
  plc.set({ of: null, tab: "controllers", dialog: null, shown: null, problems: [], checked: null, running: null }); bench.set({ project: `p${Math.random()}`, doc: all, saved: all, past: [], future: [], messages: [] });
};
beforeEach(() => { vi.spyOn(api, "validate").mockResolvedValue({ diagnostics: [] } as never); vi.spyOn(api.automation, "profiles").mockResolvedValue({ profiles: [] }); vi.spyOn(api.automation, "check").mockResolvedValue({ diagnostics: [] }); vi.spyOn(api.automation, "runs").mockResolvedValue({ runs: [] }); load(level()); });
afterEach(() => { cleanup(); plc.set({ dialog: null }); vi.restoreAllMocks(); });

describe("analog channels in the model", () => {
  it("offers the raw value, the value and whether values arrive, and not the tags that the channel gives", () => {
    const rows = targetsOf(level().model, level().studies[0]!);
    expect(rows.map((r) => [r.key, r.label, r.type])).toEqual([["lt101", "LT101: raw value", "LREAL"], ["lt101.value", "LT101: value in m", "LREAL"], ["lt101.updates", "LT101: new values arrive", "BOOL"], expect.arrayContaining(["tag-reset"]), expect.anything(), expect.anything()]);
    expect(rows.some((r) => r.id === "tag-level" || r.id === "tag-level-ok")).toBe(false);
    // Without a part the channel is only a wire, and the study gives the tags their values again.
    const plain = change(level(), ({ id, name, direction, signal, tag_id }) => ({ id, name, direction, signal, tag_id })), again = targetsOf(plain.model, level().studies[0]!);
    expect(analog(lt101(plain))).toBe(false); expect(again.some((r) => r.id === "lt101")).toBe(false); expect(again.some((r) => r.id === "tag-level")).toBe(true);
    // One program alone sets its tags itself.
    expect(targetsOf(level().model, { ...level().studies[0]!, kind: "scan", instance_id: "run-sump" } as never).some((r) => r.id === "tag-level")).toBe(true);
  });
  it("makes a result old when a setting changes, and not when a name does", () => {
    const doc = level(), key = (d: AutomationDoc) => inputKey(d, "wire-break");
    expect(key(change(doc, (c) => ({ ...c, filter_ms: 501 })))).not.toBe(key(doc)); expect(key(change(doc, (c) => ({ ...c, name: "Other" })))).toBe(key(doc));
  });
  it("raises the version only for a document that needs it", () => {
    const old = (d: AutomationDoc) => versioned({ ...d.model, schema_version: "1.0.0" }).schema_version;
    expect(old(level())).toBe("1.1.0");
    expect(old({ ...level(), model: { ...level().model, controllers: level().model.controllers.map((c) => ({ ...c, io_modules: [] })) } })).toBe("1.0.0");
  });
  it("takes the events of a deleted channel away and finds the place of a message", () => {
    expect(removeChannels(level(), ["lt101"]).studies.map((s) => s.events.length)).toEqual([2, 0]);
    expect(placeOf(level(), { code: "X", severity: "error", message: "", element_ref: { element_type: "channels", element_id: "lt101", field: "limits.under" } })).toMatchObject({ tab: "controllers", dialog: { kind: "channel", id: "lt101", parent: "card-in" } });
  });
  it("says in words what a channel does, and nothing about what is missing", () => {
    expect(settingsText(lt101(level()))).toBe("4000 to 20000 is 0 to 4 m; bad below 3000 or above 21000, then the last good value; filter 500 ms; stale after 3000 ms");
    expect(settingsText({ limits: { over: 5, answer: "value", value: 0 }, deadband: 0.5 })).toBe("bad above 5, then 0; deadband 0.5"); expect(settingsText({})).toBe("");
  });
});

describe("the dialogs of cards and channels", () => {
  const show = () => { render(<Automation />); act(() => plc.set({ tab: "controllers" })); };
  const box = (name: string) => screen.getByLabelText(name, { exact: true }) as HTMLInputElement, type = (name: string, text: string) => { fireEvent.change(box(name), { target: { value: text } }); fireEvent.blur(box(name)); };
  const press = async () => { await act(async () => { fireEvent.click(screen.getByRole("button", { name: "OK" })); }); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); };
  it("changes a channel without a word of JSON", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Edit channel LT101" }));
    type("Bad below", ""); type("Bad above", ""); type("Filter", ""); type("Deadband", "0,05"); await press();
    // Limits without any side are gone, and an empty box leaves nothing behind.
    expect(lt101()).toEqual({ id: "lt101", name: "LT101", direction: "input", signal: "analog", tag_id: "tag-level", scaling: { raw_low: 4000, raw_high: 20000, low: 0, high: 4, unit: "m" }, deadband: 0.05, stale_after_ms: 3000, quality_tag_id: "tag-level-ok" });
  });
  it("drops what the other kind of channel cannot have", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Edit channel LT101" })); fireEvent.change(box("Direction"), { target: { value: "output" } });
    expect(screen.queryByLabelText("Filter")).toBeNull(); fireEvent.change(box("Signal"), { target: { value: "digital" } }); await press();
    expect(lt101()).toEqual({ id: "lt101", name: "LT101", direction: "output", signal: "digital", tag_id: null });
  });
  it("makes a card with a channel and raises the version of the document with its first part", async () => {
    act(() => { load({ ...level(), studies: [], model: { ...level().model, schema_version: "1.0.0", controllers: level().model.controllers.map((c) => ({ ...c, io_modules: [] })) } }); });
    show();
    fireEvent.click(screen.getByRole("button", { name: "New card" })); await press(); expect(plc.doc.model.schema_version).toBe("1.0.0");
    fireEvent.click(screen.getByRole("button", { name: "New channel in Card 1" }));
    expect(within(box("Tag")).getAllByRole("option").map((o) => o.textContent)).toEqual(["none", "LT101_Level (m)", "PanelMeter (m)"]);
    fireEvent.change(box("Tag"), { target: { value: "tag-level" } }); fireEvent.click(box("Turn the raw number into engineering units")); type("Raw value 2", "20000"); await press();
    expect(channels()).toEqual([expect.objectContaining({ tag_id: "tag-level", scaling: { raw_low: 0, raw_high: 20000, low: 0, high: 100, unit: "m" } })]); expect(plc.doc.model.schema_version).toBe("1.1.0");
  });
  it("shows what the channels did", () => {
    const parts = lt101(level());
    render(<ChannelResults rows={[{ id: "a", label: "LT101", direction: "input", tag: "Level", unit: "m", parts, raw: 0, value: 2.5, quality: "UNDER", bad_ms: 1500, first_bad_ms: 5000, reasons: { UNDER: 1500 }, updated_ms: 9900 }, { id: "b", label: "LT102", direction: "input", tag: "Other", unit: null, parts: {}, raw: null, value: 0, quality: "NO_VALUE", bad_ms: 10, first_bad_ms: 0, reasons: { NO_VALUE: 10 }, updated_ms: null }]} />);
    const [, one, two] = screen.getAllByRole("row");
    expect(one!.textContent).toContain("2.5 mbelow the lower limit1500 ms5000 ms9900 ms"); expect(two!.textContent).toContain("none0no value yet10 ms0 msnever");
  });
});
