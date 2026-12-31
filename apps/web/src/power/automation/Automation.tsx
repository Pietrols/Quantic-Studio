import { useEffect } from "react";
import { Tabs } from "../dialogs/Modal";
import { useBench } from "../store";
import { Controllers } from "./Controllers";
import { PlcDialogs } from "./Dialogs";
import { Programs } from "./Programs";
import { Studies } from "./Studies";
import { Types } from "./Types";
import { plc, usePlc, type Tab } from "./store";
import "../solar/solar.css";
import "./automation.css";

export const TABS: [Tab, string][] = [["controllers", "1 Controllers and tags"], ["programs", "2 Programs"], ["types", "3 Data types"], ["studies", "4 Studies and results"]];
export function Automation() {
  const { state: { project, saved } } = useBench(), { state, doc } = usePlc();
  useEffect(() => { if (project) { plc.enter(project); void plc.loadProfiles(); } }, [project]);
  useEffect(() => { if (project) void plc.refreshAll(); }, [project, saved?.automation]);
  useEffect(() => { if (project) plc.check(); }, [project, doc]);
  // The key throws away all that a screen holds by itself when another project is opened.
  return <div className="solar automation" key={project}><Tabs label="PLC" tabs={TABS} value={state.tab} onChange={(tab) => plc.set({ tab })} />
    {state.tab === "controllers" ? <Controllers /> : state.tab === "programs" ? <Programs /> : state.tab === "types" ? <Types /> : <Studies />}<PlcDialogs /></div>;
}
