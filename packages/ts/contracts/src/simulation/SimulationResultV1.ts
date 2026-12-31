// Generated from versioned repository contract.

/**
 * CC-24 record of one simulation run. The waveforms are in a separate file with its own header.
 */
export interface SimulationResultV1 {
  schema_version: "1.0.0";
  model_id: string;
  study: "transient" | "operating_point" | "dc_sweep" | "ac" | "linearise" | "sweep" | "noise" | "fourier";
  status: "complete" | "partial" | "failed";
  /**
   * @maxItems 200
   */
  fidelity: string[];
  solver: {
    method: string;
    [k: string]: number | string | boolean | null;
  };
  reached_s?: number;
  waveforms?: null | string;
  values?: {
    [k: string]: unknown;
  };
  /**
   * @maxItems 100000
   */
  diagnostics: {
    code: string;
    message: string;
    severity: "error" | "warning" | "info";
    element_ref?: null | {
      element_type: string;
      element_id: string;
      field: string;
    };
  }[];
  /**
   * @maxItems 100000
   */
  working: {
    title: string;
    element?: string;
    equation: string;
    substituted: string;
    result: string;
    source?: string;
  }[];
  provenance: {
    solver_name: string;
    solver_version: string;
    input_hash_sha256: string;
    timestamp: string;
  };
}

export const simulationResultV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:simulation:result",
  "title": "SimulationResultV1",
  "description": "CC-24 record of one simulation run. The waveforms are in a separate file with its own header.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "model_id",
    "study",
    "status",
    "fidelity",
    "solver",
    "diagnostics",
    "working",
    "provenance"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "model_id": {
      "type": "string",
      "minLength": 1,
      "maxLength": 120,
      "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
    },
    "study": {
      "enum": [
        "transient",
        "operating_point",
        "dc_sweep",
        "ac",
        "linearise",
        "sweep",
        "noise",
        "fourier"
      ]
    },
    "status": {
      "enum": [
        "complete",
        "partial",
        "failed"
      ]
    },
    "fidelity": {
      "type": "array",
      "maxItems": 200,
      "items": {
        "type": "string",
        "minLength": 1
      }
    },
    "solver": {
      "type": "object",
      "required": [
        "method"
      ],
      "properties": {
        "method": {
          "type": "string"
        }
      },
      "additionalProperties": {
        "type": [
          "number",
          "string",
          "boolean",
          "null"
        ]
      }
    },
    "reached_s": {
      "type": "number"
    },
    "waveforms": {
      "anyOf": [
        {
          "type": "null"
        },
        {
          "type": "string"
        }
      ]
    },
    "values": {
      "type": "object",
      "additionalProperties": true
    },
    "diagnostics": {
      "type": "array",
      "maxItems": 100000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "code",
          "message",
          "severity"
        ],
        "properties": {
          "code": {
            "type": "string",
            "minLength": 1
          },
          "message": {
            "type": "string",
            "minLength": 1
          },
          "severity": {
            "enum": [
              "error",
              "warning",
              "info"
            ]
          },
          "element_ref": {
            "anyOf": [
              {
                "type": "null"
              },
              {
                "type": "object",
                "additionalProperties": false,
                "required": [
                  "element_type",
                  "element_id",
                  "field"
                ],
                "properties": {
                  "element_type": {
                    "type": "string"
                  },
                  "element_id": {
                    "type": "string"
                  },
                  "field": {
                    "type": "string"
                  }
                }
              }
            ]
          }
        }
      }
    },
    "working": {
      "type": "array",
      "maxItems": 100000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "title",
          "equation",
          "substituted",
          "result"
        ],
        "properties": {
          "title": {
            "type": "string"
          },
          "element": {
            "type": "string"
          },
          "equation": {
            "type": "string"
          },
          "substituted": {
            "type": "string"
          },
          "result": {
            "type": "string"
          },
          "source": {
            "type": "string"
          }
        }
      }
    },
    "provenance": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "solver_name",
        "solver_version",
        "input_hash_sha256",
        "timestamp"
      ],
      "properties": {
        "solver_name": {
          "type": "string",
          "minLength": 1
        },
        "solver_version": {
          "type": "string",
          "minLength": 1
        },
        "input_hash_sha256": {
          "type": "string",
          "minLength": 1
        },
        "timestamp": {
          "type": "string",
          "minLength": 1
        }
      }
    }
  }
} as const;
