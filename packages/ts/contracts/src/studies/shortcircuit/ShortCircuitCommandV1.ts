// Generated from versioned repository contract.

export interface ShortCircuitCommandV1 {
  schema_version: "1.0.0";
  id: string;
  method: "classical_no_load";
  fault_type: "three_phase" | "phase_to_phase" | "phase_to_earth" | "two_phase_to_earth";
  case: "max" | "min";
  /**
   * Voltage before the fault, per unit of the nominal voltage
   */
  voltage_pu: number;
  /**
   * null means every terminal in the study
   */
  terminal_ids: [string, ...string[]] | null;
  fault_r_ohm?: number;
  fault_x_ohm?: number;
}
