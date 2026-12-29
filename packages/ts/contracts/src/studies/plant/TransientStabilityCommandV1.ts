// Generated from versioned repository contract.

export interface TransientStabilityCommandV1 {
  schema_version: "1.0.0";
  study: "transient_stability";
  id: string;
  fault_terminal_id: string;
  /**
   * Fault resistance of the three-phase fault
   */
  fault_r_ohm: number;
  /**
   * Duration of the fault
   */
  clearing_s: number;
  /**
   * Lines, transformers or reactors that open to clear the fault; empty: the fault clears by itself
   */
  opened_element_ids: string[];
  /**
   * @minItems 1
   */
  machines: [
    {
      machine_id: string;
      /**
       * Stored energy over rated power, on the machine rating
       */
      inertia_h_s: number;
      /**
       * Transient reactance, on the machine rating
       */
      xd_transient_pu: number;
      /**
       * Power per unit of speed deviation, on the machine rating; 0 is the safe choice
       */
      damping_pu: number;
    },
    ...{
      machine_id: string;
      /**
       * Stored energy over rated power, on the machine rating
       */
      inertia_h_s: number;
      /**
       * Transient reactance, on the machine rating
       */
      xd_transient_pu: number;
      /**
       * Power per unit of speed deviation, on the machine rating; 0 is the safe choice
       */
      damping_pu: number;
    }[]
  ];
  /**
   * Simulated time after the fault starts
   */
  duration_s: number;
  /**
   * Also search the longest fault that stays stable
   */
  find_critical_time: boolean;
  /**
   * Machines with field, dampers and saturation; all others keep a constant voltage behind the transient reactance
   */
  rotor_circuits?: {
    machine_id: string;
    /**
     * Synchronous reactance, d axis, unsaturated
     */
    xd_pu: number;
    /**
     * Synchronous reactance, q axis, unsaturated
     */
    xq_pu: number;
    /**
     * Stator leakage reactance
     */
    xl_pu: number;
    /**
     * Stator resistance
     */
    ra_pu: number;
    /**
     * Open-circuit transient time constant, d axis
     */
    td0_transient_s: number;
    /**
     * Subtransient reactance, d axis; null: no damper
     */
    xd_subtransient_pu: number | null;
    /**
     * Open-circuit subtransient time constant, d axis; null: no damper
     */
    td0_subtransient_s: number | null;
    /**
     * Transient reactance, q axis; null: salient poles
     */
    xq_transient_pu: number | null;
    /**
     * Open-circuit transient time constant, q axis; null: salient poles
     */
    tq0_transient_s: number | null;
    /**
     * Subtransient reactance, q axis; null: no damper
     */
    xq_subtransient_pu: number | null;
    /**
     * Open-circuit subtransient time constant, q axis; null: no damper
     */
    tq0_subtransient_s: number | null;
    /**
     * Extra field current at 1.0 pu voltage over that of the air-gap line; null: no saturation
     */
    saturation_1_0: number | null;
    /**
     * The same at 1.2 pu voltage; null: no saturation
     */
    saturation_1_2: number | null;
  }[];
  /**
   * Voltage regulator and exciter: gain (1 + s lead) / (1 + s lag) / (1 + s exciter)
   */
  regulators?: {
    machine_id: string;
    /**
     * Field voltage per unit of voltage error
     */
    gain: number;
    /**
     * Time constant of the voltage measurement
     */
    measuring_s: number;
    /**
     * Lead time constant; 0: none
     */
    lead_s: number;
    /**
     * Lag time constant; 0: none
     */
    lag_s: number;
    /**
     * Time constant of the exciter; 0: thyristors that act at once
     */
    exciter_s: number;
    /**
     * Lowest field voltage
     */
    field_min_pu: number;
    /**
     * Ceiling of the field voltage
     */
    field_max_pu: number;
  }[];
  /**
   * Power system stabiliser: speed through a washout and two lead-lag stages into the regulator
   */
  stabilisers?: {
    machine_id: string;
    /**
     * Per unit of voltage for each per unit of speed
     */
    gain: number;
    /**
     * Washout time constant
     */
    washout_s: number;
    /**
     * Lead of the first stage
     */
    lead_1_s: number;
    /**
     * Lag of the first stage; 0: no stage
     */
    lag_1_s: number;
    /**
     * Lead of the second stage
     */
    lead_2_s: number;
    /**
     * Lag of the second stage; 0: no stage
     */
    lag_2_s: number;
    /**
     * Largest signal in either direction
     */
    limit_pu: number;
  }[];
  /**
   * Governor and turbine
   */
  governors?: {
    machine_id: string;
    kind: "steam" | "hydro";
    /**
     * Speed change that opens the gate fully
     */
    droop_pu: number;
    /**
     * Time constant of valve or gate
     */
    servo_s: number;
    /**
     * Smallest opening
     */
    gate_min_pu: number;
    /**
     * Largest opening
     */
    gate_max_pu: number;
    /**
     * Steam: high-pressure share times the reheat time; null: 0
     */
    lead_s: number | null;
    /**
     * Steam: reheat time constant; null: none
     */
    reheat_s: number | null;
    /**
     * Hydro: water starting time; null: 0
     */
    water_s: number | null;
    /**
     * Hydro: temporary droop; null: none
     */
    temporary_droop_pu: number | null;
    /**
     * Hydro: reset time of the temporary droop; null: none
     */
    reset_s: number | null;
  }[];
}

export const transientStabilityCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:transient-stability-command",
  "title": "TransientStabilityCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "transient_stability"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "fault_terminal_id": {
      "type": "string",
      "minLength": 1
    },
    "fault_r_ohm": {
      "type": "number",
      "minimum": 0,
      "default": 0,
      "description": "Fault resistance of the three-phase fault"
    },
    "clearing_s": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Duration of the fault"
    },
    "opened_element_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "minLength": 1
      },
      "description": "Lines, transformers or reactors that open to clear the fault; empty: the fault clears by itself"
    },
    "machines": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "machine_id": {
            "type": "string",
            "minLength": 1
          },
          "inertia_h_s": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Stored energy over rated power, on the machine rating"
          },
          "xd_transient_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Transient reactance, on the machine rating"
          },
          "damping_pu": {
            "type": "number",
            "minimum": 0,
            "description": "Power per unit of speed deviation, on the machine rating; 0 is the safe choice"
          }
        },
        "required": [
          "machine_id",
          "inertia_h_s",
          "xd_transient_pu",
          "damping_pu"
        ]
      },
      "minItems": 1
    },
    "duration_s": {
      "type": "number",
      "exclusiveMinimum": 0,
      "maximum": 60,
      "description": "Simulated time after the fault starts"
    },
    "find_critical_time": {
      "type": "boolean",
      "description": "Also search the longest fault that stays stable"
    },
    "rotor_circuits": {
      "type": "array",
      "description": "Machines with field, dampers and saturation; all others keep a constant voltage behind the transient reactance",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "machine_id": {
            "type": "string",
            "minLength": 1
          },
          "xd_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Synchronous reactance, d axis, unsaturated"
          },
          "xq_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Synchronous reactance, q axis, unsaturated"
          },
          "xl_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Stator leakage reactance"
          },
          "ra_pu": {
            "type": "number",
            "minimum": 0,
            "description": "Stator resistance"
          },
          "td0_transient_s": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Open-circuit transient time constant, d axis"
          },
          "xd_subtransient_pu": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Subtransient reactance, d axis; null: no damper"
          },
          "td0_subtransient_s": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Open-circuit subtransient time constant, d axis; null: no damper"
          },
          "xq_transient_pu": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Transient reactance, q axis; null: salient poles"
          },
          "tq0_transient_s": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Open-circuit transient time constant, q axis; null: salient poles"
          },
          "xq_subtransient_pu": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Subtransient reactance, q axis; null: no damper"
          },
          "tq0_subtransient_s": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Open-circuit subtransient time constant, q axis; null: no damper"
          },
          "saturation_1_0": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Extra field current at 1.0 pu voltage over that of the air-gap line; null: no saturation"
          },
          "saturation_1_2": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "The same at 1.2 pu voltage; null: no saturation"
          }
        },
        "required": [
          "machine_id",
          "xd_pu",
          "xq_pu",
          "xl_pu",
          "ra_pu",
          "td0_transient_s",
          "xd_subtransient_pu",
          "td0_subtransient_s",
          "xq_transient_pu",
          "tq0_transient_s",
          "xq_subtransient_pu",
          "tq0_subtransient_s",
          "saturation_1_0",
          "saturation_1_2"
        ]
      }
    },
    "regulators": {
      "type": "array",
      "description": "Voltage regulator and exciter: gain (1 + s lead) / (1 + s lag) / (1 + s exciter)",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "machine_id": {
            "type": "string",
            "minLength": 1
          },
          "gain": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Field voltage per unit of voltage error"
          },
          "measuring_s": {
            "type": "number",
            "minimum": 0,
            "description": "Time constant of the voltage measurement"
          },
          "lead_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lead time constant; 0: none"
          },
          "lag_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lag time constant; 0: none"
          },
          "exciter_s": {
            "type": "number",
            "minimum": 0,
            "description": "Time constant of the exciter; 0: thyristors that act at once"
          },
          "field_min_pu": {
            "type": "number",
            "description": "Lowest field voltage"
          },
          "field_max_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Ceiling of the field voltage"
          }
        },
        "required": [
          "machine_id",
          "gain",
          "measuring_s",
          "lead_s",
          "lag_s",
          "exciter_s",
          "field_min_pu",
          "field_max_pu"
        ]
      }
    },
    "stabilisers": {
      "type": "array",
      "description": "Power system stabiliser: speed through a washout and two lead-lag stages into the regulator",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "machine_id": {
            "type": "string",
            "minLength": 1
          },
          "gain": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Per unit of voltage for each per unit of speed"
          },
          "washout_s": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Washout time constant"
          },
          "lead_1_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lead of the first stage"
          },
          "lag_1_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lag of the first stage; 0: no stage"
          },
          "lead_2_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lead of the second stage"
          },
          "lag_2_s": {
            "type": "number",
            "minimum": 0,
            "description": "Lag of the second stage; 0: no stage"
          },
          "limit_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Largest signal in either direction"
          }
        },
        "required": [
          "machine_id",
          "gain",
          "washout_s",
          "lead_1_s",
          "lag_1_s",
          "lead_2_s",
          "lag_2_s",
          "limit_pu"
        ]
      }
    },
    "governors": {
      "type": "array",
      "description": "Governor and turbine",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "machine_id": {
            "type": "string",
            "minLength": 1
          },
          "kind": {
            "enum": [
              "steam",
              "hydro"
            ]
          },
          "droop_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Speed change that opens the gate fully"
          },
          "servo_s": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Time constant of valve or gate"
          },
          "gate_min_pu": {
            "type": "number",
            "minimum": 0,
            "description": "Smallest opening"
          },
          "gate_max_pu": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Largest opening"
          },
          "lead_s": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Steam: high-pressure share times the reheat time; null: 0"
          },
          "reheat_s": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Steam: reheat time constant; null: none"
          },
          "water_s": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Hydro: water starting time; null: 0"
          },
          "temporary_droop_pu": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Hydro: temporary droop; null: none"
          },
          "reset_s": {
            "anyOf": [
              {
                "type": "number",
                "minimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Hydro: reset time of the temporary droop; null: none"
          }
        },
        "required": [
          "machine_id",
          "kind",
          "droop_pu",
          "servo_s",
          "gate_min_pu",
          "gate_max_pu",
          "lead_s",
          "reheat_s",
          "water_s",
          "temporary_droop_pu",
          "reset_s"
        ]
      }
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "fault_terminal_id",
    "fault_r_ohm",
    "clearing_s",
    "opened_element_ids",
    "machines",
    "duration_s",
    "find_critical_time"
  ]
} as const;
