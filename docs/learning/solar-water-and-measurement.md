# Water, hills and meters

Continues [the solar plant engine](solar-plant-engine.md). Each part is small enough to check with a pocket calculator.

## 1. A pump on solar power

A pump has a curve: the more water, the less head. The pipe has one too: the lift that is always there, plus friction that grows with the
square of the flow. The pump works where both meet.

    pump at speed n (1 = full):   H = n^2 x Hcurve(Q / n)
    pipe:                         H = Hstatic + Hfriction x (Q / Qrated)^2
    electrical power:             P = 9.80665 x Q x H / 3600 / efficiency       [kW, m3/h, m]

Why not simply "power falls with the cube of the speed"? Because of the lift. Below the speed where `n^2 x Hcurve(0)` equals the lift,
no water moves at all, however long the pump runs. With a 50 m pump and a 20 m lift that is n = sqrt(20/50) = 63 percent.

**Example.** Curve H = 50 - 0.02 Q^2, lift 20 m, friction 10 m at 30 m3/h. Both meet at 0.02 Q^2 + 0.0111 Q^2 = 30, so Q = 31.1 m3/h
and H = 30.7 m. The water itself takes 9.80665 x 31.1 x 30.7 / 3600 = 2.6 kW. Divide by the efficiency of pump and motor.

**The tank is a battery.** Water that is pumped at noon is there at night, and a tank costs less than a battery and does not fade. So the
pump takes the surplus sun first, and the battery gets what is left. Only when the tank falls below its alarm (or a sump rises above it)
does the pump take power from any source, because then the water matters more than the bill. In an outage a generator that runs for the
site gives the voltage as well, so the pump takes the free sun then too, but never makes the generator burn more.

## 2. Optimisers

In a string all modules carry one current, so a shaded module either holds the others back or is bypassed. An optimiser gives each module
its own current. The plant then makes the sum of the best points of all modules:

    P = efficiency x sum over modules of max(U x I)

It helps where shadows are uneven, and costs its own loss everywhere else, all year (its data sheet says how much). Run the study with and without
before you buy.

## 3. Hills

Rows on a slope are built in pieces, each level, each at the height of its ground. Two things change. A row that stands lower than the one
in front sits longer in its shadow. And the end of a higher piece shades the next piece of its own row when the sun is low in the east or
west. The second effect was missing at first. A test that throws single rays at every table found it.

## 4. Heat that arrives late

A module stores heat. After a cloud it needs minutes to warm up:

    C dT/dt = U (Tend - T)        T = Tend + (Tstart - Tend) x exp(-t U / C)

For example, with C = 11 kJ/m2K (a made-up value) and U = 29 W/m2K the time constant is C / U = 380 s, about 6 minutes. In data by the hour it hardly shows. In data of
one to fifteen minutes it does.

## 5. kW and kVA

A grid limit in kVA counts the current, not the energy. With a power factor of 0.95, 100 kVA carry only 95 kW. The current in the cable
grows by 1 / 0.95, so its loss grows by 1 / 0.95^2 = 1.11.

## 6. Is the study right? Ask the meter

    difference = (calculated - measured) / measured                       is the total right?
    spread     = sqrt(mean((calculated - measured)^2)) / mean(measured)   is every hour right?

A small difference with a large spread means that errors cancel. Hours with sun in the study and nothing on the meter are listed apart:
they are outages or a dead meter, and would otherwise look like a bad model.

With a typical year only whole months can be compared, because its Tuesday never existed. Part of the difference is then the weather of the
other year. For a fair test use weather measured on the same dates.

Both sides must cover the month whole. One day of a study beside a whole February on the meter would look like a loss of 96 percent, and
nothing is wrong with the plant. So a part of a month is never compared.

## 7. The same result again

A report says what was found. An archive lets somebody else find it again: it holds the inputs, the result and the hashes of both. Hashes
find damage, but who changes a number can also write a new hash. The proof is the second calculation:

    same result  <=>  engine(inputs of the archive) = result of the archive, number by number

Send the archive with a study that others must rely on.

## 8. Three rules that are easy to get wrong

**Whose hour is one o'clock at night?** An outage "Monday 22 to 2" ends on Tuesday at 2. The hours after midnight belong to the evening before:

    hour < to_h < from_h   =>   ask for the day and the month of yesterday

Ask for today instead, and the plant loses its grid early on Monday, before the evening began. A price at the wrong hour changes the bill: with imports
of 1, 1, 1, 1, 10 and 10 kWh in the hours 0, 1, 22, 23, 24 and 25 the night price of 1.0 and the day price of 0.1 make 22.2, not 6.0.

**How long is a string?** Three limits count, each at its own temperature:

    n x U_open(cold)  <= largest voltage          else the inverter breaks
    n x U_work(cold)  <= end of the tracking range    else it cannot reach the best point in the cold
    n x U_work(hot)   >= start of the tracking range  else it cannot reach the best point in the heat

The first one is about safety, the other two about energy. An automatic design must respect all three.

**Can one diode do what the data sheet says?** The equation has few free numbers. When the asked efficiency in weak light lies outside of what it can reach,
the best fit is still a miss. A fit without its remaining error is only half an answer, so the study shows both numbers.

## Try it

1. In `solar_mine`, give the operation a pump that empties a sump at 40 m3/h. Compare "Overflow" with and without the plant.
2. Read four heights into the design: 0 m in the west and 6 m in the east. Which rows lose more light, and when?
3. Set the power factor to 0.9 and use the plant in the load flow, once with "gives" and once with "takes". Watch the voltage.

Sources: `docs/sources/entries/pv-water-and-measurement-2026-12-30.yaml`.
