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
