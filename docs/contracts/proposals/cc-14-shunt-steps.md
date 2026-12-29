# Proposal CC-14: steps of a shunt bank

Status: **built on the integration branch on 2026-12-29 with WP-3.12, approved by Peter the same day.**

A capacitor bank is switched in steps. Network v1 only knew one fixed value, so automatic shunt adjustment had to be
refused.

New optional fields of a shunt, in network 1.1.0 (not released yet, so the version stays):

| Field | Meaning | Left out |
| --- | --- | --- |
| `steps_max` | number of equal steps | 1 |
| `steps_on` | steps switched on; a scenario may override it | all steps |
| `shunt_controller` | `enabled`, `controlled_terminal`, `lower_pu`, `upper_pu` | no automatic switching |

`p_mw` and `q_mvar` now mean **one step**. With one step that is the old meaning, so existing networks give the same
result.

Refused: more steps on than the bank has, an unknown controlled terminal, a band without width.
