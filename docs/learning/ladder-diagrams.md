# Ladder diagrams

You know relay panels: a start button, an auxiliary contact that holds the contactor, a stop button, an overload contact. A ladder diagram is that
drawing, read by a computer. This note explains what the picture means, in which order it runs, and which habits keep you out of trouble.

Source for the conventions: Bolton, Programmable Logic Controllers, 6th ed (Newnes, 2015), pp. 117 to 118, 127 and 192.

## 1. From a relay panel to a rung

On a relay drawing current flows from one rail to the other, through contacts, into a coil. In a ladder program nothing flows. We only ask: *would* current
reach the coil? That answer is called **power**, and it is TRUE or FALSE.

```
|--[ Start ]--+--[/ Stop ]--[ OverloadOk ]--( Coil )--|
|             |                                       |
|--[ Coil  ]--+                                       |
```

- `[ X ]` is an open contact: it passes power while X is TRUE.
- `[/ X ]` is a closed contact: it passes power while X is FALSE.
- `( Y )` is a coil: Y becomes the power that arrives.

**A trap with real wiring.** A stop button is wired with a normally closed contact, so that a broken wire stops the machine. The input is then TRUE while
nobody presses it. In the program you need an *open* contact `[ StopOk ]` for it. The symbol in the program belongs to the value, not to the button. Name the
variable after what TRUE means, and you will never mix them up.

## 2. Series is AND, parallel is OR

Power that passes A and then B needs both. Power with two ways needs one of them:

$$P = (\text{Start} \vee \text{Coil}) \wedge \neg\text{Stop} \wedge \text{OverloadOk}$$

That is exactly the Structured Text `Coil := (Start OR Coil) AND NOT Stop AND OverloadOk;`. The two languages say the same. Use the one in which
the reader sees the mistake faster: ladder for interlocks, text for calculations.

Work it out from left to right, as Quantic Studio does. With $P_0 = 1$ at the left rail:

$$P_1 = \text{Start},\quad P_2 = \text{Coil},\quad P_3 = (P_1 \vee P_2) \wedge \neg\text{Stop},\quad P_4 = P_3 \wedge \text{OverloadOk},\quad \text{Coil} := P_4$$

Each $P_n$ is kept. That is what you see in the debugger as filled contacts and thick wires, and it is how you find the one contact that holds a machine: the
power ends in front of it.

## 3. The latch

Press Start: $P_1 = 1$, so the coil is TRUE at the end of the rung. In the next scan Start is released, but the contact of the coil is now TRUE and
$P_2 = 1$. The program holds itself, until Stop or the overload takes the power away. After a power failure the coil is FALSE, so the motor waits for
somebody to press Start. This is why the latch is the standard for motors, and a set coil on its own is not.

## 4. Order is part of the meaning

A relay panel does everything at the same time. A controller runs rung 1, then rung 2, then rung 3, and starts again.

```
1  |--[ A ]--( M )--|            1  |--[ M ]--( Y )--|
2  |--[ M ]--( Y )--|            2  |--[ A ]--( M )--|
```

On the left Y follows A in the same scan. On the right rung 1 asks for M before rung 2 writes it, so Y comes one scan later. With a scan of 50 ms and a chain of ten such
rungs from bottom to top, that is half a second. Draw rungs in the order of cause and effect.

## 5. One coil, one rung

```
1  |--[ Auto ]--( Pump )--|
2  |--[ Hand ]--( Pump )--|
```

It looks like "Auto or Hand". It is not. Rung 1 writes Pump, then rung 2 writes it again, in every scan. With Auto TRUE and Hand FALSE the pump stays
off, and rung 1 shows power the whole time. Write one rung with two branches. Quantic Studio warns about the second coil (`DUPLICATE_OUTPUT`).

Set and reset coils are different: they write only while they have power. They belong together as a pair, and the one further down wins when both have
power. Put the one that is safe at the bottom.

## 6. Timers and edges in a rung

A block takes the power at one input and gives it on at one output:

```
|--[ Coil ]--[/ Feedback ]--[ Watch: TON  IN..Q  PT = 200 ms ]--(S Fault )--|
```

The timer is called in every scan, also without power. That is how it notices that it has to go back to zero. Therefore every branch of a rung is worked out, even when
another one already has power.

An edge is a block as well (`R_TRIG`). It remembers the last value, and a memory should have a name that you can look at.

## 7. What the compiler does

Each element becomes one statement:

```
power 2:1 := Coil;
power 2:2 := power 2:1 AND NOT Feedback;
Watch(IN := power 2:2, PT := T#200ms, Q => power 2:3);
IF power 2:3 THEN Fault := TRUE; END_IF;
```

These go the same way as Structured Text: types are checked, the intermediate form is built, the same machine runs it. So a study, a restart or a breakpoint does not know
in which language you wrote. The two starters in `examples/automation/plc_ladder` show it: their signals are equal at every time.

**How do we know that it is right?** Small rungs have truth tables worked by hand. For large ones a test makes 300 random programs with nested branches, timers and edges, and
evaluates the rungs a second time in a completely different way: it walks along the wires with a dictionary of values. Both must agree in every scan.

## 8. Try it

1. Open the project `plc_ladder` and run "One starter in two languages". Compare `Coil_Ladder` with `Coil_Text`.
2. Open StarterLadder, set a breakpoint on rung 1 and step. Watch the power grow from left to right. In the first scan with Start pressed the contact of the coil is dark although its value says TRUE. Why? (It was asked before the coil was written, see section 4.)
3. Move rung 1 below rung 2. Now the timer sees the coil one scan later. By how much does the fault come later, and which other signal still agrees with the text program?
4. Add a second normal coil for `Coil` in a new rung and read the warning. Then put its contacts into a branch of rung 1 instead.
