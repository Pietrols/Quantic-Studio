// Generated from versioned repository contract.

/**
 * Resistance and reactance
 *
 * @minItems 2
 * @maxItems 2
 */
export type Pair = [number, number];

export interface ShortCircuitResultV1 {
  schema_version: "1.0.0";
  command_id: string;
  network_id: string;
  scenario_id: string | null;
  method: "classical_no_load" | "iec60909";
  fault_type: "three_phase" | "phase_to_phase" | "phase_to_earth" | "two_phase_to_earth";
  case: "max" | "min";
  voltage_pu: number | null;
  fault_r_ohm: number;
  fault_x_ohm: number;
  status: "completed" | "partial";
  faults: {
    terminal_id: string;
    status: "solved" | "no_source";
    nominal_kv: number;
    /**
     * Largest phase current at the fault
     */
    ik_ka: number | null;
    ik_earth_ka: number | null;
    /**
     * Three-phase faults only
     */
    sk_mva: number | null;
    currents: Currents | null;
    sequence_currents: {
      i1: Phasor;
      i2: Phasor;
      i0: Phasor;
    } | null;
    z1: Impedance | null;
    z2: Impedance | null;
    /**
     * null when no path to earth exists, or when the fault type does not use it
     */
    z0: Impedance | null;
    contributions: Contribution[];
    sources: {
      element_id: string;
      terminal_id: string;
      currents: Currents;
    }[];
    /**
     * Phase-to-earth voltages during the fault, per unit of the nominal phase voltage
     */
    remaining_voltages: {
      terminal_id: string;
      va_pu: number;
      vb_pu: number;
      vc_pu: number;
    }[];
    working: {
      equation: string;
      voltage_pu: number;
      base_mva: number;
      base_kv: number;
      base_ka: number;
      z1_pu: Pair;
      z2_pu: Pair | null;
      z0_pu: Pair | null;
      zf_pu: Pair;
      i1_pu: number;
    } | null;
    iec: {
      c: number;
      rx_ratio: number;
      kappa: number;
      ip_ka: number;
      near_generator: boolean;
      ib_ka: number | null;
      ik_steady_ka: number | null;
      m: number;
      n: number;
      ith_ka: number;
      unavailable: {
        field: string;
        reason: string;
      }[];
    } | null;
  }[];
  assumptions: string[];
  provenance: {
    engine: string;
    engine_version: string;
    input_hash_sha256: string;
  };
  iec_settings: {
    lv_tolerance_percent: 6 | 10;
    t_min_s: number;
    duration_s: number;
    lv_correction_c_max?: number | null;
  } | null;
  /**
   * Impedance correction factors that were applied
   */
  factors: {
    element_id: string;
    factor: string;
    value: number;
  }[];
  /**
   * Ratings of switches against the largest current at their terminals. IEC 60909, maximum three-phase faults
   */
  equipment_checks?: {
    element_id: string;
    terminal_id: string;
    check: "making" | "breaking" | "short_time";
    duty_ka: number;
    rating_ka: number;
    used_percent: number;
    sufficient: boolean;
    note: string;
  }[];
}
export interface Currents {
  i_a: Phasor;
  i_b: Phasor;
  i_c: Phasor;
  earth: Phasor1;
}
export interface Phasor {
  magnitude: number;
  degree: number;
}
/**
 * 3 I0 in kA
 */
export interface Phasor1 {
  magnitude: number;
  degree: number;
}
export interface Impedance {
  r_ohm: number;
  x_ohm: number;
}
/**
 * Current in kA from the element into the faulted terminal
 */
export interface Contribution {
  element_id: string;
  side: string;
  currents: Currents;
}
