// Generated from versioned repository contract.

/**
 * CC-22 drawings of an automation project. A drawing refers to project elements by ID and holds only positions, so moving a symbol never changes what a program does.
 */
export interface AutomationDiagramV1 {
  schema_version: "1.0.0";
  project_id: string;
  /**
   * @maxItems 256
   */
  diagrams: {
    id: string;
    name: string;
    kind: "system" | "io" | "program_unit";
    /**
     * @maxItems 4096
     */
    symbols: {
      id: string;
      element_id: string;
      symbol: string;
      x: number;
      y: number;
      rotation?: 0 | 90 | 180 | 270;
    }[];
    /**
     * @maxItems 8192
     */
    connections: {
      id: string;
      from: {
        symbol_id: string;
        port: string;
      };
      to: {
        symbol_id: string;
        port: string;
      };
      /**
       * @maxItems 64
       */
      points: {
        x: number;
        y: number;
      }[];
    }[];
    unit_id?: string;
  }[];
}

export const automationDiagramV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:automation:diagram",
  "title": "AutomationDiagramV1",
  "description": "CC-22 drawings of an automation project. A drawing refers to project elements by ID and holds only positions, so moving a symbol never changes what a program does.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "project_id",
    "diagrams"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "project_id": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
    },
    "diagrams": {
      "type": "array",
      "maxItems": 256,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "id",
          "name",
          "kind",
          "symbols",
          "connections"
        ],
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
          },
          "name": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200
          },
          "kind": {
            "enum": [
              "system",
              "io",
              "program_unit"
            ]
          },
          "symbols": {
            "type": "array",
            "maxItems": 4096,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "id",
                "element_id",
                "symbol",
                "x",
                "y"
              ],
              "properties": {
                "id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 200,
                  "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
                },
                "element_id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 200,
                  "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
                },
                "symbol": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 200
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
                }
              }
            }
          },
          "connections": {
            "type": "array",
            "maxItems": 8192,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "id",
                "from",
                "to",
                "points"
              ],
              "properties": {
                "id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 200,
                  "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
                },
                "from": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "symbol_id",
                    "port"
                  ],
                  "properties": {
                    "symbol_id": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 200,
                      "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
                    },
                    "port": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 64
                    }
                  }
                },
                "to": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "symbol_id",
                    "port"
                  ],
                  "properties": {
                    "symbol_id": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 200,
                      "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
                    },
                    "port": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 64
                    }
                  }
                },
                "points": {
                  "type": "array",
                  "maxItems": 64,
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
          "unit_id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)"
          }
        }
      }
    }
  }
} as const;
