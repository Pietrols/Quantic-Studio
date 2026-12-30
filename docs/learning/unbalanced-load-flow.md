# Load flow with unequal phases

Built in `qe_power.native.unbalanced`. Read `sequence-networks-and-faults.md` first.

## The question

A welding machine or a workshop on one or two phases pulls the three voltages apart. Motors suffer most: the
negative-sequence voltage meets their small locked-rotor impedance, so 2 % of voltage unbalance drives far more than 2 % of
unbalanced current, and that heats the rotor.

## The trick

Written per phase the network has three times the unknowns. But lines, transformers and machines are alike in all phases.
In symmetrical components their three networks do not touch, and only the unequal loads couple them:

    repeat
        phase voltages  ->  current of each phase of each load  ->  I0, I1, I2
        positive sequence   ordinary load flow, the load draws V1 conj(I1)
        negative sequence   Y2 V2 = -I2
        zero sequence       Y0 V0 = -I0
    until nothing changes

    voltage unbalance = V2 / V1

## Lines that are not transposed

Three conductors on a pole do not sit alike: the middle one is close to both others. The line then has a matrix instead of one
impedance:

    [dVa]   [Zaa Zab Zac] [Ia]
    [dVb] = [Zab Zbb Zbc] [Ib]
    [dVc]   [Zac Zbc Zcc] [Ic]

and even a balanced load gets unbalanced voltages. Long lines are transposed: the conductors change places on the way, and the mean
remains:

    Z1 = mean of the diagonal - mean of the rest,      Z0 = mean of the diagonal + 2 x mean of the rest

The study puts these means into the sequence networks and adds what is left as one more current at each end, renewed in every round.
Give the matrix per km, with earth wires already eliminated, as line programs print it.

Can any nine numbers be a line? No. For currents I, the losses are I* R I and the energy in the magnetic field goes with I* X I.
Losses are never negative, so R has no eigenvalue below zero. A field always needs energy, so every eigenvalue of X is above zero.
The study checks both before it solves, and names the line that fails. A matrix that passes always has an inverse.

## A rule for the workshop

For one load between two phases:

    V2 / V1 = S load / S short circuit

0.5 MVA on a busbar with 20 MVA fault level gives about 2.5 %. In the example plant the rule gives 4.6 % for the whole 0.4 kV load on
two phases, and the engine 4.9 %. The rule leaves out that the voltage is lower and that other loads take part.

## What it does not do

- Single-phase and two-phase lines, single-phase transformers and regulators with a tap for each phase. Network version 1 has only
  terminals with three phases. The IEEE 13-node feeder needs all of these and stays open.
- A load in star needs a path to earth at its terminal. Without one the study says so.

## Try it

    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/unbalanced.json --out out

Change the shares to 100, 0, 0. Then predict V2 / V1 from the fault level before you run it.

## How we know it is right

| Check | Reference |
| --- | --- |
| Loads of every kind in star and delta, with and without neutral resistance | the same network wired conductor by conductor |
| IEEE 4-node test feeder: untransposed lines, unbalanced load, four transformer connections | published voltages; 35 of 36 within 1 V, the last 1.9 V, 0.03 % |
| Voltage drop of a line with a matrix | V = Z I, phase by phase |
| Balanced loads | the ordinary load flow |
