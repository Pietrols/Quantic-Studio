# Importing networks

Built in `qe_power.io`. Three formats: MATPOWER cases (.m), PSS/E raw data of version 33 (.raw) and PowerFactory DGS text files (.dgs).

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

## PowerFactory: a file of objects

MATPOWER and PSS/E give a table of branches. DGS gives a table for every class of object, and the objects point at each other:

    ElmTerm (terminal) <- StaCubic (cubicle) -> ElmLne (line) -> TypLne (line type)
                               ^
                          StaSwitch (switch in the cubicle)

So the reader first finds all objects, then follows the pointers. Three things to know:

- The side of an element is in the cubicle, not in the element: `obj_bus` 0 is the first or HV side, 1 the second or LV side.
- An open switch in a cubicle leaves the element energised from its other end. A long cable open at one end still takes
  charging current. So the import gives the open end a terminal of its own, behind an open switch.
- Ratings, impedances and vector groups sit in the type. They become project types here, so one change reaches every element.

The tap changer multiplies the voltage of its own side:

    ratio = 1 + (position - neutral) step / 100

and a phase shifter adds that step at an angle: `ratio = 1 + n step / 100 e^(j phi)`. With no step but an angle, the angle is
the step. Network v1 moves only real tap changers, so a phase shifter keeps the position of the file as ratio and angle.

The no-load current of a transformer lies between the two halves of its leakage impedance. Half of `Y = S0 / U^2` at each end
is the same to a few parts in a thousand. In the solved public cases we tried, the power balance closed within 0.6 MW of 1500 MVA and
0.08 MW of 180 MVA. Without it, 4 Mvar were missing: a shunt you forget shows up in the check as reactive power.

## Old Quantic networks

A `network.json` of version 0.2 goes through the same door. Everything in it has a place in version 1; only the frequency is
missing there, so choose it in the dialog. The old file is not touched.

## What is refused

- A MATPOWER case that calculates its data by program. We read the file and never run it, so its numbers are not those of the case.
- PSS/E versions other than 33: their columns differ, and we have no description to follow.
- A DGS file as a database or as XML: only the text form is read.
- Negative resistance, which comes from a network reduction. Setting it to zero would change the answer without a word.
