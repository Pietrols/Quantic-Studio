import { useEffect } from "react";
import { bench, useBench } from "../store";
import { Tabs } from "../dialogs/Modal";
import { Equipment } from "./Equipment";
import { Place } from "./Place";
import { Plan } from "./Plan";
import { Conditions, Operation } from "./Settings";
import { Studies } from "./Studies";
import { newConditions, placed } from "./model";
import { solar, useSolar, type Tab } from "./store";
import "./solar.css";

const TABS: [Tab, string][] = [["place", "1 Site and weather"], ["equipment", "2 Equipment"], ["plan", "3 Plan"], ["conditions", "4 Conditions"], ["operation", "5 Operation"], ["studies", "6 Studies and results"]];
export function Solar() {
  const { state: { project } } = useBench(), { state, doc } = useSolar();
  useEffect(() => {
    if (!project) return;
    void solar.enter(project);
    // A new project starts with its place, a finished one with its plan.
    if (!placed(solar.doc.site)) solar.set({ tab: "place" });
  }, [project]);
  useEffect(() => { if (state.tab === "conditions" && !doc.conditions.length && bench.state.doc) solar.edit({ conditions: [newConditions("usual", "Usual conditions")] }); }, [state.tab]);
  // The key throws away all that a screen holds by itself (answers, open forms, checks) when another project is opened.
  return <div className="solar" key={project}><Tabs label="Solar" tabs={TABS} value={state.tab} onChange={(tab) => solar.set({ tab })} />
    {state.tab === "place" ? <Place /> : state.tab === "equipment" ? <Equipment /> : state.tab === "plan" ? <Plan /> : state.tab === "conditions" ? <Conditions /> : state.tab === "operation" ? <Operation /> : <Studies />}</div>;
}
