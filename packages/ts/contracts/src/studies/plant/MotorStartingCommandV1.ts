// Generated from versioned repository contract.

export type MotorStartingCommandV1 = {
  [k: string]: unknown;
} & {
  schema_version: "1.0.0";
  study: "motor_starting";
  id: string;
  /**
   * The motor that starts; all others keep running
   */
  motor_id: string;
  starter: "direct" | "star_delta" | "autotransformer" | "series_reactor";
  /**
   * Motor voltage at the tap, for the autotransformer only
   */
  autotransformer_tap_percent?: number;
  /**
   * Reactance per phase, for the series reactor only
   */
  reactor_ohm?: number;
  /**
   * Synchronous speed at which the starter switches to full voltage
   */
  changeover_speed_percent?: number;
  /**
   * Speed at rated torque, from the nameplate
   */
  rated_speed_rpm: number;
  /**
   * Starting torque at full voltage, percent of rated torque
   */
  locked_rotor_torque_percent: number;
  /**
   * Largest torque at full voltage, percent of rated torque
   */
  breakdown_torque_percent: number;
  /**
   * Motor and load together, at the motor shaft
   */
  inertia_kgm2: number;
  /**
   * Load torque at standstill, percent of rated torque
   */
  load_breakaway_percent: number;
  /**
   * Load torque at rated speed, percent of rated torque
   */
  load_torque_percent: number;
  /**
   * Shape between the two: 0 constant, 1 linear, 2 fan or pump
   */
  load_exponent: number;
  /**
   * Lowest voltage allowed at any terminal while starting, or null
   */
  min_voltage_pu: number | null;
};

export const motorStartingCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:motor-starting-command",
  "title": "MotorStartingCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "motor_starting"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "motor_id": {
      "type": "string",
      "minLength": 1,
      "description": "The motor that starts; all others keep running"
    },
    "starter": {
      "enum": [
        "direct",
        "star_delta",
        "autotransformer",
        "series_reactor"
      ]
    },
    "autotransformer_tap_percent": {
      "type": "number",
      "exclusiveMinimum": 0,
      "maximum": 100,
      "description": "Motor voltage at the tap, for the autotransformer only"
    },
    "reactor_ohm": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Reactance per phase, for the series reactor only"
    },
    "changeover_speed_percent": {
      "type": "number",
      "exclusiveMinimum": 0,
      "exclusiveMaximum": 100,
      "description": "Synchronous speed at which the starter switches to full voltage"
    },
    "rated_speed_rpm": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Speed at rated torque, from the nameplate"
    },
    "locked_rotor_torque_percent": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Starting torque at full voltage, percent of rated torque"
    },
    "breakdown_torque_percent": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Largest torque at full voltage, percent of rated torque"
    },
    "inertia_kgm2": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Motor and load together, at the motor shaft"
    },
    "load_breakaway_percent": {
      "type": "number",
      "minimum": 0,
      "description": "Load torque at standstill, percent of rated torque"
    },
    "load_torque_percent": {
      "type": "number",
      "minimum": 0,
      "description": "Load torque at rated speed, percent of rated torque"
    },
    "load_exponent": {
      "type": "number",
      "minimum": 0,
      "description": "Shape between the two: 0 constant, 1 linear, 2 fan or pump"
    },
    "min_voltage_pu": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Lowest voltage allowed at any terminal while starting, or null"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "motor_id",
    "starter",
    "rated_speed_rpm",
    "locked_rotor_torque_percent",
    "breakdown_torque_percent",
    "inertia_kgm2",
    "load_breakaway_percent",
    "load_torque_percent",
    "load_exponent",
    "min_voltage_pu"
  ],
  "allOf": [
    {
      "if": {
        "properties": {
          "starter": {
            "const": "autotransformer"
          }
        }
      },
      "then": {
        "required": [
          "autotransformer_tap_percent"
        ]
      },
      "else": {
        "properties": {
          "autotransformer_tap_percent": false
        }
      }
    },
    {
      "if": {
        "properties": {
          "starter": {
            "const": "series_reactor"
          }
        }
      },
      "then": {
        "required": [
          "reactor_ohm"
        ]
      },
      "else": {
        "properties": {
          "reactor_ohm": false
        }
      }
    },
    {
      "if": {
        "properties": {
          "starter": {
            "const": "direct"
          }
        }
      },
      "then": {
        "properties": {
          "changeover_speed_percent": false
        }
      },
      "else": {
        "required": [
          "changeover_speed_percent"
        ]
      }
    }
  ]
} as const;
