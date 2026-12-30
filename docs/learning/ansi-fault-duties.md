# ANSI and IEEE fault duties

Built in `qe_power.native.ansi`. Read `three-phase-short-circuit.md` first. For equipment rated to IEC use
`iec-60909-native.md` instead: never check an IEC breaker with ANSI numbers, or the other way round.

## The idea

ANSI breaker standards ask one question for each moment, and give each moment its own network.

| Network | Time | Checks |
| --- | --- | --- |
| first cycle | about half a cycle | peak force on busbars, close and latch, low-voltage breakers |
| interrupting | contacts part after 1.5 to 4 cycles | the breaking duty above 1 kV |
| 30 cycles | half a second | relays with time delay |

The networks differ only in the machines. A motor feeds a fault from the energy in its rotor field, which fades in a few
cycles. ANSI imitates the fading by multiplying the motor reactance.

| Motor | First cycle | Interrupting |
| --- | --- | --- |
| above 1000 hp, or above 250 hp with two poles | 1.0 | 1.5 |
| 50 hp and above | 1.2 | 3.0 |
| below 50 hp | 1.67 | does not feed it |

The factors are those of IEEE C37.010, taken from Das (2021), Table 5.1.

## The steps

    1. multiply the machine impedances of the network
    2. E/Z from the complex network
    3. X/R from two separate networks, one with only R and one with only X
    4. multiply E/Z by a factor for the direct component

Why separate networks in step 3? The X/R of the complex network describes 50 Hz, not how the direct component decays when
several branches with different R/X feed the fault. Separate networks give a higher X/R, which is on the safe side.

    peak = sqrt(2) (1 + sin(phi) exp(-(phi + pi/2) R/X)) E/Z        phi = atan(X/R)
    MF   = sqrt(1 + 2 exp(-4 pi C / (X/R))) / S                     not below 1

C is the contact parting time in cycles. S is the direct component the breaker already proved in its test, so a breaker of 5
cycles (C = 3, S = 1.1) only needs a factor when X/R is high.

## By hand: a 5 cycle breaker

    X/R = 15:  sqrt(1 + 2 exp(-2.513)) / 1.1 = 0.98, so the factor is 1
    X/R = 25:  sqrt(1 + 2 exp(-1.508)) / 1.1 = 1.09
    peak at X/R = 15:  2.56 times E/Z

## What it does not do

- Close to generators the standard allows smaller factors, printed only as curves. We use the factor of remote sources, so the
  duty is on the safe side.
- Generators keep their subtransient reactance after 30 cycles, because the network has no transient reactance yet.

## Try it

    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/ansi-duty.json --out out

Then set `breaker_cycles` to 2. Why does the interrupting duty rise, although the fault is the same?
