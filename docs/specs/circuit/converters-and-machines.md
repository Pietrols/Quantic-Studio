# Converters and machines (WP-6.29 to 6.33)

## 1. Signals and circuit in one search (6.29)

The states of all signal blocks and every line between the two sides are unknowns of the same equations as the node voltages:

```
circuit   G z + dQ/dt + i(z) + s(t) = 0
signals   dx/dt = f(t, x, y)      u = g(t, x, y)      y: readings of sensors    u: lines into sources, gates and machines
```

A controller therefore sees the voltage of the step that is being computed. No delay of one step is put into the loop, so the result does not depend on where a loop is cut.
Only the slopes of `f` and `g` are found by small changes. They are kept while the search converges and measured again when it does not.

Order at one instant: samples that are due take their inputs, blocks with modes settle, gates follow, switches choose their modes, all with charges and fluxes held. This is repeated
until nothing changes. Then both the values before and after are recorded.

`start="auto"` begins at rest: coils and capacitors carry what they carry for ever, and no state of a signal changes, so the input of an integrator is zero and a closed loop starts at its equilibrium.
Initial values do not count then. A state that nothing determines, such as a meter that adds up for ever or an integrator in no loop, keeps its initial value and is named (`STATE_WITHOUT_REST`, an
`info`). If circuit and signals have no common rest, all signals keep their initial values and the circuit alone rests. A converter with a modulator has no rest at all; the run then begins from the
initial values of the parts, and an `info` says so. To see a loop start up, ask for `start="given"`.

## 2. Ideal switches (6.30)

Each switch is in one of a few modes and every mode is a line: `v = Vf + Ron i` closed, `i = Goff v` open. The default `Goff` is 1e-9 S and `Ron` 1 milliohm; both are numerical settings that
the user may change, not data of a product.

- A mode ends where a current or voltage passes its limit. The step is shortened to that instant. The bracket ends at 1e-12 of the run or 16 steps of the number format, whichever is larger.
- After a change the charges of capacitors and fluxes of coils stay, and the modes are chosen again until all of them fit.
- Without signals the factors of a matrix are kept per combination of modes and step length.

| Fault | Meaning |
| --- | --- |
| `SHORTED_SOURCE` | closed switches join both ends of one voltage source of any kind, directly or through an ammeter, a current sensor or the input of a current-controlled source |
| `INTERRUPTED_CURRENT` | a coil drives a current that finds only the leakage of an open switch. Judged by the voltage: more than 1000 times all that the circuit had before and its sources and capacitors give, so plain leakage of a part that blocks is no fault |
| `NO_SWITCH_STATE` | no choice of modes fits the circuit |
| `ENDLESS_SWITCHING` | events come closer and closer |
| `NO_REST` | rest was asked for, and the switches never stop |

Not modelled: recovery time of thyristors, tail currents, voltage rise during switching, dead time as a property of a leg (a signal block can make one).

## 3. Converters (6.31)

`python -m qe_circuit converter` lists them; `converter KIND` prints a subsystem that goes under `systems` of a model. They consist of ordinary parts and can be opened and changed.

| Kind | Signal inputs | Parameters |
| --- | --- | --- |
| `buck`, `boost`, `buck_boost` | `duty` 0 to 1 | `L`, `C`, `f`, `Ron`, `Vf` |
| `h_bridge` | `reference` -1 to 1 | `f`, `Ron` |
| `inverter_sine`, `inverter_space_vector` | `ref_a`, `ref_b`, `ref_c`, 1 is half the direct voltage | `f`, `Ron` |
| `diode_bridge`, `diode_bridge_three_phase` | none | `Ron`, `Vf` |
| `thyristor_bridge`, `thyristor_bridge_three_phase` | none | `f`, `angle` and `phase` in rad, `Ron`, `Vf` |

Each also exists `--averaged`. A leg then gives `v = d Vdc` and takes `d i`; a rectifier gives its mean voltage behind the resistance `2 w Ls / pi` (one phase) or `3 w Ls / pi` (three phases) that
the overlap of currents stands for. Averaged rectifiers take the peak voltage as a parameter (`Vpeak`, between two lines for three phases) and have no terminals to the mains.

Averages hold while the current flows all the time. When the mean current of a leg with a known coil is below half its ripple, the result carries the warning `AVERAGE_NOT_VALID`.

The carrier of `pwm` is a sawtooth, that of `pwm_three_phase` a triangle. Every edge is an event, so a duty is exact and does not depend on the step. Space-vector modulation is computed in its
centred form: the same common part is added to all three references so that the largest and the smallest are equally far from the limits. The reach is `2 / sqrt(3)`.
The phase of `firing_pulses` counts from the zero of the voltage a (one phase) or a to b (three phases).

## 4. Losses and temperature (6.32)

`study MODEL --study losses --window FROM TO [--cooling FILE --ambient T --sink R]`. The window should hold whole periods of a settled run; `NOT_SETTLED` warns when storage takes more than 2 %.

| Loss | From |
| --- | --- |
| conduction | `Vf |i| + Ron i^2`, integrated exactly for currents of straight pieces |
| leakage | `Goff v^2` while the part blocks; it does not change with temperature |
| switching | tables `[current, energy]` of the user at a `reference_voltage`, read at the current of each change and scaled in proportion to the blocked voltage |

There are no built-in energies. Where a switch changes without a table, its loss is missing and the result names the switch and the table (`NO_ENERGY_TABLE`). `[[0, 0]]` says that there is no such loss. Beyond the last row the last piece is continued, with a warning.
An ideal switch changes in no time, so its switching energy does not show in the waveforms. It is added to the loss and to the power of the source when the efficiency is computed.
The balance of the circuit itself, given = taken + stored + conduction, is a separate line, and what is left over is the error of the steps.

Heat flows through stages `[K/W, s]` from junction to case, then `to_sink`, then one common sink to the air. `T = Ta + Z P(T)`, with an on resistance that rises in a straight line (`resistance_rise` per
kelvin above 25 degrees Celsius), is a set of linear equations. It has a stable answer only while every root of `Z dP/dT` lies below 1 (they are real, because `Z` is symmetric; a loss that falls with temperature gives negative roots and is always stable); otherwise `THERMAL_RUNAWAY`. Without `--sink` the largest resistance that keeps every
limit is found. `peak_junction_c` repeats the course of power in the window for ever. The sink and coupling between chips have no time constant here.

The limit holds for the peak, not for the mean: `TOO_HOT`, `NO_HEATSINK` and the largest sink all look at `peak_junction_c`. Each stage `T + tau dT/dt = R P` is solved exactly over every step, so the
peak does not depend on the steps or on the length of the window. The highest temperature is searched for inside the steps too: a piece of a step is given up only when its curvature
proves that nothing higher lies in it. A switching energy `E` is released in no time and lifts a stage by `R E / tau` at once. That is too much for a stage faster than the
real edge; give such a stage the time 0, then it follows the conduction at once and the edges count with their mean. The balance is judged by the power that moves between the parts, so it also holds for a
circuit without a source, which has no efficiency.

## 5. Shafts and machines (6.33)

A shaft is a node of kind `rotational`: speed in rad/s takes the place of voltage and torque that of current. An inertia is a capacitor, friction a conductance, a gearbox a transformer, an elastic
shaft a coil. A torque counts as positive when it flows from the shaft into the part. Readings carry the units of the shaft: `v` and the terminals rad/s, `i` N*m, `power` W; without
a choice of readings a shaft is named `w(...)`.

| Part | Equations |
| --- | --- |
| `dc_machine`, `dc_machine_wound` | `v = R i + L di/dt + k w`, torque `k i`; with a field winding `k = M if` |
| `induction_machine` | five states in two axes that stand still; amplitudes kept, so torque `3/2 p (Lsa isb - Lsb isa)` |
| `pm_machine` | d and q axis of the magnets, `Ld` and `Lq` may differ |
| `fan_load`, `load_torque`, `friction`, `gearbox`, `elastic_shaft`, `inertia` | loads and transmission |

Left out: saturation, iron and friction losses inside the machine, harmonics of the field, skin effect in the rotor, damper windings, a neutral wire.

## 6. What was checked

| Question | Compared with | Result |
| --- | --- | --- |
| loop through both sides | the same loop as pure signal blocks and as an exact formula | tests in `test_circuit_mixed.py` |
| step converters | volt-seconds and charge over one period | mean voltage within 0.2 %, source current within 0.4 % |
| discontinuous current | formula of the balance of charge | within 0.3 % of the duty ratio |
| inverters | modulation times half the direct voltage over the impedance | fundamental within 1 % switched, 0.1 % averaged |
| rectifiers, overlap | mean voltage of the ideal bridge | within 0.15 %, with overlap 0.2 % |
| induction machine, run-up | another integrator (SciPy) on other states (flux linkages) | 0.06 rad/s of 157 at a tolerance of 1e-6, shrinking with it |
| the same machine, settled | equivalent circuit | speed within 0.04 % |
| losses, junctions, sink | sums done by hand | 1e-6 |

Private checks (pass or fail only): `mohan-7-1`, `mohan-7-3`, `krause-3-7`.
