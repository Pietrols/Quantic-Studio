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

## What it does not do

| Missing | Why |
| --- | --- |
| Steady-state current near generators | needs lambda curves; our books print them only as graphs |
| Breaking current of unbalanced faults near generators | our books give no formula |
| Power station units (KS, KSO) | not built; the study stops and names the element |
| Generators with a voltage range | our books give no factor; the study stops |
| n below 1 | upper bound used instead |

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
| Seven textbook machines, private | Ik'' and ip within 0.6 % for six of them; Ib within 2.6 % for five |

Two generator and motor cases differ more. We looked into both:

- The largest generator: our Ik'', ip and Ib are 3 to 4 % higher. The worked text uses a KG that does not follow from its
  own formula. The table next to it prints the KG we get.
- The largest synchronous motor: Ik'' and ip agree, our Ib is 5.5 % higher. The printed mu does not follow from the
  printed current, rating and equation. We follow the equation.

Our Ib is a little high for one more reason. We use the formula for meshed networks everywhere. For a single machine with
a high resistance it gives slightly more than mu q Ik''.

One thing pandapower does not confirm: at 60 Hz it computes m as if the grid had 50 Hz. We compare Ith at 50 Hz only.
