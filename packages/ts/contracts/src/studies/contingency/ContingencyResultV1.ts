// Generated from versioned repository contract.

export interface ContingencyResultV1 {
  schema_version: "1.0.0";
  command_id: string;
  network_id: string;
  status: "completed" | "base_case_failed";
  screening: "full_ac" | "dc_screen_then_ac";
  base_case: {
    status: string;
    violations: Violation[];
    diagnostics: string[];
  };
  /**
   * Most severe first. Elements that were not solved with AC say so and carry no violations.
   */
  contingencies: {
    id: string;
    /**
     * @minItems 1
     */
    element_ids: [string, ...string[]];
    evaluation: "full_ac" | "not_evaluated";
    status: string;
    dc_worst_loading_percent: number | null;
    worst_loading_percent: number | null;
    unsupplied_terminal_ids: string[];
    unsupplied_load_mw: number;
    violations: Violation[];
    diagnostics: string[];
  }[];
  provenance: {
    engine: string;
    engine_version: string;
    input_hash_sha256: string;
  };
}
export interface Violation {
  kind: "overload" | "undervoltage" | "overvoltage" | "no_supply";
  element_id: string;
  value: number;
  limit: number;
  unit: "percent" | "pu" | "MW";
  base_value: number | null;
}
