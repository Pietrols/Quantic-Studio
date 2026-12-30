# Dynamic motor starting

Built in `qe_power.native.motor`.

## The question

A large motor draws five to six times its rated current until it is nearly at speed. Three things can go wrong: the
voltage dips and other motors stall or contactors drop out; the motor cannot turn its load; or the run-up takes so long
that the motor overheats.

## The motor as an impedance

    Z(s) = R1 + R2(s) / s + j X(s)          s = 1 - speed / synchronous speed
    air-gap power P = I^2 R2(s) / s          torque T = P / w_sync

At standstill s = 1, so Z is small and the current large. Near synchronous speed s is small and R2/s is large.

R2 and X change with slip. At standstill the rotor sees 50 Hz and the current crowds into the top of the bars: more
resistance, less reactance. At speed the rotor frequency is about 1 Hz and that effect is gone.

## From the nameplate to the numbers

| Known | Gives |
| --- | --- |
| locked-rotor current and R/X | Z(1) |
| starting torque | R2(1) = T / I^2, and R1 is the rest of the resistance |
| rated speed and rated torque | R2 at speed |
| breakdown torque | X at speed |

If the data contradict each other, for example a starting torque that needs more resistance than the motor has, the study
stops and says which value to check.

## Example by hand

2 MW, 2.4 MVA, starting torque 90 %, current 5.5 times, rated slip 1 %. Per unit of the motor:

    rated torque  = (2 / 2.4) / 0.99 = 0.8418
    R2(1) = 0.90 x 0.8418 / 5.5^2    = 0.0250
    |Z(1)| = 1 / 5.5                 = 0.1818

## Running up

The electrical transient lasts a few cycles, the run-up seconds. So at every speed we solve an ordinary load flow with the
motor as an impedance. Then

    J dw/dt = T_motor - T_load      so      t = integral of J dw / (T_motor - T_load)

Where the surplus torque is small the motor lingers, and where it is zero it hangs. That is why a dip in voltage is
expensive: torque falls with the square of the voltage. At 0.91 pu only 83 % of the torque is left.

## Starters

| Starter | Line current | Torque |
| --- | --- | --- |
| direct | 1 | 1 |
| star-delta | 1/3 | 1/3 |
| autotransformer with tap a | a^2 | a^2 |
| series reactor | falls with the voltage | falls with its square |

An autotransformer gives the same torque per ampere from the line as star-delta. A reactor gives less.

## What it leaves out

Magnetising current, the first cycles, tap changers during the start, heating, soft starters and drives.

## How we know it is right

| Check | Reference |
| --- | --- |
| standstill, rated and breakdown points | the nameplate |
| voltage dip | impedance divider by hand |
| speed over time | the same motor in scipy's time integration |
| star-delta and autotransformer | 1/3 and a^2 |
