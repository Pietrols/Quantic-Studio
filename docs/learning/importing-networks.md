# Importing networks

Built in `qe_power.io`. Two formats: MATPOWER cases (.m) and PSS/E raw data of version 33 (.raw).

    uv run qe power import case.m --out folder

In the workbench: File, Import network. An import always makes a new project.

## The rule

The imported network behaves exactly as the file says. What network v1 cannot hold is left out and named. Every import ends
with a report:

| Kind | Meaning |
| --- | --- |
| Assumed | the file is silent, for example no rating of a transformer |
| Changed form | another element with the same behaviour, for example a negative load becomes a converter |
| Left out | not in the network, for example DC lines |
| Check | do the voltages in the file fit the imported network? |

## The check

Most files hold a solved case. We put its voltages into the imported network and calculate the power at every bus:

    S = V conj(Y V)

If that equals load and generation everywhere, impedances, ratios, shunts and signs are right. No load flow is needed. If a few
buses do not fit, something at these buses is missing or the case was never solved.

## Where imports go wrong

- One branch model, many conventions. An ideal ratio t1 at one end and t2 at the other with z between:

      Yii = 1 / (z t1^2),   Yij = -1 / (z conj(t1) t2),   Yjj = 1 / (z t2^2)

  Moving the ratio to the other side multiplies z by its square. Network v1 calls the higher voltage HV, so the import
  sometimes has to turn a transformer round.
- Per unit on which base? PSS/E allows the system base, the winding base, or watts of load loss.
- Signs. The shunt power of both formats is injected; ours is consumed. The constant-admittance load of PSS/E has the
  opposite sign from its constant-power load.

## What is refused

- A MATPOWER case that calculates its data by program. We read the file and never run it, so its numbers are not those of the case.
- PSS/E versions other than 33: their columns differ, and we have no description to follow.
- Negative resistance, which comes from a network reduction. Setting it to zero would change the answer without a word.
