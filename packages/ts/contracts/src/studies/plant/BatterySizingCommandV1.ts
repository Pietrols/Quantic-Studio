// Generated from versioned repository contract.

export interface BatterySizingCommandV1 {
  schema_version: "1.0.0";
  study: "battery_sizing";
  id: string;
  /**
   * What the battery feeds after the charger is lost
   *
   * @minItems 1
   * @maxItems 200
   */
  loads: [
    {
      name: string;
      value: number;
      unit: "A" | "W";
      start_min: number;
      duration_min: number;
      /**
       * May come at any moment, so its start does not matter
       */
      any_time: boolean;
    },
    ...{
      name: string;
      value: number;
      unit: "A" | "W";
      start_min: number;
      duration_min: number;
      /**
       * May come at any moment, so its start does not matter
       */
      any_time: boolean;
    }[]
  ];
  /**
   * Highest voltage the connected equipment allows
   */
  v_max_v: number;
  /**
   * Lowest voltage at the battery terminals
   */
  v_min_v: number;
  /**
   * Charging voltage of one cell
   */
  charge_v_per_cell: number;
  /**
   * Rated ampere-hours of the reference cell
   */
  cell_ah: number;
  /**
   * End voltage per cell for which the curve holds
   */
  curve_end_v: number;
  /**
   * Discharge data of the reference cell, from its data sheet
   *
   * @minItems 2
   * @maxItems 100
   */
  curve: [
    {
      minutes: number;
      /**
       * Constant current the reference cell holds for this time
       */
      amperes: number;
    },
    {
      minutes: number;
      /**
       * Constant current the reference cell holds for this time
       */
      amperes: number;
    },
    ...{
      minutes: number;
      /**
       * Constant current the reference cell holds for this time
       */
      amperes: number;
    }[]
  ];
  /**
   * More capacity for a cold battery room; 1 at the temperature of the data sheet
   */
  temperature_factor: number;
  /**
   * Room for growth
   */
  reserve_factor: number;
  /**
   * 1.25 if the battery is replaced at 80 % of its rating
   */
  ageing_factor: number;
}

export const batterySizingCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:battery-sizing-command",
  "title": "BatterySizingCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "battery_sizing"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "loads": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "name": {
            "type": "string",
            "minLength": 1
          },
          "value": {
            "type": "number",
            "exclusiveMinimum": 0
          },
          "unit": {
            "enum": [
              "A",
              "W"
            ]
          },
          "start_min": {
            "type": "number",
            "minimum": 0
          },
          "duration_min": {
            "type": "number",
            "exclusiveMinimum": 0
          },
          "any_time": {
            "type": "boolean",
            "description": "May come at any moment, so its start does not matter"
          }
        },
        "required": [
          "name",
          "value",
          "unit",
          "start_min",
          "duration_min",
          "any_time"
        ]
      },
      "minItems": 1,
      "description": "What the battery feeds after the charger is lost",
      "maxItems": 200
    },
    "v_max_v": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Highest voltage the connected equipment allows"
    },
    "v_min_v": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Lowest voltage at the battery terminals"
    },
    "charge_v_per_cell": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Charging voltage of one cell"
    },
    "cell_ah": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Rated ampere-hours of the reference cell"
    },
    "curve_end_v": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "End voltage per cell for which the curve holds"
    },
    "curve": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "minutes": {
            "type": "number",
            "exclusiveMinimum": 0
          },
          "amperes": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Constant current the reference cell holds for this time"
          }
        },
        "required": [
          "minutes",
          "amperes"
        ]
      },
      "minItems": 2,
      "description": "Discharge data of the reference cell, from its data sheet",
      "maxItems": 100
    },
    "temperature_factor": {
      "type": "number",
      "minimum": 0.5,
      "maximum": 5,
      "description": "More capacity for a cold battery room; 1 at the temperature of the data sheet"
    },
    "reserve_factor": {
      "type": "number",
      "minimum": 1,
      "maximum": 5,
      "description": "Room for growth"
    },
    "ageing_factor": {
      "type": "number",
      "minimum": 1,
      "maximum": 5,
      "description": "1.25 if the battery is replaced at 80 % of its rating"
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "loads",
    "v_max_v",
    "v_min_v",
    "charge_v_per_cell",
    "cell_ah",
    "curve_end_v",
    "curve",
    "temperature_factor",
    "reserve_factor",
    "ageing_factor"
  ]
} as const;
