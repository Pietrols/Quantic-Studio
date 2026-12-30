# Harmonic analysis

Built in `qe_power.native.harmonic`.

## The question

Rectifiers and drives draw a current that is not a sine wave. Taken apart, it is a 50 Hz current plus smaller ones at 250,
350, 550 Hz and so on. Each one flows through the network impedance and makes a voltage at its own frequency. The sum
distorts the voltage of everybody. Capacitors can make it far worse.

## One network per order

    Zline(h) = R + j h X       Bcable(h) = h B       capacitor: j h B       reactor: 1 / (j h X)

The grid and machines are short circuits behind their impedance, because they make no harmonics. For each order h

    Y(h) V(h) = -I(h)

    THD = sqrt(V5^2 + V7^2 + V11^2 + ...) / V1

## Resonance

The grid reactance grows with h, a capacitor's falls. Where they are equal the parallel impedance is limited only by
resistance:

    h X = Xc / h      so      h = sqrt(Xc / X) = sqrt(Sk / Qc)

250 MVA of fault level and 5 Mvar give h = 7.07, almost exactly on the seventh harmonic. That bank would be a bad choice.
Switching steps moves the resonance, so check every number of steps.

## Direction of rotation

The three phase currents of order h are h times 120 degrees apart. Order 7 turns forwards like the fundamental, order 5
backwards, and order 3 not at all: it is the same in all phases, so it flows in the neutral. This study refuses multiples
of 3, because they need the zero-sequence network.

A Dy transformer turns forward and backward systems in opposite directions. Put half of the rectifiers behind Dd and half
behind Dy, and orders 5 and 7 cancel in the grid while 11 and 13 add. That is the twelve-pulse connection, and one of our
tests.

## Damping

Other loads damp a resonance. They are modelled as R and X in parallel. The study can also leave them out, which gives the
worst case. Resistance does not rise with frequency in our model, so peaks come out too high rather than too low.

## Limits of the model

Fixed current sources, balanced network, no skin effect, no triplen orders, no interharmonics. We do not compare with a
standard: you give the limit.

## How we know it is right

| Check | Reference |
| --- | --- |
| distortion and capacitor current on one busbar | parallel impedances by hand |
| resonance order and height | sqrt(Sk / Qc) and Xl Xc / R |
| twelve-pulse arrangement | 5 and 7 vanish, 11 and 13 double |
| current through a transformer | the ratio, for four vector groups |
| cable | pi section by hand at every order |
