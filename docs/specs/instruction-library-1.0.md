# Instruction library quantic-iec-1.0, version 1.0.0

Status: built with WP-5.07. It belongs to the profile `quantic-st-1.0`. Code: `packages/py/qe_plc/src/qe_plc/library/`. A change of
behaviour gets a new library version; a stored program keeps the version it names.

We do not own IEC 61131-3, claim no conformance with it and no equivalence with a product. Each rule below names its source, or says
**(choice)**. Sources, web pages read on 30 December 2026:

- [B] Bolton, Programmable Logic Controllers, 6th ed (2015): latches pp. 196 to 197, timers p. 226, counters p. 246.
- [S1] Schneider Electric, [S8] Beckhoff CTU, [S9] Panasonic CTU: see `docs/research/automation/capability-register.md`.
- [BK] Beckhoff Tc2_Standard, bistable and trigger blocks, INSERT. [AB] ABB Automation Builder help: R_TRIG, F_TRIG, LIMIT, SEL, MUX, SHL, ROL,
  string functions. [RW] Rockwell Automation, F_TRIG. All in `docs/sources/entries/plc-library-pages-2026-12-30.yaml`.

## 1. Rules for all blocks

1. **Omitted input:** keeps the value of the previous call; before that FALSE, 0 or T#0ms [S1].
2. **Input that no call gives:** the build adds the warning `INPUT_NEVER_GIVEN`. A block that is never called gives `BLOCK_NOT_CALLED`.
   The program still runs **(choice)**.
3. **Skipped call:** nothing changes, outputs included. Timers measure from a start time, so the time without calls counts at the next
   call **(choice)**.
4. **Several calls in one scan** are several calls. An edge is a change between two calls. No time passes between them **(choice)**.
5. Time is the start of the scan, in whole milliseconds.

## 2. Blocks

| Block | Inputs | Outputs | Rule |
| --- | --- | --- | --- |
| R_TRIG | CLK | Q | TRUE for the one call where CLK became TRUE. Before the first call CLK counts as FALSE [AB] |
| F_TRIG | CLK | Q | TRUE for the one call where CLK became FALSE [RW]. No edge at the first call, see below |
| SR | SET1, RESET | Q1 | Q1 := SET1 OR (Q1 AND NOT RESET): set wins [BK; B p. 197] |
| RS | SET, RESET1 | Q1 | Q1 := NOT RESET1 AND (Q1 OR SET): reset wins [BK; B p. 197] |
| TON | IN, PT | Q, ET | IN TRUE: ET rises to PT, then Q. IN FALSE: both reset [B] |
| TOF | IN, PT | Q, ET | Q follows IN to TRUE, and stays TRUE for PT after IN fell [B] |
| TP | IN, PT | Q, ET | a rising IN gives one pulse of PT; no new start during it [B; choice] |
| CTU | CU, R, PV | Q, CV | R wins. An edge adds 1 while CV < PV [B, S8]. Q := CV >= PV |
| CTD | CD, LD, PV | Q, CV | LD loads PV and wins. An edge subtracts 1 while CV > 0 [B]. Q := CV <= 0 |
| CTUD | CU, CD, R, LD, PV | QU, QD, CV | R, then LD, then edges; both edges together change nothing (choice). QU := CV >= PV, QD := CV <= 0 |

PT and PV may change at any call and apply at once. PT = 0: TON is TRUE at once, TOF falls at once, TP gives no pulse. A negative PT
stops the run with `TIMER_PRESET`. Counters use INT and never wrap.

### Where products differ

- **F_TRIG at the start.** The code that [AB] prints gives TRUE at the first call when CLK is FALSE. Its text and [RW] ask for a TRUE before
  the edge. We follow the text: a signal that was never TRUE has not fallen.
- **CTU beyond PV.** [B] and [S8] stop at PV. [S9] counts on to 32767. Q is the same. Do not use CV of a CTU as a total: use your own variable.
- **RS and SR names.** Bolton shows a vendor whose SR box has reset priority. Ours follow [BK]: the input with the 1 wins.

## 3. Functions

Arguments widen like operands (`structured-text-1.0.md` section 4). All are calculated before the call. They have names, as in
`LIMIT(MN := 0, IN := x, MX := 100)`, or none.

| Function | Result | Rule |
| --- | --- | --- |
| MAX, MIN (IN1, IN2, ...) | common type | numbers or TIME |
| LIMIT (MN, IN, MX) | common type | MIN(MAX(IN, MN), MX) [AB], so MX wins when the limits are the wrong way round |
| SEL (G, IN0, IN1) | type of IN0 | IN1 when G is TRUE [AB] |
| MUX (K, IN0, IN1, ...) | type of IN0 | the K-th, from 0 [AB]. K outside: `INDEX_RANGE` (choice; [AB] takes the last one) |
| ABS (IN) | type of IN | signed numbers; the lowest whole number stops with `INT_OVERFLOW` |
| SQRT, LN, LOG, EXP, SIN, COS, TAN, ASIN, ACOS, ATAN (IN), EXPT (IN1, IN2) | REAL or LREAL | LOG to base 10, angles in radians. No finite result: `REAL_RANGE` |
| TRUNC (IN) | DINT | drops the fraction (choice of DINT) |
| SHL, SHR, ROL, ROR (IN, N) | bit string of IN | zeros come in; SHL and SHR by the full width or more give 0 (choice; [AB] leaves it to the system); ROL and ROR turn by N MOD width; negative N: `SHIFT_COUNT` (choice) |
| LEN (IN), FIND (IN1, IN2) | INT | FIND gives the first position of IN2 in IN1, from 1, or 0 [AB]; an empty IN2 gives 0 (choice) |
| LEFT, RIGHT (IN, L), MID (IN, L, P) | text | L characters, or as many as there are |
| CONCAT (IN1, IN2, ...) | text | |
| INSERT (IN1, IN2, P) | text | IN2 behind character P of IN1; P = 0 puts it in front [AB, BK] |
| DELETE (IN, L, P), REPLACE (IN1, IN2, L, P) | text | L characters from character P [AB] |

A position outside the text or a negative length stops with `TEXT_POSITION` (choice). A text longer than 1024 characters stops with
`STRING_LENGTH`. Sine and the other functions of a real are calculated in 64 bits and rounded to the type; the last digit may differ
between products.

## 4. Evidence

Every block has cases worked by hand (`test_instruction_library.py`, 32 tables). Shifts agree with single steps, text functions with a
plain character loop. No product has been measured: that is WP-5.35.

Not in the library: retentive timers, conversions between numbers and texts, date functions, EN and ENO, PID and vendor blocks.
