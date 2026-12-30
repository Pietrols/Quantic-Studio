# Proposal CC-12: data for unbalanced faults and motor contribution

Status: **approved by Peter on 2026-12-29 and built the same day.** Network 1.0.0 is archived unchanged under
`contracts/v1.0/`.

Differences between this proposal and what was built:

- `sn_mva` was added to the static generator. `max_fault_current_pu` is per unit of the rated current, and the
  element had no rating.
- A motor or converter without fault data stops a maximum-current study. For the minimum current both are left
  out and the result says so.
- Voltages during the fault are listed for the faulted terminal only when places times terminals exceeds 10,000.

## Why

About a balanced fault, network v1 knows enough for grids and synchronous machines. It cannot answer
what flows when one phase touches earth. That current depends on how each
neutral is earthed, and no field says so. It also cannot count the current that running motors add.

## 1. Network model 1.0.0 to 1.1.0

All new fields are optional. Every 1.0.0 network stays valid and gives the same load flow. A study that needs
a missing field stops and names the element and the field. No default is filled in silently.

| Object | New fields | Used for |
| --- | --- | --- |
| Line and cable type, line overrides | `r0_ohm_per_km`, `x0_ohm_per_km`, `b0_us_per_km` | zero-sequence impedance; `b0` gives the earth-fault current of an unearthed cable network |
| Line with direct data | `r0_pu`, `x0_pu`, `b0_pu` | the same, per unit |
| Two-winding transformer type | `uk0_percent`, `ur0_percent`, optional `x0_magnetising_pu` | zero-sequence impedance |
| Three-winding transformer type | `r0_hl_pu`, `x0_hl_pu`, `r0_ht_pu`, `x0_ht_pu`, `r0_lt_pu`, `x0_lt_pu` | the same, per winding pair |
| Transformer element | `neutral_hv`, `neutral_lv`, `neutral_tv`, each `{ "earthing": "isolated", "solid" or "impedance", "r_ohm", "x_ohm" }` | the star point. It is on the element because the site decides it, not the factory |
| Synchronous machine type | `x2_pu`, `x0_pu` | negative and zero sequence |
| Synchronous machine element | `neutral`, as above | the star point |
| Asynchronous machine type | `locked_rotor_current_ratio`, `locked_rotor_rx`, `pole_pairs` | motor contribution; `pole_pairs` for its decay in WP-3.21 |
| External grid | `x2x1_max`, `x2x1_min`, `x0x1_max`, `x0x1_min`, `r0x0_max`, `r0x0_min` | sequence impedances of the utility |
| Static generator | `max_fault_current_pu` | converters limit their current, so they are a current source and not an impedance |
| New list `earthing_transformers[]` | `bus`, `r0_ohm`, `x0_ohm`, `neutral` | earthing on the delta side of a transformer |

### The vector group decides the path

Zero-sequence current needs a star point that is connected to earth. The existing `vector_group` with the new
`neutral` fields gives the connection, so the user never enters it twice:

| Winding pair | Zero-sequence path |
| --- | --- |
| YN with d | from the YN terminal through Z0 + 3 Zn to earth; open at the delta terminal |
| YN with yn | through, between both terminals, with 3 Zn of each neutral |
| Y or D with yn | Y: magnetising path only. D: from the yn terminal through Z0 + 3 Zn to earth |
| D with d, D with y, Y with y | open on both sides |

The factor 3 is there because the three equal zero-sequence phase currents add up in the neutral.
A vector group without N or n together with an earthed neutral on that side is rejected as contradictory.

## 2. New command `studies/short-circuit-command` 1.0.0

| Field | Values |
| --- | --- |
| `method` | `classical_no_load` now; `iec60909` is added by its own contract change when WP-3.21 is specified |
| `fault_type` | `three_phase`, `phase_to_phase`, `phase_to_earth`, `two_phase_to_earth` |
| `case` | `max`, `min` |
| `voltage_pu` | voltage before the fault |
| `terminal_ids` | a list, or null for every terminal |
| `fault_r_ohm`, `fault_x_ohm` | impedance at the fault, default 0 |

## 3. New result `studies/short-circuit-result` 1.0.0

Per terminal: status (`solved` or `no_source`), phase currents and sequence currents as magnitude and angle, earth
current 3 I0, fault power for a three-phase fault, Z1, Z2 and Z0 in ohm, contributions of adjacent branches and
of sources, remaining voltages, and the working. Plus assumptions, diagnostics and provenance as in the other results.

The existing v0.2 request and v0.3 result stay as they are for the old workbench.

## 4. How it will be verified

1. Phase-to-earth fault behind a YNd transformer with a neutral resistor, by hand, in ohms.
2. All four fault types against pandapower where it supports the case, otherwise against a full three-phase
   (a, b, c) matrix written separately from the sequence equations.
3. An isolated network: the earth-fault current is the cable charging current only.
4. Sequence currents transformed back to phases satisfy the fault conditions at the fault, for example Ib = Ic = 0.

## 5. Decisions for Peter

| Question | Recommendation | Why |
| --- | --- | --- |
| A. Accept the new optional fields as network 1.1.0? | Yes | Without them no earth-fault study is possible |
| B. Include `earthing_transformers[]` now? | Yes | The alternative is a second contract change as soon as a delta winding feeds an earthed network |
| C. If Z2 of a grid or machine is missing, stop, or use Z2 = Z1? | Stop and name the field | It matches our rule for engineering numbers. The dialog can offer "same as positive sequence" as a visible choice |

## Order of work after approval

Schema and generated types, dialogs, zero-sequence engine with the tests of section 4, then the short-circuit
command, results and report in the workbench.
