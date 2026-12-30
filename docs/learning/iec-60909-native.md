# IEC 60909 on the native fault engine

Built in `qe_power.native.fault.iec60909`. Read `sequence-networks-and-faults.md` first: the network solution is the
same. IEC 60909 only changes what goes in and what is derived afterwards.

## Why a second method

The classical method needs the voltage before the fault. In design you do not know it: load, taps and generators
change all day. IEC 60909 replaces it by one fixed voltage at the fault, c Un, and corrects the impedances so that the
answer is safe for selecting equipment without a load flow.

## The steps

    1. correct the impedances                 KT, KG, conductor temperature
    2. solve the same network with V = c Un   gives Ik''
    3. find R/X at the fault                  gives kappa, then ip
    4. decide near or far from generators     gives Ib and Ik
    5. heat over the duration                 gives Ith

| Current | Question it answers |
| --- | --- |
| Ik'' initial | how strong is the fault at the first instant? |
| ip peak | do the busbars survive the force of the first half cycle? |
| Ib breaking | can the breaker interrupt what still flows when its contacts part? |
| Ik steady state | what is left after the transients? |
| Ith thermal | which constant current heats the conductor equally over 1 s or 3 s? |

## 1. Voltage factor and corrections

| | c max | c min |
| --- | --- | --- |
| up to 1 kV | 1.05 (6 % tolerance) or 1.10 (10 %) | 0.95 |
| above 1 kV | 1.10 | 1.00 |

    KT = 0.95 c_max / (1 + 0.6 xT)
    KG = (Un / UrG) c_max / (1 + xd'' sin(phi))
    R(theta) = R20 (1 + 0.004 (theta - 20))      minimum case only

Why KG: a loaded generator holds its terminal voltage by raising the voltage behind xd''. Its real fault current is
therefore higher than c Un alone would give. A smaller impedance brings that back.

KT applies to the maximum current only.

If the generator runs above its rated voltage for long periods, UrG (1 + pG) takes the place of UrG. pG is the field
`voltage_control_range_percent`.

### Which c_max goes into KT at low voltage?

A 20/0.4 kV transformer has two places where c appears: the voltage at the fault, and c_max inside KT. With a tolerance of
10 % the textbook puts 1.10 in both. Programs differ. One commercial program keeps 1.10 at the fault but puts
1.05 into KT unless you change it (private study notes, short-circuit engine). The impedance is then 4.5 % smaller and the current higher.

You choose with `lv_correction_c_max`. A new study in the workbench starts with 1.05, the safe side for equipment. A stored
command without the field keeps the textbook rule.

### Impedance tolerance

A transformer ordered with uk = 6 % may leave the factory with 5.4 % or 6.6 %. Before it is measured you do not know. Give
the tolerance (`impedance_tolerance_percent`) and every study takes the pessimistic end:

| Study | Impedance used | Why |
| --- | --- | --- |
| load flow, motor starting, stability | z (1 + tolerance) | more voltage drop |
| maximum fault current, arc flash, ANSI duty | z (1 - tolerance) | more current |
| minimum fault current | z (1 + tolerance) | less current for the relay to see |

By hand: 1 MVA, 20/0.4 kV, uk = 6 %, tolerance 10 %, strong grid. Rated current 1.443 kA. The maximum current is about
1.443 x 1.1 / 0.054 = 29.4 kA instead of 26.5 kA, before KT. A breaker for 25 kA fails either way, one for 28 kA only
because of the tolerance.

Enter 0 once the test report gives the measured value.

### Generator with its own transformer

In a power station the generator feeds one unit transformer. The pair gets one factor for both, because the taps and the
excitation work together:

    with taps under load:     KS  = (UnQ / UrG / tr)^2 c_max / (1 + abs(xd'' - xT) sin(phi))
    without:                  KSO = UnQ / (UrG (1 + pG) tr) c_max / (1 + xd'' sin(phi))

tr is the rated voltage ratio of the transformer. Mark the pair with `power_station_transformer_id` on the generator and
`oltc` on the transformer.

The factor depends on where the fault is. In the network both impedances get KS. At the generator terminals or in the
station auxiliaries the generator gets KG alone, the transformer keeps its plain impedance, and the fault is driven by
c UrG. So one study solves the network once for the grid side and once for each unit with a fault behind its transformer.
How do we know which side a terminal is on? Take the transformer out. What still hangs together with the generator is the
generator side. If the grid hangs there too, the pair is not a unit and the study says so.

## 2. By hand: a 25 MVA, 110/21 kV transformer with uk = 11 % and ur = 0.4 %

    xT = sqrt(0.11^2 - 0.004^2) = 0.1099
    KT = 0.95 x 1.1 / (1 + 0.6 x 0.1099) = 0.980

The fault current rises by about 2 % where this transformer is the only impedance.

## 3. Peak current

    kappa = 1.02 + 0.98 exp(-3 R/X)
    ip = kappa sqrt(2) Ik''

With no resistance kappa is 2: the direct component does not decay. In a meshed network the parts have different R/X,
so one ratio at 50 Hz is not enough. We solve the network again at 0.4 times the frequency (20 Hz at 50 Hz) with
the same resistances, then

    R/X = 0.4 Rc / Xc

For this step a generator uses the fictitious resistance RGf (0.05, 0.07 or 0.15 times xd'').

## 4. Near or far from generators

A fault is near a generator when a synchronous machine feeds more than twice its rated current, or when motors add
more than 5 %.

Far away nothing decays: Ib = Ik''.

The steady-state current is Ik'' without the motors, also when only motors make the fault "near". Close to a generator it
needs the factor lambda, which we do not have.

Near, each machine loses part of its current before the contacts open:

    mu = a + b exp(-c Ik''/Ir)       from the table for t_min, 1 up to twice the rated current
    q  = a + b ln(MW per pole pair)  for motors, on top of mu

    Ib = abs(Ik'' - sum of (dU / (c Un / sqrt(3))) (1 - mu q) Ik''_machine)

dU is the voltage drop over the reactance of the machine. The further away the machine, the smaller dU, and the less its
decay matters at the fault.

## 5. Thermal current

    m = (exp(4 f T ln(kappa - 1)) - 1) / (2 f T ln(kappa - 1))
    Ith = Ik'' sqrt(m + n)

m is the heat of the direct component. n describes the decay of the alternating component. We use n = 1: exact far from
generators, too high (so safe) near them.

## 6. Is the breaker strong enough?

Give a switch its ratings, and the maximum three-phase study compares them:

| Rating | Compared with |
| --- | --- |
| `rated_making_ka` (peak) | ip |
| `rated_breaking_ka` | Ib, or Ik'' where Ib is not known |
| `rated_short_time_ka` for `rated_short_time_s` | Ith, at equal heat: Icw^2 Tcw = Ith^2 Tk |

A fault that lasts longer than the rated time lowers the allowed current by sqrt(Tcw / Tk). A shorter fault does not raise
it. We use the whole current of the busbar. A breaker in one feeder sees a little less, because its own feeder does not flow
through it.

## Hot and cold conductors

Copper and aluminium gain about 0.4 % resistance per degree. The same cable therefore has two honest resistances:

    R(theta) = R20 (1 + 0.004 (theta - 20))

| Question | Temperature |
| --- | --- |
| Voltage drop and losses | in operation, for example 70 or 90 degC: 20 to 28 % more than at 20 degC |
| Largest fault current | 20 degC, because a cold cable limits least |
| Smallest fault current, IEC 60909 | the end of the fault, for example 160 or 250 degC |

You enter R at 20 degC once, and the two temperatures. Each study picks its own.

## What it does not do

| Missing | Why |
| --- | --- |
| Steady-state current near generators | needs lambda curves; our books print them only as graphs |
| Breaking current of unbalanced faults near generators | our books give no formula |
| n below 1 | upper bound used instead |
| The off-load tap range pT of a unit transformer | counted as zero |
| Direct component and asymmetrical breaking current of a breaker | only the symmetrical Ib is compared |

We do not own IEC 60909-0. The factors come from two textbooks of 2002. Have the result checked before it carries a
safety decision.

The books disagree once. For motors at 0.25 s, Kasikci prints 0.12 and Das 0.10 for the slope of q. We use 0.10. Whoever
gets access to the standard should check this first.

## How we know it is right

| Check | Reference |
| --- | --- |
| Ik'', ip and Ith in a looped 110/20/0.4 kV network, both cases, with and without generator | pandapower to 1e-9 |
| Phase-to-phase and phase-to-earth, both cases | pandapower to 1e-6 |
| One generator; one motor beside a grid | hand calculation from the rating plate |
| Breaking current behind four vector groups | all equal: a winding shift must not change it |
| Generator with unit transformer: faults on both sides, with and without taps under load, both cases | pandapower to 1e-9 |
| Ten busbars of a plant from 33 kV to 0.4 kV, solved by a commercial program (private study notes) | Ik'' equal in all printed digits; ip 0 to 0.7 % lower; Ith within 0.2 %, except near a generator, where our upper bound is 13 % higher |
| Seven textbook machines, private | Ik'' and ip within 0.6 % for six of them; Ib within 2.6 % for five |

Two generator and motor cases differ more. We looked into both:

- The largest generator: our Ik'', ip and Ib are 3 to 4 % higher. The worked text uses a KG that does not follow from its
  own formula. The table next to it prints the KG we get.
- The largest synchronous motor: Ik'' and ip agree, our Ib is 5.5 % higher. The printed mu does not follow from the
  printed current, rating and equation. We follow the equation.

Our Ib is a little high for one more reason. We use the formula for meshed networks everywhere. For a single machine with
a high resistance it gives slightly more than mu q Ik''.

One thing pandapower does not confirm: at 60 Hz it computes m as if the grid had 50 Hz. We compare Ith at 50 Hz only.
