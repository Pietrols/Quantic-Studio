# How a solar plant is calculated

For Peter: the ideas and equations behind `qe_pv/plant`, in the order in which the energy flows. Read it beside a result: each
heading is a group of lines in "Where the energy goes".

## 1. The drawing decides more than the module

A row of slope length `c` and tilt `b`, with the next row at distance `p`, is shaded over the length

    s = c - p sin(h) / sin(b + h)          h: height of the sun, seen across the rows

So the shade begins when `sin(h) / sin(b + h) < c / p`. That is why the program can choose the row distance from the hours that must stay
free on the darkest day. In Kitwe that day is in June, when the sun stands north at noon.

In general two rows are parallel rectangles. The shadow of one on the other is the same rectangle, only moved. With the direction to
the sun `d`, the normal of the module `n` and the vector `r` from my corner to the corner of the other row:

    t = (r . n) / (d . n)        shadow starts at r - t d

This is exact and fast. Walls and rows in other planes are tested with single rays instead.

Even without direct sun a row takes light away, because it hides a part of the sky. For endless rows the part that is still seen follows
from Hottel's crossed strings; the program adds up all directions of the half sphere, and the test compares the two.

## 2. Light on the module

    direct = DNI cos(angle between sun and module)
    sky    = Perez model: even sky + ring around the sun + bright horizon
    ground = GHI x albedo x (1 - cos b) / 2

The glass reflects more at flat angles. The direct light gets the factor for its angle, the sky and the ground the mean factor over all
directions.

## 3. One module: the diode equation

    I = I_L - I_0 [exp((V + I Rs) / (n Ns k T / q)) - 1] - (V + I Rs) / Rsh

A data sheet gives six facts: short circuit, open circuit, the best point (two numbers) and two temperature coefficients. The program finds
the numbers of the equation that meet them. Heat comes from a balance: what the module takes in and does not turn into electricity must
leave through its surface,

    T_cell = T_air + absorption x G x (1 - efficiency) / (U0 + U1 x wind)

## 4. Why a small shadow can cost a lot

All cells of a string carry the same current. A shaded cell gives less, so it would hold back all others. A bypass diode bridges its
group of cells: the group then gives nothing, but the string goes on.

    voltage of a string at current I = sum over all groups of max(voltage of the group at I, -0.48 V)

The 0.48 V is the typical value of a Schottky diode made for solar modules (Vishay VSB1545S, at 15 A and 25 degC).

The best point of such a curve can jump. A shadow along the lower edge touches all three groups of an upright module, but only one group of a
module that lies across. The same shaded area, another loss. That is the line "Shadows on the strings", apart from "Shadows on the
light".

## 5. The inverter

A string lies in areas that catch the same light, because its weakest module sets the current. Its cable runs from both ends to the inverter,
and also wherever two modules of the string do not touch: at the end of a row, over a hole, on the way to another area.

Strings on one input share a voltage, so their currents add. The input searches the best point inside its tracking range. Then

    output = efficiency(load, voltage) x input,       never above the limit of power

The cold morning decides the longest string: `n x Voc(cold)` must stay below the limit, or the inverter is destroyed. The hot noon decides
the shortest: `n x Vmpp(hot)` must stay inside the tracking range.

## 6. The ledger

Each step stands on what the step before it left over. So percentages multiply and never add:

    energy = light on level ground x area x (1 - l1) x (1 - l2) x ...

    yield             = energy at the meter / rated power of the modules        kWh per kWp
    performance ratio = yield / (light on the modules / 1 kW per m2)            how well the plant works, whatever the weather

## 7. The mine

Hour by hour: the sun feeds the demand, the rest charges the battery, the rest goes to the grid. In an outage the solar inverters stop,
because they follow a voltage. Only a battery that forms one, or a generator, keeps them running. A generator must not run below its
lowest load, so the sun sometimes has to step back for it.

The same year runs a second time without sun and battery. The difference between the two bills is the saving. One thing to watch: a
battery that refills right after an outage raises the highest import of the month, and with a demand charge that costs money. The example
`solar_mine` shows it.

## Try it

1. Open `solar_mine`, run both studies. Trackers give more energy for each kWp. Why is their total smaller? (Look at the row distance.)
2. Turn the modules of the first design to landscape with four up the slope. Compare "Shadows on the strings".
3. Set the battery reserve to 100 percent. What happens to the bill, and why?

Sources: `docs/sources/entries/pv-plant-engine-2026-12-30.yaml` and `pv-weather-checks-2026-12-30.yaml`.
