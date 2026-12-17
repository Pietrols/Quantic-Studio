// Generated from versioned repository contract.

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
