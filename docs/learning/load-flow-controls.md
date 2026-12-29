# Load flow controls

A load flow solves the network for one fixed set of tap positions and machine
modes. Real equipment then reacts to the answer. The controls sit in an outer loop
around the solver:

    solve with the present control state
    1. a machine past its reactive limit: hold Q at the limit (largest violation only)
    2. a held machine that could regulate again: return it to voltage control
    3. each transformer outside its band: one tap step toward the band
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

Continuous tap control, taps on three-winding transformers that move by themselves,
switched shunts (network v1 has no step data) and reactive sharing between several
nodes that regulate one terminal. Each is refused by name.
