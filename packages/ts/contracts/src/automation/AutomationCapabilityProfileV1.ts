// Generated from versioned repository contract.

/**
 * CC-22 named list of what a controller language supports and how the open points behave. Anything not listed is refused when the program is built.
 */
export interface AutomationCapabilityProfileV1 {
  schema_version: "1.0.0";
  profile_id: string;
  version: string;
  status: "draft" | "released";
  /**
   * @minItems 1
   * @maxItems 4
   */
  languages: ["st"] | ["st", "st"] | ["st", "st", "st"] | ["st", "st", "st", "st"];
  /**
   * @maxItems 64
   */
  types: string[];
  /**
   * @maxItems 4
   */
  derived_types:
    | []
    | ["alias" | "array" | "enumeration" | "structure"]
    | ["alias" | "array" | "enumeration" | "structure", "alias" | "array" | "enumeration" | "structure"]
    | [
        "alias" | "array" | "enumeration" | "structure",
        "alias" | "array" | "enumeration" | "structure",
        "alias" | "array" | "enumeration" | "structure"
      ]
    | [
        "alias" | "array" | "enumeration" | "structure",
        "alias" | "array" | "enumeration" | "structure",
        "alias" | "array" | "enumeration" | "structure",
        "alias" | "array" | "enumeration" | "structure"
      ];
  /**
   * @maxItems 64
   */
  statements: string[];
  /**
   * @maxItems 64
   */
  operators: string[];
  /**
   * @minItems 1
   * @maxItems 3
   */
  program_unit_kinds:
    | ["program" | "function" | "function_block"]
    | ["program" | "function" | "function_block", "program" | "function" | "function_block"]
    | [
        "program" | "function" | "function_block",
        "program" | "function" | "function_block",
        "program" | "function" | "function_block"
      ];
  library: {
    library_id: string;
    version: string;
    /**
     * @maxItems 256
     */
    blocks: string[];
    /**
     * @maxItems 1024
     */
    functions: string[];
  };
  limits: {
    max_scans: number;
    max_nesting: number;
    max_expression_nesting: number;
    max_steps_per_scan: number | null;
  };
  semantics: {
    omitted_block_input: "default_value" | "previous_value";
    integer_overflow: "fault";
    real_not_finite: "fault";
    real_expression: "binary64_then_round_on_store" | "round_every_operation";
    real_to_integer: "not_offered" | "nearest_ties_to_even" | "nearest_ties_away_from_zero";
    timer_clock: "scan_time_at_call";
  };
  /**
   * @maxItems 64
   */
  notes: string[];
}

export const automationCapabilityProfileV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:automation:capability-profile",
  "title": "AutomationCapabilityProfileV1",
  "description": "CC-22 named list of what a controller language supports and how the open points behave. Anything not listed is refused when the program is built.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "profile_id",
    "version",
    "status",
    "languages",
    "types",
    "derived_types",
    "statements",
    "operators",
    "program_unit_kinds",
    "library",
    "limits",
    "semantics",
    "notes"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "profile_id": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200
    },
    "version": {
      "type": "string",
      "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$(?!\\n)"
    },
    "status": {
      "enum": [
        "draft",
        "released"
      ]
    },
    "languages": {
      "type": "array",
      "maxItems": 4,
      "items": {
        "enum": [
          "st"
        ]
      },
      "minItems": 1
    },
    "types": {
      "type": "array",
      "maxItems": 64,
      "uniqueItems": true,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      }
    },
    "derived_types": {
      "type": "array",
      "maxItems": 4,
      "items": {
        "enum": [
          "alias",
          "array",
          "enumeration",
          "structure"
        ]
      }
    },
    "statements": {
      "type": "array",
      "maxItems": 64,
      "uniqueItems": true,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      }
    },
    "operators": {
      "type": "array",
      "maxItems": 64,
      "uniqueItems": true,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      }
    },
    "program_unit_kinds": {
      "type": "array",
      "maxItems": 3,
      "items": {
        "enum": [
          "program",
          "function",
          "function_block"
        ]
      },
      "minItems": 1
    },
    "library": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "library_id",
        "version",
        "blocks",
        "functions"
      ],
      "properties": {
        "library_id": {
          "type": "string",
          "minLength": 1,
          "maxLength": 200
        },
        "version": {
          "type": "string",
          "minLength": 1,
          "maxLength": 200
        },
        "blocks": {
          "type": "array",
          "maxItems": 256,
          "uniqueItems": true,
          "items": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200
          }
        },
        "functions": {
          "type": "array",
          "maxItems": 1024,
          "uniqueItems": true,
          "items": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200
          }
        }
      }
    },
    "limits": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "max_scans",
        "max_nesting",
        "max_expression_nesting",
        "max_steps_per_scan"
      ],
      "properties": {
        "max_scans": {
          "type": "integer",
          "minimum": 1
        },
        "max_nesting": {
          "type": "integer",
          "minimum": 1
        },
        "max_expression_nesting": {
          "type": "integer",
          "minimum": 1
        },
        "max_steps_per_scan": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 1
        }
      }
    },
    "semantics": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "omitted_block_input",
        "integer_overflow",
        "real_not_finite",
        "real_expression",
        "real_to_integer",
        "timer_clock"
      ],
      "properties": {
        "omitted_block_input": {
          "enum": [
            "default_value",
            "previous_value"
          ]
        },
        "integer_overflow": {
          "const": "fault"
        },
        "real_not_finite": {
          "const": "fault"
        },
        "real_expression": {
          "enum": [
            "binary64_then_round_on_store",
            "round_every_operation"
          ]
        },
        "real_to_integer": {
          "enum": [
            "not_offered",
            "nearest_ties_to_even",
            "nearest_ties_away_from_zero"
          ]
        },
        "timer_clock": {
          "const": "scan_time_at_call"
        }
      }
    },
    "notes": {
      "type": "array",
      "maxItems": 64,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 2000
      }
    }
  }
} as const;
