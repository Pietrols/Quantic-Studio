// Generated from versioned repository contract.

export interface ProtectionCommandV1 {
  schema_version: "1.0.0";
  study: "protection";
  id: string;
  /**
   * Fault level of the grids; motors and converters only feed the maximum
   */
  case: "max" | "min";
  /**
   * Voltage before the fault, per unit of nominal
   */
  voltage_pu: number;
  /**
   * @minItems 1
   */
  devices: [
    {
      id: string;
      name: string;
      /**
       * Line, transformer, switch or source whose current the device measures
       */
      element_id: string;
      /**
       * End of the element where the device sits
       */
      side: "from" | "to" | "hv" | "lv" | "tv" | "bus";
      curve:
        | "iec_standard_inverse"
        | "iec_very_inverse"
        | "iec_extremely_inverse"
        | "iec_long_time"
        | "ieee_moderately_inverse"
        | "ieee_very_inverse"
        | "ieee_extremely_inverse"
        | "definite_time";
      /**
       * Setting current on the primary side
       */
      pickup_a: number;
      /**
       * Time multiplier (IEC), time dial (IEEE), or seconds for definite time
       */
      time_setting: number;
      /**
       * Instantaneous element on the primary side, or null
       */
      instantaneous_a: number | null;
      /**
       * Opening time of the breaker
       */
      breaker_s: number;
      /**
       * Earth-fault element, or null
       */
      earth?: {
        curve:
          | "iec_standard_inverse"
          | "iec_very_inverse"
          | "iec_extremely_inverse"
          | "iec_long_time"
          | "ieee_moderately_inverse"
          | "ieee_very_inverse"
          | "ieee_extremely_inverse"
          | "definite_time";
        /**
         * Setting for the residual current 3 I0, on the primary side
         */
        pickup_a: number;
        /**
         * Time multiplier (IEC), time dial (IEEE), or seconds for definite time
         */
        time_setting: number;
        /**
         * Instantaneous element for 3 I0, or null
         */
        instantaneous_a: number | null;
      } | null;
    },
    ...{
      id: string;
      name: string;
      /**
       * Line, transformer, switch or source whose current the device measures
       */
      element_id: string;
      /**
       * End of the element where the device sits
       */
      side: "from" | "to" | "hv" | "lv" | "tv" | "bus";
      curve:
        | "iec_standard_inverse"
        | "iec_very_inverse"
        | "iec_extremely_inverse"
        | "iec_long_time"
        | "ieee_moderately_inverse"
        | "ieee_very_inverse"
        | "ieee_extremely_inverse"
        | "definite_time";
      /**
       * Setting current on the primary side
       */
      pickup_a: number;
      /**
       * Time multiplier (IEC), time dial (IEEE), or seconds for definite time
       */
      time_setting: number;
      /**
       * Instantaneous element on the primary side, or null
       */
      instantaneous_a: number | null;
      /**
       * Opening time of the breaker
       */
      breaker_s: number;
      /**
       * Earth-fault element, or null
       */
      earth?: {
        curve:
          | "iec_standard_inverse"
          | "iec_very_inverse"
          | "iec_extremely_inverse"
          | "iec_long_time"
          | "ieee_moderately_inverse"
          | "ieee_very_inverse"
          | "ieee_extremely_inverse"
          | "definite_time";
        /**
         * Setting for the residual current 3 I0, on the primary side
         */
        pickup_a: number;
        /**
         * Time multiplier (IEC), time dial (IEEE), or seconds for definite time
         */
        time_setting: number;
        /**
         * Instantaneous element for 3 I0, or null
         */
        instantaneous_a: number | null;
      } | null;
    }[]
  ];
  pairs: {
    /**
     * Device nearest to the fault
     */
    primary_id: string;
    backup_id: string;
    fault_terminal_id: string;
  }[];
  /**
   * Smallest time between both relays: breaker, overshoot, errors and safety
   */
  margin_s: number;
  /**
   * Faults for which the order of tripping is worked out
   */
  faults?: {
    id: string;
    name: string;
    /**
     * Terminal or line where the fault is
     */
    element_id: string;
    /**
     * Distance from the from end of the line in percent of its length, or null at a terminal
     */
    position_percent: number | null;
    fault_type: "three_phase" | "phase_to_phase" | "phase_to_earth" | "two_phase_to_earth";
    /**
     * Resistance of the fault
     */
    fault_r_ohm: number;
  }[];
}

export const protectionCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:protection-command",
  "title": "ProtectionCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "protection"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "case": {
      "enum": [
        "max",
        "min"
      ],
      "description": "Fault level of the grids; motors and converters only feed the maximum"
    },
    "voltage_pu": {
      "type": "number",
      "exclusiveMinimum": 0,
      "default": 1,
      "description": "Voltage before the fault, per unit of nominal"
    },
    "devices": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1
          },
          "name": {
            "type": "string",
            "minLength": 1
          },
          "element_id": {
            "type": "string",
            "minLength": 1,
            "description": "Line, transformer, switch or source whose current the device measures"
          },
          "side": {
            "enum": [
              "from",
              "to",
              "hv",
              "lv",
              "tv",
              "bus"
            ],
            "description": "End of the element where the device sits"
          },
          "curve": {
            "enum": [
              "iec_standard_inverse",
              "iec_very_inverse",
              "iec_extremely_inverse",
              "iec_long_time",
              "ieee_moderately_inverse",
              "ieee_very_inverse",
              "ieee_extremely_inverse",
              "definite_time"
            ]
          },
          "pickup_a": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Setting current on the primary side"
          },
          "time_setting": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Time multiplier (IEC), time dial (IEEE), or seconds for definite time"
          },
          "instantaneous_a": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Instantaneous element on the primary side, or null"
          },
          "breaker_s": {
            "type": "number",
            "minimum": 0,
            "description": "Opening time of the breaker"
          },
          "earth": {
            "anyOf": [
              {
                "type": "object",
                "additionalProperties": false,
                "properties": {
                  "curve": {
                    "enum": [
                      "iec_standard_inverse",
                      "iec_very_inverse",
                      "iec_extremely_inverse",
                      "iec_long_time",
                      "ieee_moderately_inverse",
                      "ieee_very_inverse",
                      "ieee_extremely_inverse",
                      "definite_time"
                    ]
                  },
                  "pickup_a": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "description": "Setting for the residual current 3 I0, on the primary side"
                  },
                  "time_setting": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "description": "Time multiplier (IEC), time dial (IEEE), or seconds for definite time"
                  },
                  "instantaneous_a": {
                    "anyOf": [
                      {
                        "type": "number",
                        "exclusiveMinimum": 0
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Instantaneous element for 3 I0, or null"
                  }
                },
                "required": [
                  "curve",
                  "pickup_a",
                  "time_setting",
                  "instantaneous_a"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Earth-fault element, or null"
          }
        },
        "required": [
          "id",
          "name",
          "element_id",
          "side",
          "curve",
          "pickup_a",
          "time_setting",
          "instantaneous_a",
          "breaker_s"
        ]
      },
      "minItems": 1
    },
    "pairs": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "primary_id": {
            "type": "string",
            "minLength": 1,
            "description": "Device nearest to the fault"
          },
          "backup_id": {
            "type": "string",
            "minLength": 1
          },
          "fault_terminal_id": {
            "type": "string",
            "minLength": 1
          }
        },
        "required": [
          "primary_id",
          "backup_id",
          "fault_terminal_id"
        ]
      }
    },
    "margin_s": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Smallest time between both relays: breaker, overshoot, errors and safety"
    },
    "faults": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "id": {
            "type": "string",
            "minLength": 1
          },
          "name": {
            "type": "string",
            "minLength": 1
          },
          "element_id": {
            "type": "string",
            "minLength": 1,
            "description": "Terminal or line where the fault is"
          },
          "position_percent": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0,
                "exclusiveMaximum": 100
              },
              {
                "type": "null"
              }
            ],
            "description": "Distance from the from end of the line in percent of its length, or null at a terminal"
          },
          "fault_type": {
            "enum": [
              "three_phase",
              "phase_to_phase",
              "phase_to_earth",
              "two_phase_to_earth"
            ]
          },
          "fault_r_ohm": {
            "type": "number",
            "minimum": 0,
            "description": "Resistance of the fault"
          }
        },
        "required": [
          "id",
          "name",
          "element_id",
          "position_percent",
          "fault_type",
          "fault_r_ohm"
        ]
      },
      "description": "Faults for which the order of tripping is worked out"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "case",
    "voltage_pu",
    "devices",
    "pairs",
    "margin_s"
  ]
} as const;
