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

## A rule for the workshop

For one load between two phases:

    V2 / V1 = S load / S short circuit

0.5 MVA on a busbar with 20 MVA fault level gives about 2.5 %. In the example plant the rule gives 4.6 % for the whole 0.4 kV load on
two phases, and the engine 4.9 %. The rule leaves out that the voltage is lower and that other loads take part.

## What it does not do

- Lines that are not transposed, single-phase lines, and single-phase transformers. These couple the sequences in the network itself.
  The plan foresaw a phase-domain method and the IEEE test feeders for that; it stays open.
- A load in star needs a path to earth at its terminal. Without one the study says so.

## Try it

    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/unbalanced.json --out out

Change the shares to 100, 0, 0. Then predict V2 / V1 from the fault level before you run it.
