// Generated from network-v1.schema.json. Do not edit.

export type Line = {
  [k: string]: unknown;
} & {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  from: Connection;
  to: Connection;
  type_id?: string;
  overrides?: {
    r_ohm_per_km?: number | null;
    x_ohm_per_km?: number | null;
    b_us_per_km?: number | null;
    max_current_ka?: number | null;
    end_temperature_celsius?: number | null;
    r0_ohm_per_km?: number | null;
    x0_ohm_per_km?: number | null;
    b0_us_per_km?: number | null;
    operating_temperature_celsius?: number | null;
  };
  r_ohm_per_km?: number;
  x_ohm_per_km?: number;
  b_us_per_km?: number;
  max_current_ka?: number;
  end_temperature_celsius?: number;
  type_kind?: "line" | "cable";
  model: "type" | "direct";
  length_km: number;
  parallel?: number;
  r_pu?: number;
  x_pu?: number;
  b_pu?: number;
  r0_ohm_per_km?: number;
  x0_ohm_per_km?: number;
  b0_us_per_km?: number;
  r0_pu?: number;
  x0_pu?: number;
  b0_pu?: number;
  /**
   * Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not
   */
  operating_temperature_celsius?: number;
};
export type Transformer_2W = {
  [k: string]: unknown;
} & {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  hv: Connection;
  lv: Connection;
  type_id?: string;
  overrides?: {
    sn_mva?: number | null;
    vn_hv_kv?: number | null;
    vn_lv_kv?: number | null;
    r_pu?: number | null;
    x_pu?: number | null;
    tap_ratio?: number | null;
    phase_shift_degree?: number | null;
    power_station_unit?: boolean | null;
    oltc?: boolean | null;
    uk_percent?: number | null;
    pcu_kw?: number | null;
    tap_step_percent?: number | null;
    tap_min?: number | null;
    tap_max?: number | null;
    tap_neutral?: number | null;
    tap_side?: ("hv" | "lv") | null;
    vector_group?: string | null;
    uk0_percent?: number | null;
    ur0_percent?: number | null;
    x0_magnetising_pu?: number | null;
    impedance_tolerance_percent?: number | null;
  };
  sn_mva?: number;
  vn_hv_kv?: number;
  vn_lv_kv?: number;
  r_pu?: number;
  x_pu?: number;
  tap_ratio?: number;
  phase_shift_degree?: number;
  power_station_unit?: boolean;
  oltc?: boolean;
  uk_percent?: number;
  pcu_kw?: number;
  tap_step_percent?: number;
  tap_min?: number;
  tap_max?: number;
  tap_neutral?: number;
  tap_side?: "hv" | "lv";
  vector_group?: string;
  model: "type" | "direct";
  tap_position?: number;
  tap_controller?: TapController;
  uk0_percent?: number;
  ur0_percent?: number;
  x0_magnetising_pu?: number;
  neutral_hv?: Neutral;
  neutral_lv?: Neutral;
  /**
   * Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current
   */
  impedance_tolerance_percent?: number;
};
export type Transformer_3W = {
  [k: string]: unknown;
} & {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  hv: Connection;
  lv: Connection;
  tv: Connection;
  type_id?: string;
  overrides?: {
    sn_hv_mva?: number | null;
    sn_lv_mva?: number | null;
    sn_tv_mva?: number | null;
    vn_hv_kv?: number | null;
    vn_lv_kv?: number | null;
    vn_tv_kv?: number | null;
    r_hl_pu?: number | null;
    x_hl_pu?: number | null;
    r_ht_pu?: number | null;
    x_ht_pu?: number | null;
    r_lt_pu?: number | null;
    x_lt_pu?: number | null;
    tap_step_percent?: number | null;
    tap_min?: number | null;
    tap_max?: number | null;
    tap_neutral?: number | null;
    tap_side?: ("hv" | "lv" | "tv") | null;
    vector_group?: string | null;
    phase_shift_lv_degree?: number | null;
    phase_shift_tv_degree?: number | null;
    r0_hl_pu?: number | null;
    x0_hl_pu?: number | null;
    r0_ht_pu?: number | null;
    x0_ht_pu?: number | null;
    r0_lt_pu?: number | null;
    x0_lt_pu?: number | null;
    impedance_tolerance_percent?: number | null;
  };
  sn_hv_mva?: number;
  sn_lv_mva?: number;
  sn_tv_mva?: number;
  vn_hv_kv?: number;
  vn_lv_kv?: number;
  vn_tv_kv?: number;
  r_hl_pu?: number;
  x_hl_pu?: number;
  r_ht_pu?: number;
  x_ht_pu?: number;
  r_lt_pu?: number;
  x_lt_pu?: number;
  tap_step_percent?: number;
  tap_min?: number;
  tap_max?: number;
  tap_neutral?: number;
  tap_side?: "hv" | "lv" | "tv";
  vector_group?: string;
  phase_shift_lv_degree?: number;
  phase_shift_tv_degree?: number;
  model: "type" | "direct";
  tap_position?: number;
  tap_controller?: TapController;
  r0_hl_pu?: number;
  x0_hl_pu?: number;
  r0_ht_pu?: number;
  x0_ht_pu?: number;
  r0_lt_pu?: number;
  x0_lt_pu?: number;
  neutral_hv?: Neutral;
  neutral_lv?: Neutral;
  neutral_tv?: Neutral;
  /**
   * Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current
   */
  impedance_tolerance_percent?: number;
};

export interface PowerNetworkV1 {
  schema_version: "1.1.0";
  network_id: string;
  base_mva?: number;
  types: {
    line?: LineType[];
    cable?: CableType[];
    transformer_2w?: Transformer_2WType[];
    transformer_3w?: Transformer_3WType[];
    synchronous_machine?: SynchronousMachineType[];
    asynchronous_machine?: AsynchronousMachineType[];
    load?: LoadType[];
  };
  grids: Grid[];
  areas?: Area[];
  zones?: Zone[];
  terminals: Terminal[];
  switches: Switch[];
  lines: Line[];
  transformers_2w: Transformer_2W[];
  transformers_3w: Transformer_3W[];
  loads: Load[];
  synchronous_machines: SynchronousMachine[];
  asynchronous_machines: AsynchronousMachine[];
  static_generators: StaticGenerator[];
  external_grids: ExternalGrid[];
  shunts: Shunt[];
  series_reactors: SeriesReactor[];
  scenarios: Scenario[];
  earthing_transformers?: EarthingTransformer[];
}
export interface LineType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  r_ohm_per_km?: number;
  x_ohm_per_km?: number;
  b_us_per_km?: number;
  max_current_ka?: number;
  end_temperature_celsius?: number;
  r0_ohm_per_km?: number;
  x0_ohm_per_km?: number;
  b0_us_per_km?: number;
  /**
   * Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not
   */
  operating_temperature_celsius?: number;
}
export interface CableType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  r_ohm_per_km?: number;
  x_ohm_per_km?: number;
  b_us_per_km?: number;
  max_current_ka?: number;
  end_temperature_celsius?: number;
  r0_ohm_per_km?: number;
  x0_ohm_per_km?: number;
  b0_us_per_km?: number;
  /**
   * Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not
   */
  operating_temperature_celsius?: number;
}
export interface Transformer_2WType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  sn_mva?: number;
  vn_hv_kv?: number;
  vn_lv_kv?: number;
  r_pu?: number;
  x_pu?: number;
  tap_ratio?: number;
  phase_shift_degree?: number;
  power_station_unit?: boolean;
  oltc?: boolean;
  uk_percent?: number;
  pcu_kw?: number;
  tap_step_percent?: number;
  tap_min?: number;
  tap_max?: number;
  tap_neutral?: number;
  tap_side?: "hv" | "lv";
  vector_group?: string;
  uk0_percent?: number;
  ur0_percent?: number;
  x0_magnetising_pu?: number;
  /**
   * Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current
   */
  impedance_tolerance_percent?: number;
}
export interface Transformer_3WType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  sn_hv_mva?: number;
  sn_lv_mva?: number;
  sn_tv_mva?: number;
  vn_hv_kv?: number;
  vn_lv_kv?: number;
  vn_tv_kv?: number;
  r_hl_pu?: number;
  x_hl_pu?: number;
  r_ht_pu?: number;
  x_ht_pu?: number;
  r_lt_pu?: number;
  x_lt_pu?: number;
  tap_step_percent?: number;
  tap_min?: number;
  tap_max?: number;
  tap_neutral?: number;
  tap_side?: "hv" | "lv" | "tv";
  vector_group?: string;
  phase_shift_lv_degree?: number;
  phase_shift_tv_degree?: number;
  r0_hl_pu?: number;
  x0_hl_pu?: number;
  r0_ht_pu?: number;
  x0_ht_pu?: number;
  r0_lt_pu?: number;
  x0_lt_pu?: number;
  /**
   * Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current
   */
  impedance_tolerance_percent?: number;
}
export interface SynchronousMachineType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  p_min_mw?: number;
  p_max_mw?: number;
  q_min_mvar?: number;
  q_max_mvar?: number;
  sn_mva?: number;
  vn_kv?: number;
  xdss_pu?: number;
  rdss_ohm?: number;
  cos_phi?: number;
  voltage_control_range_percent?: number;
  x2_pu?: number;
  x0_pu?: number;
}
export interface AsynchronousMachineType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  sn_mva?: number;
  vn_kv?: number;
  rated_p_mw?: number;
  rated_efficiency?: number;
  cos_phi?: number;
  locked_rotor_current_ratio?: number;
  locked_rotor_rx?: number;
  pole_pairs?: number;
}
export interface LoadType {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  rated_mva?: number;
  rated_kv?: number;
}
export interface Grid {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  frequency_hz: 50 | 60;
}
export interface Area {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
}
export interface Zone {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
}
export interface Terminal {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  grid_id: string;
  nominal_kv: number;
  phase_technology: "ABC";
  usage: "busbar" | "junction" | "internal";
  v_min_pu?: number;
  v_max_pu?: number;
  initial_vm_pu?: number;
  initial_va_degree?: number;
}
export interface Switch {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  from: Connection;
  to: Connection;
  kind: "circuit_breaker" | "disconnector" | "load_break" | "fuse" | "coupler";
  closed: boolean;
  rated_current_ka?: number;
  /**
   * Largest peak current the switch can close on
   */
  rated_making_ka?: number;
  /**
   * Symmetrical rms current it can interrupt
   */
  rated_breaking_ka?: number;
  /**
   * Thermal current it can carry for rated_short_time_s
   */
  rated_short_time_ka?: number;
  /**
   * Duration of the rated short-time current
   */
  rated_short_time_s?: number;
}
export interface Connection {
  terminal: string;
}
export interface TapController {
  enabled: boolean;
  controlled_terminal: string;
  v_setpoint_pu: number;
  deadband_pu?: number;
  lower_pu?: number;
  upper_pu?: number;
  mode: "stepped" | "continuous";
}
/**
 * Connection of a star point to earth
 */
export interface Neutral {
  earthing: "isolated" | "solid" | "impedance";
  r_ohm?: number;
  x_ohm?: number;
}
export interface Load {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  type_id?: string;
  overrides?: {
    rated_mva?: number | null;
    rated_kv?: number | null;
  };
  p_mw: number;
  q_mvar: number;
  model: "constant_power" | "constant_current" | "constant_impedance" | "zip" | "exponential";
  /**
   * @minItems 3
   * @maxItems 3
   */
  p_zip?: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  q_zip?: [number, number, number];
  p_exponent?: number;
  q_exponent?: number;
}
export interface SynchronousMachine {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  type_id?: string;
  overrides?: {
    p_min_mw?: number | null;
    p_max_mw?: number | null;
    q_min_mvar?: number | null;
    q_max_mvar?: number | null;
    sn_mva?: number | null;
    vn_kv?: number | null;
    xdss_pu?: number | null;
    rdss_ohm?: number | null;
    cos_phi?: number | null;
    voltage_control_range_percent?: number | null;
    x2_pu?: number | null;
    x0_pu?: number | null;
  };
  p_min_mw?: number;
  p_max_mw?: number;
  q_min_mvar?: number;
  q_max_mvar?: number;
  sn_mva?: number;
  vn_kv?: number;
  xdss_pu?: number;
  rdss_ohm?: number;
  cos_phi?: number;
  voltage_control_range_percent?: number;
  control: "voltage" | "pq" | "slack";
  p_mw: number;
  q_mvar?: number;
  v_setpoint_pu?: number;
  va_setpoint_degree?: number;
  controlled_terminal?: string;
  power_station_transformer_id?: string;
  x2_pu?: number;
  x0_pu?: number;
  neutral?: Neutral;
}
export interface AsynchronousMachine {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  type_id?: string;
  overrides?: {
    sn_mva?: number | null;
    vn_kv?: number | null;
    rated_p_mw?: number | null;
    rated_efficiency?: number | null;
    cos_phi?: number | null;
    locked_rotor_current_ratio?: number | null;
    locked_rotor_rx?: number | null;
    pole_pairs?: number | null;
  };
  sn_mva?: number;
  vn_kv?: number;
  rated_p_mw?: number;
  rated_efficiency?: number;
  cos_phi?: number;
  p_mw: number;
  q_mvar: number;
  locked_rotor_current_ratio?: number;
  locked_rotor_rx?: number;
  pole_pairs?: number;
}
export interface StaticGenerator {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  p_mw: number;
  q_mvar: number;
  control: "pq" | "voltage";
  v_setpoint_pu?: number;
  q_min_mvar?: number;
  q_max_mvar?: number;
  sn_mva?: number;
  /**
   * Per unit of the rated current from sn_mva
   */
  max_fault_current_pu?: number;
}
export interface ExternalGrid {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  va_setpoint_degree?: number;
  s_sc_max_mva?: number;
  s_sc_min_mva?: number;
  rx_max?: number;
  rx_min?: number;
  v_setpoint_pu?: number;
  control: "slack" | "pv" | "pq";
  p_mw?: number;
  q_mvar?: number;
  q_min_mvar?: number;
  q_max_mvar?: number;
  x2x1_max?: number;
  x2x1_min?: number;
  x0x1_max?: number;
  x0x1_min?: number;
  r0x0_max?: number;
  r0x0_min?: number;
}
export interface Shunt {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  /**
   * Active power of one step at nominal voltage
   */
  p_mw: number;
  /**
   * Reactive power of one step at nominal voltage; negative for a capacitor
   */
  q_mvar: number;
  /**
   * Number of equal steps that can be switched on
   */
  steps_max?: number;
  /**
   * Steps switched on now; all of them when left out
   */
  steps_on?: number;
  shunt_controller?: ShuntController;
}
export interface ShuntController {
  enabled: boolean;
  controlled_terminal: string;
  lower_pu: number;
  upper_pu: number;
}
export interface SeriesReactor {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  from: Connection;
  to: Connection;
  r_ohm: number;
  x_ohm: number;
  rated_current_ka?: number;
}
export interface Scenario {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  overrides: {
    element_id: string;
    fields: {
      closed?: boolean;
      out_of_service?: boolean;
      p_mw?: number;
      q_mvar?: number;
      v_setpoint_pu?: number;
      va_setpoint_degree?: number;
      tap_position?: number;
      steps_on?: number;
    };
  }[];
}
export interface EarthingTransformer {
  id: string;
  name: string;
  description?: string;
  out_of_service?: boolean;
  bus: Connection;
  r0_ohm: number;
  x0_ohm: number;
  neutral: Neutral;
}

export const powerNetworkV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.1.0:power:network",
  "title": "PowerNetworkV1",
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "schema_version": {
      "const": "1.1.0"
    },
    "network_id": {
      "type": "string",
      "minLength": 1
    },
    "base_mva": {
      "type": "number",
      "exclusiveMinimum": 0,
      "default": 100
    },
    "types": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "line": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/line_type"
          }
        },
        "cable": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/cable_type"
          }
        },
        "transformer_2w": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/transformer_2w_type"
          }
        },
        "transformer_3w": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/transformer_3w_type"
          }
        },
        "synchronous_machine": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/synchronous_machine_type"
          }
        },
        "asynchronous_machine": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/asynchronous_machine_type"
          }
        },
        "load": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/load_type"
          }
        }
      },
      "required": []
    },
    "grids": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/grid"
      }
    },
    "areas": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/area"
      }
    },
    "zones": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/zone"
      }
    },
    "terminals": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/terminal"
      }
    },
    "switches": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/switch"
      }
    },
    "lines": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/line"
      }
    },
    "transformers_2w": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/transformer_2w"
      }
    },
    "transformers_3w": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/transformer_3w"
      }
    },
    "loads": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/load"
      }
    },
    "synchronous_machines": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/synchronous_machine"
      }
    },
    "asynchronous_machines": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/asynchronous_machine"
      }
    },
    "static_generators": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/static_generator"
      }
    },
    "external_grids": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/external_grid"
      }
    },
    "shunts": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/shunt"
      }
    },
    "series_reactors": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/series_reactor"
      }
    },
    "scenarios": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/scenario"
      }
    },
    "earthing_transformers": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/earthing_transformer"
      }
    }
  },
  "required": [
    "schema_version",
    "network_id",
    "grids",
    "terminals",
    "types",
    "switches",
    "lines",
    "transformers_2w",
    "transformers_3w",
    "loads",
    "synchronous_machines",
    "asynchronous_machines",
    "static_generators",
    "external_grids",
    "shunts",
    "series_reactors",
    "scenarios"
  ],
  "$defs": {
    "identifier": {
      "type": "string",
      "minLength": 1
    },
    "connection": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "terminal": {
          "type": "string",
          "minLength": 1
        }
      },
      "required": [
        "terminal"
      ]
    },
    "grid": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "frequency_hz": {
          "enum": [
            50,
            60
          ]
        }
      },
      "required": [
        "id",
        "name",
        "frequency_hz"
      ]
    },
    "area": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "zone": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "terminal": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "grid_id": {
          "type": "string",
          "minLength": 1
        },
        "nominal_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "phase_technology": {
          "enum": [
            "ABC"
          ]
        },
        "usage": {
          "enum": [
            "busbar",
            "junction",
            "internal"
          ]
        },
        "v_min_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "v_max_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "initial_vm_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "initial_va_degree": {
          "type": "number"
        }
      },
      "required": [
        "id",
        "name",
        "grid_id",
        "nominal_kv",
        "phase_technology",
        "usage"
      ]
    },
    "switch": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "from": {
          "$ref": "#/$defs/connection"
        },
        "to": {
          "$ref": "#/$defs/connection"
        },
        "kind": {
          "enum": [
            "circuit_breaker",
            "disconnector",
            "load_break",
            "fuse",
            "coupler"
          ]
        },
        "closed": {
          "type": "boolean"
        },
        "rated_current_ka": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_making_ka": {
          "type": "number",
          "exclusiveMinimum": 0,
          "description": "Largest peak current the switch can close on"
        },
        "rated_breaking_ka": {
          "type": "number",
          "exclusiveMinimum": 0,
          "description": "Symmetrical rms current it can interrupt"
        },
        "rated_short_time_ka": {
          "type": "number",
          "exclusiveMinimum": 0,
          "description": "Thermal current it can carry for rated_short_time_s"
        },
        "rated_short_time_s": {
          "type": "number",
          "exclusiveMinimum": 0,
          "description": "Duration of the rated short-time current"
        }
      },
      "required": [
        "id",
        "name",
        "from",
        "to",
        "kind",
        "closed"
      ]
    },
    "line_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "r_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x_ohm_per_km": {
          "type": "number"
        },
        "b_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "max_current_ka": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "end_temperature_celsius": {
          "type": "number",
          "minimum": 20
        },
        "r0_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x0_ohm_per_km": {
          "type": "number"
        },
        "b0_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "operating_temperature_celsius": {
          "type": "number",
          "minimum": 20,
          "description": "Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not"
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "cable_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "r_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x_ohm_per_km": {
          "type": "number"
        },
        "b_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "max_current_ka": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "end_temperature_celsius": {
          "type": "number",
          "minimum": 20
        },
        "r0_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x0_ohm_per_km": {
          "type": "number"
        },
        "b0_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "operating_temperature_celsius": {
          "type": "number",
          "minimum": 20,
          "description": "Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not"
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "transformer_2w_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_hv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_lv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "r_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_pu": {
          "type": "number"
        },
        "tap_ratio": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "phase_shift_degree": {
          "type": "number"
        },
        "power_station_unit": {
          "type": "boolean"
        },
        "oltc": {
          "type": "boolean"
        },
        "uk_percent": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "pcu_kw": {
          "type": "number",
          "minimum": 0
        },
        "tap_step_percent": {
          "type": "number"
        },
        "tap_min": {
          "type": "integer"
        },
        "tap_max": {
          "type": "integer"
        },
        "tap_neutral": {
          "type": "integer"
        },
        "tap_side": {
          "enum": [
            "hv",
            "lv"
          ]
        },
        "vector_group": {
          "type": "string",
          "minLength": 1
        },
        "uk0_percent": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "ur0_percent": {
          "type": "number",
          "minimum": 0
        },
        "x0_magnetising_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "impedance_tolerance_percent": {
          "type": "number",
          "minimum": 0,
          "exclusiveMaximum": 100,
          "description": "Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current"
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "transformer_3w_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "sn_hv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "sn_lv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "sn_tv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_hv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_lv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_tv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "r_hl_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_hl_pu": {
          "type": "number"
        },
        "r_ht_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_ht_pu": {
          "type": "number"
        },
        "r_lt_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_lt_pu": {
          "type": "number"
        },
        "tap_step_percent": {
          "type": "number"
        },
        "tap_min": {
          "type": "integer"
        },
        "tap_max": {
          "type": "integer"
        },
        "tap_neutral": {
          "type": "integer"
        },
        "tap_side": {
          "enum": [
            "hv",
            "lv",
            "tv"
          ]
        },
        "vector_group": {
          "type": "string",
          "minLength": 1
        },
        "phase_shift_lv_degree": {
          "type": "number"
        },
        "phase_shift_tv_degree": {
          "type": "number"
        },
        "r0_hl_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_hl_pu": {
          "type": "number"
        },
        "r0_ht_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_ht_pu": {
          "type": "number"
        },
        "r0_lt_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_lt_pu": {
          "type": "number"
        },
        "impedance_tolerance_percent": {
          "type": "number",
          "minimum": 0,
          "exclusiveMaximum": 100,
          "description": "Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current"
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "synchronous_machine_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "p_min_mw": {
          "type": "number"
        },
        "p_max_mw": {
          "type": "number"
        },
        "q_min_mvar": {
          "type": "number"
        },
        "q_max_mvar": {
          "type": "number"
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "xdss_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rdss_ohm": {
          "type": "number",
          "minimum": 0
        },
        "cos_phi": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "voltage_control_range_percent": {
          "type": "number",
          "minimum": 0
        },
        "x2_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "x0_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "asynchronous_machine_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_p_mw": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_efficiency": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "cos_phi": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "locked_rotor_current_ratio": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "locked_rotor_rx": {
          "type": "number",
          "minimum": 0
        },
        "pole_pairs": {
          "type": "integer",
          "minimum": 1
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "load_type": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "rated_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        }
      },
      "required": [
        "id",
        "name"
      ]
    },
    "line": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "from": {
          "$ref": "#/$defs/connection"
        },
        "to": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "r_ohm_per_km": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x_ohm_per_km": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "b_us_per_km": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "max_current_ka": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "end_temperature_celsius": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 20
                },
                {
                  "type": "null"
                }
              ]
            },
            "r0_ohm_per_km": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_ohm_per_km": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "b0_us_per_km": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "operating_temperature_celsius": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 20
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "r_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x_ohm_per_km": {
          "type": "number"
        },
        "b_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "max_current_ka": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "end_temperature_celsius": {
          "type": "number",
          "minimum": 20
        },
        "type_kind": {
          "enum": [
            "line",
            "cable"
          ]
        },
        "model": {
          "enum": [
            "type",
            "direct"
          ]
        },
        "length_km": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "parallel": {
          "type": "integer",
          "minimum": 1
        },
        "r_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_pu": {
          "type": "number"
        },
        "b_pu": {
          "type": "number",
          "minimum": 0
        },
        "r0_ohm_per_km": {
          "type": "number",
          "minimum": 0
        },
        "x0_ohm_per_km": {
          "type": "number"
        },
        "b0_us_per_km": {
          "type": "number",
          "minimum": 0
        },
        "r0_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_pu": {
          "type": "number"
        },
        "b0_pu": {
          "type": "number",
          "minimum": 0
        },
        "operating_temperature_celsius": {
          "type": "number",
          "minimum": 20,
          "description": "Conductor temperature in normal operation. The resistance is given at 20 degC; load flow and other studies of normal operation raise it, the maximum fault current does not"
        }
      },
      "required": [
        "id",
        "name",
        "from",
        "to",
        "length_km",
        "model"
      ],
      "allOf": [
        {
          "if": {
            "properties": {
              "model": {
                "const": "type"
              }
            },
            "required": [
              "model"
            ]
          },
          "then": {
            "required": [
              "type_id"
            ]
          },
          "else": {
            "required": [],
            "not": {
              "required": [
                "type_id"
              ]
            }
          }
        }
      ]
    },
    "tap_controller": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "enabled": {
          "type": "boolean"
        },
        "controlled_terminal": {
          "type": "string",
          "minLength": 1
        },
        "v_setpoint_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "deadband_pu": {
          "type": "number",
          "minimum": 0
        },
        "lower_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "upper_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "mode": {
          "enum": [
            "stepped",
            "continuous"
          ]
        }
      },
      "required": [
        "enabled",
        "controlled_terminal",
        "v_setpoint_pu",
        "mode"
      ]
    },
    "transformer_2w": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "hv": {
          "$ref": "#/$defs/connection"
        },
        "lv": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "sn_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_hv_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_lv_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "r_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_ratio": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "phase_shift_degree": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "power_station_unit": {
              "anyOf": [
                {
                  "type": "boolean"
                },
                {
                  "type": "null"
                }
              ]
            },
            "oltc": {
              "anyOf": [
                {
                  "type": "boolean"
                },
                {
                  "type": "null"
                }
              ]
            },
            "uk_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "pcu_kw": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_step_percent": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_min": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_max": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_neutral": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_side": {
              "anyOf": [
                {
                  "enum": [
                    "hv",
                    "lv"
                  ]
                },
                {
                  "type": "null"
                }
              ]
            },
            "vector_group": {
              "anyOf": [
                {
                  "type": "string",
                  "minLength": 1
                },
                {
                  "type": "null"
                }
              ]
            },
            "uk0_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "ur0_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_magnetising_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "impedance_tolerance_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0,
                  "exclusiveMaximum": 100
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_hv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_lv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "r_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_pu": {
          "type": "number"
        },
        "tap_ratio": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "phase_shift_degree": {
          "type": "number"
        },
        "power_station_unit": {
          "type": "boolean"
        },
        "oltc": {
          "type": "boolean"
        },
        "uk_percent": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "pcu_kw": {
          "type": "number",
          "minimum": 0
        },
        "tap_step_percent": {
          "type": "number"
        },
        "tap_min": {
          "type": "integer"
        },
        "tap_max": {
          "type": "integer"
        },
        "tap_neutral": {
          "type": "integer"
        },
        "tap_side": {
          "enum": [
            "hv",
            "lv"
          ]
        },
        "vector_group": {
          "type": "string",
          "minLength": 1
        },
        "model": {
          "enum": [
            "type",
            "direct"
          ]
        },
        "tap_position": {
          "type": "integer"
        },
        "tap_controller": {
          "$ref": "#/$defs/tap_controller"
        },
        "uk0_percent": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "ur0_percent": {
          "type": "number",
          "minimum": 0
        },
        "x0_magnetising_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "neutral_hv": {
          "$ref": "#/$defs/neutral"
        },
        "neutral_lv": {
          "$ref": "#/$defs/neutral"
        },
        "impedance_tolerance_percent": {
          "type": "number",
          "minimum": 0,
          "exclusiveMaximum": 100,
          "description": "Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current"
        }
      },
      "required": [
        "id",
        "name",
        "hv",
        "lv",
        "model"
      ],
      "allOf": [
        {
          "if": {
            "properties": {
              "model": {
                "const": "type"
              }
            },
            "required": [
              "model"
            ]
          },
          "then": {
            "required": [
              "type_id"
            ]
          },
          "else": {
            "required": [],
            "not": {
              "required": [
                "type_id"
              ]
            }
          }
        }
      ]
    },
    "transformer_3w": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "hv": {
          "$ref": "#/$defs/connection"
        },
        "lv": {
          "$ref": "#/$defs/connection"
        },
        "tv": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "sn_hv_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "sn_lv_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "sn_tv_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_hv_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_lv_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_tv_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "r_hl_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x_hl_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "r_ht_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x_ht_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "r_lt_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x_lt_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_step_percent": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_min": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_max": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_neutral": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ]
            },
            "tap_side": {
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
              ]
            },
            "vector_group": {
              "anyOf": [
                {
                  "type": "string",
                  "minLength": 1
                },
                {
                  "type": "null"
                }
              ]
            },
            "phase_shift_lv_degree": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "phase_shift_tv_degree": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "r0_hl_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_hl_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "r0_ht_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_ht_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "r0_lt_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_lt_pu": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "impedance_tolerance_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0,
                  "exclusiveMaximum": 100
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "sn_hv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "sn_lv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "sn_tv_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_hv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_lv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_tv_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "r_hl_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_hl_pu": {
          "type": "number"
        },
        "r_ht_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_ht_pu": {
          "type": "number"
        },
        "r_lt_pu": {
          "type": "number",
          "minimum": 0
        },
        "x_lt_pu": {
          "type": "number"
        },
        "tap_step_percent": {
          "type": "number"
        },
        "tap_min": {
          "type": "integer"
        },
        "tap_max": {
          "type": "integer"
        },
        "tap_neutral": {
          "type": "integer"
        },
        "tap_side": {
          "enum": [
            "hv",
            "lv",
            "tv"
          ]
        },
        "vector_group": {
          "type": "string",
          "minLength": 1
        },
        "phase_shift_lv_degree": {
          "type": "number"
        },
        "phase_shift_tv_degree": {
          "type": "number"
        },
        "model": {
          "enum": [
            "type",
            "direct"
          ]
        },
        "tap_position": {
          "type": "integer"
        },
        "tap_controller": {
          "$ref": "#/$defs/tap_controller"
        },
        "r0_hl_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_hl_pu": {
          "type": "number"
        },
        "r0_ht_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_ht_pu": {
          "type": "number"
        },
        "r0_lt_pu": {
          "type": "number",
          "minimum": 0
        },
        "x0_lt_pu": {
          "type": "number"
        },
        "neutral_hv": {
          "$ref": "#/$defs/neutral"
        },
        "neutral_lv": {
          "$ref": "#/$defs/neutral"
        },
        "neutral_tv": {
          "$ref": "#/$defs/neutral"
        },
        "impedance_tolerance_percent": {
          "type": "number",
          "minimum": 0,
          "exclusiveMaximum": 100,
          "description": "Manufacturing tolerance of the impedance. Studies use the pessimistic end: larger for load flow, smaller for the maximum fault current"
        }
      },
      "required": [
        "id",
        "name",
        "hv",
        "lv",
        "tv",
        "model"
      ],
      "allOf": [
        {
          "if": {
            "properties": {
              "model": {
                "const": "type"
              }
            },
            "required": [
              "model"
            ]
          },
          "then": {
            "required": [
              "type_id"
            ]
          },
          "else": {
            "required": [],
            "not": {
              "required": [
                "type_id"
              ]
            }
          }
        }
      ]
    },
    "load": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "rated_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "rated_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "p_mw": {
          "type": "number",
          "minimum": 0
        },
        "q_mvar": {
          "type": "number"
        },
        "model": {
          "enum": [
            "constant_power",
            "constant_current",
            "constant_impedance",
            "zip",
            "exponential"
          ]
        },
        "p_zip": {
          "type": "array",
          "items": {
            "type": "number",
            "minimum": 0
          },
          "minItems": 3,
          "maxItems": 3
        },
        "q_zip": {
          "type": "array",
          "items": {
            "type": "number",
            "minimum": 0
          },
          "minItems": 3,
          "maxItems": 3
        },
        "p_exponent": {
          "type": "number"
        },
        "q_exponent": {
          "type": "number"
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "p_mw",
        "q_mvar",
        "model"
      ]
    },
    "synchronous_machine": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "p_min_mw": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "p_max_mw": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "q_min_mvar": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "q_max_mvar": {
              "anyOf": [
                {
                  "type": "number"
                },
                {
                  "type": "null"
                }
              ]
            },
            "sn_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "xdss_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "rdss_ohm": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "cos_phi": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0,
                  "maximum": 1
                },
                {
                  "type": "null"
                }
              ]
            },
            "voltage_control_range_percent": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x2_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "x0_pu": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "p_min_mw": {
          "type": "number"
        },
        "p_max_mw": {
          "type": "number"
        },
        "q_min_mvar": {
          "type": "number"
        },
        "q_max_mvar": {
          "type": "number"
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "xdss_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rdss_ohm": {
          "type": "number",
          "minimum": 0
        },
        "cos_phi": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "voltage_control_range_percent": {
          "type": "number",
          "minimum": 0
        },
        "control": {
          "enum": [
            "voltage",
            "pq",
            "slack"
          ]
        },
        "p_mw": {
          "type": "number"
        },
        "q_mvar": {
          "type": "number"
        },
        "v_setpoint_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "va_setpoint_degree": {
          "type": "number"
        },
        "controlled_terminal": {
          "type": "string",
          "minLength": 1
        },
        "power_station_transformer_id": {
          "type": "string",
          "minLength": 1
        },
        "x2_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "x0_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "neutral": {
          "$ref": "#/$defs/neutral"
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "control",
        "p_mw"
      ]
    },
    "asynchronous_machine": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "type_id": {
          "type": "string",
          "minLength": 1
        },
        "overrides": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "sn_mva": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "vn_kv": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "rated_p_mw": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "rated_efficiency": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0,
                  "maximum": 1
                },
                {
                  "type": "null"
                }
              ]
            },
            "cos_phi": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0,
                  "maximum": 1
                },
                {
                  "type": "null"
                }
              ]
            },
            "locked_rotor_current_ratio": {
              "anyOf": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "locked_rotor_rx": {
              "anyOf": [
                {
                  "type": "number",
                  "minimum": 0
                },
                {
                  "type": "null"
                }
              ]
            },
            "pole_pairs": {
              "anyOf": [
                {
                  "type": "integer",
                  "minimum": 1
                },
                {
                  "type": "null"
                }
              ]
            }
          },
          "required": []
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "vn_kv": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_p_mw": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rated_efficiency": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "cos_phi": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1
        },
        "p_mw": {
          "type": "number",
          "minimum": 0
        },
        "q_mvar": {
          "type": "number"
        },
        "locked_rotor_current_ratio": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "locked_rotor_rx": {
          "type": "number",
          "minimum": 0
        },
        "pole_pairs": {
          "type": "integer",
          "minimum": 1
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "p_mw",
        "q_mvar"
      ]
    },
    "static_generator": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "p_mw": {
          "type": "number"
        },
        "q_mvar": {
          "type": "number"
        },
        "control": {
          "enum": [
            "pq",
            "voltage"
          ]
        },
        "v_setpoint_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "q_min_mvar": {
          "type": "number"
        },
        "q_max_mvar": {
          "type": "number"
        },
        "sn_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "max_fault_current_pu": {
          "type": "number",
          "minimum": 0,
          "description": "Per unit of the rated current from sn_mva"
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "p_mw",
        "q_mvar",
        "control"
      ]
    },
    "external_grid": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "va_setpoint_degree": {
          "type": "number"
        },
        "s_sc_max_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "s_sc_min_mva": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "rx_max": {
          "type": "number",
          "minimum": 0
        },
        "rx_min": {
          "type": "number",
          "minimum": 0
        },
        "v_setpoint_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "control": {
          "enum": [
            "slack",
            "pv",
            "pq"
          ]
        },
        "p_mw": {
          "type": "number"
        },
        "q_mvar": {
          "type": "number"
        },
        "q_min_mvar": {
          "type": "number"
        },
        "q_max_mvar": {
          "type": "number"
        },
        "x2x1_max": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "x2x1_min": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "x0x1_max": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "x0x1_min": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "r0x0_max": {
          "type": "number",
          "minimum": 0
        },
        "r0x0_min": {
          "type": "number",
          "minimum": 0
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "control"
      ]
    },
    "shunt_controller": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "enabled": {
          "type": "boolean"
        },
        "controlled_terminal": {
          "type": "string",
          "minLength": 1
        },
        "lower_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "upper_pu": {
          "type": "number",
          "exclusiveMinimum": 0
        }
      },
      "required": [
        "enabled",
        "controlled_terminal",
        "lower_pu",
        "upper_pu"
      ]
    },
    "shunt": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "p_mw": {
          "type": "number",
          "description": "Active power of one step at nominal voltage"
        },
        "q_mvar": {
          "type": "number",
          "description": "Reactive power of one step at nominal voltage; negative for a capacitor"
        },
        "steps_max": {
          "type": "integer",
          "minimum": 1,
          "default": 1,
          "description": "Number of equal steps that can be switched on"
        },
        "steps_on": {
          "type": "integer",
          "minimum": 0,
          "description": "Steps switched on now; all of them when left out"
        },
        "shunt_controller": {
          "$ref": "#/$defs/shunt_controller"
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "p_mw",
        "q_mvar"
      ]
    },
    "series_reactor": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "from": {
          "$ref": "#/$defs/connection"
        },
        "to": {
          "$ref": "#/$defs/connection"
        },
        "r_ohm": {
          "type": "number",
          "minimum": 0
        },
        "x_ohm": {
          "type": "number"
        },
        "rated_current_ka": {
          "type": "number",
          "exclusiveMinimum": 0
        }
      },
      "required": [
        "id",
        "name",
        "from",
        "to",
        "r_ohm",
        "x_ohm"
      ]
    },
    "scenario": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "overrides": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "properties": {
              "element_id": {
                "type": "string",
                "minLength": 1
              },
              "fields": {
                "type": "object",
                "additionalProperties": false,
                "properties": {
                  "closed": {
                    "type": "boolean"
                  },
                  "out_of_service": {
                    "type": "boolean"
                  },
                  "p_mw": {
                    "type": "number"
                  },
                  "q_mvar": {
                    "type": "number"
                  },
                  "v_setpoint_pu": {
                    "type": "number",
                    "exclusiveMinimum": 0
                  },
                  "va_setpoint_degree": {
                    "type": "number"
                  },
                  "tap_position": {
                    "type": "integer"
                  },
                  "steps_on": {
                    "type": "integer",
                    "minimum": 0
                  }
                },
                "required": []
              }
            },
            "required": [
              "element_id",
              "fields"
            ]
          }
        }
      },
      "required": [
        "id",
        "name",
        "overrides"
      ]
    },
    "neutral": {
      "type": "object",
      "additionalProperties": false,
      "description": "Connection of a star point to earth",
      "properties": {
        "earthing": {
          "enum": [
            "isolated",
            "solid",
            "impedance"
          ]
        },
        "r_ohm": {
          "type": "number",
          "minimum": 0
        },
        "x_ohm": {
          "type": "number"
        }
      },
      "required": [
        "earthing"
      ],
      "if": {
        "properties": {
          "earthing": {
            "const": "impedance"
          }
        }
      },
      "then": {
        "required": [
          "r_ohm",
          "x_ohm"
        ]
      },
      "else": {
        "properties": {
          "r_ohm": false,
          "x_ohm": false
        }
      }
    },
    "earthing_transformer": {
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
        "description": {
          "type": "string"
        },
        "out_of_service": {
          "type": "boolean",
          "default": false
        },
        "bus": {
          "$ref": "#/$defs/connection"
        },
        "r0_ohm": {
          "type": "number",
          "minimum": 0
        },
        "x0_ohm": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "neutral": {
          "$ref": "#/$defs/neutral"
        }
      },
      "required": [
        "id",
        "name",
        "bus",
        "r0_ohm",
        "x0_ohm",
        "neutral"
      ]
    }
  }
} as const;
