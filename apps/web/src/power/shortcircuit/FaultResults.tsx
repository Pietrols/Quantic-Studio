import { useState } from "react";
import { format } from "../preferences";
import { Table } from "../results/Results";
import { bench, useBench } from "../store";
import { FAULT_TYPES } from "./ShortCircuitDialog";

const ohms = (z: { r_ohm: number; x_ohm: number } | null) => (z ? `${format(z.r_ohm, 4)} ${z.x_ohm < 0 ? "-" : "+"} j${format(Math.abs(z.x_ohm), 4)}` : "-");
const CHECKS: Record<string, string> = { making: "Making, peak", breaking: "Breaking", short_time: "Short-time" };
const phasor = (p: { magnitude: number; degree: number }) => `${format(p.magnitude, 4)} at ${format(p.degree, 1)}`;

/** Fault currents of every place, then the details of one of them. */
export function FaultResults({ result }: { result: Record<string, any> }) {
  const { state } = useBench(), [chosen, setChosen] = useState<string>("");
  const earth = result.fault_type.endsWith("earth"), balanced = result.fault_type === "three_phase", iec = result.method === "iec60909", faults = result.faults as any[];
  const marked = state.selection.find((id) => faults.some((f) => f.terminal_id === id));
  const fault = faults.find((f) => f.terminal_id === (marked ?? chosen)) ?? faults[0];
  return (
    <div className="page">
      <p><b>{FAULT_TYPES[result.fault_type]} fault, {result.case === "max" ? "maximum" : "minimum"} current</b>, {iec ? `IEC 60909, minimum time delay ${result.iec_settings.t_min_s} s, duration ${result.iec_settings.duration_s} s` : `classical method at ${result.voltage_pu} pu, not an IEC 60909 study`}, scenario {result.scenario_id ?? "base data"}.</p>
      <Table caption="Fault currents" head={["Terminal", "U (kV)", "Ik (kA)", ...(earth ? ["Earth current 3 I0 (kA)"] : balanced ? ["Sk (MVA)"] : []), "Z1 (ohm)", ...(balanced ? [] : ["Z2 (ohm)"]), ...(earth ? ["Z0 (ohm)"] : [])]}
        rows={faults.map((f) => ({ id: f.terminal_id, cells: f.status !== "solved" ? [f.terminal_id, format(f.nominal_kv, 2), "no source"] : [f.terminal_id, format(f.nominal_kv, 2), format(f.ik_ka, 3), ...(earth ? [format(f.ik_earth_ka, 4)] : balanced ? [format(f.sk_mva, 1)] : []), ohms(f.z1), ...(balanced ? [] : [ohms(f.z2)]), ...(earth ? [f.z0 ? ohms(f.z0) : "no path to earth"] : [])] }))} />
      {iec && <><Table caption="Currents for equipment selection (kA)" head={["Terminal", "c", "Initial Ik''", "Peak ip", "Breaking Ib", "Steady-state Ik", "Thermal Ith", "kappa", "Near generator or motors"]}
          rows={faults.filter((f) => f.iec).map((f) => ({ id: f.terminal_id, cells: [f.terminal_id, format(f.iec.c, 2), format(f.ik_ka, 3), format(f.iec.ip_ka, 3), format(f.iec.ib_ka, 3), format(f.iec.ik_steady_ka, 3), format(f.iec.ith_ka, 3), format(f.iec.kappa, 3), f.iec.near_generator ? "yes" : "no"] }))} />
        <p className="note">A dash means not available, never zero.</p>{fault?.iec?.unavailable.map((u: any) => <p key={u.field + u.reason} className="note">{fault.terminal_id}: {u.reason}.</p>)}</>}
      {result.equipment_checks?.length > 0 && <><Table caption="Switch ratings" head={["Switch", "At terminal", "Check", "Duty (kA)", "Allowed (kA)", "Used (%)", "Verdict", "Basis"]}
          rows={result.equipment_checks.map((c: any) => ({ id: c.element_id, cells: [c.element_id, c.terminal_id, CHECKS[c.check]!, format(c.duty_ka, 3), format(c.rating_ka, 3), format(c.used_percent, 1), c.sufficient ? "sufficient" : "TOO SMALL", c.note] }))} />
        <p className="note">Each switch is judged by the whole current of its busbar. The current through one switch can be smaller.</p></>}
      {fault && <>
        <label className="pick">Details of the fault at <select value={fault.terminal_id} onChange={(e) => { setChosen(e.target.value); bench.select([e.target.value], true); }}>{faults.map((f) => <option key={f.terminal_id}>{f.terminal_id}</option>)}</select></label>
        {fault.status === "solved" ? <>
          <Table caption="Contributions into the fault (kA, degrees)" head={["Element", "Side", "Phase a", "Phase b", "Phase c", "Earth 3 I0"]} rows={[...fault.contributions.map((c: any) => ({ id: c.element_id, cells: [c.element_id, c.side, phasor(c.currents.i_a), phasor(c.currents.i_b), phasor(c.currents.i_c), phasor(c.currents.earth)] })),
            { cells: ["Sum at the fault", "", phasor(fault.currents.i_a), phasor(fault.currents.i_b), phasor(fault.currents.i_c), phasor(fault.currents.earth)] }]} />
          <p className="note">The sum adds phasors. Magnitudes alone add up only when the angles agree.</p>
          <Table caption="Phase-to-earth voltages during the fault (pu)" head={["Terminal", "Phase a", "Phase b", "Phase c"]} rows={fault.remaining_voltages.map((v: any) => ({ id: v.terminal_id, cells: [v.terminal_id, format(v.va_pu, 3), format(v.vb_pu, 3), format(v.vc_pu, 3)] }))} />
          <h3>Working</h3><p className="sum">{fault.working.equation}</p>
          <Table caption="Values used, per unit" head={["Quantity", "Value"]} rows={[["V", format(fault.working.voltage_pu, 5)], ["Z1", pair(fault.working.z1_pu)], ["Z2", pair(fault.working.z2_pu)], ["Z0", pair(fault.working.z0_pu)], ["Zf", pair(fault.working.zf_pu)], ["I1", format(fault.working.i1_pu, 5)], ["Base current (kA)", format(fault.working.base_ka, 5)], ["I1 (kA) = I1 (pu) x base", format(fault.sequence_currents.i1.magnitude, 5)]].map((cells) => ({ cells }))} />
          {result.factors.length > 0 && <Table caption="Impedances multiplied before the calculation" head={["Element", "Factor", "Value"]} rows={result.factors.map((f: any) => ({ id: f.element_id, cells: [f.element_id, f.factor, format(f.value, 4)] }))} />}
        </> : <p>No source reaches this terminal, so there is no current to give.</p>}</>}
      <h3>Assumptions</h3><ul>{result.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}
const pair = (z: [number, number] | null) => (z ? `${format(z[0], 5)} ${z[1] < 0 ? "-" : "+"} j${format(Math.abs(z[1]), 5)}` : "not used");
