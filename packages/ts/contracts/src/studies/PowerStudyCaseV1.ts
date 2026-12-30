// Generated from versioned repository contract.

export interface PowerStudyCaseV1 {
  schema_version: "1.0.0";
  id: string;
  name: string;
  /**
   * @minItems 1
   */
  grid_ids: [string, ...string[]];
  scenario_id: string | null;
  command_ids: string[];
  study_time?: string;
  result_box_template_id?: string;
}
