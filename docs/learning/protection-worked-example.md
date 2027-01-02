# A complete protection scheme, step by step

The plant: a 66 kV supply, two transformers T1 and T2 of 20 MVA, two 11 kV boards A and B with an open coupler, a mill board fed by the cables F1 (from A) and
F2 (from B), a pump board fed by F3 (from A) and F4 (from B), and T3 of 1.6 MVA down to 0.4 kV. The project is `examples/power_protected`.

Read this with the program open. Every number marked with * can be seen there, and a test checks it.

## Step 0: what has to be true

    1. every fault is cleared, by the devices next to it and nothing else
    2. if one of them fails, the next ones do it, 0.3 s later or more
    3. nothing trips for load, a motor start or switching on a transformer
    4. copper and windings survive, also when one device fails
    5. all of that also holds with the weakest grid, and with T1 out of service

The 0.3 s: breaker 0.06 s, errors of the relays and current transformers, overshoot and some reserve.

Point 2 does not hold everywhere in this scheme. Step 9 says where.

## Step 1: collect the currents

**Faults**

| Current | Value | Why it is needed |
| --- | --- | --- |
| three-phase fault at the mill board | 13.5 kA*, 7.0 kA* of it through F1 | time grading |
| the same with the weakest grid | 11.6 kA* | does the relay still see it? |
| fault at the 11 kV side, seen at 66 kV | 1.28 kA* | setting of the instantaneous element |
| earth fault anywhere at 11 kV | 620 A* | limited by the 20 ohm resistors. No phase relay sees that |

Phase relays see thousands of ampere, earth faults give 620 A. So every place needs an earth element as well.

**Healthy currents.** Load is the easy part: F1 carries 497 A* when F2 is out. The start of the pumps is the hard part. They are 5 MVA, switched directly on line, and draw 5.5 times their
rated 262 A: 1443 A at full voltage. Run the study "Motor starting" with one cable out, then with one transformer out, and a load flow with that current:

| What is out | Where | Current while starting | For |
| --- | --- | --- | --- |
| F4 | F3 | 1323 A* | 12.5 s* |
| F4 | F2, over the mill board and back through F1 | 744 A*, 490 A* | 12.5 s* |
| F3 | F4 | 1327 A* | 12.4 s* |
| F3 | F1, over the mill board and back through F2 | 750 A*, 495 A* | 12.4 s* |
| T1 and F1 | T2 at 11 kV, at 66 kV | 1608 A*, 268 A* | 14.6 s*, 15.3 s* with F4 out as well |

The largest current is taken for the whole run-up. It falls only near full speed, so this is close and on the safe side.

Two surprises. The start does not last a second or two but twelve and more, so time grading cannot help: **the pickup itself has to be above it**. And the cables of the *mill*
carry the start of the *pumps*, because the two pairs of cables form a ring through both boards. Nobody finds that without a load flow.

## Step 2: the idea that fails

The textbook answer for two parallel cables: time-graded relays at the near ends, quick directional relays at the far ends. Try it: take the differential zones of
the cables and boards out, and set the far relays to 0.05 s.

A fault in the middle of F1. F1 far trips in 0.05 s, correct. But F3 far trips as well*, in the healthy cable of the pumps.

Why? Follow the current: board B, cable F4, pump board, cable F3, board A, and into F1. F3 carries fault current in the same direction as it would for a fault
*in* F3. Direction alone cannot tell them apart. It is the ring of step 1 again, and that is not the parallel pair of the textbook.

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

**Switching on a transformer is the enemy of its zone.** The inrush of T1, assumed here as 8 x 175 = 1400 A for 0.1 s, flows in at 66 kV and nowhere out:

    difference = 1400 A        bias = 1400 / 2 = 700 A
    needed     = 0.3 x 350 + 1.0 x (700 - 350) = 455 A        1400 > 455: it trips*

No setting can avoid that, because an inrush looks like a fault inside. A real relay looks at the shape of the current: an inrush is full of second harmonic, a fault is not.
So the relays of T1 and T2 **must** have a harmonic restraint or blocking. The project says that they have (`inrush_restraint`), and the program then writes
"yes, by its restraint". That is a statement about the relay you buy, not a calculation. The program does not check it, and you have to, in the manual and at commissioning.

Why no distance relays? F1 is 0.8 km and has 0.10 ohm. 80 % of that is 0.08 ohm, and an arc alone can have more. Distance protection is for lines of
many kilometres.

## Step 4: backup at the near ends

A zone protects nothing outside. The mill board has no zone, and a zone can fail. So the near ends get overcurrent relays.

**Pickup.** 1000 A for F1 and F2, a third above 750 A. 1600 A for F3 and F4, a fifth above 1327 A, and still above 1443 A at full voltage plus 60 A for T3.
A first version of this example had 600 A everywhere, from load alone. It would have switched the pumps off at every start with one cable out.

**Time.** IEC standard inverse, multiplier 0.15 for F1 and F2, 0.12 for F3 and F4:

    F1, 6959 A for a fault at the mill board     I / Is = 6.96     t = 0.15 x 0.14 / (6.96^0.02 - 1) = 0.53 s*
    F3, 6367 A* for a fault at the pump board    I / Is = 3.98     t = 0.12 x 0.14 / (3.98^0.02 - 1) = 0.60 s*

That leaves the zones (0.03 + 0.06 s) enough time before them.

**Earth** 30 A with multiplier 0.2. Load and motor starts have no residual current, so this setting stays low. 620 A share themselves over both cables, 318 A* in F1:

    t = 0.2 x 0.14 / (10.6^0.02 - 1) = 0.58 s*

**What these relays are not:** overload protection. At 1600 A a cable for 500 A burns slowly and no relay here says a word. That is the job of a thermal element, which follows the
heat over minutes, and of the motor protection. The program does not model them yet.

## Step 5: backup at the far ends

For a fault in F1 with its zone dead, the mill end has to open as well. Directional, looking into the cable, 750 A, fixed time 0.35 s. That
is 0.32 s* after the zones. The pickup is half above the 495 A that flow *into* the cable there when the pumps start with F3 out. For the earth element: 30 A, compared with
the residual voltage at 0 degree, as the neutral has a resistor.

As in step 2 F3 far will go with it when a zone fails*. That is the price of a backup here: after one failure a healthy cable is lost, but the fault is cleared.

**A second earth element** at each far end, without direction, 30 A and 1.1 s. It is for an earth fault at the mill or pump board when a near relay fails. 620 A are below every
phase pickup, and the earth current comes from the earthing transformers at the boards, not through T1. Nothing behind the near relay would see it. The far breaker does.

## Step 6: incomers and the high voltage side

Incomers at 11 kV: 2000 A, a quarter above the 1608 A of a start with the other transformer out. At 66 kV 350 A, a third above 268 A. The multiplier is a lesson.
Margins for a fault at the pump board:

| Multiplier, both sides | Fault | normal running | T1 out |
| --- | --- | --- | --- |
| 0.25 | three phases | 0.39 s* | 0.32 s* |
| 0.25 | two phases | 0.38 s* | 0.19 s*, too short |
| 0.30 | three phases | 0.39 s* | 0.59 s* |
| 0.30 | two phases | 0.38 s* | 0.47 s* |

Two lessons in one table:

- In normal running the incomers share the current and are slow. With T1 out everything flows through T2: its relay gets faster, while the cables share less
  fault current and their relays get slower. Both move towards each other. **Grade for the day when something is out.**
- A fault between two phases is the harder one. The cables see 87 % of the three-phase current and get slower. Behind a delta-star transformer one phase of the 66 kV side
  still carries the full value: 2 / sqrt(3) = 1.15 times* what the 11 kV side suggests. **Grade across a transformer with two-phase faults.**

In normal running the 0.38 s are not even the incomers. They are the far relays of step 5, which see the fault once the first of the two near ends has opened.

At 66 kV there is also an instantaneous element at 2600 A. That one must be blind for faults at 11 kV (1.28 kA at most*) and must see faults at 66 kV
with the weakest grid (two phases, 4.5 kA*). 2600 A is twice the first and well below the second.

## Step 7: the small transformer

T3 has a fuse. Three conditions:

    inrush           12 x 84 A = 1008 A for 0.1 s. The fuse melts after 0.15 s*: it holds
    fault at 0.4 kV  1264 A* at 11 kV: melts after 0.08 s*, cleared after 0.20 s*
    heat             0.3 kA2 s* against 1.4^2 x 2 = 3.9 kA2 s: it survives

**And if the fuse fails?** For the cables 1264 A is nothing special, it is less than the start of the pumps. No cable relay will ever act*. T3 would burn. So it gets a relay of its own
that opens its breaker: 200 A, fixed time 1.6 s.

    above            84 A rated current, and 0.1 s of inrush are over long before
    after the fuse   it needs up to 1.23 s* for an earth fault at 0.4 kV with T1 out. 1.6 - 1.23 = 0.37 s
    heat             1.264^2 x (1.6 + 0.06) = 2.65 kA2 s*, below 3.9

Three limits leave a window between 1.53 s and 2.39 s, and the setting sits at its near end. This is how most settings are found: not one right value, but a window.

**Earth fault at its 11 kV terminals**: 620 A. The fuse needs 1.4 s for that*, and the cable relays trip after 0.58 s: the whole pump board would be
dark*. So the relay of T3 also has an earth element, 20 A and 0.05 s. It can be that quick because the delta winding of T3 lets no earth fault of
the 0.4 kV side through.

That breaker has to break what the fuse would have: up to 13 kA for a fault at its terminals. A load-break switch cannot do that.

## Step 8: does everything survive?

The worst of all faults, both fault levels, with and without T1:

| Element | Can take | All devices work* | One device fails* |
| --- | --- | --- | --- |
| cables | 28 kA for 1 s, 784 kA2 s | 29 kA2 s | 122 kA2 s |
| T1, T2 | 10 x 175 A for 2 s, 6.1 kA2 s | 2.1 kA2 s | 3.2 kA2 s |
| T3 | 1.4 kA for 2 s, 3.9 kA2 s | 0.67 kA2 s | 2.65 kA2 s |

A transformer limits its own current to rated current / short-circuit voltage, and has to carry that for 2 s: Alstom guide, section 16.2.8.2. The 28 kA are an
assumption for this example; take yours from the cable data.

The slowest clearing decides, not the largest current. That is why the last column matters: a failed device costs time, and time is heat. The faults of step 9 are left out of the last
column. They have no end.

## Step 9: what the scheme still cannot do

Look at the output window after a run. It says*:

    Board A earth: nothing clears the fault if Busbar A fails

It is right, and the limits are reported as exceeded for that reason. It holds for an earth fault at board A, at board B and at the 11 kV terminals of T1 and T2. 620 A are below
every phase pickup, and an incomer sees no residual current at all: behind it is a delta winding, and the earth current comes from the earthing transformers at the
boards. A real plant has an earth relay in the neutral of each earthing transformer that trips the incomer of its board. The program cannot place that yet, so
the gap stays visible here instead of being hidden.

Also open:

- One failure at a time was judged. Two at once were not.
- A fault at the pump board or the mill board takes 0.6 s, with T1 out up to 1.3 s, as they have no zone of their own.
- With T1 out the coupler must be closed. With the coupler open, board A would hang on the cables, and the far relays would trip wrongly for faults at the mill board*.
- Overload, and the harmonic restraint of step 3.

## What was checked

17 places with four fault types each, at the highest and lowest fault level, and the 60 that are left with T1 out. The test holds a table, written by hand from the drawing, of the devices that
should open first. In all four states the program opens exactly those.

- **Margin:** at least 0.3 s wherever a device stands behind that would switch off more than needed. For some faults there is none, such as a fault in F1 close to the mill board, where the next
  devices are the two ends of F1 itself.
- **One failure:** something else clears the fault, except for the earth faults of step 9.
- **Healthy currents:** no phase relay picks up in 15 switching states, running and starting. Faults with T2 out were not run; the plant is nearly symmetrical.

Source for the rules: Alstom Grid, *Network Protection and Automation Guide* (May 2011), sections 9.14.3 (directional relays at parallel feeders), 16.2.8.2 (faults through a
transformer) and 16.19.3.2 (slope and tap changer). The fuse, the inrush currents and the short-time current of the cables are assumptions of this example.

## Try it yourself

1. Delete the zone `F1 differential`, put a fault on F1 and run. Which relay opens that should not?
2. Set the incomers and the 66 kV relays to 0.25, put a phase to phase fault on the pump board and run the study case `T1 maintenance`.
3. Give the fuse of T3 half of its currents. What does the cross in the time-current chart tell you?
4. Set F3 near back to 600 A. Which row of "Currents that must pass" says no, and after how many seconds would the pumps be dark?
