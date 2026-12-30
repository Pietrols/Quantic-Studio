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
  /**
   * Lines with their impedance matrix, earth wires already eliminated. They replace the series data of the line; all other lines are alike in every phase
   */
  untransposed_lines?: {
    line_id: string;
    /**
     * Phase a with its earth return, resistance
     */
    r_aa_ohm_per_km: number;
    /**
     * Phase a with its earth return, reactance
     */
    x_aa_ohm_per_km: number;
    /**
     * Phase b with its earth return, resistance
     */
    r_bb_ohm_per_km: number;
    /**
     * Phase b with its earth return, reactance
     */
    x_bb_ohm_per_km: number;
    /**
     * Phase c with its earth return, resistance
     */
    r_cc_ohm_per_km: number;
    /**
     * Phase c with its earth return, reactance
     */
    x_cc_ohm_per_km: number;
    /**
     * Between phases a and b, resistance
     */
    r_ab_ohm_per_km: number;
    /**
     * Between phases a and b, reactance
     */
    x_ab_ohm_per_km: number;
    /**
     * Between phases b and c, resistance
     */
    r_bc_ohm_per_km: number;
    /**
     * Between phases b and c, reactance
     */
    x_bc_ohm_per_km: number;
    /**
     * Between phases c and a, resistance
     */
    r_ca_ohm_per_km: number;
    /**
     * Between phases c and a, reactance
     */
    x_ca_ohm_per_km: number;
  }[];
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
    },
    "untransposed_lines": {
      "type": "array",
      "description": "Lines with their impedance matrix, earth wires already eliminated. They replace the series data of the line; all other lines are alike in every phase",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "line_id": {
            "type": "string",
            "minLength": 1
          },
          "r_aa_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Phase a with its earth return, resistance"
          },
          "x_aa_ohm_per_km": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Phase a with its earth return, reactance"
          },
          "r_bb_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Phase b with its earth return, resistance"
          },
          "x_bb_ohm_per_km": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Phase b with its earth return, reactance"
          },
          "r_cc_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Phase c with its earth return, resistance"
          },
          "x_cc_ohm_per_km": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Phase c with its earth return, reactance"
          },
          "r_ab_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Between phases a and b, resistance"
          },
          "x_ab_ohm_per_km": {
            "type": "number",
            "description": "Between phases a and b, reactance"
          },
          "r_bc_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Between phases b and c, resistance"
          },
          "x_bc_ohm_per_km": {
            "type": "number",
            "description": "Between phases b and c, reactance"
          },
          "r_ca_ohm_per_km": {
            "type": "number",
            "minimum": 0,
            "description": "Between phases c and a, resistance"
          },
          "x_ca_ohm_per_km": {
            "type": "number",
            "description": "Between phases c and a, reactance"
          }
        },
        "required": [
          "line_id",
          "r_aa_ohm_per_km",
          "x_aa_ohm_per_km",
          "r_bb_ohm_per_km",
          "x_bb_ohm_per_km",
          "r_cc_ohm_per_km",
          "x_cc_ohm_per_km",
          "r_ab_ohm_per_km",
          "x_ab_ohm_per_km",
          "r_bc_ohm_per_km",
          "x_bc_ohm_per_km",
          "r_ca_ohm_per_km",
          "x_ca_ohm_per_km"
        ]
      }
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
