# Ladder programs (WP-5.16)

A program, function block or function can be written as rungs, in the form of [contract CC-25](../contracts/automation-v1.md). Code:
`qe_plc/st/ladder.py` compiles, `qe_core/automation/ladder.py` checks the form, `Ladder.tsx` and `ladder.ts` in
`apps/web/src/power/automation` draw and edit.

Sources: [B] Bolton, Programmable Logic Controllers, 6th ed (Newnes, 2015), id `bolton-2015-plc`: reading order pp. 117 to 118, latch
p. 127, several outputs pp. 127 to 128, feedback to an earlier rung p. 192, set and reset section 7.5 from p. 194. "(choice)" marks a rule of
our own. We do not own IEC 61131-3 and claim no conformance with it.

## 1. Where it runs

Rungs are compiled to the tree that the parser makes of Structured Text. From there on both languages are one: the same types, names, messages,
blocks, intermediate representation, studies, tasks, restarts and debugger. A profile names its text languages only, so the list of
profiles that also take rungs is in `qe_core/automation/ladder.py`: today `quantic-st-1.0`. Another profile refuses a ladder program with
`PROFILE_LANGUAGE`.

Both languages can stand in one project, and each can call the blocks and functions of the other. A program is never turned into the other language.

## 2. Order

1. Rungs from top to bottom, and a rung from left to right [B].
2. Branches from top to bottom, and **all** of them, also when the first one already has power (choice). So a timer in a lower branch never misses a call.
3. Outputs after the whole condition, from top to bottom. They all get the power that the condition had at that moment (choice).
4. A coil is written when it is reached. A rung below sees the new value in the same scan, a rung above sees it one scan later [B].

Comparisons and operands are worked out also where no power arrives, as in Structured Text, where `AND` looks at both sides. `N <> 0` in front of
`10 / N > 1` therefore does not protect the division.

## 3. Elements

With $P$ the power that arrives and $P'$ the power that leaves:

| Element | Rule |
| --- | --- |
| open contact | $P' = P \wedge x$ |
| closed contact | $P' = P \wedge \neg x$ |
| comparison | $P' = P \wedge (a \mathbin{\mathrm{op}} b)$ |
| series | the power of one part is what arrives at the next; an empty series is a wire, $P' = P$ |
| parallel | $P' = P'_1 \vee P'_2 \vee \dots$, and $P$ arrives at each branch |
| block | called in every run with `power_in` $= P$ and the given arguments; $P'$ is its output `power_out` |
| normal, negated coil | $y := P$, or $y := \neg P$, in every run |
| set, reset coil | if $P$: $y :=$ TRUE, or FALSE. Without power nothing is written |
| calculation | if $P$: target $:=$ value |

The left rail always has power. An operand is a Structured Text expression of type BOOL; a coil writes a BOOL variable. An argument with the name of an output
of the block takes that output (`ET => Passed`). An input that is not given keeps its last value, as in Structured Text.

## 4. What a rung becomes

Each element is one statement. What it lets pass is kept in a temporary of its own, named `power rung:element`. A user's name has no space, so no program can
meet one:

```
--[ Start ]--+--[/ Stop ]--( Coil )--      power 1:1 := Start;
--[ Coil  ]--+                             power 1:2 := Coil;
                                           power 1:3 := (power 1:1 OR power 1:2) AND NOT Stop;
                                           Coil      := power 1:3;
```

Set and reset coils and calculations become an `IF` with one assignment. Power that leaves several branches and is used more than once is stored once more
(`power 2:4a`). The number of statements of a run, and with it the assumed time of a task, counts these statements.

Places are a pair: the number of the rung and of the element in it, both from 1, in the order of section 2.

## 5. Messages

Every message of a ladder program names the rung, the element and the ID of the element. Two belong to ladder alone:

| Code | Meaning |
| --- | --- |
| `INCOMPLETE` (error) | `?` stands at a place that is not filled in yet. All such places are named at once. The program can be saved |
| `DUPLICATE_OUTPUT` (warning) | a normal or negated coil and another output of the same program write the same target. In every scan the last one decides |

Set and reset coils with one target are a pair and give no warning. Targets count as the same when their text is the same without spaces and case; `L[I]` and `L[1]` are not compared.

## 6. Editor

The drawing follows from the data. Nothing has a position, so no connection can be open or crossed.

| Keys | Do |
| --- | --- |
| Alt+C, Alt+N, Alt+M | open contact, closed contact, comparison behind the selected place |
| Alt+B | a branch around the selected parts; on the only part of a branch, one more branch below it |
| Alt+O, Alt+A | coil, calculation |
| Alt+R | rung below the selected one |
| Alt+Delete, Alt+Backspace | the selected parts away, and branches that they leave empty |
| Enter, Left, Right at the end of a text | next box, part before, part after; with Shift the selection grows |
| Page Up, Page Down | rung before, rung after |
| F9 | breakpoint on the rung |

A click on a contact or coil changes its kind. A new block also declares its instance. The last output of a rung cannot be deleted, it is emptied. Every change is one step of undo.
A program of more than 60 rungs draws only what is near the screen (choice).

## 7. Debugger

A breakpoint stands on a rung and moves with it. A step goes to the next element; a set coil or a calculation with power takes two, one to ask and one to write. Parts that
carry power are filled and their wires thick. Under an operand that is a plain name stands its value **now**, which can differ from the value when the contact was
asked: in a latch the contact of the coil is dark in the first scan although the coil is TRUE below it.

## 8. Limits

2,000 rungs; 200 elements and 200 groups in a rung; 16 groups inside each other; and the limits of the language.

Not in the language: jumps, labels, master control, several power rails, edge contacts (use `R_TRIG` and `F_TRIG`), and import from other tools.

## 9. Evidence

`packages/py/qe_plc/tests/test_ladder.py`: truth tables and times by hand; 300 random programs of 12 scans against an evaluation of the rungs that shares nothing
with the compiler; three programs in both languages with equal signals; every kind of mistake with its element; damaged projects.
`test_ladder_debug.py`: steps and power flow by hand. `ladder.test.ts`: 4,000 random edits keep every element exactly once.
