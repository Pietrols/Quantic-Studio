# Block diagram editor (WP-6.07)

Code: `apps/web/src/power/circuits/`. Contract of what it writes: CC-24. The editor has no list of blocks of its own.

## 1. What comes from where

| Part | Source |
| --- | --- |
| blocks, fields, units, limits, help, equation | `GET /circuits/elements`, read from the engine's classes |
| ports of a block whose fields shape them (sum, product, function) | `POST /circuits/ports`, kept by type and fields |
| problems | `POST .../circuits/check`, 0.4 s after the last change |
| picture of a block | `Symbol.tsx`; a type without a picture shows its title |

A new element of the engine therefore appears in the library with a working dialog before anybody draws a picture for it.

## 2. Rules of the drawing

- The grid is 10. Every port lies on it, in every turn. A symbol is mirrored first, then turned.
- One output has one line with any number of ends. An input has at most one line.
- New lines are numbered `l0`, `l1` in the order they are drawn. The same loop drawn in the same order has the same input hash.
- Lines are not stored as points. They are calculated from the ports: of the simple shapes with right angles, the one that crosses the fewest blocks, lies on no other line and is short. A `routes` entry of a file is kept, and not shown yet.
- An element without a place in the file gets one in columns from the source to the load. The place is stored with the next change.
- An empty field is not stored: the engine takes its default. A typed value is stored as it was typed, `5 ms` as value and unit.

## 3. Reasons that are said

| Attempt | Answer |
| --- | --- |
| output to output | each sets its own value; use a sum |
| input to input | one needs a line from an output |
| a second line to an input | names the block that feeds it now |
| signal to a terminal of a circuit part | a sensor or a controlled source is the bridge |
| fewer inputs than lines | the lines are listed, and go only after a second button |

## 4. Keys

| Key | On the sheet |
| --- | --- |
| `/` | search; Enter places the first block that is found, to the right of the chosen one |
| Tab | next block or line |
| arrows, with Shift | move by 10, by 50 |
| Enter or F2 | open the block |
| C | draw a line from this block |
| R, M | turn, mirror |
| Space | add to the selection |
| Delete, Ctrl+C, Ctrl+V, Ctrl+Z | as everywhere |

Every step is said to a screen reader through one live region.

## 5. Not here yet

Parameters of a subsystem and dialogs for own blocks (WP-6.50). Circuit parts, nets and sheets: `schematic.md`. Running and reading signals: `scope.md`.
