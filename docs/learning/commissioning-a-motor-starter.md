# Commissioning a motor starter

A program that looks right and a program that is right are two things. Commissioning is the work that turns the first into the second. This note walks through it with the smallest
useful machine: one motor, a start and a stop button, a contactor and an overload relay. The project is `examples/automation/plc_motor`.

## 1. The circuit

```
   Start button  ---o o---+                       +---( contactor coil )--- overload contact ---
   Stop button   ---o/o---+---[ inputs | PLC | outputs ]
   Reset button  ---o o---+                       +---( lamps )
   Overload relay contact-+
   Contactor auxiliary ---+
```

| Input | TRUE means | Why this way |
| --- | --- | --- |
| Start | pressed | an open contact: a broken wire cannot start anything |
| StopOk | **not** pressed | a closed contact: a broken wire stops the motor |
| OverloadOk | healthy | the same reason |
| Feedback | the contactor is closed | tells what happened, not what was asked |

Name an input after what TRUE means. `Stop` for a contact that is TRUE while nobody presses it will be read wrongly by the next person, and that may be you.

The overload contact also sits in the wire of the coil. The contactor opens even when the PLC is stuck. The program only learns about it and keeps the trip. **Never let
a program be the only thing that protects people or a motor.**

## 2. The program

With $S$ start, $R$ released in the scan before, $C$ coil, $O$ StopOk, $T$ tripped:

$$C_k = \big((S_k \wedge R_{k-1}) \vee C_{k-1}\big) \wedge O_k \wedge \neg T_k, \qquad R_k = \neg S_k$$

Three things in it are there because of real accidents:

1. **A start needs a new press.** $S_k \wedge R_{k-1}$ is TRUE in one scan only: when the button is pressed now and was seen released before. Somebody who leans on the button while another
   one resets the trip does not start the motor. An `R_TRIG` would do nearly the same, but its memory starts with FALSE. With a button that is stuck when the power comes, it sees an edge and
   starts. $R$ also starts with FALSE, and here that means "not yet seen released": no start.
2. **The trips stand below the reset.** When both act in one scan, the last one wins, so a trip wins.
3. **The trip is kept without power** (`retain`), the coil is not. After a power failure the motor stands, and the lamp still says why it tripped.

## 3. Write the sequence before you run

If you run first and then ask "does this look right?", your eyes will agree with almost anything. Work it out from the circuit and the scan rules, write it down, and let the machine compare.

The scan rules for a period $T$ and an event at time $t$:

$$t_\text{read} = T\,\lceil t / T \rceil, \qquad t_\text{output} = t_\text{read} + T$$

Start at 250 ms with $T = 100$ ms: read at 300 ms, coil at 400 ms. The contactor of our simple model moves with the coil, the program sees the feedback in the scan at 400 ms, the lamp is on at 500 ms.

The table has the times and the signals that matter. An empty cell stays as above, `-` is not checked, `#` is a remark:

```
time_ms,Coil_Ladder,Running_Ladder,Fault_Ladder,note
0,FALSE,FALSE,FALSE,nothing runs
400,TRUE,,,start pressed at 250 is read at 300 and counts at 400
500,,TRUE,,the lamp sees the contactor one scan later
1100,FALSE,,,stop pressed at 950
```

Compare:

```
qe automation run examples/automation/plc_motor --study commissioning --expect examples/automation/plc_motor/commissioning.expected.csv
```

A change that your table does not have is a difference too. A lamp that flickers for one scan is found, although every row that you thought of is right.

## 4. What belongs into the sequence

Everybody tests "start, stop". The mistakes are elsewhere:

| Step | What it finds |
| --- | --- |
| Stop and start at the same moment | stop must win |
| Start while tripped | the trip must hold |
| Trip while running | coil off, lamp on, and it stays so after the relay was reset |
| Reset while the relay is still tripped | no effect |
| Reset with a pressed start button | no start |
| Contactor that does not answer | trip after 300 ms |
| Power failure while running, warm and cold | no start by itself |
| Start button stuck when the power comes | no start |

## 5. Two languages, one behaviour

MotorLadder and MotorText are written separately and meet the same table. Random button presses over 6,000 scans give equal signals. If you translate a program at work, do the same: the old program gives the
trace, the new one has to meet it. Export the trace of the old one (`commissioning.csv`) and use it as `--expect` for the new one.

## 6. What this does not prove

- The contactor here has no travel time, no bounce and never welds. The motor has no current. Scan time is exactly 100 ms, which no real controller holds.
- It says nothing about wiring. At the panel you go through the same table again with a meter in your hand: pull the wire of the stop button and see that the motor stops.
- It is no safety function. An emergency stop needs its own rated parts.

What it does prove is worth a lot: the logic does what you wrote down, in every step, every time you change a line. Keep the table beside the program and run it after each change.

## 7. Try it

1. Move rung 1 (reset) below rung 3 in MotorLadder and run the comparison. Which row catches it, and why not the others? If none does: write the row that would.
2. Take `Released` out of rung 4. The motor now starts in two places of `commissioning` where nobody pressed anew; the comparison names the first. Which accident is each of them? What does `power-failures` say?
3. Take "Keeps its value" away from Tripped and run `power-failures`. A tripped motor starts again after a power failure. Find the row.
4. Write a sequence for a star-delta starter before you write its program.
