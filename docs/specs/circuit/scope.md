# Scope and readings (WP-6.08)

Screen: `apps/web/src/power/circuits/Scope.tsx`, `Results.tsx`. Readings: `qe_circuit/measure.py`, asked for by `GET .../readings`.

## 1. Picture and numbers come from different places

| | Source | Changes with the zoom |
| --- | --- | --- |
| line on the screen | reduced view: least and greatest value of each group of rows, and the rows on either side | yes, asked for again |
| every number | raw rows of the run | no, unless "only the part on the screen" is chosen |

## 2. Definitions

| Reading | Meaning |
| --- | --- |
| Mean | over time, on straight lines between the rows |
| Effective | root of the mean square over time. Exact for straight lines: a piece from a to b counts (a a + a b + b b) / 3 |
| Final | last value of the range |
| Overshoot | highest value above the end of the step, in percent of the step. The top is the vertex of a parabola through three rows |
| Peak after | time from the first row to that top |
| Rise time | from 10 to 90 percent of the step |
| Settling time | from the first row until the signal stays within the band, 2 or 5 percent of the step |
| at A, at B | on the straight line between two rows. On a jump both sides are given: `2 to 5` |

A step goes from the first value to the last one, or to the value under **Goes to**. A signal whose end is within 2 percent of its whole travel from its beginning has no step.

Definitions of the step figures: Ogata, Modern Control Engineering, 4th ed (2002), section 5-3.

## 3. Old and broken runs

- A run is current while the circuit on the screen has the fingerprint of its model. Otherwise it says "Inputs changed since this run", in the picture too, and an export asks first.
- A run that ended early keeps its values and says "stopped before the end", in the picture too.
- A cancelled run is in the list and has nothing to show.

## 4. Two runs

The second run has the colours and dashes of the first, in thin lines, on the same axes. Its readings stand below those of the first. The two stored models are compared place by place: parameters, fields, lines and settings.

## 5. Keys

| Key | |
| --- | --- |
| arrows, with Shift | cursor A, cursor B, by a hundredth of the screen; with Alt by a thousandth |
| + and - | zoom around cursor A, or the middle |
| Page Up, Page Down | shift |
| Home | whole run |
| F10 | run the circuit |
