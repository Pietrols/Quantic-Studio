// Generated from versioned repository contract.

export interface ContingencyCommandV1 {
  schema_version: "1.0.0";
  id: string;
  load_flow: LoadFlowCommandV1;
  /**
   * Take every in-service element of these classes out, one at a time.
   */
  n_minus_1: (
    "lines" | "transformers_2w" | "transformers_3w" | "series_reactors" | "synchronous_machines" | "static_generators"
  )[];
  /**
   * Named outages of one or more elements at the same time.
   */
  groups: {
    id: string;
    /**
     * @minItems 1
     */
    element_ids: [string, ...string[]];
  }[];
  /**
   * Branches and terminals to check; null means all.
   */
  monitored_element_ids?: string[] | null;
  /**
   * Terminal voltage limits stored in the network take priority over the band here.
   */
  limits: {
    loading_percent: number;
    v_min_pu: number;
    v_max_pu: number;
  };
  screening: "full_ac" | "dc_screen_then_ac";
  /**
   * How many top-ranked contingencies get a full AC solution after DC screening.
   */
  ac_count?: number;
}
export interface LoadFlowCommandV1 {
  schema_version: "1.0.0";
  id: string;
  method:
    | "ac_newton_raphson"
    | "ac_newton_raphson_current"
    | "ac_gauss_seidel"
    | "ac_fast_decoupled_xb"
    | "ac_fast_decoupled_bx"
    | "dc";
  initialization: "flat_start" | "from_previous";
  /**
   * PLAN.md WP-3.5, step 3
   */
  tolerance_mva?: number;
  /**
   * PLAN.md WP-3.5, step 3
   */
  max_iterations_inner?: number;
  /**
   * PLAN.md WP-3.5, step 3
   */
  max_iterations_outer?: number;
  consider_q_limits: boolean;
  automatic_tap_adjustment: "off" | "stepped" | "continuous";
  automatic_shunt_adjustment: boolean;
  load_voltage_dependency: boolean;
  distributed_slack: "none" | "by_generation" | "by_load";
  /**
   * PLAN.md WP-3.5, step 3
   */
  gs_acceleration?: number;
  /**
   * PLAN.md WP-3.5, step 3
   */
  fd_angle_cap_rad?: number;
  /**
   * PLAN.md WP-3.5, step 3
   */
  fd_voltage_cap_pu?: number;
  /**
   * PLAN.md WP-3.5, step 3
   */
  nr_max_voltage_step_pu?: number | null;
}
