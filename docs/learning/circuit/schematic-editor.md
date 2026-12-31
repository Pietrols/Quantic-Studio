# Drawing a circuit, and checking it before it costs money

For Peter. WP-6.25. Example: `examples/circuit_amplifier/`, one transistor that amplifies about 200 times.

## 1. A net is a list, not a line

What matters electrically is only **which terminals are joined**:

```
out: R4 n, Q1 c
```

Where the wire runs is for your eyes. So the program stores the list and draws the wires itself. Move a resistor and nothing can come loose, because nothing hangs on the picture.

Two labels with the same name are therefore the same net, even at opposite ends of the sheet. This is how large drawings stay readable: `supply` and `gnd` as labels, wires only where they explain something.

## 2. Calculate the stage on paper

Divider 47k and 10k at 12 V, 1k at the emitter, 4k7 at the collector, current gain 200:

```
V_base    = 12 * 10 / 57                = 2.11 V, a little less with the base current: 2.05 V
V_emitter = V_base - 0.66               = 1.39 V
I_c       = V_emitter / 1k              = 1.38 mA
V_out     = 12 - 4.7k * 1.38 mA         = 5.5 V      near the middle: room to swing both ways
g_m       = I_c / 25.9 mV               = 53 mS
gain      = g_m * 4.7k * 0.81           = 203        0.81 is what 600 ohm of the source leave
```

Press F10 and compare. `v(out)` swings 1 V up and down for 5 mV at the input: 200 times, upside down.

## 3. 4k7

On paper a decimal point gets lost in the third copy, and 4.7k becomes 47k. So the letter takes its place: `4k7` cannot lose its point. `0R1` is 0.1 ohm, `2u2` is 2.2 microfarad.

Take care with `M` and `m`: a thousand million times apart. In SPICE `M` means milli. Here it means mega, as on the part.

## 4. The rule check asks what you forgot

| It says | Usually it means |
| --- | --- |
| Terminal n is joined to nothing | you stopped one grid step before the wire |
| Both ends are on the same net | the part was dropped on a wire and is short-circuited |
| The circuit has no ground | voltages are differences: 0 V must be somewhere |
| These outputs drive the same net | in the real world one of them gets hot |

The simulation of a wrong circuit gives a correct answer to the wrong question. The rule check costs a second, a wrong board costs three weeks.

## 5. The list of parts is the first page of an offer

```
uv run qe circuit bill examples/circuit_amplifier
```

Quantity, names, value. Add a price column, and you know what a repair or a small series costs before you promise it.

## Question

You copy a block of five parts and paste it. The net `supply` of the copy is joined with the old one, but `n3` is not. Why?

Answer: `supply` is a name, and names are the same everywhere. `n3` is only a number the program gave, so the copy gets its own. If the copy should have a supply of its own, give that net another name.
