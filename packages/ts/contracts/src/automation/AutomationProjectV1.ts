// Generated from versioned repository contract.

/**
 * Stable identity. Unique in the whole project. It stays the same when the element is renamed or moved.
 */
export type Id = string;
export type DataType =
  | {
      id: Id;
      name: Name;
      kind: "enumeration";
      /**
       * @minItems 1
       * @maxItems 1024
       */
      values: [Name, ...Name[]];
      initial?: Name;
      description?: string;
    }
  | {
      id: Id;
      name: Name;
      kind: "structure";
      /**
       * @minItems 1
       * @maxItems 256
       */
      fields: [
        {
          name: Name;
          type: TypeRef;
          initial?: Value;
          unit?: Unit;
          description?: string;
        },
        ...{
          name: Name;
          type: TypeRef;
          initial?: Value;
          unit?: Unit;
          description?: string;
        }[]
      ];
      description?: string;
    }
  | {
      id: Id;
      name: Name;
      kind: "alias";
      type: TypeRef;
      initial?: Value;
      description?: string;
    };
/**
 * Structured Text identifier. Not case sensitive.
 */
export type Name = string;
/**
 * A type by name (elementary type, declared data type, function block, library block), a text of a fixed greatest length, or an array.
 */
export type TypeRef =
  | Name
  | {
      string_length: number;
    }
  | {
      /**
       * @minItems 1
       * @maxItems 3
       */
      array:
        | [
            {
              low: number;
              high: number;
            }
          ]
        | [
            {
              low: number;
              high: number;
            },
            {
              low: number;
              high: number;
            }
          ]
        | [
            {
              low: number;
              high: number;
            },
            {
              low: number;
              high: number;
            },
            {
              low: number;
              high: number;
            }
          ];
      of:
        | Name
        | {
            string_length: number;
          };
    };
/**
 * Typed value. TIME is whole milliseconds. LINT, ULINT and LWORD outside the range that JavaScript holds exactly are decimal strings. An enumeration value is its name. Arrays are flat lists, last index fastest. Structures are objects.
 */
export type Value = boolean | number | string | unknown[] | {};
/**
 * Engineering unit of a numeric value, for example kPa, degC, m^3/h, %.
 */
export type Unit = string;
export type Task =
  | {
      id: Id;
      name: string;
      kind: "cyclic";
      period_ms: number;
      /**
       * 0 is the most urgent.
       */
      priority: number;
      watchdog_ms?: number;
    }
  | {
      id: Id;
      name: string;
      kind: "event";
      trigger_tag_id: Id;
      priority: number;
      watchdog_ms?: number;
    };

/**
 * CC-22 automation project. Hardware, tasks and tags are kept apart from the programs, so one program can run in several places. Diagrams live in automation/diagram.
 */
export interface AutomationProjectV1 {
  schema_version: "1.0.0";
  project_id: Id;
  name: string;
  /**
   * @maxItems 256
   */
  data_types: DataType[];
  /**
   * @maxItems 512
   */
  program_units: ProgramUnit[];
  /**
   * @maxItems 64
   */
  controllers: Controller[];
  /**
   * @maxItems 1024
   */
  devices: Device[];
  /**
   * @maxItems 64
   */
  processes: Process[];
  migrated_from?: {
    contract: string;
    schema_version: string;
    sha256: string;
  };
}
export interface ProgramUnit {
  id: Id;
  name: Name;
  kind: "program" | "function" | "function_block";
  /**
   * @maxItems 1024
   */
  variables: Variable[];
  /**
   * Statements only: the declarations are the structured variables above. Graphical bodies arrive as minor versions of this contract, each with the package that can run them.
   */
  body: {
    language: "st";
    text: string;
  };
  return_type?: TypeRef;
  description?: string;
}
export interface Variable {
  id: Id;
  name: Name;
  section: "input" | "output" | "in_out" | "internal" | "temporary" | "external";
  type: TypeRef;
  initial?: Value;
  constant?: boolean;
  retain?: boolean;
  unit?: Unit;
  description?: string;
}
export interface Controller {
  id: Id;
  name: string;
  profile: {
    profile_id: string;
    version: string;
  };
  /**
   * @maxItems 16
   */
  resources:
    | []
    | [Resource]
    | [Resource, Resource]
    | [Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource]
    | [Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource, Resource]
    | [
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource
      ]
    | [
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource
      ]
    | [
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource
      ]
    | [
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource
      ]
    | [
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource,
        Resource
      ];
  /**
   * @maxItems 256
   */
  io_modules: IoModule[];
}
export interface Resource {
  id: Id;
  name: string;
  /**
   * @maxItems 4096
   */
  tags: Tag[];
  /**
   * @maxItems 32
   */
  tasks: Task[];
  /**
   * @maxItems 256
   */
  program_instances: ProgramInstance[];
}
export interface Tag {
  id: Id;
  name: Name;
  type: TypeRef;
  initial?: Value;
  retain?: boolean;
  unit?: Unit;
  description?: string;
}
export interface ProgramInstance {
  id: Id;
  name: Name;
  unit_id: Id;
  task_id: Id;
  /**
   * @maxItems 1024
   */
  connections: {
    variable_id: Id;
    tag_id: Id;
  }[];
}
export interface IoModule {
  id: Id;
  name: string;
  /**
   * @maxItems 1024
   */
  channels: Channel[];
}
export interface Channel {
  id: Id;
  name: string;
  direction: "input" | "output";
  signal: "digital" | "analog";
  tag_id: Id | null;
}
export interface Device {
  id: Id;
  label: string;
  /**
   * @minItems 1
   * @maxItems 1024
   */
  tag_ids: [Id, ...Id[]];
}
export interface Process {
  id: Id;
  kind: "motor_starter";
  /**
   * Tag IDs.
   */
  wiring: {
    coil: Id;
    contactor_feedback: Id;
    overload_ok: Id;
  };
  initial: {
    contactor_closed: boolean;
    overload_tripped: boolean;
  };
}

export const automationProjectV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:automation:project",
  "title": "AutomationProjectV1",
  "description": "CC-22 automation project. Hardware, tasks and tags are kept apart from the programs, so one program can run in several places. Diagrams live in automation/diagram.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "project_id",
    "name",
    "data_types",
    "program_units",
    "controllers",
    "devices",
    "processes"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "project_id": {
      "$ref": "#/$defs/id"
    },
    "name": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000
    },
    "data_types": {
      "type": "array",
      "maxItems": 256,
      "items": {
        "$ref": "#/$defs/dataType"
      }
    },
    "program_units": {
      "type": "array",
      "maxItems": 512,
      "items": {
        "$ref": "#/$defs/programUnit"
      }
    },
    "controllers": {
      "type": "array",
      "maxItems": 64,
      "items": {
        "$ref": "#/$defs/controller"
      }
    },
    "devices": {
      "type": "array",
      "maxItems": 1024,
      "items": {
        "$ref": "#/$defs/device"
      }
    },
    "processes": {
      "type": "array",
      "maxItems": 64,
      "items": {
        "$ref": "#/$defs/process"
      }
    },
    "migrated_from": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "contract",
        "schema_version",
        "sha256"
      ],
      "properties": {
        "contract": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "schema_version": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$(?!\\n)"
        }
      }
    }
  },
  "$defs": {
    "id": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "pattern": "^[^.\\u0000-\\u001f]+$(?!\\n)",
      "description": "Stable identity. Unique in the whole project. It stays the same when the element is renamed or moved."
    },
    "name": {
      "type": "string",
      "maxLength": 64,
      "pattern": "^[A-Za-z_][A-Za-z0-9_]*$(?!\\n)",
      "description": "Structured Text identifier. Not case sensitive."
    },
    "typeRef": {
      "description": "A type by name (elementary type, declared data type, function block, library block), a text of a fixed greatest length, or an array.",
      "oneOf": [
        {
          "$ref": "#/$defs/name"
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "string_length"
          ],
          "properties": {
            "string_length": {
              "type": "integer",
              "minimum": 1,
              "maximum": 1024
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "array",
            "of"
          ],
          "properties": {
            "array": {
              "type": "array",
              "maxItems": 3,
              "items": {
                "type": "object",
                "additionalProperties": false,
                "required": [
                  "low",
                  "high"
                ],
                "properties": {
                  "low": {
                    "type": "integer",
                    "minimum": -2147483648,
                    "maximum": 2147483647
                  },
                  "high": {
                    "type": "integer",
                    "minimum": -2147483648,
                    "maximum": 2147483647
                  }
                }
              },
              "minItems": 1
            },
            "of": {
              "oneOf": [
                {
                  "$ref": "#/$defs/name"
                },
                {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "string_length"
                  ],
                  "properties": {
                    "string_length": {
                      "type": "integer",
                      "minimum": 1,
                      "maximum": 1024
                    }
                  }
                }
              ]
            }
          }
        }
      ]
    },
    "value": {
      "description": "Typed value. TIME is whole milliseconds. LINT, ULINT and LWORD outside the range that JavaScript holds exactly are decimal strings. An enumeration value is its name. Arrays are flat lists, last index fastest. Structures are objects.",
      "type": [
        "boolean",
        "number",
        "string",
        "array",
        "object"
      ]
    },
    "unit": {
      "type": "string",
      "maxLength": 32,
      "pattern": "^[A-Za-z%]+(\\^-?[1-3])?([*/][A-Za-z%]+(\\^-?[1-3])?)*$(?!\\n)",
      "description": "Engineering unit of a numeric value, for example kPa, degC, m^3/h, %."
    },
    "variable": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "section",
        "type"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "$ref": "#/$defs/name"
        },
        "section": {
          "enum": [
            "input",
            "output",
            "in_out",
            "internal",
            "temporary",
            "external"
          ]
        },
        "type": {
          "$ref": "#/$defs/typeRef"
        },
        "initial": {
          "$ref": "#/$defs/value"
        },
        "constant": {
          "type": "boolean"
        },
        "retain": {
          "type": "boolean"
        },
        "unit": {
          "$ref": "#/$defs/unit"
        },
        "description": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        }
      }
    },
    "tag": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "type"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "$ref": "#/$defs/name"
        },
        "type": {
          "$ref": "#/$defs/typeRef"
        },
        "initial": {
          "$ref": "#/$defs/value"
        },
        "retain": {
          "type": "boolean"
        },
        "unit": {
          "$ref": "#/$defs/unit"
        },
        "description": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        }
      }
    },
    "dataType": {
      "oneOf": [
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "id",
            "name",
            "kind",
            "values"
          ],
          "properties": {
            "id": {
              "$ref": "#/$defs/id"
            },
            "name": {
              "$ref": "#/$defs/name"
            },
            "kind": {
              "const": "enumeration"
            },
            "values": {
              "type": "array",
              "maxItems": 1024,
              "items": {
                "$ref": "#/$defs/name"
              },
              "minItems": 1
            },
            "initial": {
              "$ref": "#/$defs/name"
            },
            "description": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "id",
            "name",
            "kind",
            "fields"
          ],
          "properties": {
            "id": {
              "$ref": "#/$defs/id"
            },
            "name": {
              "$ref": "#/$defs/name"
            },
            "kind": {
              "const": "structure"
            },
            "fields": {
              "type": "array",
              "maxItems": 256,
              "items": {
                "type": "object",
                "additionalProperties": false,
                "required": [
                  "name",
                  "type"
                ],
                "properties": {
                  "name": {
                    "$ref": "#/$defs/name"
                  },
                  "type": {
                    "$ref": "#/$defs/typeRef"
                  },
                  "initial": {
                    "$ref": "#/$defs/value"
                  },
                  "unit": {
                    "$ref": "#/$defs/unit"
                  },
                  "description": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 2000
                  }
                }
              },
              "minItems": 1
            },
            "description": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "id",
            "name",
            "kind",
            "type"
          ],
          "properties": {
            "id": {
              "$ref": "#/$defs/id"
            },
            "name": {
              "$ref": "#/$defs/name"
            },
            "kind": {
              "const": "alias"
            },
            "type": {
              "$ref": "#/$defs/typeRef"
            },
            "initial": {
              "$ref": "#/$defs/value"
            },
            "description": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            }
          }
        }
      ]
    },
    "programUnit": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "kind",
        "variables",
        "body"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "$ref": "#/$defs/name"
        },
        "kind": {
          "enum": [
            "program",
            "function",
            "function_block"
          ]
        },
        "variables": {
          "type": "array",
          "maxItems": 1024,
          "items": {
            "$ref": "#/$defs/variable"
          }
        },
        "body": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "language",
            "text"
          ],
          "properties": {
            "language": {
              "const": "st"
            },
            "text": {
              "type": "string",
              "maxLength": 65536
            }
          },
          "description": "Statements only: the declarations are the structured variables above. Graphical bodies arrive as minor versions of this contract, each with the package that can run them."
        },
        "return_type": {
          "$ref": "#/$defs/typeRef"
        },
        "description": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        }
      }
    },
    "task": {
      "oneOf": [
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "id",
            "name",
            "kind",
            "period_ms",
            "priority"
          ],
          "properties": {
            "id": {
              "$ref": "#/$defs/id"
            },
            "name": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            },
            "kind": {
              "const": "cyclic"
            },
            "period_ms": {
              "type": "integer",
              "minimum": 1,
              "maximum": 60000
            },
            "priority": {
              "type": "integer",
              "minimum": 0,
              "maximum": 31,
              "description": "0 is the most urgent."
            },
            "watchdog_ms": {
              "type": "integer",
              "minimum": 1,
              "maximum": 60000
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "id",
            "name",
            "kind",
            "trigger_tag_id",
            "priority"
          ],
          "properties": {
            "id": {
              "$ref": "#/$defs/id"
            },
            "name": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            },
            "kind": {
              "const": "event"
            },
            "trigger_tag_id": {
              "$ref": "#/$defs/id"
            },
            "priority": {
              "type": "integer",
              "minimum": 0,
              "maximum": 31
            },
            "watchdog_ms": {
              "type": "integer",
              "minimum": 1,
              "maximum": 60000
            }
          }
        }
      ]
    },
    "programInstance": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "unit_id",
        "task_id",
        "connections"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "$ref": "#/$defs/name"
        },
        "unit_id": {
          "$ref": "#/$defs/id"
        },
        "task_id": {
          "$ref": "#/$defs/id"
        },
        "connections": {
          "type": "array",
          "maxItems": 1024,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "variable_id",
              "tag_id"
            ],
            "properties": {
              "variable_id": {
                "$ref": "#/$defs/id"
              },
              "tag_id": {
                "$ref": "#/$defs/id"
              }
            }
          }
        }
      }
    },
    "resource": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "tags",
        "tasks",
        "program_instances"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "tags": {
          "type": "array",
          "maxItems": 4096,
          "items": {
            "$ref": "#/$defs/tag"
          }
        },
        "tasks": {
          "type": "array",
          "maxItems": 32,
          "items": {
            "$ref": "#/$defs/task"
          }
        },
        "program_instances": {
          "type": "array",
          "maxItems": 256,
          "items": {
            "$ref": "#/$defs/programInstance"
          }
        }
      }
    },
    "channel": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "direction",
        "signal",
        "tag_id"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "direction": {
          "enum": [
            "input",
            "output"
          ]
        },
        "signal": {
          "enum": [
            "digital",
            "analog"
          ]
        },
        "tag_id": {
          "oneOf": [
            {
              "$ref": "#/$defs/id"
            },
            {
              "type": "null"
            }
          ]
        }
      }
    },
    "ioModule": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "channels"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "channels": {
          "type": "array",
          "maxItems": 1024,
          "items": {
            "$ref": "#/$defs/channel"
          }
        }
      }
    },
    "controller": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "name",
        "profile",
        "resources",
        "io_modules"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "name": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "profile": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "profile_id",
            "version"
          ],
          "properties": {
            "profile_id": {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            },
            "version": {
              "type": "string",
              "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$(?!\\n)"
            }
          }
        },
        "resources": {
          "type": "array",
          "maxItems": 16,
          "items": {
            "$ref": "#/$defs/resource"
          }
        },
        "io_modules": {
          "type": "array",
          "maxItems": 256,
          "items": {
            "$ref": "#/$defs/ioModule"
          }
        }
      }
    },
    "device": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "label",
        "tag_ids"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "label": {
          "type": "string",
          "minLength": 1,
          "maxLength": 2000
        },
        "tag_ids": {
          "type": "array",
          "maxItems": 1024,
          "items": {
            "$ref": "#/$defs/id"
          },
          "minItems": 1
        }
      }
    },
    "process": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "kind",
        "wiring",
        "initial"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/id"
        },
        "kind": {
          "const": "motor_starter"
        },
        "wiring": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "coil",
            "contactor_feedback",
            "overload_ok"
          ],
          "properties": {
            "coil": {
              "$ref": "#/$defs/id"
            },
            "contactor_feedback": {
              "$ref": "#/$defs/id"
            },
            "overload_ok": {
              "$ref": "#/$defs/id"
            }
          },
          "description": "Tag IDs."
        },
        "initial": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "contactor_closed",
            "overload_tripped"
          ],
          "properties": {
            "contactor_closed": {
              "type": "boolean"
            },
            "overload_tripped": {
              "type": "boolean"
            }
          }
        }
      }
    }
  }
} as const;
