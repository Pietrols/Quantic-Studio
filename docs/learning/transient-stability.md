# Transient stability

Built in `qe_power.native.dynamics`. Read `three-phase-short-circuit.md` first.

## The question

A fault close to a power station stops the electrical power, but the turbine keeps pushing. The rotor speeds up. If the
fault lasts too long, the rotor runs away from the grid and the machine falls out of step. How long is too long?

## The equations

    d(angle)/dt = w0 dw
    2 H d(dw)/dt = Pm - Pe - D dw

H is the stored energy over the rated power, in seconds. H = 4 s means that at full power the rotor could feed the network
for 4 s before it stands still.

Classical model: the machine is a constant voltage E' behind its transient reactance. Loads are admittances. The network then
reduces to one small matrix between the machines, one for each state: before, during and after the fault.

    Pe = Re(E conj(Y E))

## By hand: the equal-area criterion

One machine of 100 MVA, H = 4 s, xd' = 0.3, feeds 80 MW through 0.2 pu into a stiff grid at 1 pu. Its terminals are at 1.02
pu. A solid fault at the terminals clears by itself.

    E' = 1.094 pu at 21.4 deg            P = 2.19 sin(angle)
    last angle with P = 0.8 on the falling side: 158.6 deg

During the fault Pe = 0, so the rotor gains energy evenly. Afterwards it must lose the same energy before 158.6 deg. Equal
areas give the largest clearing angle, 93.2 deg, and with constant acceleration

    t = sqrt(4 H (93.2 - 21.4 deg in rad) / (w0 Pm)) = 0.282 s

The engine finds the same time by trying: it halves the interval between a stable and an unstable fault until 0.1 ms is left.

## Reading the result

Protection and breaker must clear well inside the critical time. Two things help: a faster breaker, and a stronger connection
that remains after the faulted line has opened.

## What it does not do

First swing only, about one second. No voltage regulators, governors or detailed machine windings. For damping and later
swings they matter; the plan keeps them open.

## Try it

    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/transient-stability.json --out out

Raise H of G1 to 8 s. By which factor should the critical time grow if G1 stood alone?
