# The circuit engine (WP-6.22 to 6.24, 6.27, 6.28)

## 1. Equations

```
G z + dQ/dt + i(z) + s(t) = 0        Q = C z + q(z)
```

`z` holds the voltage of every node against ground, then the current of every part that gives a voltage (sources, coils, ammeters). Row by
row: the currents that leave a node add up to zero; a part that gives a voltage keeps it. Every row and column keeps the name of its
node or part, so a fault can be told in words.

A current counts as positive when it flows into the first terminal of a part. A source that delivers power therefore shows a negative current.

## 2. Faults that are found before any number is computed

| Fault | Found by |
| --- | --- |
| no ground | no ground in the drawing |
| a node that no direct current reaches | nodes joined through parts that carry a direct current; the rest floats |
| a ring of sources and coils | a ring of parts that each give a voltage |

What is left, such as an ideal amplifier without feedback, shows as a matrix without a single solution. The message names the unknowns that can move together
and the equations that repeat each other.

## 3. Rest

Newton's search starts at zero. A junction voltage may grow only slowly from turn to turn, because its current grows by e every 26 mV.
When the search fails, a helping conductance from every node to ground is put in and taken away in steps. When that fails, all sources grow from zero together.
The result says which way led there. Every junction has 1e-12 S beside it; that is a numerical setting and part of the model.

A circuit with several points of rest gives one of them. A sweep starts each point from the one before, so it follows a hysteresis.

## 4. Time

| Method | Formula for Q' | Property |
| --- | --- | --- |
| `trapezoidal` | `2 (Q1 - Q0) / h - Q0'` | order 2, keeps the swing of an ideal LC |
| `gear2` | slope of the parabola through three points | order 2, damps fast swings, also real ones |

- Every corner of a source is a point of the grid. Each method starts anew there with two half steps of backward Euler against one whole step.
- The error of a step comes from the third divided difference of Q, turned into volts and amperes with the matrix of the step. Tolerance: 1e-4 of the largest
  value so far plus 1e-6 V or 1e-9 A, unless the model says otherwise. Errors of steps add up: for an RC step the largest error of the whole run was 0.02 % (trapezoidal)
  and 0.05 % (gear2) with the default, and 0.0013 % and 0.0027 % with 1e-6.
- Trapezoidal ringing: a jump that is no corner of a source, such as a diode that turns off, can make a current or voltage jump up and down with every step. Four such
  steps in a row start the method anew. The number of new starts is in the result.
- With `step_s` the step is fixed and no error is checked. This is for comparison by hand only.
- `start="given"` begins from the `initial` values of capacitors and coils, 0 where nothing is given. They hold exactly. Where other parts already determine a value (capacitors in a ring, two inertias with a gear between them), a part without a value of its own follows; a value there that contradicts the others is refused (`START_CONTRADICTION`). Coils in series need equal values.
- A run is refused before its first step when its span divided by the longest allowed step, or by the period of a pulse, is more than `max_steps` (5 000 000 unless the model says
  otherwise). The message names the span, the step and the limit.
- An ideal jump on a capacitor without any resistance has no answer and is refused.

## 5. Frequency, noise, harmonics

`ac` replaces every curve by its slope at rest and solves `(G + j w C) z = -s`. `noise` adds the powers of independent random currents:
thermal `4 k T / R`, channel `4 k T (2/3) gm` in saturation, shot `2 q I` in every junction, also in the body diodes of a MOSFET. There is no flicker noise, and the result says so. `fourier` integrates the last period of a run
exactly for straight lines between the rows, and compares it with the period before. When the two differ, the status is `partial`.

## 6. Parts

`python -m qe_circuit blocks` lists every part with its fields. What each model leaves out is a sentence in the result (`fidelity`).

| Part | Model |
| --- | --- |
| diode, Zener | exponential with series resistance, junction and diffusion charge, breakdown; a Zener goes through the point of its data sheet with the given slope |
| bipolar transistor | Gummel and Poon, without substrate and with constant base resistance |
| MOSFET | square law, body effect, channel length modulation, body diodes, constant gate capacitances |
| operational amplifier | one pole, slew rate, output limits, offset, input and output resistance |

Compared with ngspice-42 on the same netlists (`tests/data/make_ngspice_reference.py`): 14 points of rest between -40 and 100 degrees Celsius within 2e-5 of each voltage, frequency
responses within 0.1 %, noise within 0.2 %, three runs over time within 0.5 % of the swing.

The reading `power` is the sum of voltage times current over all terminals of a part: what it takes from the circuit at that instant.

Temperature changes the thermal voltage, saturation currents and gain. The mobility of a MOSFET follows only an exponent that the user gives, because the program has no source for one, and its threshold stays. Resistors follow `tc1` and `tc2`.

## 7. Netlists

Read and written: R C L K V I E G F H D Q M X, `.model` of type D, NPN, PNP, NMOS, PMOS (level 1), `.subckt` without parameters, `.param`, `.temp`, `.op`, `.dc`, `.ac`, `.tran`.
Everything else is named with its line. A part that cannot be read stops the import, because a circuit without it would be another circuit. A setting or model
value without a counterpart becomes a note. As in SPICE, a pulse with a rise of 0 gets the step of `.tran`, and that is a note as well.

## 8. Part library

An entry has a name, a category, a type, values, a **source** and **rights**. Without the last two it is refused. The category is a label for people only. The built-in entries
are round numbers to learn with and say so. Models of manufacturers are loaded by the user with `.model` cards and stay in the user's file.

## 9. Tolerance study

Values vary independently within `tolerance`, evenly or normally (three standard deviations, cut there). The same seed gives the same runs. The corners assume that each part keeps the direction
of its effect; where that is not so, the random runs can lie outside.
