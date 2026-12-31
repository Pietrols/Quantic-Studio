# Instruments change what they measure

For Peter. WP-6.26. Example: `examples/circuit_filter/`.

## 1. The meter that lies honestly

Two resistors of 10 megohm at 12 V. The middle has 6 V. Now hold a multimeter to it, 10 megohm inside:

```
R2 beside the meter = 10M || 10M = 5M
V                   = 12 * 5 / (10 + 5) = 4 V
```

The meter shows 4 V. It is not broken: 4 V **is** there, as long as the probe is there. This happens at pH electrodes, preamplifiers and long sensor cables: everywhere with little current.

Rule of thumb: the meter must have 100 times the resistance of the circuit, then the error is below 1 percent. The missing part is `R_circuit / (R_circuit + R_meter)`, with `R_circuit` seen from the probe: here 5M / 15M, a third.

Try it: draw the divider, press **Measure at rest**, open the voltmeter, set Loading to false, measure again. 4 V, then 6 V.

## 2. In series the same thing upside down

An ammeter is a small resistor with a voltmeter across it. On the 10 A range about 37 mV fall at 1 A. In a 230 V circuit nobody sees that. In a 3.3 V circuit with 5 A it is 6 percent of the supply, and the board resets when the meter is in.

## 3. Mean, effective, and what a cheap meter shows

```
mean       X  = 1/T integral x dt
effective  Xe = sqrt(1/T integral x^2 dt)      the direct voltage that heats a resistor equally
```

A square wave of 0 and 8 V, on for a quarter of the time: mean 2 V, effective 8 * sqrt(0.25) = 4 V. A cheap meter takes the mean of the rectified signal and multiplies it by 1.11, because that is right for a sine. Behind a frequency converter it is wrong. "True RMS" on the case means that the second formula is really calculated.

## 4. Power needs both at the same time

```
P  = 1/T integral v i dt        what the meter bills and the shaft gets
S  = Ve * Ie                    what heats cable and transformer
PF = P / S
```

For 10 ohm and 50 mH at 50 Hz: Z = 10 + j 15.7, |Z| = 18.6, PF = 10 / 18.6 = 0.54. Only half of the current that the cable carries does work. `cos(phi)` is the same number only for pure sines. With a rectifier behind it, PF is smaller although nothing is shifted.

## 5. Why the program waits for the end of the run

Switch a coil on at the wrong moment and the current first runs beside its final course. If that part went into the mean, the reading would depend on the moment of switching. So the program looks for periods that repeat, and reads only the last whole ones. Your multimeter does the same when the number jumps first and then stands still.

If it says "still changes", believe it and run longer.

## 6. The corner frequency

```
f_c = 1 / (2 pi R C) = 1 / (2 pi * 10k * 10n) = 1592 Hz
```

There the capacitor has as many ohms as the resistor. The voltage is 1/sqrt(2) of the full one (-3 dB), the phase is -45 degrees, and a resistor behind it gets half the power.

The example shows **1604 Hz**. The instruments are at work: scope, plotter and voltmeter together are 476 kilohm beside the output and 128 pF beside C1.

```
R = 10k || 476k = 9.79k      C = 10n + 0.128n = 10.128n      f_c = 1604 Hz
```

## 7. Where this earns money

A customer says: "The signal is too low, the sensor is broken." Before you order a sensor for 2000 dollars, write down the resistance of the source and of everything that hangs on it. A second display added in parallel is often the fault. That note, with a calculation, is a product.

## Question

You measure a corner frequency of 100 kHz with a probe of 1 megohm and 14 pF, behind 100 kilohm. What does the filter really do without the probe? Hint: calculate 1 / (2 pi * 100k * 14p) first.
