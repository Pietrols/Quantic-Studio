# Reading a step response

For Peter. WP-6.08: run the servo loop, look at it, and trust the numbers.

## 1. What the loop should do

The servo of the example is a system of second order:

```
J s^2 + (B + K Kh) s + K

natural frequency  wn   = sqrt(K / J)                      = 3.354 rad/s
damping            zeta = (B + K Kh) / (2 sqrt(K J))       = 0.3634
overshoot          exp(-pi zeta / sqrt(1 - zeta^2))        = 29.4 %
peak time          pi / (wn sqrt(1 - zeta^2))              = 1.005 s
```

Always make this estimate **before** you run. A picture that looks smooth proves nothing. A picture that agrees with three numbers from paper does.

## 2. Try it

1. Circuits, From file, `examples/circuit/servo-position-loop.json`, then F10.
2. Read the overshoot of `position`: 30.3 %. The formula says 29.4 %. Which one is wrong?

Neither. The run ends at 4 s, and there the angle is still 0.9926 and not 1. Overshoot is measured from the end value, so a wrong end makes a wrong overshoot:

```
(1.2934 - 0.9926) / 0.9926 = 30.3 %
(1.2934 - 1     ) / 1      = 29.3 %, and with the top between two rows 29.4 %
```

Enter `1` under **Goes to**, or run for 8 s. The lesson holds for every measurement: **know what your reading divides by.**

## 3. Why the picture must not give the numbers

A long run has a million rows, the screen has 1000 columns. The picture shows the least and greatest value of each column. That is right for the eye. But the time of such a value is known only to one column, and zooming would change every reading. So numbers are always calculated from the rows, by the service.

## 4. Mean and effective value

The solver takes small steps where much happens. A plain average over rows would count the busy part many times. The right way weighs each piece with its length in time:

```
mean      = sum of (a + b)/2 * dt, divided by the time
effective = sqrt( sum of (a^2 + a b + b^2)/3 * dt / time )
```

The second formula is the integral of a straight line squared. It is exact, not an approximation, as long as the signal is straight between two rows.

## 5. One change at a time

Set `Kh` to 0.05, run again, and put the first run beside it. The table below says what differs: one line, `parameter Kh`. If it ever shows three lines, you do not know which one caused the change.

## Question

`speed` shows "no step" instead of an overshoot. Why is that better than a number?

Answer: speed starts at 0 and ends at 0. The step is nearly nothing, so the overshoot would be 33 000 %. Correctly calculated, and meaningless.
