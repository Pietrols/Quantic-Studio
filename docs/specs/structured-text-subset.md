# Structured Text subset (qe_plc engine, WP-2.8)

Status: frozen by WP-2.2 (CC-6) as language `quantic-st-0.1`. The contract that carries
programs, I/O and scan results is `docs/specs/plc-program-and-scan.md`. WP-2.2 changed
three rules of the WP-2.8 draft to follow the sources: counters stop at their limits
(section 6), TIME has a range, and a negative timer preset is a fault. The engine is
brought into line in WP-2.9.

This is a deliberately bounded subset of IEC 61131-3 Structured Text. IEC 61131-3
itself is not owned (PLAN.md section 9, paid-source table), so nothing here claims
conformance with it. Sources are cited per rule; where the owned books are silent the
rule is a declared Quantic subset choice, listed in section 6.

Sources:

- Bolton, W., Programmable Logic Controllers, 6th ed (Newnes/Elsevier, 2015), in
  `Pietrols/QE-References` as `bolton-2015-plc`: mass I/O copying pp. 106 to 107; scan
  cycle p. 117; Structured Text section 6.3, Table 6.3 p. 168 and pp. 168 to 169; timers
  section 9.1 p. 225, Figures 9.2 and 9.3 p. 226; counters section 10.1 p. 245.
- Petruzella, F. D., Programmable Logic Controllers, 3rd ed (McGraw-Hill, 2005),
  `petruzella-2005-plc`, for background on timer and counter instructions.
- Beckhoff Information System, Tc2_Standard TON, TOF, TP, CTU and CTUD pages, accessed
  2026-10-14 (`beckhoff-tc2-standard-2026`). Behaviour is cited; nothing is copied.

## 1. Program structure

```
PROGRAM <name>
  VAR_INPUT  <declarations> END_VAR     (read from the input image; the program cannot write them)
  VAR_OUTPUT <declarations> END_VAR     (copied to the output image at the end of each scan)
  VAR        <declarations> END_VAR     (internal, retained between scans; function-block instances)
  <statements>
END_PROGRAM
```

Under CC-6 the declarations are structured data in the `automation.plc` model and the
model's `program.body` holds only the statements; the engine joins the two, and
diagnostics give lines and columns of the body. The full text form below remains the
engine's direct input for tests.

A declaration is `name {, name} : TYPE [:= constant] ;`. Inputs take no initial value.
Function-block instances are declared only in VAR and take no initial value. Each name is
declared once.

## 2. Lexical rules

- Not case sensitive, for keywords and names (Bolton p. 169). Spaces and line breaks are
  free. Comments: `(* ... *)` and `// ...` to end of line.
- Literals: `TRUE`, `FALSE`; integers `42`; reals with a decimal point `0.5`, `1.0e3`;
  durations `T#` or `TIME#` followed by parts in `d`, `h`, `m`, `s`, `ms`, for example
  `T#1m30s`, `TIME#250ms`. Durations resolve to whole milliseconds.
- Words outside the subset (FOR, WHILE, REPEAT, CASE, FUNCTION, FUNCTION_BLOCK, POINTER,
  ARRAY, STRUCT, AT, RETAIN, DINT, LREAL, STRING and others) are rejected with
  UNSUPPORTED_SYNTAX, never ignored.

## 3. Statements

- Assignment `target := expression ;` to an output or internal variable.
- `IF c THEN ... {ELSIF c THEN ...} [ELSE ...] END_IF ;` with BOOL conditions.
- Function-block call `instance(INPUT := expression, ...) ;` with named inputs only;
  omitted inputs take FALSE, 0 or T#0ms. Outputs are read as `instance.Q`, `instance.ET`,
  `instance.CV`, `instance.QU`, `instance.QD`.
- Statements run once per scan, top to bottom. There are no loops, so every scan does a
  bounded amount of work.

## 4. Types and operators

Types: BOOL; INT (16-bit, -32768 to 32767); REAL (IEEE 754 binary32: values are rounded
to single precision on assignment); TIME (whole milliseconds, -2147483648 to 2147483647
ms, about 24.8 days either way, a declared range: a result outside it is TIME_OVERFLOW).

Precedence, lowest first (Bolton Table 6.3, p. 168): OR; XOR; AND and &; = and <>;
<, >, <= and >=; + and -; *, / and MOD; unary - and NOT; **; parentheses. Binary
operators of equal precedence associate to the left, including ** (choice).

| Operator | Operands | Result |
|---|---|---|
| AND, &, OR, XOR | BOOL | BOOL |
| NOT | BOOL | BOOL |
| unary - | INT, REAL, TIME | same |
| + and - | INT and INT; TIME and TIME; INT or REAL mixed | INT; TIME; REAL |
| * and / | INT and INT; INT or REAL mixed | INT; REAL |
| MOD | INT and INT | INT |
| ** | INT or REAL | REAL |
| =, <> | equal types, or INT with REAL | BOOL |
| <, >, <=, >= | equal non-BOOL types, or INT with REAL | BOOL |

INT and REAL may be mixed; the INT is widened to REAL (choice). Assigning REAL to INT is
a type error. A REAL literal outside binary32, and any calculation without a finite result, is REAL_RANGE, also
in the middle of an expression. TIME literals are added exactly. Integer `/` truncates toward zero and MOD takes the sign of the dividend:
-7 / 2 = -3, -7 MOD 3 = -1.

## 5. Scan cycle

Each scan, at simulated time t (Bolton pp. 106 to 107, "mass I/O copying"):

1. Copy every input into the input image. An input event at time t_e is first seen by
   the first scan that starts at or after t_e.
2. Execute the statements in order, reading inputs from the image and writing outputs to
   the output image. Function blocks are evaluated with the scan start time t.
3. Transfer the output image.
4. Advance t by the scan period.

Time is simulated, so results never depend on the speed of the computer. A run is
limited to 100000 scans.

The depth of a program is limited, so that every program ends in a result or a diagnostic (choice, WP-2.6): 64 IF
statements inside one another, 40 parentheses and unary operators inside one another, 199 operators that depend on
one another in one expression, and 38 digits in a number.

Each scan returns its working (decision D11): the input image, every executed statement
with its source line, expression text and value, every IF condition with its value, every
function-block call with its inputs and outputs, the output image and the state of every
instance.

## 6. Function blocks

Timer shapes follow Bolton Figure 9.3 (p. 226); counters follow section 10.1 (p. 245).
Rules marked (choice) are Quantic subset choices where the books do not decide.

Timers take the preset PT at every call: a PT changed during timing applies from that
call (choice; the Beckhoff pages are silent). A negative PT is a runtime fault,
TIMER_PRESET (choice).

**TON (on-delay).** While IN is TRUE, ET = t - t_start, capped at PT, where t_start is the
scan in which IN was first seen TRUE; Q = (ET >= PT). When IN is FALSE, Q = FALSE and
ET = 0 (Beckhoff TON: a falling edge resets).

**TOF (off-delay).** While IN is TRUE, Q = TRUE and ET = 0. When IN falls, timing starts:
ET = t - t_fall capped at PT, and Q stays TRUE until ET >= PT. After expiry ET holds PT
until IN is TRUE again (Beckhoff TOF: Q is FALSE when IN is FALSE and ET = PT). Before
IN has ever been TRUE, Q = FALSE (choice).

**TP (pulse).** A rising edge of IN starts a pulse: Q = TRUE while ET = t - t_start < PT,
whatever IN does. A rising edge during a pulse is ignored (choice: not retriggerable).
After the pulse, ET holds PT while IN stays TRUE and returns to 0 when IN is FALSE
(choice).

Counters use INT for PV and CV, as in Bolton Figure 10.1 (p. 246); Beckhoff uses WORD.

**CTU (up counter).** R sets CV = 0 and takes priority (choice). Otherwise a rising edge
of CU adds 1 while CV < PV: counting stops at PV (Bolton Figure 10.1b, p. 246).
Q = (CV >= PV) (Beckhoff CTU).

**CTD (down counter).** LD loads CV = PV and takes priority (choice). Otherwise a rising
edge of CD subtracts 1 while CV > 0: counting stops at 0 (Bolton Figure 10.1a, p. 246).
Q = (CV <= 0).

**CTUD (up-down counter).** Priority (choice): R (CV = 0), then LD (CV = PV), then edges.
A rising CU adds 1 up to the INT maximum (choice: the sources do not stop CTUD at PV); a
rising CD subtracts 1 only while CV > 0 (Beckhoff CTUD); both rising in the same scan
leave CV unchanged (choice). QU = (CV >= PV) and QD = (CV <= 0) (Beckhoff CTUD).

An input that a call does not give is FALSE or 0 for that call (choice). It does not keep its previous value, so a
counter called without PV has PV = 0 and does not count. Schneider Electric's product help states the opposite
rule for IEC 61131-3: the previous value is kept. A later language profile will follow that rule
(`docs/research/automation/capability-register.md`, AF7).

An instance that is not called in a scan keeps its state. Its timer still measures from t_start, so the time without
calls counts (choice). Two calls in one scan are two calls: each one can see an edge.

No counter wraps. Edges are detected
between successive calls of the same instance; the first call compares with FALSE. A zero
PT gives: TON on in the same scan, TOF off in the falling scan, TP no pulse.

## 7. Errors

Static errors are found before any scan runs; runtime errors stop the run at that scan,
as a PLC faults, keeping the scans already completed. Each is a diagnostic whose
`element_ref.field` is `source:<line>:<column>`.

| Code | Meaning |
|---|---|
| SYNTAX | The text does not follow the grammar |
| UNSUPPORTED_SYNTAX | A construct outside the subset |
| UNKNOWN_NAME, UNKNOWN_TYPE | Undeclared name, unknown type or block input |
| DUPLICATE_NAME | Name or block input given twice |
| TYPE_MISMATCH | Operand, assignment, condition or block input of the wrong type |
| READ_ONLY | Assignment to an input |
| INT_OVERFLOW | INT result or constant outside -32768 to 32767 |
| TIME_OVERFLOW | TIME result or constant outside the declared range |
| TIMER_PRESET | Negative timer preset PT |
| DIVIDE_BY_ZERO | / or MOD by zero |
| REAL_RANGE | REAL result not finite or not real |
| TIME_PRECISION | Duration that is not a whole number of milliseconds |
| NESTING_LIMIT, EXPRESSION_LIMIT, LITERAL_LENGTH | Beyond a limit of section 5 |
| INPUT_EVENT, SCAN_PERIOD, RUN_LIMIT | Invalid run settings |

Program text is only tokenised and interpreted by our own code. It is never passed to
Python's eval or exec, a shell, or any external runtime.
