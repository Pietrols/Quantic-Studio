# Proposal CC-16: five more studies in the plant study frame

Status: **built on the integration branch on 2026-12-29 with WP-3.27, WP-3.30, WP-3.31, WP-3.32 and WP-3.33; decided by Claude on 2026-12-30
under Peter's instruction of that day to take decisions while he is away; for his review.**

## Five commands, no new result

| Command | `study` | Work package |
| --- | --- | --- |
| `ansi-duty-command` | `ansi_duty` | WP-3.27 |
| `voltage-stability-command` | `voltage_stability` | WP-3.33 |
| `unbalanced-load-flow-command` | `unbalanced_load_flow` | WP-3.30 |
| `transient-stability-command` | `transient_stability` | WP-3.31 |
| `optimal-power-flow-command` | `optimal_power_flow` | WP-3.32 |

All five return the `study-result` of CC-9. The only change to an existing contract is that its `study` field allows these five
names. Stored results and commands stay valid. No version changes.

## Choices worth knowing

- Inertia, transient reactance, costs and limits of the sources are in the commands, as relay settings are since CC-9. The network
  contract stays small. The price: two stability commands repeat the machine data.
- A null list means all: every terminal, every load. An empty list is refused.
- The ANSI duty is always for the largest current, so its `case` allows only `max`.
- Sources that an optimal power flow does not list keep their schedule. The source that balances the network must be listed.

## Not a contract

`POST /api/v1/imports` takes a file and returns the new project with a list of diagnostics. It uses network v1 and the diagnostic
contract as they are.
