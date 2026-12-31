# From a drawn model to a controller

For Peter. Batch 2 of Phase 6: WP-6.14 and 6.16 to 6.20. Every section ends with something to try in the command window:
`uv run python -m qe_circuit script FILE.qm`.

## 1. Subsystems that sleep (6.14)

A subsystem with an **enable** line works only while the line is above zero, like a machine behind a contactor. The question that matters is what its
integrator does while it sleeps: keep its value, or start again. Both are right in different plants, so you choose it.

A **trigger** runs a subsystem once, at an edge. It has no time of its own, so an integrator `x' = u` has no meaning inside; a counter has.

**Windup:** a PI controller asks for 150 % from a valve that gives 100 %. The error stays, the integrator keeps growing, and later it must be paid back as
a long overshoot. Back-calculation feeds the part that did not fit back into the integrator: `I' = K e / Ti + (u_real - u_wanted) / Tt`.

## 2. Three views of one system (6.16)

```
transfer function   G(s) = (b1 s + b0) / (s^2 + a1 s + a0)       good for reading
zeros and poles     G(s) = k (s - z) / ((s - p1)(s - p2))        good for understanding
state space         x' = A x + B u,   y = C x + D u              good for computing
```

A **pole** is a way in which the system moves by itself: `exp(p t)`. Real part below zero means it dies out. The views are equal on paper only.
Multiplying out ten poles loses digits, and the roots of the product are then elsewhere. The programs therefore compute in state space
and measure what a conversion has lost.

For a computer that holds its output for T seconds, the exact sampled system comes from one matrix exponential:
`exp([A B; 0 0] T) = [Ad Bd; 0 1]`.

## 3. How far from swinging? (6.17)

Close a loop around G with a gain of 1. If somewhere `G(jw) = -1`, a wave comes back upside down with equal size, and the loop swings for ever. The
**margins** say how far away this is:

- gain margin: how much more gain until the size is 1 where the phase is -180 degrees,
- phase margin: how much more delay in degrees until the phase is -180 where the size is 1.

**The trap:** a process that is unstable by itself needs enough gain. Its gain margin can be a number below 1, "you may lower the gain down to
this". A single number then reads as safe when it is not. `margin` lists all crossings, and always says whether the closed loop is stable.

*Try it:* `g = tf(10, [1 3 2 0]); margin(g)`. By hand: the phase is -180 where `w^2 = 2`, and the size there is `10 / (3 w^2) = 10/6`.

**What the review found.** `sqrt(2) e^(-sT) / (s + 1)` with `T = 3 pi / 4` is exactly -1 at `w = 1`: the size is `sqrt(2)/sqrt(2)` and the phase `-45 - 135` degrees. This loop swings for ever, and the
program called it stable. It counted the turns of the curve around -1 and rounded the number. But a curve that runs through a point does not turn around it, so there is nothing to round. Now the program
first looks for the pole itself, and says `at the limit of stability, not stable`. A limit is never a yes.

## 4. A straight line at a point (6.18)

A pendulum obeys `J a'' = T - m g l sin(a)`. Near an angle a0 a small movement sees only the slope: `sin(a) -> cos(a0) (a - a0)`. The computer
does the same for any drawing: it rests the model at a moment, moves every state and the input by a little, and reads the change. That gives A, B, C and D.

What has no slope at that point, such as a relay or a sampled block, is refused by name. A switch or limiter keeps its present position, and the result says so.

## 5. Choosing the controller (6.19)

| Method | Needs | Gives |
| --- | --- | --- |
| Ziegler-Nichols | one step response, or the gain where the loop swings | a fast, nervous start |
| lambda, SIMC, AMIGO | gain, time constant, dead time | calm loops |
| lead, lag | margin wanted | more phase at the crossover, or more gain at low frequency |
| pole placement | the model | poles where you want them |
| LQR | a price for error and for effort | the cheapest feedback, `K = R^-1 B' S` |
| observer, Kalman | the model, noise | the states you cannot measure |

The proof that LQR is the cheapest is a test here: every small change of K costs more.

*Try it:* `g = delayed(tf(2, [10 1]), 2); pidtune(g, 'simc'); pidtune(g, 'zn')`. Compare the two gains, then say which one you would put on a flotation cell level loop, and why.

## 6. A language that cannot hurt you (6.20)

The language reads a text into a tree and walks the tree. It never gives text to Python. Everything that can grow has a limit: steps, seconds, elements,
text, depth of calls.

**The hole I found while testing:** `s = [s s]` in a loop doubles a text. Sixty turns make more letters than any computer holds, and
the test machine ran out of memory in a second. Matrices had a limit, texts did not. Rule to keep: list everything that can grow, then bound each one.

*Try it:* `examples/circuit/motor-loop-tuning.qm`. It takes the drawn servo, cuts the loop open, and gives it a faster crossover with 60 degrees of margin.
The overshoot comes out near 10 %. Then find the design that keeps it below 5 %.

## Pseudocode of the linearisation

```
rest the model at the time; keep every mode as it is
f0, y0 = slopes and output there
for each state i:   move x[i] by a little to both sides; column i of A and C = change / movement
move the input:     B and D the same way
```
