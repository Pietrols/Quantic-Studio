# Meaning of a signal model, version 1.0

What a result means, independent of the code. Engine: `qe_circuit/engine.py`. Contract: `docs/contracts/simulation-v1.md`.

## 1. Signals and wires

A **line** carries a value one way, from one output to any number of inputs. A **node** joins terminals: they share a quantity
(voltage, speed) and what flows into the node adds up to zero. The two never mix; a sensor or a controlled source is the only bridge.

## 2. Time

| Kind of block | Computed |
| --- | --- |
| continuous | at every instant that the solver asks for |
| sampled | at `offset + k * period`; the output is held in between |

`k` counts from 0 on the time axis of the model. A run that starts later takes the same samples as one that started earlier.

Period and offset are exact fractions. `1/10` and `3/10` therefore meet at every third sample for ever, which binary numbers would not
guarantee.

A run is at least 1e-30 s long (`RUN_TOO_SHORT`). A run that cannot reach its end within the allowed steps is refused before it starts (`RUN_TOO_LONG`).

## 3. Trial and commit

A step is a proposal. It is computed from the last accepted state and becomes the new state only when its error estimate passes and
no event lies inside it. A rejected step changes no stored value, takes no sample and writes no row.

## 4. Order at one instant

1. **Before:** all signals as the step left them. This row is recorded.
2. **Sample:** the blocks that are due compute their outputs from the signals of this instant.
3. **Settle:** every mode and reset that does not agree with the signals changes, all of them together, and the signals are computed
   again. This repeats until nothing changes, at most 100 times.
4. **After:** when any signal differs from point 1, a second row with the same time is recorded.
5. **Store:** the due blocks store their new state, all from the signals of point 4.

Point 5 is why two delays that read each other do not depend on their order. Another product may use another rule; two results can then
agree at the end and still differ in between.

## 5. Events

A block with modes (relay, switch, comparison, limit, friction, reset) names values whose change of sign matters. The engine compares
the signs at both ends and in the middle of each step, and shortens the step until it ends just behind the first change, within
1e-13 of the run or 8 rounding units of the time.

**Limit of the method:** two changes between the start and the middle, or between the middle and the end, leave no trace. A smaller
`max_step_s` finds them. After an event the next step starts at a tenth of the time since the event before it, so events that come closer
together are followed. Thirty events within 1e-9 of the run stop it with `ENDLESS_SWITCHING`: a bouncing ball without a rest state is
the usual example. A ball that loses nearly all its speed at each bounce can still sink through the floor before that.

Source jumps are not searched for: a step, ramp or pulse tells the engine its next edge, and a step ends exactly there.

## 6. Algebraic loops

When blocks that pass their input on at once form a ring, their values are the solution of `g(z) - z = 0`. Newton iteration solves it.
Three failures are kept apart: no solution, infinitely many, and not solved. The first two are claimed only when the error does not change along a
free direction, near and far, because a flat slope alone proves nothing: `y = y - y^3` has exactly one solution. No delay is ever inserted, because it would change the model.

## 6a. Conditional subsystems and dead time (batch 2)

An `enable` port runs its subsystem while the line is above zero. At rest, outputs keep their last value; states are held, or start again
at the next enable when `states` is `reset`. A `trigger` port runs its subsystem once per edge, in point 2 of section 4, so it can hold only blocks
that compute at an instant or are sampled with the period `trigger`; a continuous state inside is refused. A condition inside a condition needs both.

A dead time keeps the accepted past of its input, with both values of a jump, and reads it by a cubic between two rows. Steps are never
longer than the dead time, so the past is always known.

## 7. Methods

| Method | Order | Step | Use |
| --- | --- | --- | --- |
| `euler`, `heun`, `rk4` | 1, 2, 4 | fixed, cut at samples, source edges and events | comparison with a controller or by hand |
| `rk45` | 5 with an estimate of order 4 | adapts | the normal choice |
| `rosenbrock23` | 2 with an estimate of order 3 | adapts, damps fast parts | stiff models |

Defaults, all of them numerical settings and not engineering values: relative tolerance 1e-6, absolute tolerance 1e-9, longest step 1/50
of the run. The error of a step is the root mean square of the estimates, each divided by `absolute + relative * |state|`.

## 8. Units

A parameter with a unit holds its value in SI: 5 mH is 0.005. Block fields are in SI. When a field with a unit holds one bare name or a
value with a unit, the two must measure the same thing. **Not checked:** units inside a longer expression, and units of signals.

## Refusals and limits

Whatever is handed in, a study gives a result that meets its contract: status `failed` and a sentence for each fault, also when the document is no model at all.
A run is refused before its first step when its span divided by the longest allowed step, or by the shortest sample time, is more than `max_steps` (10 000 000 unless the model says
otherwise). A run that needs more steps than expected on its way ends as `partial` and says where it stopped.
