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
      /**
       * Single points instead of a line
       */
      points?: boolean;
    }[];
    /**
     * Both axes have the same scale, as in an R-X diagram
     */
    equal?: boolean;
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
      /**
       * Relay, or differential zone; a zone has one row per end
       */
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
      stage: "phase" | "earth" | "zone_1" | "zone_2" | "zone_3" | "zone_4" | "zone_5" | "differential";
      relay_s: number;
      /**
       * Time at which the current has stopped, or null when the data sheet curve does not assure it
       */
      open_s: number | null;
      /**
       * No other relay stands between this one and the fault
       */
      nearest: boolean;
    }[];
    /**
     * Winding of the transformer that the fault is at
     */
    side?: ("hv" | "lv" | "tv") | null;
  }[];
}
