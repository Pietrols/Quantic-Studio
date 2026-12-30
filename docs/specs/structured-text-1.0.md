# Structured Text, language quantic-st-1.0

Status: complete, version 1.0.0. Types and expressions were built with WP-5.05, functions, function blocks and loops with WP-5.06, and
the instruction library (`instruction-library-1.0.md`) with WP-5.07. The profile `quantic-st-1.0` is released. Code: `packages/py/qe_plc/src/qe_plc/st/`.

We do not own IEC 61131-3. This page describes our own language; it follows the owned books and public vendor pages where they
state a rule, and says **(choice)** where the rule is ours. `quantic-st-0.1` keeps its own page and its own behaviour.

Sources:

- [B] Bolton, Programmable Logic Controllers, 6th ed (Newnes, 2015), id `bolton-2015-plc`: number formats pp. 69 to 71 and 76;
  Structured Text pp. 167 to 173, operators Table 6.3, p. 168.
- [R1] Rockwell Automation, Studio 5000 instruction set, "REAL to Integer", accessed 2026-12-30.
- [A1] ABB Automation Builder help, "REAL_TO conversions", accessed 2026-12-30.
- [F1] ABB Automation Builder help, "FOR loop" and "ST instruction FOR", accessed 2026-12-30.
- [R2] Rockwell Automation, Studio 5000 instruction set, "FOR_DO", accessed 2026-12-30.
- IEEE 754 binary32 and binary64 for REAL and LREAL.

## 1. The principle

**No number changes silently.** A value widens by itself only when the wider type holds every value of the narrower one. Every
other change is written in the program. A result that does not fit stops the run with its line and column; it never wraps.

Real controllers often wrap instead. We stop, because a wrapped value looks valid **(choice)**.

## 2. Types

| Type | Values |
| --- | --- |
| BOOL | FALSE, TRUE |
| SINT, INT, DINT, LINT | signed, 8, 16, 32, 64 bits, two's complement [B p. 70] |
| USINT, UINT, UDINT, ULINT | unsigned, 8, 16, 32, 64 bits |
| BYTE, WORD, DWORD, LWORD | bit strings; no arithmetic |
| REAL, LREAL | binary32, binary64; never infinite or "not a number" |
| TIME | whole milliseconds, 32 bits signed, about 24.8 days either way (choice, as in 0.1) |
| STRING[n] | up to n characters, n from 1 to 1024; STRING means 80 (choice) |

```
TYPE
  Mode   : (Off, Auto, Manual) := Off;
  Level  : REAL := 50.0;
  Limits : STRUCT Low : REAL := 20.0; High : REAL := 80.0; Log : ARRAY[1..3] OF INT; END_STRUCT;
END_TYPE
```

Arrays have one to three dimensions with constant bounds, and at most 65536 elements. An array of arrays needs a named type.
A type cannot contain itself. Storing an array or structure copies it.

Start values: the one in the declaration, else that of the type, else FALSE, 0, '' or the first name of an enumeration. A list
`[1, 2(0)]` fills an array from the left; `(Low := 5.0)` sets fields.

## 3. Literals

`42`, `1_000`, `16#FF`, `8#17`, `2#1010_0101`, `1.5`, `1.5e-3`, `T#1m30s`, `TIME#-1.5s`, `'text'`, `TRUE`. In a text `$$`, `$'`,
`$L`, `$N`, `$P`, `$R`, `$T` and `$41` (two hexadecimal digits) stand for special characters.

A number without a prefix takes its type from its neighbour: in `N < 40000` with N an INT both sides become DINT. With nothing
to follow, a whole number is the first of INT, DINT, LINT and ULINT that holds it, and a real is LREAL. A prefix fixes the
type: `DINT#5`, `WORD#16#FF`, `REAL#1`, `BOOL#1`, `Mode#Auto`.

## 4. Expressions

Precedence, lowest first [B Table 6.3]: OR; XOR; AND, &; =, <>; <, >, <=, >=; +, -; *, /, MOD; unary - and NOT; **.
Equal levels go from left to right. Note that `-2 ** 2` is -4.

| Operator | Operands | Result |
| --- | --- | --- |
| + - * / | whole numbers or reals | the common type |
| MOD | whole numbers | the common type; sign of the left operand |
| ** | numbers | REAL, or LREAL when an operand or the target is LREAL or an operand needs it |
| + - | TIME and TIME | TIME |
| * / | TIME and a whole number | TIME, fraction dropped |
| AND OR XOR NOT | BOOL, or bit strings | BOOL, or the wider bit string |
| = <> | equal types, numbers, texts, enumerations | BOOL |
| < > <= >= | numbers, bit strings, TIME, texts | BOOL |

- **Common type:** the first of SINT, USINT, INT, UINT, DINT, UDINT, LINT, ULINT, REAL, LREAL that holds every value of both. INT
  and UINT give DINT. DINT and REAL give LREAL. LINT and REAL have none, so the program must convert one.
- **The operands decide the type of a calculation, never the target.** With `I : INT := 300`, `D := I * 200` stops with
  `INT_OVERFLOW` although D is a DINT. Write `D := I * DINT#200`.
- Whole number division drops the fraction: 7 / 2 = 3, -7 / 2 = -3.
- REAL results are rounded to binary32 after every operation.
- Both sides of AND and OR always run **(choice)**.

## 5. Conversions

`A_TO_B(x)` for any two of the elementary types except STRING.

| From, to | Rule | Source |
| --- | --- | --- |
| real to whole number or TIME | nearest; a tie goes to the even number: 2.5 gives 2, 3.5 gives 4 | [R1]; [A1] says the tie depends on the target system |
| bit string and whole number of the same width | the same bits: `WORD_TO_INT(16#FFFF)` is -1 | (choice) |
| other whole numbers and bit strings | the same value, or `CONVERSION_RANGE` | (choice) |
| whole number to real | nearest real | IEEE 754 |
| number to BOOL | FALSE for 0, else TRUE | (choice) |

## 6. Program units

```
FUNCTION Scale : REAL                         FUNCTION_BLOCK Counter
VAR_INPUT Raw : INT; High : REAL := 100.0;    VAR_INPUT Up : BOOL; END_VAR
END_VAR                                       VAR_OUTPUT N : INT; END_VAR
Scale := Raw * High / 1000.0;                 VAR Old : BOOL; END_VAR
END_FUNCTION                                  IF Up AND NOT Old THEN N := N + 1; END_IF;
                                              Old := Up;
Level := Scale(Raw := Value);                 END_FUNCTION_BLOCK
C1(Up := Button, N => Total);
```

| | Function | Function block |
| --- | --- | --- |
| Memory | none: every call starts again | each instance keeps its own |
| Called | in an expression, or alone | as a statement, by instance |
| Omitted input | its initial value | the value of the previous call; at first its initial value [Schneider, `capability-register.md` AF7] |
| Can hold blocks | no | yes, also arrays of them |

Parameters:

- **Input** (`IN := x`): a copy. The unit cannot write it **(choice)**.
- **Output** (`Q => x`): copied to x when the call ends. Outside a call it is read as `C1.N`.
- **In-out** (`VAR_IN_OUT`): the variable of the caller itself. Type and length must be equal. It must always be given. Two in-outs may
  name the same variable, or a structure and one of its fields; they then share it.
- A function may be called without names, in the order of its inputs and in-outs. All arguments have names or none has. The
  inputs of a function block always have names **(choice)**.

Scope: a unit sees its own variables only. Global variables come with the runtime package. A variable cannot have the name of a
program unit. `RETURN` leaves the unit. The result of a function that never sets it is the start value of its type.

A function block instance that is never called, or an input that no call gives and that has no initial value of its own, gives a warning in
the list `warnings` of the built program.

A function that calls itself, directly or through others, and a block inside itself are refused before a run. Calls may be
nested until the deepest path holds 330 operations.

## 7. Statements

- **CASE** takes a whole number or an enumeration. Labels are literals, lists and ranges `1, 3..5:`. Exactly one branch runs, or ELSE, or
  none. A value with two branches is refused **(choice)**.
- **FOR i := a TO b BY s**: a, b and s are read once, before the first turn **(choice)**. The test comes before each turn [F1], so the
  body may never run. The body cannot change i **(choice)**. After the loop i holds the first value beyond the end, or the last
  value when its type cannot hold that one. A loop to the largest value of its type therefore ends; [F1] warns that it runs for ever in
  that system. A step of 0 is refused or stops the run.
- **WHILE** tests before each turn. **REPEAT** tests after each turn and ends when UNTIL is TRUE.
- **EXIT** leaves the innermost loop. **CONTINUE** goes to its next test.
- **Budget:** a scan runs at most 1,000,000 statements and turns (choice), then stops with `EXECUTION_LIMIT` at the statement that was
  running. Real controllers stop in the same way when a loop takes too long [R2].

The working of a scan keeps its first 2000 steps and a run its first 200,000; `steps_omitted` counts the rest.

## 8. Diagnostics

Before a run: the codes of `structured-text-subset.md` section 7, and `ARRAY_BOUNDS`, `TYPE_STRUCTURE`, `RESERVED_NAME`,
`CONSTANT`, `RETAIN`, `NOT_CONSTANT`, `STRING_LENGTH`, `RECURSION`, `MISSING_ARGUMENT`, `BLOCK_SECTION`, `LOOP_VARIABLE`,
`NOT_IN_LOOP`, `CASE_LABEL`, `MEMORY_LIMIT`. Warnings: `BLOCK_NOT_CALLED`, `INPUT_NEVER_GIVEN`. During a run: `EXECUTION_LIMIT`, `LOOP_STEP`, `TIMER_PRESET`, `TEXT_POSITION`, `SHIFT_COUNT`, `INT_OVERFLOW`, `TIME_OVERFLOW`, `REAL_RANGE`, `DIVIDE_BY_ZERO`,
`INDEX_RANGE`, `CONVERSION_RANGE`, `STRING_LENGTH`. A program of a stored project names its program unit and `body:line:column`.

Limits: 64 statements and 40 parts of an expression inside one another, 199 operators that depend on one another.

## 9. Not in the language

Pointers and references, direct addresses (`%IX0.0`, AT), access to one bit (`W.3`), date types, LTIME, WSTRING, classes and
methods, GOTO, global variables, EN and ENO. Each is refused before a run.

## 10. Evidence

Whole numbers, bits, reals and conversions agree with NumPy fixed-width types and exact fractions over every type, including
the edges. 1500 random mixed expressions agree with a second evaluation written for the test. 4000 random word sequences gave
a diagnostic or ran. 800 random programs with loops, CASE
and functions agree with the same programs in Python. The Structured Text examples of [B] section 6.3 give the printed
behaviour in a private test, with two notes: its FOR example counts down but prints a positive step, and its furnace example gives
one temperature to two branches.
