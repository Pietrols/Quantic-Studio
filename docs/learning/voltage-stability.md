# Voltage stability

Built in `qe_power.native.stability`. Read `newton-raphson-load-flow.md` first.

## The question

How much more load can this network carry? Not until a cable is too hot, but until no voltage exists at which the power
can arrive at all. Beyond that point the voltage collapses.

## Why there is a largest load

Take a source of 1 pu, a reactance X and a load P with power factor 1. The load wants more power, so the current rises. The
current also lowers the voltage. First the current wins, later the falling voltage wins. In between lies the maximum:

    P max = V^2 / (2 X)        at a voltage of 1 / sqrt(2) = 0.707 pu

With X = 0.2 pu on 100 MVA that is 250 MW. The curve of voltage over load is called the nose curve. Every load below the
nose has two solutions: the upper one is normal operation.

## Why an ordinary load flow cannot find it

At the nose the Jacobian is singular, so Newton-Raphson fails near it. A failed load flow does not prove a collapse
either. The continuation method makes the load growth one more unknown and adds one more equation, the length of the step:

    F(x, growth) = 0
    (point - predicted) . tangent = 0

    predictor:  walk a step along the tangent
    corrector:  Newton back onto the curve
    nose:       the tangent has no growth in it any more

The larger system stays regular, so it walks around the nose.

## Reactive limits

A generator holds its voltage only until Qmax. After that the voltage falls faster, and the nose can come at that very
point. The study finds the exact load at which each machine reaches its limit, and says what ended the curve: the network, or
a limit.

## Reading the result

The voltage is a bad warning. With capacitors it can be 0.95 pu one step before the collapse. Look at the margin in
percent, and at the weakest terminal: that is where a capacitor or a new line helps most.

## What it does not do

It is a sequence of steady states. Motors that stall and tap changers that keep the load up can collapse earlier. Taps and
shunts stay where they are.

## Try it

    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/voltage-stability.json --out out

Take transformer T1 out with `--scenario T1-out` and compare the margin.
