// Generated from versioned repository contract.

export interface HarmonicCommandV1 {
  schema_version: "1.0.0";
  study: "harmonic";
  id: string;
  /**
   * May be empty for a frequency scan only
   */
  sources: {
    /**
     * Load that draws the distorted current
     */
    load_id: string;
    /**
     * @minItems 1
     */
    spectrum: [
      {
        order: number;
        /**
         * Percent of the fundamental current
         */
        percent: number;
        /**
         * Phase of the harmonic when the fundamental current is at zero
         */
        angle_degree: number;
      },
      ...{
        order: number;
        /**
         * Percent of the fundamental current
         */
        percent: number;
        /**
         * Phase of the harmonic when the fundamental current is at zero
         */
        angle_degree: number;
      }[]
    ];
  }[];
  /**
   * Fault level that gives the grid impedance; motors are left out at the minimum
   */
  grid_level: "max" | "min";
  /**
   * Damping by the other loads: R and X in parallel, or none
   */
  load_model: "parallel" | "none";
  scan_terminal_ids: string[];
  /**
   * Harmonic order
   */
  scan_from: number;
  /**
   * Harmonic order
   */
  scan_to: number;
  /**
   * Harmonic order
   */
  scan_step: number;
  /**
   * Largest voltage distortion allowed, or null
   */
  thd_limit_percent: number | null;
}

export const harmonicCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:harmonic-command",
  "title": "HarmonicCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "harmonic"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "sources": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "load_id": {
            "type": "string",
            "minLength": 1,
            "description": "Load that draws the distorted current"
          },
          "spectrum": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "properties": {
                "order": {
                  "type": "integer",
                  "minimum": 2
                },
                "percent": {
                  "type": "number",
                  "minimum": 0,
                  "description": "Percent of the fundamental current"
                },
                "angle_degree": {
                  "type": "number",
                  "description": "Phase of the harmonic when the fundamental current is at zero"
                }
              },
              "required": [
                "order",
                "percent",
                "angle_degree"
              ]
            },
            "minItems": 1
          }
        },
        "required": [
          "load_id",
          "spectrum"
        ]
      },
      "description": "May be empty for a frequency scan only"
    },
    "grid_level": {
      "enum": [
        "max",
        "min"
      ],
      "description": "Fault level that gives the grid impedance; motors are left out at the minimum"
    },
    "load_model": {
      "enum": [
        "parallel",
        "none"
      ],
      "description": "Damping by the other loads: R and X in parallel, or none"
    },
    "scan_terminal_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "minLength": 1
      }
    },
    "scan_from": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Harmonic order"
    },
    "scan_to": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Harmonic order"
    },
    "scan_step": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Harmonic order"
    },
    "thd_limit_percent": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Largest voltage distortion allowed, or null"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "sources",
    "grid_level",
    "load_model",
    "scan_terminal_ids",
    "scan_from",
    "scan_to",
    "scan_step",
    "thd_limit_percent"
  ]
} as const;
