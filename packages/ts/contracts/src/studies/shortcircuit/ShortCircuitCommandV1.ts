// Generated from versioned repository contract.

export interface ShortCircuitCommandV1 {
  schema_version: "1.0.0";
  id: string;
  method: "classical_no_load" | "iec60909";
  fault_type: "three_phase" | "phase_to_phase" | "phase_to_earth" | "two_phase_to_earth";
  case: "max" | "min";
  /**
   * Voltage before the fault, per unit of the nominal voltage. Classical method only; IEC 60909 uses its factor c
   */
  voltage_pu?: number;
  /**
   * null means every terminal in the study
   */
  terminal_ids: [string, ...string[]] | null;
  fault_r_ohm?: number;
  fault_x_ohm?: number;
  /**
   * IEC 60909: voltage tolerance of low-voltage networks, which decides c
   */
  lv_tolerance_percent?: 6 | 10;
  /**
   * IEC 60909: largest voltage factor used in the impedance corrections of low-voltage networks. 1.05 gives the higher current. Left out: the c of lv_tolerance_percent
   */
  lv_correction_c_max?: 1.05 | 1.1;
  /**
   * IEC 60909: minimum time delay of the breaker
   */
  t_min_s?: 0.02 | 0.05 | 0.1 | 0.25;
  /**
   * IEC 60909: duration of the short circuit for the thermal current
   */
  duration_s?: number;
}
