// Generated from versioned repository contract.

export type StudyRunEnvelopeV1 = {
  [k: string]: unknown;
} & {
  schema_version: "1.0.0";
  run_id: string;
  project_id: string;
  model_revision: string;
  study_case_id: string;
  command_id: string;
  input_hash: string;
  engine: string;
  engine_version: string;
  lifecycle: "queued" | "running" | "completed" | "failed" | "cancelled";
  /**
   * partial: every part with supply is solved, and another part has no supply
   */
  convergence: "not_evaluated" | "converged" | "not_converged" | "partial";
  limit_assessment: "not_evaluated" | "passed" | "violated";
  diagnostics: {}[];
  trace_ref: string | null;
  valid_result: boolean;
};
