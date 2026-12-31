// Generated from versioned repository contract.

/**
 * CC-24 drawing of a simulation model. It refers to elements, lines and nodes by ID and holds positions only.
 */
export interface SimulationDiagramV1 {
  schema_version: "1.0.0";
  model_id: string;
  /**
   * @maxItems 1000
   */
  sheets: {
    system: string;
    /**
     * @maxItems 20000
     */
    symbols: {
      element: string;
      x: number;
      y: number;
      rotation?: 0 | 90 | 180 | 270;
      mirrored?: boolean;
      width?: number;
      height?: number;
    }[];
    /**
     * @maxItems 40000
     */
    routes?: {
      connection: string;
      /**
       * @maxItems 1000
       */
      points: {
        x: number;
        y: number;
      }[];
    }[];
    /**
     * @maxItems 2000
     */
    notes?: {
      text: string;
      x: number;
      y: number;
    }[];
  }[];
}

export const simulationDiagramV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:simulation:diagram",
  "title": "SimulationDiagramV1",
  "description": "CC-24 drawing of a simulation model. It refers to elements, lines and nodes by ID and holds positions only.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "model_id",
    "sheets"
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
    "sheets": {
      "type": "array",
      "maxItems": 1000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "system",
          "symbols"
        ],
        "properties": {
          "system": {
            "type": "string",
            "minLength": 1,
            "maxLength": 120,
            "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
          },
          "symbols": {
            "type": "array",
            "maxItems": 20000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "element",
                "x",
                "y"
              ],
              "properties": {
                "element": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "x": {
                  "type": "number"
                },
                "y": {
                  "type": "number"
                },
                "rotation": {
                  "enum": [
                    0,
                    90,
                    180,
                    270
                  ]
                },
                "mirrored": {
                  "type": "boolean"
                },
                "width": {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                "height": {
                  "type": "number",
                  "exclusiveMinimum": 0
                }
              }
            }
          },
          "routes": {
            "type": "array",
            "maxItems": 40000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "connection",
                "points"
              ],
              "properties": {
                "connection": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "points": {
                  "type": "array",
                  "maxItems": 1000,
                  "items": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "x",
                      "y"
                    ],
                    "properties": {
                      "x": {
                        "type": "number"
                      },
                      "y": {
                        "type": "number"
                      }
                    }
                  }
                }
              }
            }
          },
          "notes": {
            "type": "array",
            "maxItems": 2000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "text",
                "x",
                "y"
              ],
              "properties": {
                "text": {
                  "type": "string",
                  "maxLength": 2000
                },
                "x": {
                  "type": "number"
                },
                "y": {
                  "type": "number"
                }
              }
            }
          }
        }
      }
    }
  }
} as const;
