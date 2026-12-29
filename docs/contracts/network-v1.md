# Network v1 contract (CC-10)
Status: implementation candidate; legacy v0.2 remains authoritative for existing callers.
The versioned schema is contracts/power/network-v1.schema.json. Validate with
qe_core.power.validate_network_v1; apply operating overlays using apply_scenario.
No bus type is persisted. The solver must derive control modes and electrically
connected islands. No equipment parameter is inferred by the schema.

## Field mapping

| v0.2 | v1 |
| --- | --- |
| network_id, base_mva | unchanged; omitted base defaults to the plan's 100 MVA |
| buses[].bus_id, name, vn_kv | terminals[].id, name, nominal_kv |
| buses[].vm_pu, va_degree | terminals[].initial_vm_pu, initial_va_degree |
| buses[].bus_type | source control mode, never stored on a terminal |
| lines[].line_id and from_bus/to_bus | lines[].id and from/to.terminal |
| lines[].length_km, impedances, rating | unchanged direct fields; type references and overrides optional |
| transformers[].transformer_id, hv_bus/lv_bus | transformers_2w[].id and hv/lv.terminal |
| transformers[].sn_mva, rated voltages, r_pu/x_pu, tap_ratio and phase_shift_degree | direct transformer values |
| generators[].generator_id, bus_id, vm_setpoint_pu | synchronous_machines[].id, bus.terminal, v_setpoint_pu |
| external_grids[].external_grid_id, bus_id, vm_setpoint_pu | external_grids[].id, bus.terminal, v_setpoint_pu |
| loads[].load_id, bus_id, p_mw, q_mvar | loads[].id, bus.terminal, p_mw, q_mvar, constant_power model |
| shunts[].shunt_id, bus_id, p_mw, q_mvar | shunts[].id, bus.terminal, p_mw, q_mvar |

New objects: grids (frequency); areas and zones (identity); explicit switches
and couplers; three-winding transformers with pair impedances; static generators,
asynchronous machines, series reactors; named rated equipment types; operating scenarios.
Each object has a stable globally unique ID and name. A scenario lists target IDs
and only allowed operating fields; validation rejects unknown targets and fields.
Applying a scenario deep-copies the model and validates the resulting object.

Line direct data uses either ohms per kilometre plus length, or per-unit values
on the system base. Type definitions carry rated or per-length data. No silent
conversion between representations occurs here. A null override means use type data.
Terminal pairs are fixed named connections; a separate diagram contract will carry layout.

The feeder and ring in the Python tests are invented synthetic models, not reference
product fixtures or equipment recommendations. Their numerical fields test shape
and relationships, not engineering accuracy. Adapter projection and numerical
validation are reserved for WP-3.6 and WP-3.1.

## Conventions used by the native engine

The schema stores values; these are the meanings the native engine gives them.

| Field | Meaning |
| --- | --- |
| r_pu, x_pu of a two-winding transformer | on its own sn_mva and rated voltages |
| r_hl_pu ... x_lt_pu of a three-winding transformer | per winding pair, on the smaller rating of the pair |
| uk_percent, pcu_kw | short-circuit test at rated current; give these or r_pu and x_pu, not both |
| vector_group, phase_shift_degree | LV lags HV by 30 degrees per clock hour; if both are given they must agree |
| tap_side, tap_step_percent | the rated voltage of that winding changes by this percentage per position |
| tap_controller.mode | `stepped` for a changer with whole steps, `continuous` for a regulator without steps, which holds v_setpoint_pu exactly |
| p_mw, q_mvar of a shunt | one step at nominal voltage; steps_on counts how many are in service (default: all of steps_max, which defaults to 1) |
| shunt_controller | keeps a terminal between lower_pu and upper_pu by switching steps (CC-14) |
| deadband_pu | full width of the band, centred on v_setpoint_pu; lower_pu and upper_pu take priority |
| p_zip, q_zip | fractions in the order constant impedance, constant current, constant power |
| load, motor and shunt power | positive when drawn from the terminal |
| source power | positive when supplied to the terminal |

## Version 1.1.0 (CC-12)

Version 1.1.0 adds optional fields for faults with earth and for motor contribution. A 1.0.0 file stays valid
against its archived schema and gives the same load flow. The workbench writes 1.1.0 when a network is edited.

| Field | Meaning |
| --- | --- |
| r0_ohm_per_km, x0_ohm_per_km, b0_us_per_km | zero-sequence line data per phase, including the earth return |
| uk0_percent, ur0_percent | zero-sequence impedance and its resistive part, on sn_mva, seen from the star side with a delta closed |
| x0_magnetising_pu | needed when one star point is earthed and no winding is a delta |
| r0_hl_pu ... x0_lt_pu | zero-sequence pair impedances, on the smaller rating of the pair |
| neutral_hv, neutral_lv, neutral_tv, neutral | star point: isolated, solid, or impedance with the actual ohms. The engine applies the factor 3 |
| x2_pu, x0_pu | on the machine rating |
| x2x1, x0x1, r0x0 (max and min) | X2/X1, X0/X1 and R0/X0 of an external grid |
| locked_rotor_current_ratio, locked_rotor_rx | locked-rotor over rated current, and R/X at standstill |
| sn_mva, max_fault_current_pu of a static generator | rating, and the largest current per unit of rated current; 0 states that it feeds nothing |
| earthing_transformers | zero-sequence ohms per phase and the star point; open for normal load current |

Fields added by CC-17, all optional:

| Field | Meaning |
| --- | --- |
| impedance_tolerance_percent | of a transformer or its type. Studies use the pessimistic end; left out or 0: the impedance is exact |
| operating_temperature_celsius | of a line, a cable or its type: conductor temperature in operation. Line resistances are at 20 degC; load flow and the minimum fault current raise them by 0.4 % per degree, the maximum fault current does not. IEC 60909 uses `end_temperature_celsius` for its minimum instead |
| rated_making_ka, rated_breaking_ka | of a switch: peak current it can close on, symmetrical rms current it can interrupt |
| rated_short_time_ka, rated_short_time_s | of a switch: thermal current and how long; the time defaults to 1 s |
