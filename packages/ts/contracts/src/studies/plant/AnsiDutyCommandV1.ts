// Generated from versioned repository contract.

export interface AnsiDutyCommandV1 {
  schema_version: "1.0.0";
  study: "ansi_duty";
  id: string;
  /**
   * Voltage before the fault, per unit of nominal
   */
  voltage_pu: number;
  /**
   * Duties are always calculated for the largest current
   */
  case: "max";
  /**
   * Null: every terminal
   */
  terminal_ids: [string, ...string[]] | null;
  /**
   * Rated interrupting time of breakers above 1 kV, in cycles
   */
  breaker_cycles: 2 | 3 | 5 | 8;
  /**
   * For elements that stand for a group of motors
   */
  motor_classes: {
    motor_id: string;
    /**
     * Overrides the class that follows from rating and speed
     */
    size: "large" | "medium" | "small";
  }[];
  breakers: {
    name: string;
    terminal_id: string;
    /**
     * Symmetrical interrupting rating at this voltage
     */
    interrupting_ka: number;
    /**
     * Close and latch rating as peak, above 1 kV
     */
    close_latch_peak_ka: number | null;
    /**
     * Decides the test circuit of a breaker up to 1 kV
     */
    low_voltage_kind: ("power" | "molded_above_20ka" | "molded_10_to_20ka" | "molded_below_10ka") | null;
  }[];
}

export const ansiDutyCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:ansi-duty-command",
  "title": "AnsiDutyCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "ansi_duty"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "voltage_pu": {
      "type": "number",
      "exclusiveMinimum": 0,
      "default": 1,
      "description": "Voltage before the fault, per unit of nominal"
    },
    "case": {
      "const": "max",
      "description": "Duties are always calculated for the largest current"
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
      "description": "Null: every terminal"
    },
    "breaker_cycles": {
      "enum": [
        2,
        3,
        5,
        8
      ],
      "description": "Rated interrupting time of breakers above 1 kV, in cycles"
    },
    "motor_classes": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "motor_id": {
            "type": "string",
            "minLength": 1
          },
          "size": {
            "enum": [
              "large",
              "medium",
              "small"
            ],
            "description": "Overrides the class that follows from rating and speed"
          }
        },
        "required": [
          "motor_id",
          "size"
        ]
      },
      "description": "For elements that stand for a group of motors"
    },
    "breakers": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "name": {
            "type": "string",
            "minLength": 1
          },
          "terminal_id": {
            "type": "string",
            "minLength": 1
          },
          "interrupting_ka": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Symmetrical interrupting rating at this voltage"
          },
          "close_latch_peak_ka": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Close and latch rating as peak, above 1 kV"
          },
          "low_voltage_kind": {
            "anyOf": [
              {
                "enum": [
                  "power",
                  "molded_above_20ka",
                  "molded_10_to_20ka",
                  "molded_below_10ka"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Decides the test circuit of a breaker up to 1 kV"
          }
        },
        "required": [
          "name",
          "terminal_id",
          "interrupting_ka",
          "close_latch_peak_ka",
          "low_voltage_kind"
        ]
      }
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "voltage_pu",
    "case",
    "terminal_ids",
    "breaker_cycles",
    "motor_classes",
    "breakers"
  ]
} as const;
