// Generated from versioned repository contract.

export interface UnbalancedLoadFlowCommandV1 {
  schema_version: "1.0.0";
  study: "unbalanced_load_flow";
  id: string;
  /**
   * Loads that are not listed are balanced and connected in delta
   */
  phase_loads: {
    load_id: string;
    /**
     * Star: phase to neutral, needs an earthed neutral. Delta: phase to phase
     */
    connection: "star" | "delta";
    /**
     * Phase a, or a to b in delta
     */
    share_a_percent: number;
    /**
     * Phase b, or b to c in delta
     */
    share_b_percent: number;
    /**
     * Phase c, or c to a in delta
     */
    share_c_percent: number;
  }[];
  /**
   * Largest negative over positive-sequence voltage allowed, or null
   */
  max_unbalance_percent: number | null;
}

export const unbalancedLoadFlowCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:unbalanced-load-flow-command",
  "title": "UnbalancedLoadFlowCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "unbalanced_load_flow"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "phase_loads": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "load_id": {
            "type": "string",
            "minLength": 1
          },
          "connection": {
            "enum": [
              "star",
              "delta"
            ],
            "description": "Star: phase to neutral, needs an earthed neutral. Delta: phase to phase"
          },
          "share_a_percent": {
            "type": "number",
            "minimum": 0,
            "maximum": 100,
            "description": "Phase a, or a to b in delta"
          },
          "share_b_percent": {
            "type": "number",
            "minimum": 0,
            "maximum": 100,
            "description": "Phase b, or b to c in delta"
          },
          "share_c_percent": {
            "type": "number",
            "minimum": 0,
            "maximum": 100,
            "description": "Phase c, or c to a in delta"
          }
        },
        "required": [
          "load_id",
          "connection",
          "share_a_percent",
          "share_b_percent",
          "share_c_percent"
        ]
      },
      "description": "Loads that are not listed are balanced and connected in delta"
    },
    "max_unbalance_percent": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Largest negative over positive-sequence voltage allowed, or null"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "phase_loads",
    "max_unbalance_percent"
  ]
} as const;
