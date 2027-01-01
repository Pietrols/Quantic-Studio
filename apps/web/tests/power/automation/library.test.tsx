import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api } from "../../../src/power/api";
import { Automation } from "../../../src/power/automation/Automation";
import { EMPTY_AUTOMATION, addBlock, type AutomationDoc, type Library } from "../../../src/power/automation/model";
import { plc } from "../../../src/power/automation/store";
import { bench } from "../../../src/power/store";

const library: Library = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../../packages/py/qe_plc/src/qe_plc/library/control-1.0.0.json"), "utf-8"));
const names = (d: AutomationDoc | Error) => (d instanceof Error ? d.message : [...d.model.data_types, ...d.model.program_units].map((u) => u.name));
beforeAll(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
afterEach(() => { cleanup(); plc.set({ dialog: null }); vi.restoreAllMocks(); });
const start = () => {
  vi.spyOn(api.automation, "profiles").mockResolvedValue({ profiles: [] }); vi.spyOn(api.automation, "check").mockResolvedValue({ diagnostics: [] }); vi.spyOn(api.automation, "runs").mockResolvedValue({ runs: [] });
  const all = { network: { grids: [], scenarios: [], terminals: [] }, diagrams: { schema_version: "1.0.0", diagrams: [] }, studies: { schema_version: "1.0.0", cases: [], commands: [] }, solar: {}, automation: EMPTY_AUTOMATION } as never;
  plc.set({ of: null, dialog: null, shown: null, problems: [], checked: null, running: null }); bench.set({ project: `p${Math.random()}`, doc: all, saved: all, past: [], future: [], messages: [] });
  render(<Automation />); act(() => plc.set({ tab: "programs" }));
};

describe("blocks from the library", () => {
  it("adds a block with the types that it needs, each once", () => {
    const one = addBlock(EMPTY_AUTOMATION, library, "RATIO") as AutomationDoc, two = addBlock(one, library, "PID");
    expect(names(one)).toEqual(["RATIO"]); expect(names(two)).toEqual(["PID_Form", "RATIO", "PID"]); expect(names(addBlock(two as AutomationDoc, library, "PID"))).toEqual(["PID_Form", "RATIO", "PID"]);
  });
  it("refuses a name that the project uses for something else", () => {
    const own = { ...EMPTY_AUTOMATION, model: { ...EMPTY_AUTOMATION.model, program_units: [{ ...library.program_units[0]!, id: "mine", name: "pid", variables: [] }] } };
    expect(names(addBlock(own, library, "PID"))).toBe("This project already has a program or type with the name PID");
  });
  it("shows what a block does, adds it as one step of undo and opens it", async () => {
    vi.spyOn(api.automation, "library").mockResolvedValue({ libraries: [library] }); start();
    fireEvent.click(screen.getByRole("button", { name: "Add from the library" })); fireEvent.click(await screen.findByRole("button", { name: "Add PID" }));
    expect(plc.state.dialog).toBeNull(); expect(plc.unit?.name).toBe("PID"); expect(bench.state.past).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Add from the library" })); await screen.findByText("in this project"); expect(screen.queryByRole("button", { name: "Add PID" })).toBeNull();
    act(() => bench.undo()); expect(plc.doc.model.program_units).toHaveLength(0);
  });
  it("says why the library did not come, and does nothing when the answer is late", async () => {
    let fail = (_: Error) => {}; vi.spyOn(api.automation, "library").mockReturnValue(new Promise((_, no) => { fail = no; })); start();
    fireEvent.click(screen.getByRole("button", { name: "Add from the library" })); act(() => fail(new Error("No answer"))); await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("No answer"));
  });
});
