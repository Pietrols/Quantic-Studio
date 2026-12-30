# Proposal CC-17: conventions for fault currents, and switch ratings

Status: **built on the integration branch on 2026-12-30. Decided by Claude under Peter's instruction of 30 December to take
decisions while he is away; for his review.**

A comparison with stored results of a commercial program (private study notes) showed our low-voltage fault currents 3 to
13 % lower. Two conventions explained all of it. Too low is the unsafe side when equipment is chosen.

| Where | Field | Left out |
| --- | --- | --- |
| two- and three-winding transformer, their types and overrides | `impedance_tolerance_percent` | exact impedance |
| short-circuit command, IEC 60909 only | `lv_correction_c_max`: 1.05 or 1.10 in KT and KG up to 1 kV | the c that belongs to `lv_tolerance_percent` |
| line and cable, their types and overrides | `operating_temperature_celsius` | resistance as given, at 20 degC |
| switch | `rated_making_ka`, `rated_breaking_ka`, `rated_short_time_ka`, `rated_short_time_s` | no check |
| short-circuit result | `equipment_checks`, and `lv_correction_c_max` in `iec_settings` | |

All optional, so stored networks, commands and results stay valid and give the same numbers. No version changes.

The workbench writes 1.05 into a new study. That is a choice for the safe side, not a rule of the standard.

`power_station_unit`, `power_station_transformer_id`, `oltc` and `voltage_control_range_percent` existed since version 1.0.0 and
were refused by the native engine. It uses them now.
