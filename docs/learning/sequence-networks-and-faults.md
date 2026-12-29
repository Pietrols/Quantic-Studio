# Sequence networks and faults, part 1: the balanced fault

Status: this part describes what is built in `qe_power.native.fault`. Unbalanced faults (part 2)
need earthing data that the network model does not have yet, see
`docs/contracts/proposals/cc-12-short-circuit.md`.

## Why we calculate it

The three-phase fault current decides whether a breaker can interrupt a fault, whether a busbar survives
the forces, and whether a relay sees enough current to trip. The largest value checks equipment. The
smallest value checks protection.

## The idea in one line

Seen from the fault, the whole network is one voltage behind one impedance (Thevenin):

    Ik = V / Zk

V is the voltage before the fault. Zk is the impedance looking into the network from the faulted terminal,
with every source replaced by its internal impedance.

## By hand: a 66 kV grid, a transformer and a cable

Everything in ohms on the 11 kV side. Data: grid 1000 MVA with R/X = 0.1; transformer 20 MVA, uk = 10 %,
copper loss 100 kW; cable 0.8 km of 0.08 + j0.10 ohm/km.

| Part | Formula | Z (ohm) |
| --- | --- | --- |
| Grid | abs(Z) = U^2 / S = 121 / 1000, X = abs(Z) / sqrt(1 + 0.1^2), R = 0.1 X | 0.0120 + j0.1204 |
| Transformer | abs(Z) = uk U^2 / Sn = 0.605, R = Pcu U^2 / Sn^2 = 0.0303 | 0.0303 + j0.6042 |
| Cable | 0.8 (0.08 + j0.10) | 0.0640 + j0.0800 |
| Sum | | 0.1063 + j0.8046 |

    Ik = 11 / (sqrt(3) x 0.8116) = 7.82 kA

On the board in front of the cable it is 8.75 kA. The transformer is by far the largest impedance, so it
mostly sets the fault level of the board. A second identical transformer in parallel raises it to 15.0 kA.
That is less than double, because both transformers share the grid impedance.

## For a meshed network

No chain of impedances exists in a mesh, so we use matrices. With the node equation I = Y V and every source
added to Y as 1/Z, the impedance matrix is Z = inverse(Y), and Zk is its diagonal element k.

    pseudocode
    Y = branch stamps + 1/Z of each source
    factor Y = L U                      once, for all fault places
    for each faulted node k:
        solve Y z = e_k                 z is column k of Z, no full inverse needed
        Ik = V / z[k]
        dV = -z Ik                      how much each voltage falls
        contribution of a branch = its stamp times dV

Solving for one column costs far less than inverting the matrix, because Y is mostly zeros.

**A check that needs no reference:** all contributions into the faulted node must add up to Ik as phasors
(Kirchhoff's current law). The tests check this at every terminal. Adding magnitudes would be wrong when
the angles differ.

## What the method leaves out

- Load before the fault, line charging and shunts. The voltage is V everywhere before the fault.
- The correction factors, peak current and heating current of IEC 60909. Those are WP-3.21. Do not use these
  results as an IEC 60909 study.
- **Motors.** A running motor feeds a fault for some cycles. The network model has no locked-rotor current
  yet, so the engine names each motor in a warning and says that the real current is higher.
- Converters (solar and battery inverters), for the same reason and with the same warning.

A grid or generator without fault data stops the study with an error. Treating it as infinite, or leaving it
out, would give a number that looks right and is not.

## How we know it is right

| Check | Reference |
| --- | --- |
| Radial feeder, resistance and reactance | the hand calculation above |
| Fault at the grid terminal | the declared fault level itself |
| 110 kV ring fed from two sides | pandapower short circuit, agreement within 1e-9 |
| Looped plant, tapped and phase-shifting transformers, generator | pandapower's admittance matrix with a dense numpy inverse, within 1e-9 |
| Contributions | Kirchhoff's current law |
