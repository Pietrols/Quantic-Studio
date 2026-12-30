# Proposal CC-15: say when part of the network has no supply

Status: **built on the integration branch on 2026-12-29 after the review of PR #89, approved by Peter the same day.**

The review found that a load flow with 1 MW of dead load was stored as converged with its limits passed. The run envelope
had no word for it.

| Contract | Change |
| --- | --- |
| `run-envelope` | `convergence` gets `partial`: every part with supply is solved, and another part has no supply. Results stay valid |
| `contingency-result` | a violation may have the kind `no_supply` with the unit `MW`, for load that is dead before any outage |

Neither contract is on `main` yet, so both stay at 1.0.0.

A load or motor in service at a terminal without supply is now an exceeded limit in load flow, contingency and motor
starting, and the limit is 0 MW. A dead busbar without load exceeds nothing, but the run is still marked partial.
