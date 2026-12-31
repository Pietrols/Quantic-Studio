# Schematic editor (WP-6.25)

Works on the sheet of `editor.md`. Code: `parts.tsx` (symbols), `model.ts` (nets), `qe_circuit/rules.py` (rules and list of parts).

## 1. Nets

A net is a node of CC-24: a list of terminals. Wires are drawn from it and stored nowhere.

| Edit | Result |
| --- | --- |
| join two free terminals | a net with the next number: `n1`, `n2` |
| join two nets | one net. A name that somebody gave stays; of two numbers the lower one |
| join two named nets | refused: both have a name |
| give a net the name of another one | they become one net. That is what a label does |
| delete a wire | its terminal leaves the net |
| fewer than two terminals left | a numbered net goes; a named one stays as a label with one terminal |

Net `out` is recorded as `v(out)`.

**Labels.** A net is drawn as labels at its terminals when its entry in `routes` of the drawing has no points. This gives a meaning to a form that CC-24 allows and had no use for; the model is not touched and the fingerprint stays.

**Bus.** This version has no bus line. "Join as a bus" joins pin after pin of two groups such as `q0` to `q7` with nets `D0` to `D7`, shown as labels. CC-24 has no place for a bus on the drawing.

## 2. Symbols

Two styles, IEC and ANSI, chosen in the library. They differ for resistors and for logic gates. The choice is kept in the browser, not in the project. A part without a symbol is a box: what drives a level or gives a signal is on the right.

## 3. Values

The letter stands for the decimal point: `4k7`, `0R1`, `2u2`, `3V3`, `100n`, `47k`. A unit may follow: `4.7kΩ`, `100nF`.

| Letter | G | M | k, K | R, V, A, F, H | m | u, µ | n | p | f |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Size | 1e9 | 1e6 | 1e3 | 1 | 1e-3 | 1e-6 | 1e-9 | 1e-12 | 1e-15 |

`M` is mega and `m` is milli. SPICE netlists read both as milli and write `Meg`; the netlist reader of the engine follows SPICE. A single letter is a parameter: `K` stays an expression.

## 4. Rule check

Errors stop a run. Warnings do not.

| Code | Kind | Meaning |
| --- | --- | --- |
| `NO_GROUND`, `VOLTAGE_LOOP`, `FLOATING` | error | the circuit has no answer, or more than one |
| `OPEN_TERMINAL` | warning | a terminal of a part, or a ground, is joined to nothing |
| `OPEN_INPUT` | warning | a logic input without a level. Inputs with a usual level, such as reset, are left out |
| `BOTH_ENDS_JOINED` | warning | nothing flows through this part |
| `OUTPUTS_JOINED` | warning | outputs that do not let go drive one net |

## 5. List of parts

Parts with the same type, name and values are one row. Ground, meters, controlled sources and other helpers of the calculation are left out. A cell that begins like a formula is written as text. `qe circuit bill FOLDER` prints the same table.

## 6. Sheets

"New sheet" makes a system and the block that shows it. Terminals to the outside are the elements `connector`, `inport` and `outport` on the inner sheet. The last block of a sheet takes the sheet away with it.

## 7. Keys, besides those of the editor

| Key | |
| --- | --- |
| C | join a terminal of this part |
| N | name the net at a terminal, or show it as labels |
| O, U | open the sheet of a block, go one sheet up |
