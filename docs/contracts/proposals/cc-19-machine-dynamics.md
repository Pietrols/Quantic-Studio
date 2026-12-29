# Proposal CC-19: rotor circuits, regulators, stabilisers and governors

Status: **built on the integration branch on 2026-12-30 with WP-3.31. Decided by Claude under Peter's instruction of 30 December
to take decisions while he is away; for his review.**

The transient stability command gets four optional lists, each with one row for a machine:

| List | Needs | Content |
| --- | --- | --- |
| `rotor_circuits` | the machine in `machines` | unsaturated reactances, open-circuit time constants, two points of the saturation curve |
| `regulators` | rotor circuits | gain, measurement, one lead-lag, exciter with firm limits |
| `stabilisers` | a regulator | gain, washout, two lead-lag stages, limit |
| `governors` | rotor circuits | droop, servo, limits; steam with reheat, or hydro with water time and temporary droop |

Left out, a command means what it meant before and gives the same numbers. The result stays the `study-result` of CC-9, with
`method` "rotor_circuits", one more table and four more charts. No version changes.

## Choices worth knowing

- Data stay in the command, as inertia and transient reactance do since CC-16. The network contract stays small.
- Time constants are the open-circuit ones, which data sheets give. The classical definitions turn them into circuits.
- An empty damper means that the winding does not exist, so a salient-pole machine needs no invented numbers.
- One general regulator and two turbines. Named vendor or IEEE models would each need their own fields.
