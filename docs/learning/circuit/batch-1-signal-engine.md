# How a block diagram becomes a simulation

For Peter. Batch 1 of Phase 6: WP-6.00 to 6.03, 6.05, 6.06 and 6.10 to 6.13. Every section ends with something to try.

## 1. Two kinds of connection (6.01)

A **signal line** is an instruction: "this number goes there". A **wire** is an agreement: everything joined shares one voltage, and the
currents add up to zero. In a signal diagram you can say what causes what. In a circuit you cannot: the source and the load decide
together. This is why the model keeps two lists, and why this batch solves only the first.

## 2. In which order are blocks computed? (6.02)

In `error -> gain -> motor -> error` everything seems to depend on everything. The way out: some blocks do not need their input to give
their output. An integrator outputs its **state**, which is known. So:

```
known states  -->  outputs of the blocks with states  -->  the rest, inputs first  -->  slopes of the states
```

A block that needs its input at once has **direct feedthrough**. The compiler follows only those links. A ring made only of them is an
**algebraic loop**.

## 3. Moving forward in time (6.05, 6.10)

All states together are a vector x with slopes `x' = f(t, x)`. Euler walks along the slope: `x1 = x0 + h f(t0, x0)`. The classic method
looks four times:

```
k1 = f(t, x)            k2 = f(t + h/2, x + h/2 k1)
k3 = f(t + h/2, x + h/2 k2)      k4 = f(t + h, x + h k3)
x1 = x0 + h (k1 + 2 k2 + 2 k3 + k4) / 6
```

**Order** says how fast the error falls: halve the step, and order 4 gives an error 16 times smaller. `rk45` computes two answers of
different order. Their difference estimates the error, and that sets the step:

`h_new = 0.9 h (1 / error)^(1/5)`, with error = 1 meaning "just good enough".

**Stiff** means that a very fast part, long finished, still forces tiny steps. `rosenbrock23` solves a small set of equations per step
and may then step over it. In the tests a filter with a time constant of 1 us costs `rk45` over 50 times more steps.

*Try it:* `python -m qe_circuit run examples/circuit/servo-position-loop.json --step position=1`. Work out the damping
`(B + K Kh) / (2 sqrt(K J))` first, then the overshoot `exp(-pi z / sqrt(1 - z^2))`, and compare. Then set `Kh` to 0.

## 4. A step is only a proposal

The solver may compute a step and throw it away. If a counter had already counted, the count would be wrong. So blocks here never store
anything: they receive a state and return a new one, and only the engine decides which one is kept. Simulators that add this rule late
have to rewrite every block.

## 5. Samples (6.11)

A digital controller reads, computes and holds. Two controllers with 10 ms and 30 ms meet at every third sample. Written as 0.01 and 0.03
in binary they would drift apart after a while; as the fractions 1/100 and 3/100 they never do. When several are due, all read first and
all store afterwards. Otherwise the drawing order would change the result.

*Try it:* `examples/circuit/sampled-speed-loop.json`, then a `sample_time` of 1/4 in both blocks. The loop starts to swing, because holding
a value for T seconds is on average a delay of T/2.

## 6. Loops without a state (6.12)

`y = 1 - 3 y` has the answer 0.25. Putting the last answer in again and again gives 1, -2, 7, -20. Newton uses the slope of the error and
lands at once. `y = y + 1` has no answer, `y = y` has too many, and the messages say which.

## 7. Events (6.13)

A relay switches at a moment, not at the end of a step. The engine watches a value that changes sign there, sees plus before and minus
after, and narrows the step down to the moment.

**The trap I fell into while building this:** a ball leaves the floor and comes back within one step. Below zero at both ends, so no change
of sign, and the ball falls through the floor. The engine now also looks at the middle of each step, and takes small steps after an event.
The limit that remains is written in the specification, section 5.

## 8. Names and units (6.06)

`{"name": "L", "value": 5, "unit": "mH"}` is 0.005 everywhere. Put L into a field for a capacitance and it is refused. The language has its
own reader; it never hands text to Python, so a model from a stranger cannot run a program.

## 9. The file with the curves (6.03)

A plot of 1000 points of a run with two million rows could miss a spike of one row. The reduced view keeps the least and the greatest
value of each group, so the spike stays visible.

## Pseudocode of a run

```
state = start; settle; record
while time < stop:
    end   = the nearest of: wanted step, next sample, next source edge, stop
    trial = method(state, end)
    if its error is too large: make end nearer and repeat
    if a watched value changes sign at the end or in the middle: narrow end down to the first change
    accept trial; record the values before
    take samples that are due; change modes until nothing changes; record the values after
    store the sampled states together
```
