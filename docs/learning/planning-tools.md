# Planning tools: capacitors and station batteries

Built in `qe_power.native.planning`. In the workbench: Capacitor placement or Battery sizing in the dialog for plant studies.

    uv run qe power run network.json command.json

## Capacitors: what do they do?

A motor needs reactive power for its magnetic field. If it comes from far away, it occupies every cable on the way:

    I = sqrt(P^2 + Q^2) / (sqrt(3) U),   losses = 3 I^2 R

A capacitor beside the motor supplies Q on the spot. The current falls, and with it losses and voltage drop. So the best
place is near the load and far from the supply. The catch: at night the load is small, the capacitor still gives its Q, and the
voltage rises. That is why the study wants load levels with their hours, not one load.

### Is it worth the money?

Money saved in ten years is worth less than money today. The study brings everything to today:

    value today = yearly saving x (1 - (1 + i)^-n) / i
    cost = value today of the losses + price of the banks

It takes the set of banks with the lowest cost. Voltage comes first: a set that keeps voltages in the band always beats one
that does not, whatever it costs.

### Loads without supply

Behind an open switch there is no voltage, so nothing can be too low there. The study lists such loads as exceeded limits, and says
that voltages, losses and money belong to the supplied part only. A place without supply cannot take a bank.

### Is it really the best?

With up to 600 combinations it calculates every one, so the answer is the best on your list. With more it climbs: from nothing, and
again from everything, it makes the best single change until none helps. A hill can hide a higher one. The result says which of
the two happened, and how many trials there were.

### Resonance

A capacitor and the network resonate near order

    h = sqrt(Sk / Qc)

If your drives inject a harmonic near that order (5, 7, 11, 13), the capacitor makes it worse and may burn. The study prints h for each bank. It
is a hint for one bank alone. Run the harmonic study before you buy.

## Batteries: why ampere-hours are not enough

A 100 Ah cell gives 10 A for ten hours, but never 100 A for one hour. The faster you empty it, the less you get. The data sheet
says how much current a cell holds for a time t until a chosen end voltage. From that:

    K(t) = rated Ah / current for t        ampere-hours you must buy per ampere you need

### The duty cycle

Order the loads of a substation by time: trip coils in the first minute, relays and lights for hours, a breaker that closes
at the end. The current is then a staircase A1, A2, A3. For each step, ask: if the battery were empty right after it, how large must
it be?

    size = A1 K(T) + (A2 - A1) K(T - t1) + (A3 - A2) K(T - t2) + ...

Each term is a change of current that lasts from its start to the end. The largest answer counts. A short high load at the
end can need more than all hours before it, and a sum of ampere-hours would miss that.

Loads that may come at any moment are added to the worst section. Then come factors for cold (a cold cell gives less), for
reserve, and for ageing (an old battery is replaced at 80 %, so a new one must be 1.25 times as large).

### Number of cells

    cells = highest allowed voltage / charging voltage per cell, rounded down
    end voltage per cell = lowest allowed voltage / cells

The curve you enter must be for that end voltage or a higher one. A curve for a deeper discharge promises current at a voltage your
relays cannot use, so the study refuses it.

## What it does not do

| Missing | Why |
| --- | --- |
| Charges for maximum demand or reactive energy | tariffs differ; add them to your own comparison |
| Switched banks per load level | banks stay on at every level |
| Values of IEEE 485 | we do not own the standard. The method was public before it (Hoxie, 1954); factors and curve come from you |
| Voltage drop in the DC cables | allow for it in the lowest battery voltage |

## How we know it is right

| Check | Reference |
| --- | --- |
| Losses, voltages and money of a set of banks | an independent load flow with ordinary shunts; present value by hand |
| The climb | compared with every combination on random feeders |
| Duty cycle, sections, loads at any moment, cells | sums written out in the test |
