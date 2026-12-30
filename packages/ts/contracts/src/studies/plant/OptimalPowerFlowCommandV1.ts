// Generated from versioned repository contract.

export interface OptimalPowerFlowCommandV1 {
  schema_version: "1.0.0";
  study: "optimal_power_flow";
  id: string;
  /**
   * Cheapest generation, or smallest losses
   */
  objective: "cost" | "losses";
  /**
   * Every source that is not listed keeps its schedule
   *
   * @minItems 1
   */
  sources: [
    {
      /**
       * Grid, generator or static generator that may be dispatched
       */
      element_id: string;
      p_min_mw: number;
      p_max_mw: number;
      q_min_mvar: number;
      q_max_mvar: number;
      /**
       * Money per MW2 and hour
       */
      cost_quadratic: number;
      /**
       * Money per MWh
       */
      cost_linear: number;
    },
    ...{
      /**
       * Grid, generator or static generator that may be dispatched
       */
      element_id: string;
      p_min_mw: number;
      p_max_mw: number;
      q_min_mvar: number;
      q_max_mvar: number;
      /**
       * Money per MW2 and hour
       */
      cost_quadratic: number;
      /**
       * Money per MWh
       */
      cost_linear: number;
    }[]
  ];
  /**
   * Used where a terminal has no limit of its own
   */
  v_min_pu: number;
  /**
   * Used where a terminal has no limit of its own
   */
  v_max_pu: number;
  /**
   * Largest current in rated lines and transformers, or null for no limit
   */
  loading_percent: number | null;
}

export const optimalPowerFlowCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:optimal-power-flow-command",
  "title": "OptimalPowerFlowCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "optimal_power_flow"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "objective": {
      "enum": [
        "cost",
        "losses"
      ],
      "description": "Cheapest generation, or smallest losses"
    },
    "sources": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "element_id": {
            "type": "string",
            "minLength": 1,
            "description": "Grid, generator or static generator that may be dispatched"
          },
          "p_min_mw": {
            "type": "number"
          },
          "p_max_mw": {
            "type": "number"
          },
          "q_min_mvar": {
            "type": "number"
          },
          "q_max_mvar": {
            "type": "number"
          },
          "cost_quadratic": {
            "type": "number",
            "minimum": 0,
            "description": "Money per MW2 and hour"
          },
          "cost_linear": {
            "type": "number",
            "description": "Money per MWh"
          }
        },
        "required": [
          "element_id",
          "p_min_mw",
          "p_max_mw",
          "q_min_mvar",
          "q_max_mvar",
          "cost_quadratic",
          "cost_linear"
        ]
      },
      "minItems": 1,
      "description": "Every source that is not listed keeps its schedule"
    },
    "v_min_pu": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Used where a terminal has no limit of its own"
    },
    "v_max_pu": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Used where a terminal has no limit of its own"
    },
    "loading_percent": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Largest current in rated lines and transformers, or null for no limit"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "objective",
    "sources",
    "v_min_pu",
    "v_max_pu",
    "loading_percent"
  ]
} as const;
