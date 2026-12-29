# Proposal CC-9: plant studies

Status: **built on the integration branch on 2026-12-29 with WP-3.22, WP-3.24 and WP-3.25, approved by Peter the same day.**
CC-9 is in the plan as WP-3.23. It asked for harmonic, protection and arc-flash contracts; motor starting joined them.

## Four commands, one result

| Command | `study` |
| --- | --- |
| `motor-starting-command` | `motor_starting` |
| `harmonic-command` | `harmonic` |
| `protection-command` | `protection` |
| `arc-flash-command` | `arc_flash` |

All four return a `study-result`: facts, tables, charts, exceeded limits, working, assumptions, messages and provenance.
Column names, units and digits travel with the values. One view and one report therefore serve every study, and the next
study needs only a command and an engine.

What this costs: a table is generic, so a program that wants one certain number has to look it up by title and column.

## Choices worth knowing

- Relay settings and motor starting data are in the commands, not in the network. Relays could become network elements
  later, when the diagram shows them.
- A value that does not exist is null, never zero.
- A rule between fields is checked by name: a device needs a known element and one of its sides; a place needs either a
  device or a fixed time; multiples of 3 are refused as harmonic orders.
