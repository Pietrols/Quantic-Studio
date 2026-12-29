# Sequence networks and faults

Built in `qe_power.native.fault`. Part 1 is the balanced fault, part 2 the unbalanced ones.
The data behind it are described in `docs/contracts/network-v1.md`.

# Part 1: the balanced fault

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

# Part 2: faults that are not balanced

## Why we need three networks

When one phase touches earth, the three phases no longer carry equal currents, and one phase can no longer
stand for all three. Fortescue's idea: any three phasors are the sum of three balanced sets.

    a = one turn of 120 degrees
    Ia = I0 +       I1 +       I2       positive (1): the normal rotation
    Ib = I0 + a^2 I1 + a   I2           negative (2): the opposite rotation
    Ic = I0 + a   I1 + a^2 I2           zero (0): all three in step

In a balanced network the three sets do not mix. Each has its own network and its own impedance at the
fault: Z1, Z2 and Z0. Only the positive network has voltage sources.

| Network | What is different |
| --- | --- |
| Z1 | the network of part 1 |
| Z2 | the same lines and transformers; machines have another reactance; winding shifts turn the other way |
| Z0 | decided by the earthing. Often nothing like Z1 |

## The fault connects the networks

Each fault type gives three conditions. A bolted fault from phase a to earth has Va = 0 and Ib = Ic = 0. From
Ib = Ic = 0 follows I0 = I1 = I2, and Va = V0 + V1 + V2 = 0 puts the three networks in series:

| Fault | Result |
| --- | --- |
| Three-phase | I1 = V / (Z1 + Zf) |
| Phase to phase | I1 = V / (Z1 + Z2 + Zf), I2 = -I1 |
| Phase to earth | I1 = I2 = I0 = V / (Z1 + Z2 + Z0 + 3 Zf), earth current 3 I0 |
| Two phases to earth | I1 = V / (Z1 + Z2 in parallel with (Z0 + 3 Zf)) |

## Where zero sequence can flow

Three currents in step have no return path in the other phases. They must return through earth.

- **Star point earthed (YN):** they flow, and all three meet in the neutral. The neutral carries 3 I0, so a
  neutral impedance Zn drops 3 I0 Zn, and each phase sees **3 Zn**.
- **Delta (D):** nothing leaves the terminals, but current can circulate inside the delta. So a YNd
  transformer is a path to earth on its star side and an open end on its delta side.
- **Star without earth (Y), or an isolated star point:** no path.

This is why an 11 kV earth fault behind a delta does not depend on the earthing of the 66 kV grid. The
engine follows the same rule: it asks only for the data that the chosen fault can see.

## By hand: an earth fault on the example board

`examples/power_v1`, busbar main-A at 11 kV. Behind the delta windings, two earthing transformers with
20 ohm resistors are the only paths to earth. Two paths in parallel give Z0 near 3 x 20 / 2 = 30 ohm.

    Z1 = Z2 = 0.0448 + j0.4095      Z0 = 30.4158 + j1.7075       (ohm, from the study)
    Z1 + Z2 + Z0 = 30.5054 + j2.5265,  magnitude 30.61 ohm
    3 I0 = 3 x 11000 / sqrt(3) / 30.61 = 622 A

| Fault at main-A | Current |
| --- | --- |
| Three-phase | 15.42 kA |
| Phase to earth | 0.62 kA |

The resistor, not the transformer, sets the earth-fault current. That protects motors and cable screens from
damage, but it also means that an overcurrent relay set for 15 kA never sees this fault. It needs an
earth-fault element of its own.

The price is in the voltage table of the result: while phase a is at zero, phases b and c rise to about
1.7 pu. Insulation in such a network must stand the phase-to-phase voltage.

**Without any earthed neutral** only the cable capacitance closes the circuit. The current is
3 omega C0 V, a few amperes for a few kilometres of cable. If b0 is not given in such a network the study
stops, because an answer of zero would look safe and be wrong.

**Compare the 0.4 kV board:** its star point is solidly earthed right at the transformer, so Z0 is a little
smaller than Z1 and the earth fault (37.1 kA) is larger than the three-phase fault (35.1 kA). The three-phase
current is not always the worst case.

## What the method leaves out

- Load before the fault, positive-sequence line charging and shunts. The voltage is the same everywhere.
- The correction factors, peak, breaking and thermal current of IEC 60909. Those are WP-3.21. Do not choose
  switchgear from these results alone.
- Motors and converters in the minimum case, on purpose: they may be off when the current is lowest.

Sources are modelled like this:

| Source | Model |
| --- | --- |
| Grid | abs(Z1) = V U^2 / Sk with the given R/X, and the given ratios for Z2 and Z0 |
| Synchronous machine | xd'', x2 and x0 on its rating |
| Motor | abs(Z1) = Ur^2 / (Sr k), k = locked-rotor over rated current; Z2 = Z1; no path to earth |
| Converter | a current source at its limit, purely reactive, positive sequence only |

Missing data stops the study and names the element and the field. Leaving a source out would give a number
that looks right and is too low.

## How we know it is right

| Check | Reference |
| --- | --- |
| Radial feeder and earthing resistor | hand calculation |
| Fault at the grid terminal | the declared fault level itself |
| 110 kV ring fed from two sides | pandapower short circuit |
| Tapped and phase-shifting transformers in a loop | pandapower's admittance matrix with a dense numpy inverse |
| Phase-to-earth and phase-to-phase behind an earthed transformer | pandapower short circuit |
| All four fault types, six networks, with and without fault impedance | a model in phases a, b, c where windings are wired as delta or star and the neutral is a real node |
| Contributions in every phase | Kirchhoff's current law |

The phase model knows nothing about sequence networks, so the factor 3 and the delta rule have to come out
of it by themselves. We also broke the engine on purpose in six ways, for example 1 Zn instead of 3 Zn. The
tests failed every time. A test that cannot fail proves nothing.
