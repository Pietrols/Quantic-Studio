// Generated from versioned repository contract.

export interface ArcFlashCommandV1 {
  schema_version: "1.0.0";
  study: "arc_flash";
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
   * The 2002 edition is superseded; see the result
   */
  method: "ieee1584_2002" | "lee";
  devices: {
    id: string;
    name: string;
    /**
     * Line, transformer or source whose current the device measures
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
  }[];
  /**
   * @minItems 1
   */
  locations: [
    {
      terminal_id: string;
      equipment: "switchgear" | "mcc_panel" | "cable" | "open_air";
      /**
       * Only solid earthing counts as earthed
       */
      earthing: "earthed" | "unearthed_or_resistance";
      /**
       * Distance between conductors
       */
      gap_mm: number;
      /**
       * From the arc to the face and chest
       */
      working_distance_mm: number;
      /**
       * Device that clears the arc, or null
       */
      device_id: string | null;
      /**
       * Fixed arcing time when no device is named
       */
      clearing_s: number | null;
    },
    ...{
      terminal_id: string;
      equipment: "switchgear" | "mcc_panel" | "cable" | "open_air";
      /**
       * Only solid earthing counts as earthed
       */
      earthing: "earthed" | "unearthed_or_resistance";
      /**
       * Distance between conductors
       */
      gap_mm: number;
      /**
       * From the arc to the face and chest
       */
      working_distance_mm: number;
      /**
       * Device that clears the arc, or null
       */
      device_id: string | null;
      /**
       * Fixed arcing time when no device is named
       */
      clearing_s: number | null;
    }[]
  ];
  /**
   * Energy that defines the arc flash boundary
   */
  boundary_j_cm2: number;
  /**
   * Largest energy allowed, or null
   */
  limit_j_cm2: number | null;
}

export const arcFlashCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:arc-flash-command",
  "title": "ArcFlashCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "arc_flash"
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
    "method": {
      "enum": [
        "ieee1584_2002",
        "lee"
      ],
      "description": "The 2002 edition is superseded; see the result"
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
            "description": "Line, transformer or source whose current the device measures"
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
      }
    },
    "locations": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "terminal_id": {
            "type": "string",
            "minLength": 1
          },
          "equipment": {
            "enum": [
              "switchgear",
              "mcc_panel",
              "cable",
              "open_air"
            ]
          },
          "earthing": {
            "enum": [
              "earthed",
              "unearthed_or_resistance"
            ],
            "description": "Only solid earthing counts as earthed"
          },
          "gap_mm": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Distance between conductors"
          },
          "working_distance_mm": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "From the arc to the face and chest"
          },
          "device_id": {
            "anyOf": [
              {
                "type": "string",
                "minLength": 1
              },
              {
                "type": "null"
              }
            ],
            "description": "Device that clears the arc, or null"
          },
          "clearing_s": {
            "anyOf": [
              {
                "type": "number",
                "exclusiveMinimum": 0
              },
              {
                "type": "null"
              }
            ],
            "description": "Fixed arcing time when no device is named"
          }
        },
        "required": [
          "terminal_id",
          "equipment",
          "earthing",
          "gap_mm",
          "working_distance_mm",
          "device_id",
          "clearing_s"
        ]
      },
      "minItems": 1
    },
    "boundary_j_cm2": {
      "type": "number",
      "exclusiveMinimum": 0,
      "default": 5,
      "description": "Energy that defines the arc flash boundary"
    },
    "limit_j_cm2": {
      "anyOf": [
        {
          "type": "number",
          "exclusiveMinimum": 0
        },
        {
          "type": "null"
        }
      ],
      "description": "Largest energy allowed, or null"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "case",
    "voltage_pu",
    "method",
    "devices",
    "locations",
    "boundary_j_cm2",
    "limit_j_cm2"
  ]
} as const;
