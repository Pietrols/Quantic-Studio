// Generated from versioned repository contract.

export interface StudyResultV1 {
  schema_version: "1.0.0";
  study:
    | "motor_starting"
    | "harmonic"
    | "protection"
    | "arc_flash"
    | "ansi_duty"
    | "voltage_stability"
    | "unbalanced_load_flow"
    | "transient_stability"
    | "optimal_power_flow"
    | "capacitor_placement"
    | "battery_sizing";
  network_id: string;
  command_id: string;
  scenario_id: string | null;
  method: string;
  status: "completed" | "not_converged";
  summary: {
    label: string;
    value: number | string | null;
    unit: string;
    digits: number;
  }[];
  tables: {
    title: string;
    note: string;
    /**
     * @minItems 1
     */
    columns: [
      {
        label: string;
        unit: string;
        digits: number;
      },
      ...{
        label: string;
        unit: string;
        digits: number;
      }[]
    ];
    rows: {
      element_id: string | null;
      cells: (number | string | null)[];
    }[];
  }[];
  charts: {
    title: string;
    x: {
      label: string;
      unit: string;
      log: boolean;
    };
    y: {
      label: string;
      unit: string;
      log: boolean;
    };
    series: {
      name: string;
      x: number[];
      y: number[];
    }[];
  }[];
  limits_checked: boolean;
  violations: {
    element_id: string;
    kind: string;
    value: number | null;
    limit: number;
    unit: string;
  }[];
  working: string[];
  assumptions: string[];
  messages: string[];
  provenance: {
    engine: string;
    engine_version: string;
    input_hash_sha256: string;
  };
  /**
   * Protection study only: what the relays do for each fault
   */
  relay_operations?: {
    fault_id: string;
    name: string;
    element_id: string;
    position_percent: number | null;
    fault_type: "three_phase" | "phase_to_phase" | "phase_to_earth" | "two_phase_to_earth";
    verdict: "selective" | "margin_short" | "not_selective" | "not_cleared" | "no_current";
    fault_ka: number | null;
    cleared_s: number | null;
    trips: {
      device_id: string;
      element_id: string;
      side: string;
      /**
       * 1 opens for this fault, 2 opens when the relays of order 1 fail, and so on
       */
      order: number;
      /**
       * Element of the relay that trips
       */
      stage: "phase" | "earth";
      relay_s: number;
      open_s: number;
      /**
       * No other relay stands between this one and the fault
       */
      nearest: boolean;
    }[];
  }[];
}
