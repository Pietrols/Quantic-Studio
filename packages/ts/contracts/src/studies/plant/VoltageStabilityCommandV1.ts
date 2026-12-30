// Generated from versioned repository contract.

export interface VoltageStabilityCommandV1 {
  schema_version: "1.0.0";
  study: "voltage_stability";
  id: string;
  /**
   * Loads that grow together at constant power factor; null: all loads
   */
  load_ids: [string, ...string[]] | null;
  /**
   * Who covers the growth: the reference source, or every generator in proportion to its schedule
   */
  generation: "slack" | "proportional";
  /**
   * Machines stop holding their voltage at Qmin or Qmax
   */
  consider_q_limits: boolean;
  /**
   * Terminals drawn in the chart; null: the five weakest
   */
  terminal_ids: [string, ...string[]] | null;
  /**
   * Smallest load growth that must still be possible, or null
   */
  margin_percent: number | null;
}

export const voltageStabilityCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:voltage-stability-command",
  "title": "VoltageStabilityCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "voltage_stability"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "load_ids": {
      "anyOf": [
        {
          "type": "array",
          "items": {
            "type": "string",
            "minLength": 1
          },
          "minItems": 1
        },
        {
          "type": "null"
        }
      ],
      "description": "Loads that grow together at constant power factor; null: all loads"
    },
    "generation": {
      "enum": [
        "slack",
        "proportional"
      ],
      "description": "Who covers the growth: the reference source, or every generator in proportion to its schedule"
    },
    "consider_q_limits": {
      "type": "boolean",
      "description": "Machines stop holding their voltage at Qmin or Qmax"
    },
    "terminal_ids": {
      "anyOf": [
        {
          "type": "array",
          "items": {
            "type": "string",
            "minLength": 1
          },
          "minItems": 1
        },
        {
          "type": "null"
        }
      ],
      "description": "Terminals drawn in the chart; null: the five weakest"
    },
    "margin_percent": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Smallest load growth that must still be possible, or null"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "load_ids",
    "generation",
    "consider_q_limits",
    "terminal_ids",
    "margin_percent"
  ]
} as const;
