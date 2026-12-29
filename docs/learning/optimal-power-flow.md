# Optimal power flow

Built in `qe_power.native.opf`. Read `newton-raphson-load-flow.md` first.

## The question

A load flow tells what happens when you choose the powers and voltages. The optimal power flow chooses them: cheapest, or with the
smallest losses, without breaking a limit.

## Without a network: equal incremental cost

Two machines cost a P^2 + b P per hour. If one more megawatt is cheaper from the first than from the second, move a
megawatt over. Stop when both cost the same:

    0.10 P1 + 20 = 0.05 P2 + 24,   P1 + P2 = 150 MW
    P1 = 76.7 MW, P2 = 73.3 MW, both at 27.67 per MWh

## With a network

    minimise    sum of a P^2 + b P,  or the losses
    subject to  S = V conj(Y V) at every node
                Vmin <= |V| <= Vmax,  |I| <= I rated,  limits of P and Q

We write V = e + j f. Then every line above is a quadratic function, its second derivatives are constant, and one Hermitian
matrix holds them all. That keeps the code short and exact.

## Interior point

A limit h <= 0 is hard for Newton, because it is either there or not. The method gives each limit a distance z and a price mu,
and asks mu z = t. With t large the solution stays in the middle of the allowed region. Then t goes to zero, and the solution
slides onto the limits that matter.

    limit not reached:  z > 0, mu = 0
    limit holds:        z = 0, mu > 0

## Prices are the interesting part

- The price of the power balance is the cost of one more megawatt at that terminal. Losses and full lines make it
  differ from place to place.
- The price of a limit is what a wider limit would save. That number decides whether a bigger transformer pays.

## What it does not do

It finds a local optimum. Taps and capacitor steps stay where they are, because they are whole numbers. No start-up costs and
no reserve for an outage.

## Try it

    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/optimal-power-flow.json --out out

Look at the table of limits that hold the result. Raise the largest P of G2 by 1 MW and compare the saving with the price.
