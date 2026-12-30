# Load flow controls

A load flow solves the network for one fixed set of tap positions and machine
modes. Real equipment then reacts to the answer. The controls sit in an outer loop
around the solver:

    solve with the present control state
    1. a machine past its reactive limit: hold Q at the limit (largest violation only)
    2. a held machine that could regulate again: return it to voltage control
    3. each transformer outside its band: one tap step toward the band, or the exact position
    4. each shunt bank outside its band: one step, once the transformers are at rest
    nothing to change: finished
    state seen before: stop, the controls are hunting

Newton-Raphson, fast-decoupled and Gauss-Seidel share this loop.

## Reactive limits

A generator holds voltage by adjusting Q. When Q reaches Qmax it can only hold Q,
so the node changes from PV (V known) to PQ (Q known). If something else later
raises its voltage above the setpoint, it no longer needs Qmax and returns to PV.
At Qmin the signs are reversed. Changing one machine at a time matters: relieving
the worst one often brings the others back inside.

## Tap changers

With turns ratio a = V_HV / V_LV, lowering a raises the LV voltage. One step per
outer iteration avoids overshooting when transformers in series react to each
other. The band must be wider than one step. If it is narrower, no position fits
and the controller alternates between two; that is reported as hunting, not
as a solution. A transformer at its last tap is reported with the voltage it left.

A three-winding transformer has its changer on one winding, so only that leg of the star moves. The rule is the
same: a higher rated voltage on the winding raises its own side and lowers the others.

## The exact position

Stepping answers "where does the changer stop?". Design often asks "which position gives exactly 1.00 pu?".

The load flow equations F(x, t) = 0 tie the voltages and angles x to the tap positions t. Move t a little and x must
follow so that F stays zero:

    J dx + (dF/dt) dt = 0      so      dx/dt = -J^-1 dF/dt

J is the Jacobian the solver already has. The rows of dx/dt at the controlled terminals are the sensitivities S: per unit
of voltage per tap step. The positions follow from

    S dt = V_setpoint - V

Solve the load flow again and repeat. This is Newton's method on the taps, so two or three rounds are enough.

A real changer has whole steps. Its exact position is rounded to the nearest one and the network is solved again. If that
leaves the voltage outside the band, the result says so. A regulator without steps keeps the exact position.

Two transformers in parallel hold one voltage with two positions, so many answers are right. We take the one where both
move alike, because a difference between them only drives a circulating current.

The voltages are only as good as the power mismatch the solver accepted. With 0.001 MVA they carry noise of about 1e-6 pu.
Our first version asked for 1e-7 pu and never finished: it was correcting noise. The setpoint tolerance now follows the
solver tolerance.

## Shunt banks

A bank has equal steps. A capacitor step raises the voltage, a reactor step lowers it, and one step moves per outer
iteration. The band must be wider than the jump of one step, otherwise the bank switches on and off for ever. That is
reported as hunting.

Banks wait until the transformers are at rest. If both moved together, each would correct for a voltage the other was
about to change.

## Remote voltage control

A machine can hold the voltage of another terminal. Its own |V| becomes an unknown
and the |V| of its target becomes known. The number of equations is unchanged, only
one column of the Jacobian moves to another node.

## Load models

    P = P0 |V|^a      Q = Q0 |V|^b      (V per unit of nominal)

Constant power, current and impedance are a = 0, 1 and 2. A ZIP load is their
weighted sum, with coefficients in the order Z, I, P. The specified power now
depends on |V|, so its slope a P0 |V|^(a-1) is subtracted on the Jacobian diagonal.
Leaving the slope out still gives the right answer but converges more slowly.

## Distributed slack

Normally one source covers all losses. With distributed slack every source takes a
share k_i of the imbalance D, so P_i = P_i0 + k_i D with the shares adding to one.
D is one more unknown, and the active power equation of the reference node is the
one more equation. Example from the tests: 30 MW of lossless load with 20 MW and
5 MW scheduled leaves D = 5 MW, split 4 to 1, so the sources give 24 MW and 6 MW.

## Not built yet

Reactive sharing between several nodes that regulate one terminal. It is refused by name.

## How we know it is right

| Check | Reference |
| --- | --- |
| exact and stepped positions | the same network with the tap written as another rated voltage, and no controller |
| three windings, changer on each of them, both step directions | the same |
| shunt bank | one fixed shunt of n times the size |
| sensitivities | the difference between two solved networks |
| fast-decoupled and Gauss-Seidel | the positions found with Newton-Raphson |
