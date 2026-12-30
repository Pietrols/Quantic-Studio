# Solar design: when should you not believe a yield?

A yield study always gives a number. This page is about the questions that decide whether the number means anything. The code is in
`apps/solar`, a preview that is not accepted yet.

## Is the light possible?

The sun gives about 1361 W/m2 outside the air, a little more in January and a little less in July. On flat ground, the light follows
the height of the sun:

    GHI = DNI cos(zenith) + DHI

GHI is all light on flat ground, DNI the direct light on a plane that faces the sun, DHI the light from the sky. Two tests follow:

1. **Limits.** Each value has a largest possible size for the height of the sun. With the sun below the horizon hardly anything is left.
   More light than that stops the study.
2. **Balance.** Both sides of the equation must agree within 8 %, or 15 % with a low sun. If not, you get a notice.

The usual mistake is the time zone. Lusaka is two hours ahead of UTC. Read a Lusaka file as UTC, and the last light of the day falls after
sunset. The first test finds it. A shift of one hour in a real year gave about 120 impossible hours out of 8760.

## How long may an interval be?

The study takes the sun at the middle of each interval. For an hour that is fine. For a day it means noon for all the light of the day.
Two clear days in the Copperbelt, against 5-minute steps:

| Interval | DC energy, February | DC energy, June |
| --- | --- | --- |
| 15 min | -0.01 % | -0.01 % |
| 30 min | -0.05 % | -0.05 % |
| 60 min | -0.20 % | -0.21 % |
| 3 h | -1.3 % | -2.6 % |
| 1 day | +40 % | +32 % |

So the study takes at most one hour. Clouds that pass within the hour are a different matter: an hourly mean hides short peaks, so it
shows too little clipping.

## Do the rows shade each other?

Look along the rows. The sun stands at height h in the plane across them. Rows of depth c, tilted by b, stand p apart, middle to middle:

    shaded part = 1 - p sin(h) / (c sin(b + h)),      never below zero

`h` is the height across the rows, not the height of the sun itself: tan(h) = tan(sun height) / cos(sun bearing - row bearing).

Example: c = 2 m, b = 15 deg, h = 20 deg, p = 2.5 m.

    1 - 2.5 x 0.342 / (2 x 0.574) = 0.25

A quarter of each row is in the dark. At p = 3.4 m the shade is gone. Wider rows cost land and cable, closer rows cost energy: that is
the trade you design.

The study takes away light in proportion to the shaded area. A real string can lose more: its weakest cells limit the current of all.

## Is it cold enough to break the inverter?

A cold module gives more voltage:

    Voc(T) = Voc(25 degC) x (1 + b (T - 25)),      b is on the data sheet

Example: fourteen modules of 50 V with b = -0.003 per degC give 700 V at 25 degC and 763 V at -5 degC. The worst moment is a clear, cold sunrise: full
voltage, no current yet. A voltage above the limit can destroy the inverter.

A voltage without its temperature is half a check. Enter both. The study stops when the data has colder air than you designed for.
One year of data does not hold the coldest morning of 25 years, so take the design temperature from long records.

## Who makes the voltage in an outage?

An ordinary solar inverter follows the grid. No grid, no power, even at noon. In an island one machine has to make voltage and frequency,
here the inverter of the battery. When the battery is empty it stops, and the solar inverter with it. So a backup system needs:

- energy left in the battery when the outage starts, which is what the reserve is for
- a battery inverter that carries the largest load of the island, including the start of motors

The study checks power and energy. Voltage, frequency, inrush and protection need a power study.

## Light that comes in flat

Glass reflects more when light comes in flat. At 50 degrees from the vertical 2 % is lost, at 60 degrees 5 %, at 80 degrees
more than a third. `iam = physical` calculates it from the refraction in the glass (Snell, Fresnel) and the absorption (Bouguer).

## Try it

    uv run --all-packages python -m apps.solar

Open the teaching case, enable shading, set the row pitch to 2.1 m and run. Read the notices first. Then set 8 m and compare.
Predict the shaded part with the formula above before you look at the table.
