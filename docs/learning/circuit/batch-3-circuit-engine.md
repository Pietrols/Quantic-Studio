# How a computer solves a circuit

For Peter. Batch 3 of Phase 6: WP-6.22, 6.23, 6.24, 6.27 and 6.28. Run the examples with `uv run python -m qe_circuit study FILE`.

## 1. One equation per node (6.22)

You know the method from class: choose ground, write for each node "the currents that leave add up to zero", solve. The computer does the same, with one trick.
A resistor adds four numbers to a table:

```
        a      b
a    [ +g    -g ]        g = 1/R between nodes a and b
b    [ -g    +g ]
```

Every part puts its share into the same table, and nobody has to find loops. A voltage source has no `i = f(v)`. So its current becomes one more unknown, and its
row says `va - vb = E`. That is **modified nodal analysis**.

*Try it by hand:* 12 V, 1 kohm, 3 kohm in series. Write the 3 by 3 table for two nodes and one current, solve it, then run it.

## 2. When a circuit has no answer (6.22)

Two capacitors in series: which voltage has the node between them at rest? Any. Two batteries of 1 V and 2 V in parallel: which current? None fits. The matrix is singular in both cases,
but the reasons differ, and "singular matrix" helps nobody. The engine looks at the drawing first and names the node or the ring.

## 3. Curves instead of lines (6.24)

A diode follows `i = Is (e^(v/Vt) - 1)`. Newton's idea: replace the curve by its tangent, solve the straight circuit, move there, repeat. With a diode the tangent can point to 100 V, where the
exponential is larger than any number in the universe. So a junction voltage may only grow like a logarithm from turn to turn.

When it still fails: make the problem easy, then slowly make it the real one. Either every node gets a helping resistor to ground which then fades away, or all batteries grow
from 0 V.

**What the comparison with ngspice found.** At rest both programs agreed to five digits. At 10 MHz the transistor was off by 0.2 %. The reason: the charge stored in the base
is `TF If / qb`, and `qb`, which grows with strong current and with the collector voltage, was missing. No test at rest can see a mistake in a charge. Test a model where its parts matter.

## 4. Stepping through time (6.23)

A capacitor with a step h becomes a resistor and a current source: `i1 = (2C/h) v1 - (2C/h) v0 - i0`. That is the trapezoidal rule. Every step is therefore a circuit at rest again.

**Ringing.** Let the current of a coil rise evenly and then stop. Its voltage must jump from 1 V to 0. The rule says `v1 = 2 L (i1 - i0)/h - v0`. With equal currents this is `v1 = -v0`, then `+v0`,
for ever. The circuit does not swing, the formula does. The cure is to forget the past at a corner and start anew. The test `test_the_trapezoidal_rule_rings_and_what_cures_it` shows both.

## 5. Small signals and noise (6.22, 6.28)

At rest, replace each curve by its slope. A transistor becomes `gm = Ic / Vt`. Then a sine is one complex equation per frequency.

A resistor at room temperature makes noise by itself: `4 k T R` volts squared per hertz. Filter it with a capacitor and add up all frequencies: R cancels and `k T / C` is left. A larger resistor is louder,
but it also filters more. The test checks this result to four digits.

*Try it:* `--study noise --range 10 1e6 --output c --source VIN` on the example. The largest share comes from the 600 ohm of the source, not from the transistor. What would you change first?

## 6. Real parts are not round numbers (6.28)

A divider of two 5 % resistors can be off by 5 % at worst, but about half of all circuits lie within 1.5 %. The worst case protects a human life, the random study tells the price of a product. Know which question you ask.

## 7. Other people's circuits (6.27)

SPICE netlists are the common language of circuit simulators. This reader takes a listed part of it. Its rule: never leave out a part silently, because then you simulate another circuit
and do not know it.

*Try it:* `examples/circuit/common-emitter.cir`. Compute by hand: base voltage `12 * 10/57`, emitter 0.65 V lower, `Ic = Ve / 1k`, gain `-Rc Ic / 26 mV`. Compare with `--study op` and `--study ac --range 10 1e8`.
Then remove CE and explain the new gain.

## Pseudocode of a run

```
z = point of rest
while t < end:
    end of step = the nearest of: wanted step, next corner of a source, end
    replace dQ/dt by the formula of the method
    repeat: tangent of every curve, solve, move        until nothing moves
    error from the third difference of Q;  too large: smaller step, again
    accept, record;  at a corner: record the values after the jump and start anew
```
