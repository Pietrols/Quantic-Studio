# Converters, heat and motors

For Peter. Batch 4 of Phase 6: WP-6.29 to 6.33. Two drawings to run and change:

```
uv run python -m qe_circuit run examples/circuit/regulated-buck-converter.json
uv run python -m qe_circuit run examples/circuit/dc-drive.json --step J.shaft=100
```

## 1. A controller and a circuit must look at the same instant (6.29)

A program could compute the circuit, hand the voltage to the controller, and use the answer in the next step. That is easy and wrong: the loop now holds a delay of one step that no real circuit has.
A delay turns phase, and phase makes loops swing. Make the step longer, and a stable loop may swing on the screen only.

Here the duty, the error and the voltage are unknowns of one set of equations. *Try it:* in `test_circuit_mixed.py` one loop is written three times: as a circuit with sensor and source, as pure signal blocks, and as
a formula. All three agree.

## 2. A switch is two circuits (6.30)

With the switch closed you have one linear circuit, with the switch open another. Both are easy. All the difficulty lies in the moment between them:

```
1. When?     Step with fixed modes. A diode current went from +2 A to -1 A? Then it passed 0 inside. Go back to that instant.
2. What stays?   The charge of every capacitor and the flux of every coil. Everything else may jump.
3. What next?    Try modes until each fits: a closed diode needs i > 0, an open one v < Vf.
```

**A lesson from the first run.** The step-down converter stopped with `INTERRUPTED_CURRENT`. I suspected the solver. But at the start the output swings above the input, so the coil current turns round, and a switch without a diode
has no way back for it. A real transistor has one inside. The model was wrong and the message was right.

*Think:* why does the program refuse to open a coil instead of showing a very large voltage? Because the number would be `i / Goff`, a product of a setting I chose.

## 3. Balance of volt-seconds (6.31)

In a steady state the coil current is the same after each period, so the mean voltage of a coil is 0. That one sentence gives you every ratio:

```
buck         (Vin - Vo) D = Vo (1 - D)              Vo = D Vin
boost        Vin D = (Vo - Vin) (1 - D)             Vo = Vin / (1 - D)
buck-boost   Vin D = Vo (1 - D)                     Vo = Vin D / (1 - D), upside down
```

It assumes that the current never stops. At light load it does: `Vo / Vin = D^2 / (D^2 + 2 L f I / Vin)`, and the voltage climbs. The **averaged** model knows only means. It is
twenty to fifty times cheaper and right for designing a controller, but it cannot see the current stop, so it compares the mean with half the ripple and warns you.

**Why the hottest moment counts.** A switch that burns 43 W for 30 percent of the time burns 13 W on average. The chip is small and heats within microseconds, so during each pulse it runs ahead of the
mean: with a fast stage of 1 K/W by up to `1 * (43 - 13) = 30` K. A heat sink chosen from the mean alone would let the chip pass its limit in every pulse, while the report says it is safe. So the program
follows each stage, `T + tau dT/dt = R P`, and sizes the sink for the peak.

**Three phases.** With sines the largest phase voltage is half the direct voltage. Only the voltages between phases matter to a motor. So shift all three by the same amount, away from the limit:
15 % more voltage for nothing. That is all that space vectors do.

## 4. Heat has its own Ohm's law (6.32)

Power is the current, temperature the voltage, K/W the ohms. Add up from the air to the junction.

The trap: a hot MOSFET has more resistance, so it gets hotter. Each round adds a share `Z dP/dT`. Below 1 the sum ends, `1 + 1/2 + 1/4 ... = 2`; at 1 or above it never does. The program computes that share and refuses to give a
temperature that the part would never settle at.

*Try it by hand:* 10 A through 50 milliohm for 30 % of the time, 1 mJ to switch on and 1 mJ off at 20 kHz. Which part of the loss is larger? What helps more, a better transistor or half the frequency?

**Honest gap:** energies come from data sheets, and none are built in. If you give no table, the result says that this part of the loss is missing.

## 5. A motor is a circuit with a shaft (6.33)

Put speed for voltage and torque for current. Then `J dw/dt = T` is a capacitor, and a motor is a part with two electrical terminals and one mechanical one. No new solver is needed.

`v = R i + k w` and `T = k i` with the **same** k: `k w i` leaves the electrical side and arrives as `T w`. The test adds up power on both sides at random values to be sure that nothing is lost.

An induction motor is a transformer whose secondary turns. In two axes instead of three phases it has four currents. At the start 50 Hz passes the rotor and its reactance is large: much current, little torque.
Near synchronous speed it is a straight line: more load, a little less speed.

*Try it:* in `dc-drive.json` take away the fan. Then double the inertia. Predict the overshoot first. Look at `controller.out`: while it stands at 1 the bridge has nothing left to give.

## Pseudocode of a run with switches

```
while t < end:
    step to the nearest of: wanted step, corner of a source or carrier, sample, end
    solve circuit and signals together with all modes fixed
    did a mode end inside?   narrow the bracket with straight lines until the instant is known, end the step there
    at a corner, sample or event:
        repeat: samples, signal modes, gates, switch modes      until nothing changes      (charges and fluxes held)
        no agreement, a shorted source or a cut-off coil: stop and name the parts
        record both values and start anew
```
