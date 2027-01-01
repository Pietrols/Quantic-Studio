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
   * @minItems 0
   */
  devices: {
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
    /**
     * Overcurrent curve, or null for a relay without a phase overcurrent element
     */
    curve:
      | (
          | "iec_standard_inverse"
          | "iec_very_inverse"
          | "iec_extremely_inverse"
          | "iec_long_time"
          | "ieee_moderately_inverse"
          | "ieee_very_inverse"
          | "ieee_extremely_inverse"
          | "definite_time"
          | "points"
        )
      | null;
    /**
     * Setting current on the primary side, or null without the element or with points
     */
    pickup_a: number | null;
    /**
     * Time multiplier (IEC), time dial (IEEE), or seconds for definite time, or null without the element or with points
     */
    time_setting: number | null;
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
        | "definite_time"
        | "points";
      /**
       * Setting for the residual current 3 I0, on the primary side, or null with points
       */
      pickup_a: number | null;
      /**
       * Time multiplier (IEC), time dial (IEEE), or seconds for definite time, or null with points
       */
      time_setting: number | null;
      /**
       * Instantaneous element for 3 I0, or null
       */
      instantaneous_a: number | null;
      /**
       * Direction in which the element acts, or null for both
       */
      direction?: {
        /**
         * Forward looks into the element, reverse looks away from it
         */
        looks: "forward" | "reverse";
        /**
         * Characteristic angle: the relay is most sensitive when the current lags the voltage by this much
         */
        angle_degree: number;
        /**
         * Voltage that the residual or negative-sequence current is compared with
         */
        polarised_by: "residual_voltage" | "negative_sequence";
      } | null;
      /**
       * Data sheet curve for the curve type points: current and time, from the smallest current up. For a fuse or a band this is the fast edge, or null
       */
      points?:
        | [
            {
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            },
            {
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            },
            ...{
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            }[]
          ]
        | null;
      /**
       * Slow edge of the same device: total clearing of a fuse, latest opening of a breaker, or null
       */
      clearing_points?:
        | [
            {
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            },
            {
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            },
            ...{
              /**
               * Primary A
               */
              amperes: number;
              /**
               * Time
               */
              seconds: number;
            }[]
          ]
        | null;
    } | null;
    /**
     * Distance element with mho zones, or null
     */
    distance?: {
      /**
       * Angle of the reach, usually the angle of the positive-sequence impedance of the line
       */
      line_angle_degree: number;
      /**
       * Residual compensation (Z0 - Z1) / (3 Z1), magnitude
       */
      k0_magnitude: number;
      /**
       * Residual compensation, angle
       */
      k0_degree: number;
      /**
       * @minItems 1
       * @maxItems 5
       */
      zones:
        | [
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            }
          ]
        | [
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            }
          ]
        | [
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            }
          ]
        | [
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            }
          ]
        | [
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            },
            {
              /**
               * Forward looks into the element, reverse looks away from it
               */
              direction: "forward" | "reverse";
              /**
               * Reach in ohm on the primary side
               */
              reach_ohm: number;
              /**
               * Time of the zone, without the breaker
               */
              time_s: number;
            }
          ];
    } | null;
    /**
     * Direction in which the element acts, or null for both
     */
    direction?: {
      /**
       * Forward looks into the element, reverse looks away from it
       */
      looks: "forward" | "reverse";
      /**
       * Characteristic angle: the relay is most sensitive when the current lags the voltage by this much
       */
      angle_degree: number;
    } | null;
    /**
     * Data sheet curve for the curve type points: current and time, from the smallest current up. For a fuse or a band this is the fast edge, or null
     */
    points?:
      | [
          {
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          },
          {
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          },
          ...{
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          }[]
        ]
      | null;
    /**
     * Slow edge of the same device: total clearing of a fuse, latest opening of a breaker, or null
     */
    clearing_points?:
      | [
          {
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          },
          {
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          },
          ...{
            /**
             * Primary A
             */
            amperes: number;
            /**
             * Time
             */
            seconds: number;
          }[]
        ]
      | null;
  }[];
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
     * Terminal, line or transformer where the fault is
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
    /**
     * Transformer only: the terminals of this winding, between the relay and the winding
     */
    side?: ("hv" | "lv" | "tv") | null;
  }[];
  /**
   * Differential zones. A trip opens every end
   */
  differentials?: {
    id: string;
    name: string;
    /**
     * Line, transformer or terminal that the zone protects, measured at all its ends
     */
    element_id: string;
    /**
     * Smallest difference current that trips, primary A on the from or HV side
     */
    pickup_a: number;
    /**
     * First slope: difference current in percent of the bias current
     */
    slope_1_percent: number;
    /**
     * Bias current where the second slope starts, primary A on the from or HV side
     */
    corner_a: number;
    /**
     * Second slope
     */
    slope_2_percent: number;
    /**
     * Time of the relay, without the breaker
     */
    time_s: number;
    /**
     * Opening time of the breakers at all ends
     */
    breaker_s: number;
    /**
     * The relay blocks or restrains on the harmonics of an inrush. A statement about the relay, not calculated
     */
    inrush_restraint?: boolean;
  }[];
  /**
   * Thermal limits: I2t of a fault until it is cleared must stay below ka2 x seconds
   */
  withstands?: {
    /**
     * Line or transformer that must survive the fault
     */
    element_id: string;
    /**
     * Side on which the current is given
     */
    side: "from" | "to" | "hv" | "lv" | "tv";
    /**
     * Short-time current that the element can carry
     */
    ka: number;
    /**
     * for this long
     */
    seconds: number;
    /**
     * It also has to survive when one of the devices that open first fails, or all of them
     */
    with_backup?: boolean;
  }[];
  /**
   * Currents that no overcurrent element of the same element may trip for
   */
  must_pass?: {
    name: string;
    /**
     * Element that carries the current
     */
    element_id: string;
    /**
     * Side on which the current is given
     */
    side: "from" | "to" | "hv" | "lv" | "tv" | "bus";
    /**
     * Currents that flow this long without a fault, such as the start of a motor or the inrush of a transformer
     *
     * @minItems 1
     * @maxItems 200
     */
    points: [
      {
        /**
         * Primary A
         */
        amperes: number;
        /**
         * Time
         */
        seconds: number;
      },
      ...{
        /**
         * Primary A
         */
        amperes: number;
        /**
         * Time
         */
        seconds: number;
      }[]
    ];
    /**
     * Into the element at this side, or out of it. Not given: the check of a directional element stays open
     */
    flows?: ("in" | "out") | null;
    /**
     * Residual current 3 I0 that comes with it, primary A. Not given: the check of an earth element stays open
     */
    residual_a?: number | null;
    /**
     * What leaves at the other side: the same power, or nothing as in the inrush of a transformer. Not given: the check of a differential zone stays open
     */
    other_side?: ("same_power" | "nothing") | null;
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
            "anyOf": [
              {
                "enum": [
                  "iec_standard_inverse",
                  "iec_very_inverse",
                  "iec_extremely_inverse",
                  "iec_long_time",
                  "ieee_moderately_inverse",
                  "ieee_very_inverse",
                  "ieee_extremely_inverse",
                  "definite_time",
                  "points"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Overcurrent curve, or null for a relay without a phase overcurrent element"
          },
          "pickup_a": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Setting current on the primary side, or null without the element or with points"
          },
          "time_setting": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Time multiplier (IEC), time dial (IEEE), or seconds for definite time, or null without the element or with points"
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
                      "definite_time",
                      "points"
                    ]
                  },
                  "pickup_a": {
                    "anyOf": [
                      {
                        "type": "number",
                        "exclusiveMinimum": 0
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Setting for the residual current 3 I0, on the primary side, or null with points"
                  },
                  "time_setting": {
                    "anyOf": [
                      {
                        "type": "number",
                        "exclusiveMinimum": 0
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Time multiplier (IEC), time dial (IEEE), or seconds for definite time, or null with points"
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
                  },
                  "direction": {
                    "anyOf": [
                      {
                        "type": "object",
                        "additionalProperties": false,
                        "properties": {
                          "looks": {
                            "enum": [
                              "forward",
                              "reverse"
                            ],
                            "description": "Forward looks into the element, reverse looks away from it"
                          },
                          "angle_degree": {
                            "type": "number",
                            "minimum": -90,
                            "maximum": 90,
                            "description": "Characteristic angle: the relay is most sensitive when the current lags the voltage by this much"
                          },
                          "polarised_by": {
                            "enum": [
                              "residual_voltage",
                              "negative_sequence"
                            ],
                            "description": "Voltage that the residual or negative-sequence current is compared with"
                          }
                        },
                        "required": [
                          "looks",
                          "angle_degree",
                          "polarised_by"
                        ]
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Direction in which the element acts, or null for both"
                  },
                  "points": {
                    "anyOf": [
                      {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": 200,
                        "items": {
                          "type": "object",
                          "additionalProperties": false,
                          "properties": {
                            "amperes": {
                              "type": "number",
                              "exclusiveMinimum": 0,
                              "description": "Primary A"
                            },
                            "seconds": {
                              "type": "number",
                              "exclusiveMinimum": 0,
                              "description": "Time"
                            }
                          },
                          "required": [
                            "amperes",
                            "seconds"
                          ]
                        }
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Data sheet curve for the curve type points: current and time, from the smallest current up. For a fuse or a band this is the fast edge, or null"
                  },
                  "clearing_points": {
                    "anyOf": [
                      {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": 200,
                        "items": {
                          "type": "object",
                          "additionalProperties": false,
                          "properties": {
                            "amperes": {
                              "type": "number",
                              "exclusiveMinimum": 0,
                              "description": "Primary A"
                            },
                            "seconds": {
                              "type": "number",
                              "exclusiveMinimum": 0,
                              "description": "Time"
                            }
                          },
                          "required": [
                            "amperes",
                            "seconds"
                          ]
                        }
                      },
                      {
                        "type": "null"
                      }
                    ],
                    "description": "Slow edge of the same device: total clearing of a fuse, latest opening of a breaker, or null"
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
          },
          "distance": {
            "anyOf": [
              {
                "type": "object",
                "additionalProperties": false,
                "properties": {
                  "line_angle_degree": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "maximum": 90,
                    "description": "Angle of the reach, usually the angle of the positive-sequence impedance of the line"
                  },
                  "k0_magnitude": {
                    "type": "number",
                    "minimum": 0,
                    "description": "Residual compensation (Z0 - Z1) / (3 Z1), magnitude"
                  },
                  "k0_degree": {
                    "type": "number",
                    "minimum": -180,
                    "maximum": 180,
                    "description": "Residual compensation, angle"
                  },
                  "zones": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 5,
                    "items": {
                      "type": "object",
                      "additionalProperties": false,
                      "properties": {
                        "direction": {
                          "enum": [
                            "forward",
                            "reverse"
                          ],
                          "description": "Forward looks into the element, reverse looks away from it"
                        },
                        "reach_ohm": {
                          "type": "number",
                          "exclusiveMinimum": 0,
                          "description": "Reach in ohm on the primary side"
                        },
                        "time_s": {
                          "type": "number",
                          "minimum": 0,
                          "description": "Time of the zone, without the breaker"
                        }
                      },
                      "required": [
                        "direction",
                        "reach_ohm",
                        "time_s"
                      ]
                    }
                  }
                },
                "required": [
                  "line_angle_degree",
                  "k0_magnitude",
                  "k0_degree",
                  "zones"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Distance element with mho zones, or null"
          },
          "direction": {
            "anyOf": [
              {
                "type": "object",
                "additionalProperties": false,
                "properties": {
                  "looks": {
                    "enum": [
                      "forward",
                      "reverse"
                    ],
                    "description": "Forward looks into the element, reverse looks away from it"
                  },
                  "angle_degree": {
                    "type": "number",
                    "minimum": -90,
                    "maximum": 90,
                    "description": "Characteristic angle: the relay is most sensitive when the current lags the voltage by this much"
                  }
                },
                "required": [
                  "looks",
                  "angle_degree"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Direction in which the element acts, or null for both"
          },
          "points": {
            "anyOf": [
              {
                "type": "array",
                "minItems": 2,
                "maxItems": 200,
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "properties": {
                    "amperes": {
                      "type": "number",
                      "exclusiveMinimum": 0,
                      "description": "Primary A"
                    },
                    "seconds": {
                      "type": "number",
                      "exclusiveMinimum": 0,
                      "description": "Time"
                    }
                  },
                  "required": [
                    "amperes",
                    "seconds"
                  ]
                }
              },
              {
                "type": "null"
              }
            ],
            "description": "Data sheet curve for the curve type points: current and time, from the smallest current up. For a fuse or a band this is the fast edge, or null"
          },
          "clearing_points": {
            "anyOf": [
              {
                "type": "array",
                "minItems": 2,
                "maxItems": 200,
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "properties": {
                    "amperes": {
                      "type": "number",
                      "exclusiveMinimum": 0,
                      "description": "Primary A"
                    },
                    "seconds": {
                      "type": "number",
                      "exclusiveMinimum": 0,
                      "description": "Time"
                    }
                  },
                  "required": [
                    "amperes",
                    "seconds"
                  ]
                }
              },
              {
                "type": "null"
              }
            ],
            "description": "Slow edge of the same device: total clearing of a fuse, latest opening of a breaker, or null"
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
      "minItems": 0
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
            "description": "Terminal, line or transformer where the fault is"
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
          },
          "side": {
            "anyOf": [
              {
                "enum": [
                  "hv",
                  "lv",
                  "tv"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Transformer only: the terminals of this winding, between the relay and the winding"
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
    },
    "differentials": {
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
            "description": "Line, transformer or terminal that the zone protects, measured at all its ends"
          },
          "pickup_a": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Smallest difference current that trips, primary A on the from or HV side"
          },
          "slope_1_percent": {
            "type": "number",
            "minimum": 0,
            "description": "First slope: difference current in percent of the bias current"
          },
          "corner_a": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Bias current where the second slope starts, primary A on the from or HV side"
          },
          "slope_2_percent": {
            "type": "number",
            "minimum": 0,
            "description": "Second slope"
          },
          "time_s": {
            "type": "number",
            "minimum": 0,
            "description": "Time of the relay, without the breaker"
          },
          "breaker_s": {
            "type": "number",
            "minimum": 0,
            "description": "Opening time of the breakers at all ends"
          },
          "inrush_restraint": {
            "type": "boolean",
            "description": "The relay blocks or restrains on the harmonics of an inrush. A statement about the relay, not calculated"
          }
        },
        "required": [
          "id",
          "name",
          "element_id",
          "pickup_a",
          "slope_1_percent",
          "corner_a",
          "slope_2_percent",
          "time_s",
          "breaker_s"
        ]
      },
      "description": "Differential zones. A trip opens every end"
    },
    "withstands": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "element_id": {
            "type": "string",
            "minLength": 1,
            "description": "Line or transformer that must survive the fault"
          },
          "side": {
            "enum": [
              "from",
              "to",
              "hv",
              "lv",
              "tv"
            ],
            "description": "Side on which the current is given"
          },
          "ka": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Short-time current that the element can carry"
          },
          "seconds": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "for this long"
          },
          "with_backup": {
            "type": "boolean",
            "description": "It also has to survive when one of the devices that open first fails, or all of them"
          }
        },
        "required": [
          "element_id",
          "side",
          "ka",
          "seconds"
        ]
      },
      "description": "Thermal limits: I2t of a fault until it is cleared must stay below ka2 x seconds"
    },
    "must_pass": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "name": {
            "type": "string",
            "minLength": 1
          },
          "element_id": {
            "type": "string",
            "minLength": 1,
            "description": "Element that carries the current"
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
            "description": "Side on which the current is given"
          },
          "points": {
            "type": "array",
            "minItems": 1,
            "maxItems": 200,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "properties": {
                "amperes": {
                  "type": "number",
                  "exclusiveMinimum": 0,
                  "description": "Primary A"
                },
                "seconds": {
                  "type": "number",
                  "exclusiveMinimum": 0,
                  "description": "Time"
                }
              },
              "required": [
                "amperes",
                "seconds"
              ]
            },
            "description": "Currents that flow this long without a fault, such as the start of a motor or the inrush of a transformer"
          },
          "flows": {
            "anyOf": [
              {
                "enum": [
                  "in",
                  "out"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "Into the element at this side, or out of it. Not given: the check of a directional element stays open"
          },
          "residual_a": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Residual current 3 I0 that comes with it, primary A. Not given: the check of an earth element stays open"
          },
          "other_side": {
            "anyOf": [
              {
                "enum": [
                  "same_power",
                  "nothing"
                ]
              },
              {
                "type": "null"
              }
            ],
            "description": "What leaves at the other side: the same power, or nothing as in the inrush of a transformer. Not given: the check of a differential zone stays open"
          }
        },
        "required": [
          "name",
          "element_id",
          "side",
          "points"
        ]
      },
      "description": "Currents that no overcurrent element of the same element may trip for"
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
