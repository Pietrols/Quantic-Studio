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
}
