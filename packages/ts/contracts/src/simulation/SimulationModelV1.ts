// Generated from versioned repository contract.

export type Value =
  | (number | boolean | string)
  | ((number | boolean | string) | (number | boolean | string)[])[]
  | {
      value: (number | boolean | string) | (number | boolean | string)[];
      unit: string;
    };
/**
 * @maxItems 2000
 */
export type Parameters = {
  name: string;
  value: Value;
  unit?: string;
  description?: string;
}[];

/**
 * CC-24 model of a control system or circuit. Lines carry a value one way; nodes join terminals that share a quantity and balance its flow. Positions live in the diagram contract, so moving a symbol never changes a result.
 */
export interface SimulationModelV1 {
  schema_version: "1.0.0";
  model_id: string;
  name: string;
  description?: string;
  parameters?: Parameters;
  root_system: string;
  /**
   * @minItems 1
   * @maxItems 1000
   */
  systems: [
    {
      id: string;
      name?: string;
      parameters?: Parameters;
      /**
       * @maxItems 20000
       */
      elements: {
        id: string;
        type: string;
        name?: string;
        system?: string;
        parameters?: {
          [k: string]: Value;
        };
      }[];
      /**
       * @maxItems 40000
       */
      lines?: {
        id: string;
        name?: string;
        from: End;
        /**
         * @minItems 1
         * @maxItems 2000
         */
        to: [End, ...End[]];
      }[];
      /**
       * @maxItems 20000
       */
      nodes?: {
        id: string;
        name?: string;
        kind: "electrical" | "rotational" | "digital";
        /**
         * @maxItems 4000
         */
        terminals: End[];
      }[];
    },
    ...{
      id: string;
      name?: string;
      parameters?: Parameters;
      /**
       * @maxItems 20000
       */
      elements: {
        id: string;
        type: string;
        name?: string;
        system?: string;
        parameters?: {
          [k: string]: Value;
        };
      }[];
      /**
       * @maxItems 40000
       */
      lines?: {
        id: string;
        name?: string;
        from: End;
        /**
         * @minItems 1
         * @maxItems 2000
         */
        to: [End, ...End[]];
      }[];
      /**
       * @maxItems 20000
       */
      nodes?: {
        id: string;
        name?: string;
        kind: "electrical" | "rotational" | "digital";
        /**
         * @maxItems 4000
         */
        terminals: End[];
      }[];
    }[]
  ];
  solver: {
    method: "euler" | "heun" | "rk4" | "rk45" | "rosenbrock23" | "trapezoidal" | "gear2";
    start_s?: number;
    stop_s: number;
    step_s?: number;
    max_step_s?: number;
    min_step_s?: number;
    relative_tolerance?: number;
    absolute_tolerance?: number;
    refine?: number;
    max_steps?: number;
  };
  /**
   * @maxItems 2000
   */
  record?: {
    system_path?: string;
    element: string;
    port: string;
    label?: string;
  }[];
}
export interface End {
  element: string;
  port: string;
}

export const simulationModelV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:simulation:model",
  "title": "SimulationModelV1",
  "description": "CC-24 model of a control system or circuit. Lines carry a value one way; nodes join terminals that share a quantity and balance its flow. Positions live in the diagram contract, so moving a symbol never changes a result.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "model_id",
    "name",
    "root_system",
    "systems",
    "solver"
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
    "name": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200
    },
    "description": {
      "type": "string",
      "maxLength": 2000
    },
    "parameters": {
      "$ref": "#/$defs/parameters"
    },
    "root_system": {
      "type": "string",
      "minLength": 1,
      "maxLength": 120,
      "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
    },
    "systems": {
      "type": "array",
      "maxItems": 1000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "id",
          "elements"
        ],
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 120,
            "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
          },
          "name": {
            "type": "string",
            "maxLength": 200
          },
          "parameters": {
            "$ref": "#/$defs/parameters"
          },
          "elements": {
            "type": "array",
            "maxItems": 20000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "id",
                "type"
              ],
              "properties": {
                "id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "type": {
                  "type": "string",
                  "pattern": "^[a-z][a-z0-9_]*$(?!\\n)",
                  "maxLength": 64
                },
                "name": {
                  "type": "string",
                  "maxLength": 200
                },
                "system": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "parameters": {
                  "type": "object",
                  "maxProperties": 400,
                  "propertyNames": {
                    "type": "string",
                    "pattern": "^[A-Za-z][A-Za-z0-9_]*$(?!\\n)",
                    "maxLength": 64
                  },
                  "additionalProperties": {
                    "$ref": "#/$defs/value"
                  }
                }
              }
            }
          },
          "lines": {
            "type": "array",
            "maxItems": 40000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "id",
                "from",
                "to"
              ],
              "properties": {
                "id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "name": {
                  "type": "string",
                  "maxLength": 200
                },
                "from": {
                  "$ref": "#/$defs/end"
                },
                "to": {
                  "type": "array",
                  "maxItems": 2000,
                  "items": {
                    "$ref": "#/$defs/end"
                  },
                  "minItems": 1
                }
              }
            }
          },
          "nodes": {
            "type": "array",
            "maxItems": 20000,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "id",
                "kind",
                "terminals"
              ],
              "properties": {
                "id": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 120,
                  "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
                },
                "name": {
                  "type": "string",
                  "maxLength": 200
                },
                "kind": {
                  "enum": [
                    "electrical",
                    "rotational",
                    "digital"
                  ]
                },
                "terminals": {
                  "type": "array",
                  "maxItems": 4000,
                  "items": {
                    "$ref": "#/$defs/end"
                  }
                }
              }
            }
          }
        }
      },
      "minItems": 1
    },
    "solver": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "method",
        "stop_s"
      ],
      "properties": {
        "method": {
          "enum": [
            "euler",
            "heun",
            "rk4",
            "rk45",
            "rosenbrock23",
            "trapezoidal",
            "gear2"
          ]
        },
        "start_s": {
          "type": "number"
        },
        "stop_s": {
          "type": "number"
        },
        "step_s": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "max_step_s": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "min_step_s": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "relative_tolerance": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "absolute_tolerance": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "refine": {
          "type": "integer",
          "minimum": 1,
          "maximum": 100
        },
        "max_steps": {
          "type": "integer",
          "minimum": 1,
          "maximum": 1000000000
        }
      }
    },
    "record": {
      "type": "array",
      "maxItems": 2000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "element",
          "port"
        ],
        "properties": {
          "system_path": {
            "type": "string",
            "maxLength": 2000
          },
          "element": {
            "type": "string",
            "minLength": 1,
            "maxLength": 120,
            "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
          },
          "port": {
            "type": "string",
            "minLength": 1,
            "maxLength": 120,
            "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
          },
          "label": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200
          }
        }
      }
    }
  },
  "$defs": {
    "value": {
      "anyOf": [
        {
          "type": [
            "number",
            "boolean",
            "string"
          ],
          "maxLength": 4000
        },
        {
          "type": "array",
          "maxItems": 4096,
          "items": {
            "anyOf": [
              {
                "type": [
                  "number",
                  "boolean",
                  "string"
                ],
                "maxLength": 4000
              },
              {
                "type": "array",
                "maxItems": 4096,
                "items": {
                  "type": [
                    "number",
                    "boolean",
                    "string"
                  ],
                  "maxLength": 4000
                }
              }
            ]
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "value",
            "unit"
          ],
          "properties": {
            "value": {
              "anyOf": [
                {
                  "type": [
                    "number",
                    "boolean",
                    "string"
                  ],
                  "maxLength": 4000
                },
                {
                  "type": "array",
                  "maxItems": 4096,
                  "items": {
                    "type": [
                      "number",
                      "boolean",
                      "string"
                    ],
                    "maxLength": 4000
                  }
                }
              ]
            },
            "unit": {
              "type": "string",
              "minLength": 1,
              "maxLength": 60
            }
          }
        }
      ]
    },
    "end": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "element",
        "port"
      ],
      "properties": {
        "element": {
          "type": "string",
          "minLength": 1,
          "maxLength": 120,
          "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
        },
        "port": {
          "type": "string",
          "minLength": 1,
          "maxLength": 120,
          "pattern": "^[A-Za-z0-9_][A-Za-z0-9_ .-]*$(?!\\n)"
        }
      }
    },
    "parameters": {
      "type": "array",
      "maxItems": 2000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "name",
          "value"
        ],
        "properties": {
          "name": {
            "type": "string",
            "pattern": "^[A-Za-z][A-Za-z0-9_]*$(?!\\n)",
            "maxLength": 64
          },
          "value": {
            "$ref": "#/$defs/value"
          },
          "unit": {
            "type": "string",
            "minLength": 1,
            "maxLength": 60
          },
          "description": {
            "type": "string",
            "maxLength": 2000
          }
        }
      }
    }
  }
} as const;
