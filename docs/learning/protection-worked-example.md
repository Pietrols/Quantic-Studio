# A complete protection scheme, step by step

The plant: a 66 kV supply, two transformers T1 and T2 of 20 MVA, two 11 kV boards A and B with an open coupler, a mill board fed by the cables F1 (from A) and
F2 (from B), a pump board fed by F3 (from A) and F4 (from B), and T3 of 1.6 MVA down to 0.4 kV. The project is `examples/power_protected`.

Read this with the program open. Every number marked with * can be seen there, and a test checks it.

## Step 0: what has to be true

    1. every fault is cleared, by the devices next to it and nothing else
    2. if they fail, the next ones do it, 0.3 s later or more
    3. nothing trips for load, a motor start or switching on a transformer
    4. copper and windings survive
    5. all of that also holds with the weakest grid, and with T1 out of service

The 0.3 s: breaker 0.06 s, errors of the relays and current transformers, overshoot and some reserve.

## Step 1: collect the currents

| Current | Value | Why it is needed |
| --- | --- | --- |
| largest load of one cable, the other one out | F1 253 + 233 = 486 A* | a pickup must be above it |
| rated current of T1 | 20 MVA / (sqrt(3) x 11 kV) = 1050 A, at 66 kV 175 A | the same for the incomers |
| three-phase fault at the mill board | 13.5 kA*, 7.0 kA* of it through F1 | time grading |
| the same with the weakest grid | 11.6 kA* | does the relay still see it? |
| fault at the 11 kV side, seen at 66 kV | 1.28 kA* | setting of the instantaneous element |
| earth fault anywhere at 11 kV | 620 A* | limited by the 20 ohm resistors. No phase relay sees that |

Phase relays see thousands of ampere, earth faults give 620 A. So every place needs an earth element as well.

## Step 2: the idea that fails

The textbook answer for two parallel cables: time-graded relays at the near ends, quick directional relays at the far ends. Try it: take the differential zones of
the cables and boards out, and set the far relays to 0.05 s.

A fault in the middle of F1. F1 far trips in 0.05 s, correct. But F3 far trips as well*, in the healthy cable of the pumps.

Why? Follow the current: board B, cable F4, pump board, cable F3, board A, and into F1. F3 carries fault current in the same direction as it would for a fault
*in* F3. Direction alone cannot tell them apart. The two pairs of cables form a ring through both boards, and that is not the parallel
pair of the textbook.

The rule to remember: direction tells on which *side* the fault is, not how far away.

## Step 3: quick and exact, the differential zones

What distinguishes F1 from F3 is whether the current comes out again. So each cable, each board and each transformer gets its own zone with 0.03 s.

| Zone | Pickup | Slopes | Reason |
| --- | --- | --- | --- |
| cables F1 to F4 | 100 A | 30 %, 100 % above 1000 A | a fifth of the rated 500 A. The charging current is below 1 A |
| boards A and B | 200 A | 30 %, 100 % above 2600 A | 620 A of an earth fault must be seen |
| T1 and T2 | 40 A at 66 kV | 30 %, 100 % above 350 A | the tap changer alone gives up to 10 %. The corner is at twice the rated current |

An earth fault at 11 kV is small for the zone of T1: 620 A are 103 A at 66 kV, and the delta winding and the missing zero sequence make it
less. It still trips*, which is why the pickup is 40 A and not 100 A.

Why no distance relays? F1 is 0.8 km and has 0.10 ohm. 80 % of that is 0.08 ohm, and an arc alone can have more. Distance protection is for lines of
many kilometres.

## Step 4: backup at the near ends

A zone protects nothing outside. The mill board has no zone, and a zone can fail. So the near ends get overcurrent relays.

**Pickup** 600 A: above 486 A, and far below the fault.

**Time.** IEC standard inverse, multiplier 0.2. For 6959 A at the mill board:

    I / Is = 6959 / 600 = 11.6        t = 0.2 x 0.14 / (11.6^0.02 - 1) = 0.56 s*

That leaves the zones (0.03 + 0.06 s) and the fuse of T3 (0.2 s) enough time before it.

**Earth** 30 A with the same multiplier. 620 A share themselves over both cables, 318 A* in F1:

    t = 0.2 x 0.14 / (10.6^0.02 - 1) = 0.58 s*

## Step 5: backup at the far ends

For a fault in F1 with its zone dead, the mill end has to open as well. Directional, looking into the cable, 600 A, fixed time 0.35 s. That
is 0.32 s* after the zones. For the earth element: 30 A, compared with the residual voltage at 0 degree, as the neutral has a resistor.

As in step 2 F3 far will go with it when a zone fails*. That is the price of a backup here: after one failure a healthy cable is lost, but the fault is cleared.

## Step 6: incomers and the high voltage side

Incomers at 11 kV: 1300 A, above 1050 A. The multiplier is a lesson.

| Multiplier | normal running, margin | T1 out, margin |
| --- | --- | --- |
| 0.25 | 0.40 s* | 0.20 s*, too short |
| 0.35 | 0.40 s* | 0.59 s* |

In normal running the incomers share the current and are slow. With T1 out everything flows through T2: its relay gets faster, while the cables share less
fault current and their relays get slower. Both move towards each other. **Grade for the day when something is out.**

In normal running the 0.40 s are not even the incomers. They are the far relays of step 5, which see the fault once the first of the two near ends has opened.

At 66 kV: 250 A with 0.35, and an instantaneous element at 2600 A. That one must be blind for faults at 11 kV (1.28 kA at most*) and must see faults at 66 kV
with the weakest grid (two phases, 4.5 kA*). 2600 A is twice the first and well below the second.

## Step 7: the small transformer

T3 has a fuse. Three conditions:

    inrush           12 x 84 A = 1008 A for 0.1 s. The fuse melts after 0.15 s*: it holds
    fault at 0.4 kV  1264 A* at 11 kV: melts after 0.08 s*, cleared after 0.20 s*
    heat             0.3 kA2 s* against 1.4^2 x 2 = 3.9 kA2 s: it survives

But an earth fault at its 11 kV terminals draws 620 A. The fuse needs 1.4 s for that, and the cable relays trip after 0.58 s: the whole pump board would be
dark*. So T3 also gets an earth relay, 20 A and 0.05 s, that opens its switch. It can be that quick because the delta winding of T3 lets no earth fault of
the 0.4 kV side through.

## Step 8: does everything survive?

| Element | Can take | Worst case* |
| --- | --- | --- |
| cables | 28 kA for 1 s, 784 kA2 s | 30 kA2 s for a fault at the mill board |
| T1, T2 | 10 x 175 A for 2 s, 6.1 kA2 s | 0.85 kA2 s for a fault at the mill board |
| T3 | 1.4 kA for 2 s, 3.9 kA2 s | 0.58 kA2 s for an earth fault at the LV board |

A transformer limits its own current to rated current / short-circuit voltage, and has to carry that for 2 s: Alstom guide, section 16.2.8.2. The 28 kA are an
assumption for this example; take yours from the cable data.

The slowest clearing decides, not the largest current: the worst cases are the boards without a zone of their own. Even so the cables use 4 % of what they can take
and the transformers about 15 %.

## Step 9: what the scheme still cannot do

Look at the output window after a run. It says*:

    Pump board earth: nothing clears the fault if F4 near fails

It is right. 620 A are below the pickup of every phase relay, and the earth current comes from the earthing transformers at the boards, not through T1. No
relay behind F4 sees it. A real plant has an earth relay in the neutral of each earthing transformer that trips the incomer of its board. The program cannot place that yet, so
the gap stays visible here instead of being hidden.

Also open: a fault at the pump board or the mill board takes 0.6 s, as they have no zone of their own. And with T1 out the coupler must be closed. With the
coupler open, board A would hang on the cables, and the far relays would trip wrongly for faults at the mill board*.

## What was checked

17 places with four fault types each, at the highest and lowest fault level: all 68 are cleared by the right devices with at least 0.3 s behind them.
With T1 out: all 60 that are left.

Source for the rules: Alstom Grid, *Network Protection and Automation Guide* (May 2011), sections 9.14.3 (directional relays at parallel feeders), 16.2.8.2 (faults through a
transformer) and 16.19.3.2 (slope and tap changer). The fuse, the inrush currents and the short-time current of the cables are assumptions of this example.

## Try it yourself

1. Delete the zone `F1 differential`, put a fault on F1 and run. Which relay opens that should not?
2. Set the incomers to 0.25 and run the study case `T1 maintenance`.
3. Give the fuse of T3 half of its currents. What does the cross in the time-current chart tell you?
