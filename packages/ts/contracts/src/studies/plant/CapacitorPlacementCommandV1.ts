// Generated from versioned repository contract.

export interface CapacitorPlacementCommandV1 {
  schema_version: "1.0.0";
  study: "capacitor_placement";
  id: string;
  /**
   * Terminals where a bank may stand, and how many steps fit there
   *
   * @minItems 1
   * @maxItems 40
   */
  places: [
    {
      terminal_id: string;
      max_steps: number;
    },
    ...{
      terminal_id: string;
      max_steps: number;
    }[]
  ];
  /**
   * Size of one step at nominal voltage
   */
  step_mvar: number;
  /**
   * Load levels of a year
   *
   * @minItems 1
   * @maxItems 12
   */
  levels:
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ]
    | [
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        },
        {
          /**
           * All loads together, relative to the network data
           */
          load_percent: number;
          /**
           * Hours per year at this level
           */
          hours: number;
        }
      ];
  /**
   * Price of the lost energy, in any currency
   */
  energy_cost_per_mwh: number;
  /**
   * Price of each place that gets a bank, without its steps
   */
  place_cost: number;
  /**
   * Price of one step
   */
  step_cost: number;
  /**
   * Planning period
   */
  years: number;
  /**
   * Interest per year for the present value
   */
  interest_percent: number;
  v_min_pu: number;
  v_max_pu: number;
}

export const capacitorPlacementCommandV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:studies:capacitor-placement-command",
  "title": "CapacitorPlacementCommandV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "study": {
      "const": "capacitor_placement"
    },
    "id": {
      "type": "string",
      "minLength": 1
    },
    "places": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "terminal_id": {
            "type": "string",
            "minLength": 1
          },
          "max_steps": {
            "type": "integer",
            "minimum": 1,
            "maximum": 50
          }
        },
        "required": [
          "terminal_id",
          "max_steps"
        ]
      },
      "minItems": 1,
      "description": "Terminals where a bank may stand, and how many steps fit there",
      "maxItems": 40
    },
    "step_mvar": {
      "type": "number",
      "exclusiveMinimum": 0,
      "description": "Size of one step at nominal voltage"
    },
    "levels": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "load_percent": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "All loads together, relative to the network data"
          },
          "hours": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Hours per year at this level"
          }
        },
        "required": [
          "load_percent",
          "hours"
        ]
      },
      "minItems": 1,
      "description": "Load levels of a year",
      "maxItems": 12
    },
    "energy_cost_per_mwh": {
      "type": "number",
      "minimum": 0,
      "description": "Price of the lost energy, in any currency"
    },
    "place_cost": {
      "type": "number",
      "minimum": 0,
      "description": "Price of each place that gets a bank, without its steps"
    },
    "step_cost": {
      "type": "number",
      "minimum": 0,
      "description": "Price of one step"
    },
    "years": {
      "type": "integer",
      "minimum": 1,
      "maximum": 60,
      "description": "Planning period"
    },
    "interest_percent": {
      "type": "number",
      "minimum": 0,
      "description": "Interest per year for the present value"
    },
    "v_min_pu": {
      "type": "number",
      "exclusiveMinimum": 0
    },
    "v_max_pu": {
      "type": "number",
      "exclusiveMinimum": 0
    }
  },
  "required": [
    "schema_version",
    "study",
    "id",
    "places",
    "step_mvar",
    "levels",
    "energy_cost_per_mwh",
    "place_cost",
    "step_cost",
    "years",
    "interest_percent",
    "v_min_pu",
    "v_max_pu"
  ]
} as const;
